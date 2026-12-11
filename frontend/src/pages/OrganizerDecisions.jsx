import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ChevronDown, EyeOff, Eye, FileText, Film, Subtitles, Trash2 } from "lucide-react";
import { api, cx, human } from "../lib";
import { Button, Chip, Empty, ErrorBox, Note, SkeletonRows, ToggleChip } from "../components/ui";

const KIND_ICON = { video: Film, subtitle: Subtitles, other: FileText };
const split = (p) => { const i = p.lastIndexOf("/"); return [p.slice(0, i), p.slice(i + 1)]; };

function ConfirmDelete({ items, onClose, onDone }) {
  const total = items.reduce((n, i) => n + (i.size || 0), 0);
  const phrase = `delete ${items.length} files`;
  const go = useMutation({
    mutationFn: () => api("/api/organizer/decisions/delete", { method: "POST", body: { paths: items.map((i) => i.path), confirm: phrase } }),
    onSuccess: (r) => onDone(r),
  });
  const r = go.data;
  return (
    <div className="fixed inset-0 z-[60] flex items-end justify-center bg-black/60 backdrop-blur-sm sm:items-center" onClick={onClose}>
      <div className="pb-safe max-h-[88vh] w-full max-w-xl overflow-auto rounded-t-3xl bg-zinc-900 p-5 ring-1 ring-white/10 sm:rounded-3xl" onClick={(e) => e.stopPropagation()}>
        {!r ? (
          <>
            <h2 className="flex items-center gap-2 text-lg font-bold"><AlertTriangle size={20} className="text-red-400" />Delete {items.length} file{items.length > 1 ? "s" : ""}?</h2>
            <p className="mt-1 text-sm text-zinc-400">{human(total)} from the media drive. This can't be undone. Files of active downloads or ones the current plan still moves are refused.</p>
            <div className="mt-3 max-h-60 space-y-0.5 overflow-auto rounded-xl bg-zinc-950/60 p-2 text-xs">
              {items.map((i) => <div key={i.path} className="break-all text-zinc-300">{i.path} <span className="text-zinc-600">{human(i.size)}</span></div>)}
            </div>
            {go.isError && <div className="mt-2"><ErrorBox error={go.error} /></div>}
            <div className="mt-4 flex justify-end gap-2">
              <Button variant="ghost" onClick={onClose}>Cancel</Button>
              <Button variant="danger" icon={Trash2} disabled={go.isPending} onClick={() => go.mutate()}>Delete {items.length}</Button>
            </div>
          </>
        ) : (
          <>
            <h2 className="text-lg font-bold">Deleted {r.deleted.length} file{r.deleted.length === 1 ? "" : "s"} ({human(r.freed)})</h2>
            {r.refused.length > 0 && (
              <div className="mt-3"><Note>{r.refused.length} refused:</Note>
                <div className="mt-2 max-h-48 space-y-0.5 overflow-auto text-xs">{r.refused.map((x) => <div key={x.path} className="break-all"><span className="text-zinc-300">{x.path}</span> <span className="text-amber-300">{x.why}</span></div>)}</div>
              </div>
            )}
            <p className="mt-3 text-xs text-zinc-500">Logged to organizer-decisions.jsonl. Run a new plan to refresh the list.</p>
            <div className="mt-4 flex justify-end"><Button onClick={onClose}>Done</Button></div>
          </>
        )}
      </div>
    </div>
  );
}

function Group({ g, sel, toggle, setMany, showHidden, dismiss }) {
  const [open, setOpen] = useState(g.items.length <= 12);
  const items = g.items.filter((i) => i.exists && (showHidden || !i.dismissed));
  const gone = g.items.filter((i) => !i.exists).length;
  if (!items.length) return null;
  const all = items.every((i) => sel.has(i.path));
  const size = items.reduce((n, i) => n + (i.size || 0), 0);
  return (
    <section className="rounded-2xl bg-zinc-900/60 ring-1 ring-white/5">
      <div className="flex items-start gap-3 p-3 sm:p-4">
        <input type="checkbox" aria-label={`Select all ${g.label}`} checked={all} onChange={() => setMany(items.map((i) => i.path), !all)} className="mt-1 h-5 w-5 shrink-0 accent-amber-500" />
        <button onClick={() => setOpen(!open)} className="min-w-0 flex-1 text-left">
          <div className="flex flex-wrap items-baseline gap-x-2 font-semibold">{g.label}<span className="text-sm font-normal text-zinc-500">{items.length} · {human(size)}</span>{gone > 0 && <span className="text-xs font-normal text-zinc-600">{gone} already gone</span>}</div>
          <p className="mt-0.5 text-xs text-zinc-400">{g.hint}</p>
        </button>
        <button onClick={() => setOpen(!open)} aria-label={open ? "Collapse" : "Expand"} className="rounded-lg p-2 text-zinc-500 hover:bg-white/5"><ChevronDown size={18} className={cx("transition", open && "rotate-180")} /></button>
      </div>
      {open && (
        <ul className="divide-y divide-white/5 border-t border-white/5">
          {items.map((i) => {
            const [dir, name] = split(i.path);
            const Icon = KIND_ICON[i.kind];
            return (
              <li key={i.path} className={cx("flex items-start gap-3 px-3 py-2.5 sm:px-4", i.dismissed && "opacity-50")}>
                <input type="checkbox" aria-label={`Select ${name}`} checked={sel.has(i.path)} onChange={() => toggle(i.path)} className="mt-0.5 h-5 w-5 shrink-0 accent-amber-500" />
                <label className="min-w-0 flex-1 cursor-pointer" onClick={() => toggle(i.path)}>
                  <div className="flex items-start gap-1.5 text-sm"><Icon size={14} className="mt-0.5 shrink-0 text-zinc-500" /><span className="break-all text-zinc-100">{name}</span></div>
                  <div className="mt-0.5 break-all text-xs text-zinc-500">{dir} · {human(i.size)}</div>
                  {g.key === "dupe" || g.key === "plex" || g.key === "misc" ? <div className="mt-0.5 break-words text-xs text-amber-200/80">{i.reason}</div> : null}
                </label>
                <button onClick={() => dismiss.mutate({ paths: [i.path], on: !i.dismissed })} title={i.dismissed ? "Show again" : "Hide: I've dealt with it / keep it"}
                  className="rounded-lg p-2 text-zinc-500 hover:bg-white/5 hover:text-zinc-300">{i.dismissed ? <Eye size={16} /> : <EyeOff size={16} />}</button>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

export default function Decisions() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["org-decisions"], queryFn: () => api("/api/organizer/decisions") });
  const [sel, setSel] = useState(() => new Set());
  const [showHidden, setShowHidden] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const dismiss = useMutation({
    mutationFn: (b) => api("/api/organizer/decisions/dismiss", { method: "POST", body: b }),
    onSettled: () => qc.invalidateQueries({ queryKey: ["org-decisions"] }),
  });
  const byPath = useMemo(() => new Map((q.data?.groups || []).flatMap((g) => g.items.map((i) => [i.path, i]))), [q.data]);
  if (q.isError) return <ErrorBox error={q.error} />;
  if (!q.data) return <SkeletonRows n={5} />;
  const toggle = (p) => setSel((s) => { const n = new Set(s); n.has(p) ? n.delete(p) : n.add(p); return n; });
  const setMany = (ps, on) => setSel((s) => { const n = new Set(s); ps.forEach((p) => (on ? n.add(p) : n.delete(p))); return n; });
  const chosen = [...sel].map((p) => byPath.get(p)).filter(Boolean);
  const visible = q.data.groups.reduce((n, g) => n + g.items.filter((i) => i.exists && !i.dismissed).length, 0);
  return (
    <div className="pb-24">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <p className="text-sm text-zinc-400">{visible} file{visible === 1 ? "" : "s"} the plan left alone. Select what you don't need and delete it, or hide what you're keeping.</p>
        <ToggleChip on={showHidden} onClick={() => setShowHidden(!showHidden)} icon={EyeOff}>Hidden</ToggleChip>
      </div>
      {!q.data.total ? <Empty>Nothing needs a decision.</Empty> : (
        <div className="space-y-3">
          {q.data.groups.map((g) => <Group key={g.key} g={g} sel={sel} toggle={toggle} setMany={setMany} showHidden={showHidden} dismiss={dismiss} />)}
        </div>
      )}
      {chosen.length > 0 && (
        <div className="fixed inset-x-0 bottom-[calc(env(safe-area-inset-bottom)+4.25rem)] z-50 px-3 md:bottom-4 md:left-[76px] lg:left-56">
          <div className="mx-auto flex max-w-3xl items-center gap-2 rounded-2xl bg-zinc-800/95 p-2.5 pl-4 shadow-2xl ring-1 ring-white/10 backdrop-blur">
            <span className="min-w-0 flex-1 text-sm"><b>{chosen.length}</b> selected · {human(chosen.reduce((n, i) => n + (i.size || 0), 0))}</span>
            <Button variant="ghost" onClick={() => setSel(new Set())}>Clear</Button>
            <Button variant="ghost" icon={EyeOff} onClick={() => { dismiss.mutate({ paths: chosen.map((i) => i.path), on: true }); setSel(new Set()); }}>Hide</Button>
            <Button variant="danger" icon={Trash2} onClick={() => setConfirm(true)}>Delete</Button>
          </div>
        </div>
      )}
      {confirm && <ConfirmDelete items={chosen} onClose={() => setConfirm(false)}
        onDone={() => { setSel(new Set()); qc.invalidateQueries({ queryKey: ["org-decisions"] }); qc.invalidateQueries({ queryKey: ["organizer"] }); }} />}
    </div>
  );
}
