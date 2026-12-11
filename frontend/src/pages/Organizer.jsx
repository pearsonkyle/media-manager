import { lazy, Suspense, useState } from "react";
const Decisions = lazy(() => import("./OrganizerDecisions"));
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Check, Play, ShieldCheck, ShieldAlert, Terminal } from "lucide-react";
import { api, cx } from "../lib";
import { Button, Chip, Empty, ErrorBox, Note, PageHeader, Segmented, SkeletonRows, Spinner } from "../components/ui";

const short = (p) => (p || "").replace(/^\/mnt\/media\//, "");
const when = (t) => (t ? new Date(t * 1000).toLocaleString() : "");

function inline(s) {
  const out = [];
  const re = /(\*\*[^*]+\*\*|`[^`]+`)/g;
  let last = 0, m, i = 0;
  while ((m = re.exec(s))) {
    if (m.index > last) out.push(s.slice(last, m.index));
    const t = m[0];
    out.push(t.startsWith("**") ? <b key={i++} className="text-zinc-100">{t.slice(2, -2)}</b> : <code key={i++} className="break-all rounded bg-zinc-800 px-1 text-[0.85em] text-zinc-200">{t.slice(1, -1)}</code>);
    last = m.index + t.length;
  }
  if (last < s.length) out.push(s.slice(last));
  return out;
}

/** Tiny renderer for the organizer's report.md (headings, bullet lists, bold, code). Long sections collapse. */
function Report({ md }) {
  const sections = [];
  let cur = { title: null, lines: [] };
  for (const line of md.split("\n")) {
    if (line.startsWith("## ")) { sections.push(cur); cur = { title: line.slice(3), lines: [] }; }
    else cur.lines.push(line);
  }
  sections.push(cur);
  const body = (lines) => lines.filter((l) => l.trim()).map((l, i) => {
    if (l.startsWith("# ")) return <h2 key={i} className="text-lg font-bold">{l.slice(2)}</h2>;
    const m = l.match(/^(\s*)- (.*)$/);
    if (m) return <div key={i} className={cx("break-words text-sm text-zinc-400", m[1] ? "pl-8" : "pl-3")}>• {inline(m[2])}</div>;
    return <p key={i} className="text-sm text-zinc-400">{inline(l)}</p>;
  });
  return (
    <div className="space-y-2">
      {sections.map((s, i) => !s.title ? <div key={i} className="space-y-1">{body(s.lines)}</div> : (
        <details key={i} open={/needs a decision/i.test(s.title)} className="rounded-xl bg-zinc-900/70 p-3 ring-1 ring-white/5">
          <summary className="cursor-pointer text-sm font-semibold">{s.title} <span className="font-normal text-zinc-500">({s.lines.filter((l) => /^\s*- /.test(l)).length})</span></summary>
          <div className="mt-2 max-h-[60vh] space-y-0.5 overflow-auto">{body(s.lines)}</div>
        </details>
      ))}
    </div>
  );
}

function ApplyDialog({ plan, onClose }) {
  const qc = useQueryClient();
  const [ok, setOk] = useState(false);
  const [conflictsOk, setConflictsOk] = useState(false);
  const go = useMutation({
    mutationFn: () => api("/api/organizer/apply", { method: "POST", body: { counts: plan.counts, mtime: plan.mtime, conflicts_ok: conflictsOk } }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["organizer"] }); onClose(); },
  });
  return (
    <div className="fixed inset-0 z-[60] flex items-end justify-center bg-black/60 backdrop-blur-sm sm:items-center" onClick={onClose}>
      <div className="pb-safe max-h-[90vh] w-full max-w-2xl overflow-auto rounded-t-3xl bg-zinc-900 p-5 ring-1 ring-white/10 sm:rounded-3xl" onClick={(e) => e.stopPropagation()}>
        <h2 className="flex items-center gap-2 text-lg font-bold"><AlertTriangle className="text-amber-400" size={20} />Apply the organizer plan?</h2>
        <p className="mt-1 text-sm text-zinc-400">Runs <code>organize.py apply</code> on the whole library (plan from {when(plan.mtime)}). Moves are journaled; deletions are permanent.</p>
        <div className="my-3 flex flex-wrap gap-2">{Object.entries(plan.counts).map(([k, v]) => <Chip key={k} tone={k.startsWith("delete") ? "bad" : "blue"}>{k}: {v}</Chip>)}</div>
        {plan.missing_src > 0 && <div className="mb-3"><Note>{plan.missing_src} row(s) refer to files that no longer exist (an old plan?). They will fail harmlessly, but consider running a new plan first.</Note></div>}
        <div className="mb-1 text-sm font-semibold">Every deletion ({plan.deletes.length})</div>
        <div className="max-h-64 space-y-0.5 overflow-auto rounded-xl bg-zinc-950/60 p-2 text-xs">
          {plan.deletes.length ? plan.deletes.map((r, i) => <div key={i} className="break-all"><span className={r.action === "delete_dupe" ? "text-red-400" : "text-zinc-500"}>{r.action}</span> {short(r.src)} <span className="text-zinc-600">{r.note}</span></div>) : <span className="text-zinc-500">none</span>}
        </div>
        {plan.conflicts.length > 0 && (
          <label className="mt-3 flex items-start gap-2 text-sm text-amber-200"><input type="checkbox" checked={conflictsOk} onChange={(e) => setConflictsOk(e.target.checked)} className="mt-1 accent-amber-500" />
            The plan touches {plan.conflicts.length} file(s) of downloads the pipeline hasn't filed yet. Apply anyway.</label>
        )}
        <label className="mt-3 flex items-center gap-2 text-sm"><input type="checkbox" checked={ok} onChange={(e) => setOk(e.target.checked)} className="accent-amber-500" />I've looked at the deletions above</label>
        {go.isError && <div className="mt-2"><ErrorBox error={go.error} /></div>}
        <div className="mt-4 flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button variant="danger" disabled={!ok || (plan.conflicts.length > 0 && !conflictsOk) || go.isPending} onClick={() => go.mutate()}>Apply</Button>
        </div>
      </div>
    </div>
  );
}

export default function Organizer() {
  const qc = useQueryClient();
  const [tab, setTab] = useState("decide");
  const [force, setForce] = useState(false);
  const [applying, setApplying] = useState(false);
  const q = useQuery({ queryKey: ["organizer"], queryFn: () => api("/api/organizer"), refetchInterval: (qq) => (qq.state.data?.state?.running ? 2000 : 30_000) });
  const plan = useMutation({ mutationFn: () => api("/api/organizer/plan", { method: "POST", body: { force } }), onSuccess: () => qc.invalidateQueries({ queryKey: ["organizer"] }) });
  if (q.isError) return <ErrorBox error={q.error} />;
  if (!q.data) return <SkeletonRows n={5} />;
  const d = q.data, st = d.state, p = d.plan;
  return (
    <div>
      <PageHeader title="Organizer" sub="Library-wide cleanup with media-organizer (plan → review → apply)" />
      <div className="mb-4 flex flex-wrap items-center gap-2">
        {d.plex.plan_allowed ? <Chip tone="ok"><ShieldCheck size={12} />Plex DB fresh: {d.plex.on_disk}/{d.plex.indexed} files at their paths</Chip>
          : <Chip tone="bad"><ShieldAlert size={12} />Plex DB stale: {d.plex.on_disk}/{d.plex.indexed}. Rescan in Plex first (plan refuses)</Chip>}
        {!d.plex.plan_allowed && <label className="flex items-center gap-1.5 text-xs text-zinc-400"><input type="checkbox" checked={force} onChange={(e) => setForce(e.target.checked)} className="accent-amber-500" />--force</label>}
        <Button variant="primary" icon={st.running ? null : Play} disabled={!!st.running || plan.isPending || !d.venv_ok} onClick={() => plan.mutate()}>
          {st.running ? <><Spinner />Running {st.running}…</> : "Run organizer plan"}
        </Button>
        {p && !p.applied && <Button variant="danger" disabled={!!st.running} onClick={() => setApplying(true)}>Apply plan…</Button>}
        {p?.applied && <Chip tone="ok"><Check size={12} />This plan was applied</Chip>}
      </div>
      {plan.isError && <div className="mb-3"><ErrorBox error={plan.error} /></div>}
      {!d.venv_ok && <div className="mb-3"><ErrorBox error={`organizer venv missing at ${d.organizer}/.venv`} /></div>}
      {(st.running || st.log) && (
        <details open={!!st.running || st.rc} className="mb-4 rounded-xl bg-zinc-950 p-3 ring-1 ring-white/5">
          <summary className="flex cursor-pointer items-center gap-2 text-sm"><Terminal size={14} />{st.running ? `organize.py ${st.running} running…` : `last run: exit ${st.rc} at ${when(st.finished)}`}</summary>
          <pre className="mt-2 max-h-72 overflow-auto whitespace-pre-wrap text-xs text-zinc-400">{st.log || "…"}</pre>
        </details>
      )}
      {p ? (
        <>
          <div className="mb-3 flex flex-wrap items-center gap-2 text-sm">
            <span className="text-zinc-400">plan.tsv from {when(p.mtime)}:</span>
            {Object.entries(p.counts).map(([k, v]) => <Chip key={k} tone={k.startsWith("delete") ? "bad" : "blue"}>{k} {v}</Chip>)}
            {p.missing_src > 0 && <Chip tone="warn">{p.missing_src} rows: source no longer exists</Chip>}
          </div>
          {p.conflicts.length > 0 && <div className="mb-3"><Note>This plan touches {p.conflicts.length} file(s) of downloads that are still in the pipeline (e.g. {short(p.conflicts[0].src)}). Finish or skip those first.</Note></div>}
          <div className="-mx-4 mb-3 overflow-x-auto px-4 scrollbar-none sm:mx-0 sm:px-0"><Segmented value={tab} onChange={setTab} options={[["decide", "Needs a decision"], ["report", "Report"], ["deletes", `Deletions (${p.deletes.length})`], ["moves", `Moves (${p.moves_total})`]]} /></div>
          {tab === "decide" && <Suspense fallback={<SkeletonRows n={4} />}><Decisions /></Suspense>}
          {tab === "report" && (d.report ? <Report md={d.report} /> : <Empty>No report.md yet. Run a plan.</Empty>)}
          {tab === "deletes" && (
            <div className="space-y-1 text-xs">{p.deletes.map((r, i) => <div key={i} className="break-all rounded-lg bg-zinc-900/70 px-2 py-1.5"><Chip tone={r.action === "delete_dupe" ? "bad" : "default"} className="mr-1.5">{r.action}</Chip>{short(r.src)} <span className="text-zinc-500">{r.note}</span></div>)}</div>
          )}
          {tab === "moves" && (
            <div className="space-y-1 text-xs">
              {p.moves_sample.map((r, i) => <div key={i} className="break-all rounded-lg bg-zinc-900/70 px-2 py-1.5"><span className="text-zinc-400">{short(r.src)}</span> <span className="text-zinc-600">→</span> <span className="text-zinc-200">{short(r.dst)}</span></div>)}
              {p.moves_total > p.moves_sample.length && <div className="text-zinc-500">…and {p.moves_total - p.moves_sample.length} more (full list in out/plan.tsv)</div>}
            </div>
          )}
        </>
      ) : <Empty>No plan yet. Run one to see what the organizer would change. It touches nothing until you apply.</Empty>}
      {applying && p && <ApplyDialog plan={p} onClose={() => setApplying(false)} />}
    </div>
  );
}
