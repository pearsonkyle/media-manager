import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, Navigate, useNavigate, useParams } from "react-router-dom";
import { ExternalLink, Magnet, Star, ChevronDown } from "lucide-react";
import { api, cx, human, img, pad, stripTags, usePref } from "../lib";
import { Button, Chip, ErrorBox, Input, Note, Progress, SkeletonRows, ToggleChip } from "../components/ui";
import { FavButton } from "../components/Poster";
import Watch from "../components/Watch";
import { torrentLink } from "./Missing";

const ST = { have: "text-emerald-400", missing: "text-red-400", upcoming: "text-zinc-500", extra: "text-sky-400", not_in_library: "text-zinc-500" };

function MapShow({ libKey }) {
  const [q, setQ] = useState("");
  const qc = useQueryClient();
  const s = useQuery({ queryKey: ["mapsearch", q], queryFn: () => api(`/api/search?q=${encodeURIComponent(q)}`), enabled: q.length > 1 });
  const m = useMutation({ mutationFn: (id) => api("/api/library/map", { method: "POST", body: { key: libKey, tvmaze_id: id } }), onSuccess: () => qc.invalidateQueries() });
  return (
    <details className="mt-3 text-sm text-zinc-500">
      <summary className="cursor-pointer hover:text-zinc-300">Wrong or missing TVmaze match?</summary>
      <Input className="mt-2 max-w-sm" placeholder="Search TVmaze…" value={q} onChange={(e) => setQ(e.target.value)} />
      <div className="mt-2 flex flex-wrap gap-2">
        {(s.data?.results || []).slice(0, 8).map((r) => <Button key={r.id} onClick={() => m.mutate(r.id)}>{r.title} ({r.year})</Button>)}
      </div>
    </details>
  );
}

function Season({ d, c, name, onlyMissing }) {
  const [open, setOpen] = useState(d.missing.length > 0);
  const eps = onlyMissing ? d.episodes.filter((e) => e.status === "missing") : d.episodes;
  if (onlyMissing && !eps.length) return null;
  const owned = !!c.key;
  const navigate = useNavigate();
  return (
    <div className="overflow-hidden rounded-2xl bg-zinc-900/60 ring-1 ring-white/5">
      <button onClick={() => setOpen(!open)} className="flex w-full items-center gap-3 px-4 py-3 text-left hover:bg-white/5">
        <span className="font-semibold">{d.season === 0 ? "Specials" : `Season ${d.season}`}</span>
        {owned && <span className="text-xs text-zinc-500">{d.have}/{d.aired} aired{d.upcoming ? ` · ${d.upcoming} upcoming` : ""}</span>}
        {owned && d.aired > 0 && <Progress value={(100 * d.have) / d.aired} className="hidden w-28 sm:block" />}
        <span className="flex-1" />
        {d.season !== 0 && (d.missing.length > 0 || !owned) && (
          <Link onClick={(e) => e.stopPropagation()} to={torrentLink(name, d.season, null, c.tvmaze_id)}><Chip tone="blue"><Magnet size={11} />season</Chip></Link>
        )}
        <ChevronDown size={18} className={cx("text-zinc-500 transition", open && "rotate-180")} />
      </button>
      {open && (
        <div className="divide-y divide-white/5 border-t border-white/5">
          {eps.map((e, i) => {
            const f = e.files?.[0];
            const search = (e.status === "missing" || e.status === "not_in_library") && e.number != null && d.season !== 0
              ? torrentLink(name, d.season, e.number, c.tvmaze_id) : null;
            const open = search ? () => navigate(search) : undefined;
            return (
              <div key={i} onClick={open} role={search ? "link" : undefined} tabIndex={search ? 0 : undefined}
                onKeyDown={search ? (ev) => ev.key === "Enter" && open() : undefined}
                title={search ? "Search torrents for this episode" : undefined}
                className={cx(search && "cursor-pointer hover:bg-white/10", "grid grid-cols-[3rem_1fr_auto] items-center gap-3 px-4 py-2 text-sm sm:grid-cols-[3rem_1fr_7rem_14rem_5rem]",
                e.status === "missing" && "bg-red-500/5", e.status === "upcoming" && "opacity-50", e.status === "extra" && "bg-sky-500/5")}>
                <span className="text-xs text-zinc-500">{e.number != null ? `E${pad(e.number)}` : "SP"}</span>
                <div className="min-w-0">
                  <div className="truncate">{e.name}</div>
                  {e.note && <div className="text-xs text-amber-400">{e.note}</div>}
                  {f && <div className="truncate text-xs text-zinc-500 sm:hidden">{f.res || "?"} {f.codec} · {human(f.size)}</div>}
                </div>
                <div className={cx("text-xs font-bold uppercase", ST[e.status])}>
                  {e.status === "not_in_library" ? "" : e.status === "extra" ? "not on TVmaze" : e.status}
                  <div className="font-normal normal-case text-zinc-500">{e.airdate}</div>
                </div>
                <div className="hidden truncate text-xs text-zinc-400 sm:block" title={f?.file}>
                  {f && <>{f.res || "?"} {f.codec} · {human(f.size)}{e.files.length > 1 && <Chip className="ml-1">{e.files.length} copies</Chip>}{!f.in_plex && <Chip tone="warn" className="ml-1">not in Plex</Chip>}</>}
                </div>
                <div className="hidden text-right sm:block">
                  {search && <Link to={search} onClick={(ev) => ev.stopPropagation()}><Chip tone="blue"><Magnet size={11} />search</Chip></Link>}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

function ShowView({ url, queryKey }) {
  const [specials, setSpecials] = usePref("show:specials", false);
  const [onlyMissing, setOnlyMissing] = useState(false);
  const q = useQuery({ queryKey: [...queryKey, specials], queryFn: () => api(`${url}${url.includes("?") ? "&" : "?"}specials=${specials}`) });
  if (q.isError) return <ErrorBox error={q.error} />;
  if (q.isLoading) return <div className="grid gap-6 sm:grid-cols-[220px_1fr]"><div className="shimmer aspect-[2/3] rounded-2xl" /><SkeletonRows n={5} /></div>;
  const c = q.data;
  const s = c.show || {};
  const name = c.title || s.name;
  const fav = c.key ? { kind: "libshow", key: c.key, title: name, year: c.year, image: s.image } : { ...s, kind: "tv", tvmaze_id: c.tvmaze_id, title: name };
  return (
    <>
      <div className="mb-6 grid grid-cols-[110px_1fr] gap-4 sm:grid-cols-[220px_1fr] sm:gap-8">
        <div className="relative">
          {s.image ? <img src={img(s.image_hd || s.image)} className="w-full rounded-2xl shadow-2xl ring-1 ring-white/10" alt="" /> : <div className="aspect-[2/3] rounded-2xl bg-zinc-900" />}
        </div>
        <div className="min-w-0">
          <div className="flex items-start gap-3">
            <h1 className="flex-1 text-2xl font-bold tracking-tight sm:text-4xl">{name} <span className="font-normal text-zinc-500">{c.year || s.year}</span></h1>
            <FavButton item={fav} className="h-10 w-10 shrink-0 bg-zinc-800" size={18} />
          </div>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {[s.network, s.status, s.type].filter(Boolean).map((x) => <Chip key={x}>{x}</Chip>)}
            {s.rating && <Chip tone="warn"><Star size={11} fill="currentColor" />{s.rating}</Chip>}
            {(s.genres || []).map((g) => <Chip key={g} tone="blue">{g}</Chip>)}
          </div>
          <p className="mt-3 line-clamp-4 text-sm text-zinc-400 sm:line-clamp-none">{stripTags(s.summary)}</p>
          {c.key ? (
            <div className="mt-3 text-sm">
              {c.aired != null && <><b>{c.have_aired}/{c.aired}</b> aired episodes {c.missing ? <b className="text-red-400">· {c.missing} missing</b> : c.missing === 0 ? <span className="text-emerald-400">· complete</span> : null}</>}
              {c.in_plex === false && <Chip tone="warn" className="ml-2">not in Plex — scan the TV library</Chip>}
              <div className="mt-1 text-xs text-zinc-600">Folder: {(c.folders || []).join(", ")}</div>
            </div>
          ) : <Chip className="mt-3">Not in library</Chip>}
          <Watch watch={c.watch} />
          <div className="mt-4 flex flex-wrap gap-2">
            <Link to={`/torrents?${new URLSearchParams({ q: name, cat: "tv", show: name, tvmaze: c.tvmaze_id || "" })}`}><Button icon={Magnet}>Search torrents</Button></Link>
            {c.tvmaze_id && <a href={`https://www.tvmaze.com/shows/${c.tvmaze_id}`} target="_blank" rel="noopener noreferrer"><Button icon={ExternalLink} variant="ghost">TVmaze</Button></a>}
            {c.tmdb_id && <a href={`https://www.themoviedb.org/tv/${c.tmdb_id}`} target="_blank" rel="noopener noreferrer"><Button icon={ExternalLink} variant="ghost">TMDB</Button></a>}
          </div>
        </div>
      </div>
      {c.warning && <div className="mb-3"><Note>{c.warning}</Note></div>}
      {c.error && <div className="mb-3"><ErrorBox error={c.error} /></div>}
      {c.key && <MapShow libKey={c.key} />}
      <div className="my-4 flex flex-wrap gap-2">
        {c.key && <ToggleChip on={onlyMissing} onClick={() => setOnlyMissing(!onlyMissing)}>Only missing</ToggleChip>}
        <ToggleChip on={specials} onClick={() => setSpecials(!specials)}>Specials{c.specials_on_disk ? ` (${c.specials_on_disk} on disk)` : ""}</ToggleChip>
      </div>
      <div className="space-y-3">{(c.seasons || []).map((d) => <Season key={d.season} d={d} c={c} name={name} onlyMissing={onlyMissing} />)}</div>
    </>
  );
}

export function ShowByTvmaze() {
  const { id } = useParams();
  return <ShowView url={`/api/tvshow/${id}`} queryKey={["tvshow", id]} />;
}
export function ShowByLibrary() {
  const { key } = useParams();
  return <ShowView url={`/api/library/show?key=${encodeURIComponent(key)}`} queryKey={["libshow", key]} />;
}
export function ShowByTmdb() {
  const { id } = useParams();
  const q = useQuery({ queryKey: ["tmdbresolve", id], queryFn: () => api(`/api/tmdb/tv/${id}/resolve`), staleTime: Infinity });
  if (q.isError) return <ErrorBox error={q.error}><div className="mt-1"><a className="underline" href={`https://www.themoviedb.org/tv/${id}`} target="_blank" rel="noreferrer">Open on TMDB</a></div></ErrorBox>;
  if (!q.data) return <SkeletonRows n={4} />;
  return <Navigate replace to={`/show/${q.data.tvmaze_id}`} />;
}
