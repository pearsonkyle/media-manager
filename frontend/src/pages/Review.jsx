import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Check, ChevronDown, Eye, Film, SkipForward, Trophy, Tv, Wand2 } from "lucide-react";
import { api, cx, human, pad, useDebounced } from "../lib";
import { Button, Chip, Empty, ErrorBox, Input, Note, PageHeader, Segmented, SkeletonRows } from "../components/ui";

const short = (p) => (p || "").replace(/^\/mnt\/media\//, "");
const resOf = (s) => (s?.height ? (s.height >= 1600 ? "2160p" : s.height >= 1000 ? "1080p" : s.height >= 700 ? "720p" : `${s.height}p`) : "?");

function PlanRows({ rows }) {
  if (!rows?.length) return <div className="text-xs text-zinc-500">No file actions.</div>;
  return (
    <div className="space-y-1 text-xs">
      {rows.map((r, i) => (
        <div key={i} className="break-all rounded-lg bg-zinc-950/60 px-2 py-1.5">
          <Chip tone={r.action === "move" ? "blue" : r.action === "delete_dupe" ? "bad" : "default"} className="mr-1.5">
            {r.action === "move" ? "move" : r.action === "delete_dupe" ? "delete copy" : "delete junk"}
          </Chip>
          <span className="text-zinc-400">{short(r.src)}</span>
          {r.dst && <><span className="mx-1 text-zinc-600">→</span><span className="text-zinc-100">{short(r.dst)}</span></>}
          {r.note && <span className="ml-1.5 text-zinc-500">({r.note})</span>}
        </div>
      ))}
    </div>
  );
}

function Spec({ s, best }) {
  if (!s?.exists) return <div className="text-red-400">file missing</div>;
  return (
    <div className={cx("rounded-xl p-2.5 ring-1", best ? "bg-emerald-500/10 ring-emerald-500/30" : "bg-zinc-950/60 ring-white/5")}>
      <div className="mb-1 break-all text-zinc-300">{short(s.file)}</div>
      <div className="flex flex-wrap gap-1">
        {best && <Chip tone="ok"><Trophy size={11} />better</Chip>}
        <Chip>{s.width}×{s.height} ({resOf(s)})</Chip><Chip>{s.codec || "?"}</Chip>
        <Chip>{s.bitrate ? `${Math.round(s.bitrate / 1000)} kbps` : "? kbps"}</Chip>
        <Chip>{s.duration_min ?? "?"} min</Chip><Chip>{human(s.size)}</Chip>
        {s.low_source && <Chip tone="bad">CAM/TS</Chip>}
      </div>
    </div>
  );
}

function Compare({ list, kind, res, setRes, labels, setLabels }) {
  return (
    <div className="space-y-3">
      {list.map((d) => (
        <div key={d.src + d.file} className="rounded-xl bg-zinc-900 p-3 ring-1 ring-amber-500/20">
          <div className="mb-2 text-xs font-semibold text-amber-300">
            Already in your library{d.season != null ? `: S${pad(d.season)}E${pad(d.episode)}` : ""}
          </div>
          <div className="grid gap-2 text-xs sm:grid-cols-2">
            <div><div className="mb-1 text-zinc-500">New download</div><Spec s={d.new} best={d.better === "new"} /></div>
            <div><div className="mb-1 text-zinc-500">In your library</div><Spec s={d.old} best={d.better === "old"} /></div>
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <Segmented size="sm" value={res[d.src] || ""} onChange={(v) => setRes({ ...res, [d.src]: v })}
              options={[["replace", "Use new, delete old"], ["keep_old", "Keep old, delete new"], ["both", kind === "movie" ? "Keep both (editions)" : "Keep both (versions)"]]} />
            {res[d.src] === "both" && (
              <input value={labels[d.src] ?? resOf(d.new)} onChange={(e) => setLabels({ ...labels, [d.src]: e.target.value })}
                className="w-28 rounded-lg bg-zinc-950 px-2 py-1 text-xs ring-1 ring-white/10 outline-none" placeholder="label" />
            )}
          </div>
        </div>
      ))}
    </div>
  );
}

function Lookup({ kind, q, onPick }) {
  const dq = useDebounced(q, 400);
  const s = useQuery({ queryKey: ["lookup", kind, dq], queryFn: () => api(`/api/search?${new URLSearchParams({ q: dq, kind: kind === "movie" ? "movies" : "shows" })}`), enabled: dq.trim().length > 1, staleTime: 300_000 });
  const res = (s.data?.results || s.data || []).slice(0, 6);
  if (!res.length) return null;
  return (
    <div className="flex flex-wrap gap-1.5">
      {res.map((r) => (
        <button key={`${r.kind}${r.id}`} onClick={() => onPick(r)} className="rounded-full bg-zinc-800 px-2.5 py-1 text-xs text-zinc-300 ring-1 ring-white/10 hover:bg-zinc-700">
          {r.title} {r.year ? `(${r.year})` : ""}
        </button>
      ))}
    </div>
  );
}

function Editor({ it, onChange }) {
  const ident = it.plan?.identity || {};
  const intent = it.intent || {};
  const [kind, setKind] = useState(ident.kind || (it.category === "tv" ? "tv" : "movie"));
  const [title, setTitle] = useState(ident.title || intent.title || ident.parsed?.title || "");
  const [year, setYear] = useState(ident.year || intent.year || ident.parsed?.year || "");
  const [show, setShow] = useState(ident.show?.name || intent.show || ident.parsed?.title || "");
  const [tvmaze, setTvmaze] = useState(ident.show?.id || intent.tvmaze_id || "");
  const [season, setSeason] = useState(intent.season ?? "");
  const [episode, setEpisode] = useState(intent.episode ?? "");
  const [tmdb, setTmdb] = useState(ident.tmdb_id || "");
  useEffect(() => {
    onChange(kind === "movie" ? { kind, title, year, tmdb_id: tmdb } : { kind, show, tvmaze_id: tvmaze, season, episode });
  }, [kind, title, year, show, tvmaze, season, episode, tmdb]); // eslint-disable-line
  const field = "rounded-lg bg-zinc-950 px-2.5 py-1.5 text-sm ring-1 ring-white/10 outline-none focus:ring-accent/60";
  return (
    <div className="space-y-2">
      <Segmented size="sm" value={kind} onChange={setKind} options={[["movie", "Movie", Film], ["tv", "TV", Tv]]} />
      {kind === "movie" ? (
        <>
          <div className="flex flex-wrap gap-2">
            <input className={cx(field, "min-w-0 flex-1")} value={title} onChange={(e) => { setTitle(e.target.value); setTmdb(""); }} placeholder="Title" />
            <input className={cx(field, "w-24")} value={year} onChange={(e) => setYear(e.target.value)} placeholder="Year" inputMode="numeric" />
          </div>
          <Lookup kind="movie" q={title} onPick={(r) => { setTitle(r.title); setYear(r.year); setTmdb(r.tmdb_id || r.id); }} />
        </>
      ) : (
        <>
          <div className="flex flex-wrap gap-2">
            <input className={cx(field, "min-w-0 flex-1")} value={show} onChange={(e) => { setShow(e.target.value); setTvmaze(""); }} placeholder="Show" />
            <input className={cx(field, "w-20")} value={season} onChange={(e) => setSeason(e.target.value)} placeholder="Season" inputMode="numeric" />
            <input className={cx(field, "w-20")} value={episode} onChange={(e) => setEpisode(e.target.value)} placeholder="Ep" inputMode="numeric" />
          </div>
          <Lookup kind="tv" q={show} onPick={(r) => { setShow(r.title); setTvmaze(r.tvmaze_id || r.id); }} />
          <div className="text-xs text-zinc-500">Season/episode are optional: set them when the file names don't say which episode it is.{tvmaze ? ` TVmaze #${tvmaze}.` : ""}</div>
        </>
      )}
    </div>
  );
}

function Item({ it }) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [edit, setEdit] = useState(false);
  const [override, setOverride] = useState(null);
  const [res, setRes] = useState({});
  const [labels, setLabels] = useState({});
  const [confirm, setConfirm] = useState(false);
  const body = () => ({ ...(edit && override ? { override } : {}), resolutions: res, labels });
  const prev = useMutation({ mutationFn: () => api(`/api/items/${it.hash}/preview`, { method: "POST", body: body() }) });
  useEffect(() => { if (open && !prev.data && !prev.isPending) prev.mutate(); }, [open]); // eslint-disable-line
  const done = () => { qc.invalidateQueries({ queryKey: ["review"] }); qc.invalidateQueries({ queryKey: ["history"] }); qc.invalidateQueries({ queryKey: ["pipeline"] }); };
  const apply = useMutation({ mutationFn: (extra) => api(`/api/items/${it.hash}/apply`, { method: "POST", body: { ...body(), ...extra } }), onSuccess: done });
  const skip = useMutation({ mutationFn: () => api(`/api/items/${it.hash}/skip`, { method: "POST" }), onSuccess: done });
  const p = prev.data;
  const dupes = p?.compare || [];
  const rowsPreview = p ? p.rows : it.plan?.rows;
  const deletesDupe = (rowsPreview || []).filter((r) => r.action === "delete_dupe");
  const unresolved = dupes.some((d) => !res[d.src]);
  return (
    <div className="rounded-2xl bg-zinc-900/70 p-3 ring-1 ring-white/5 sm:p-4">
      <button className="flex w-full items-start gap-2 text-left" onClick={() => setOpen(!open)}>
        <div className="min-w-0 flex-1">
          <div className="break-all text-sm font-semibold">{it.name}</div>
          <div className="mt-1 text-xs text-amber-300/90">{it.note}</div>
          <div className="mt-1 text-xs text-zinc-500">{it.category || "no category"} · {new Date((it.finished_ts || it.updated_ts) * 1000).toLocaleString()} · {short(it.content_path)}</div>
        </div>
        <Chip tone={it.state === "failed" ? "bad" : "warn"}>{it.state === "failed" ? "Failed" : "Review"}</Chip>
        <ChevronDown size={18} className={cx("mt-0.5 shrink-0 text-zinc-500 transition", open && "rotate-180")} />
      </button>
      {open && (
        <div className="mt-3 space-y-3 border-t border-white/5 pt-3">
          <div className="flex flex-wrap items-center gap-2">
            <Button className="px-3 py-1.5 text-xs" icon={Wand2} onClick={() => setEdit(!edit)}>{edit ? "Use the detected identity" : "Edit identity"}</Button>
            <Button className="px-3 py-1.5 text-xs" icon={Eye} onClick={() => prev.mutate()} disabled={prev.isPending}>{prev.isPending ? "Planning…" : "Preview plan"}</Button>
          </div>
          {edit && <div className="rounded-xl bg-zinc-950/40 p-3 ring-1 ring-white/5"><Editor it={it} onChange={setOverride} /></div>}
          {prev.isError && <ErrorBox error={prev.error} />}
          {p && (
            <>
              <div className="text-xs text-zinc-400">
                {p.identity?.kind === "movie" ? <>Movie: <b className="text-zinc-200">{p.identity.title} ({p.identity.year})</b></>
                  : p.identity?.show ? <>Show: <b className="text-zinc-200">{p.identity.show.name} ({p.identity.show.year})</b> → {short(p.identity.show_folder)}</> : "Identity unknown"}
                {p.identity?.how && <> · via {p.identity.how}</>}
                {p.identity?.candidates?.length > 0 && <> · TMDB candidates: {p.identity.candidates.map((c) => `${c.title} (${c.year})`).join(", ")}</>}
              </div>
              {p.blockers?.length > 0 && <ul className="list-disc space-y-0.5 pl-4 text-xs text-amber-300">{p.blockers.map((b) => <li key={b}>{b}</li>)}</ul>}
              {dupes.length > 0 && <Compare list={dupes} kind={p.identity?.kind} res={res} setRes={setRes} labels={labels} setLabels={setLabels} />}
              <div>
                <div className="mb-1 text-xs font-semibold text-zinc-300">Plan</div>
                <PlanRows rows={p.rows} />
                {dupes.length > 0 && Object.keys(res).length > 0 && <div className="mt-1 text-xs text-zinc-500">Press Preview plan to see your duplicate choices in the plan.</div>}
              </div>
            </>
          )}
          {apply.isError && <ErrorBox error={apply.error} />}
          {apply.isSuccess ? <Chip tone="ok"><Check size={12} />Filed</Chip> : (
            <div className="flex flex-wrap gap-2">
              <Button variant="primary" icon={Check} disabled={!p || apply.isPending || unresolved || !(p.rows?.length)}
                onClick={() => (deletesDupe.length || Object.values(res).some((v) => v !== "both") ? setConfirm(true) : apply.mutate({}))}>
                {apply.isPending ? "Applying…" : "Apply"}
              </Button>
              <Button variant="ghost" icon={SkipForward} onClick={() => skip.mutate()}>Skip (leave files)</Button>
            </div>
          )}
          {unresolved && p && <div className="text-xs text-amber-300">Choose what to do with each copy you already have.</div>}
          {confirm && (
            <div className="rounded-xl bg-red-500/10 p-3 text-sm text-red-200 ring-1 ring-red-500/30">
              <div className="flex items-center gap-2 font-semibold"><AlertTriangle size={16} />This deletes video files</div>
              <ul className="mt-1 list-disc pl-5 text-xs">
                {dupes.filter((d) => res[d.src] === "replace").map((d) => <li key={d.file}>{short(d.file)} (library copy, replaced)</li>)}
                {dupes.filter((d) => res[d.src] === "keep_old").map((d) => <li key={d.src}>{short(d.src)} (the new download)</li>)}
              </ul>
              <div className="mt-2 flex gap-2">
                <Button variant="danger" onClick={() => { apply.mutate({ confirm: "delete duplicates" }); setConfirm(false); }}>Delete and apply</Button>
                <Button variant="ghost" onClick={() => setConfirm(false)}>Cancel</Button>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export default function Review() {
  const q = useQuery({ queryKey: ["review"], queryFn: () => api("/api/review"), refetchInterval: 10_000 });
  return (
    <div>
      <PageHeader title="Review" sub="Downloads that couldn't be filed automatically. Nothing here has been moved." />
      <div className="mb-4"><Note tone="info">Each item shows why it stopped. Fix the identity if needed, choose what to do with copies you already have, then Apply. Skip leaves the files where they are.</Note></div>
      {q.isError ? <ErrorBox error={q.error} /> : !q.data ? <SkeletonRows n={3} />
        : q.data.length ? <div className="space-y-2">{q.data.map((it) => <Item key={it.hash} it={it} />)}</div>
        : <Empty>Nothing waiting for review.</Empty>}
    </div>
  );
}
