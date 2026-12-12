import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Grid3x3, List, RefreshCw, Search, Heart, HardDrive, AlertTriangle } from "lucide-react";
import { api, cx, human, img, useFavorites, usePref } from "../lib";
import { Button, Chip, Empty, ErrorBox, FilterRow, Input, PageHeader, Progress, Segmented, Select, SkeletonGrid, SkeletonRows, ToggleChip } from "../components/ui";
import { FavButton } from "../components/Poster";

const pct = (s) => (s.aired ? Math.round((100 * (s.aired - (s.missing || 0))) / s.aired) : null);

function Shows() {
  const q = useQuery({ queryKey: ["libshows"], queryFn: () => api("/api/library/shows"), refetchInterval: (x) => (x.state.data?.results?.some((s) => s.aired == null && !s.error) ? 8000 : false) });
  const { isFav } = useFavorites();
  const [text, setText] = useState("");
  const [sort, setSort] = usePref("lib:sort", "title");
  const [filter, setFilter] = usePref("lib:filter", "all");
  const [onlyFav, setOnlyFav] = usePref("lib:fav", false);
  const [view, setView] = usePref("lib:view", "grid");
  const list = useMemo(() => {
    let l = (q.data?.results || []).map((s) => ({ ...s, kind: "libshow", pct: pct(s) }));
    if (text) l = l.filter((s) => s.title.toLowerCase().includes(text.toLowerCase()));
    if (filter === "incomplete") l = l.filter((s) => s.missing > 0);
    if (filter === "complete") l = l.filter((s) => s.missing === 0);
    if (filter === "running") l = l.filter((s) => s.status === "Running");
    if (filter === "noplex") l = l.filter((s) => !s.in_plex);
    if (filter === "problems") l = l.filter((s) => s.error || s.warning);
    if (onlyFav) l = l.filter((s) => isFav(s));
    const key = { title: (s) => s.title.toLowerCase(), year: (s) => -(s.year || 0), missing: (s) => -(s.missing || 0), pct: (s) => s.pct ?? 101, size: (s) => -s.size, rating: (s) => -(s.rating || 0), episodes: (s) => -s.episodes }[sort];
    return [...l].sort((a, b) => (key(a) < key(b) ? -1 : key(a) > key(b) ? 1 : 0));
  }, [q.data, text, sort, filter, onlyFav, isFav]);
  const all = q.data?.results || [];
  return (
    <>
      <FilterRow>
        <Input icon={Search} value={text} onChange={(e) => setText(e.target.value)} placeholder="Filter shows…" className="min-w-40 sm:w-56" />
        <Select label="Sort" value={sort} onChange={setSort} options={[["title", "A–Z"], ["missing", "Most missing"], ["pct", "Least complete"], ["year", "Newest"], ["rating", "Rating"], ["size", "Size on disk"], ["episodes", "Episodes"]]} />
        <Select name="Show filter" value={filter} onChange={setFilter} options={[["all", `All (${all.length})`], ["incomplete", "Incomplete"], ["complete", "Complete"], ["running", "Still running"], ["noplex", "Not in Plex"], ["problems", "Needs attention"]]} />
        <ToggleChip on={onlyFav} onClick={() => setOnlyFav(!onlyFav)} icon={Heart}>Favorites</ToggleChip>
        <Segmented size="sm" value={view} onChange={setView} options={[["grid", "", Grid3x3, "Grid view"], ["list", "", List, "List view"]]} />
      </FilterRow>
      {q.isError ? <ErrorBox error={q.error} /> : q.isLoading ? <SkeletonGrid /> : !list.length ? <Empty>No shows match.</Empty> : view === "grid" ? (
        <div className="grid grid-cols-3 gap-x-3 gap-y-4 sm:grid-cols-4 sm:gap-4 md:grid-cols-5 lg:grid-cols-6 xl:grid-cols-7 2xl:grid-cols-8">
          {list.map((s) => (
            <Link key={s.key} to={`/lib/${encodeURIComponent(s.key)}`} className="group min-w-0">
              <div className="relative aspect-[2/3] overflow-hidden rounded-xl bg-zinc-900 ring-1 ring-white/5">
                {s.image ? <img loading="lazy" src={img(s.image)} className="h-full w-full object-cover transition group-hover:scale-105" alt="" /> : <div className="grid h-full place-items-center p-2 text-center text-xs text-zinc-500">{s.title}</div>}
                <FavButton item={s} className="absolute right-1.5 top-1.5 h-8 w-8" size={15} />
                {!s.in_plex && <span className="absolute left-1.5 top-1.5 rounded-md bg-amber-500 px-1.5 py-0.5 text-[10px] font-bold text-amber-950">NOT IN PLEX</span>}
                {s.missing > 0 && <span className="absolute bottom-1.5 right-1.5 rounded-md bg-red-500/90 px-1.5 py-0.5 text-[10px] font-bold">−{s.missing}</span>}
              </div>
              <div className="mt-1.5 truncate text-sm font-semibold">{s.title}</div>
              <div className="truncate text-xs text-zinc-500">{s.year} · {s.episodes} eps{s.pct != null ? ` · ${s.pct}%` : ""}</div>
              {s.pct != null && <Progress value={s.pct} className="mt-1" />}
            </Link>
          ))}
        </div>
      ) : (
        <div className="divide-y divide-white/5 overflow-hidden rounded-2xl bg-zinc-900/60 ring-1 ring-white/5">
          {list.map((s) => (
            <Link key={s.key} to={`/lib/${encodeURIComponent(s.key)}`} className="flex items-center gap-3 px-3 py-2 hover:bg-white/5">
              {s.image ? <img src={img(s.image)} className="h-14 w-10 rounded-md object-cover" alt="" loading="lazy" /> : <div className="h-14 w-10 rounded-md bg-zinc-800" />}
              <div className="min-w-0 flex-1">
                <div className="truncate font-medium">{s.title} <span className="text-zinc-500">{s.year}</span></div>
                <div className="flex flex-wrap gap-1 text-xs text-zinc-500">
                  {s.episodes} episodes · {human(s.size)} {Object.entries(s.res || {}).sort((a, b) => b[1] - a[1]).slice(0, 2).map(([r, n]) => <Chip key={r}>{r} ×{n}</Chip>)}
                  {!s.in_plex && <Chip tone="warn">not in Plex</Chip>}{(s.error || s.warning) && <Chip tone="warn"><AlertTriangle size={11} />{s.error || "numbering"}</Chip>}
                </div>
              </div>
              <div className="hidden w-40 sm:block">{s.pct != null && <><div className="mb-1 text-right text-xs text-zinc-400">{s.aired - s.missing}/{s.aired}</div><Progress value={s.pct} /></>}</div>
              <FavButton item={s} className="h-8 w-8 bg-transparent" />
            </Link>
          ))}
        </div>
      )}
    </>
  );
}

function Movies() {
  const q = useQuery({ queryKey: ["libmovies"], queryFn: () => api("/api/library/movies") });
  const [text, setText] = useState("");
  const [sort, setSort] = usePref("libm:sort", "title");
  const [res, setRes] = usePref("libm:res", "");
  const [limit, setLimit] = useState(200);
  const list = useMemo(() => {
    let l = q.data?.results || [];
    if (text) l = l.filter((m) => m.title.toLowerCase().includes(text.toLowerCase()) || String(m.year).includes(text));
    if (res === "noplex") l = l.filter((m) => !m.in_plex);
    else if (res) l = l.filter((m) => (m.res || "?") === res);
    const key = { title: (m) => m.title.toLowerCase(), year: (m) => -(m.year || 0), size: (m) => -(m.size || 0), res: (m) => -(m.bitrate || 0) }[sort];
    return [...l].sort((a, b) => (key(a) < key(b) ? -1 : key(a) > key(b) ? 1 : 0));
  }, [q.data, text, sort, res]);
  return (
    <>
      <FilterRow>
        <Input icon={Search} value={text} onChange={(e) => setText(e.target.value)} placeholder="Filter movies…" className="min-w-40 sm:w-56" />
        <Select label="Sort" value={sort} onChange={setSort} options={[["title", "A–Z"], ["year", "Newest"], ["size", "Largest"], ["res", "Bitrate"]]} />
        <Select name="Quality" value={res} onChange={setRes} options={[["", "Any quality"], ["4K", "4K"], ["1080p", "1080p"], ["720p", "720p"], ["576p", "576p"], ["540p", "540p"], ["SD", "SD"], ["noplex", "Not in Plex"]]} />
        <span className="text-xs text-zinc-500">{list.length} movies</span>
      </FilterRow>
      {q.isError ? <ErrorBox error={q.error} /> : q.isLoading ? <SkeletonRows /> : (
        <div className="divide-y divide-white/5 overflow-hidden rounded-2xl bg-zinc-900/60 ring-1 ring-white/5">
          {list.slice(0, limit).map((m, i) => (
            <Link key={m.file + i} to={m.tmdb_id ? `/movie/${m.tmdb_id}` : `/search?mode=movies&q=${encodeURIComponent(m.title)}`} className="flex items-center gap-3 px-4 py-2.5 hover:bg-white/5">
              {m.image ? <img loading="lazy" src={img(m.image)} className="h-14 w-10 shrink-0 rounded-md object-cover" alt="" /> : <div className="h-14 w-10 shrink-0 rounded-md bg-zinc-800" />}
              <div className="min-w-0 flex-1">
                <div className="truncate font-medium">{m.title} <span className="text-zinc-500">{m.year}</span></div>
                <div className="truncate text-xs text-zinc-600">{m.file.replace(/^\/mnt\/media\/Movies\//, "")}</div>
              </div>
              {!m.in_plex && <Chip tone="warn">not in Plex</Chip>}
              <Chip tone={m.res === "4K" || m.res === "1080p" ? "ok" : m.res === "720p" ? "blue" : "default"}>{m.res || "?"}{m.codec ? ` ${m.codec}` : ""}</Chip>
              <span className="hidden w-20 text-right text-xs text-zinc-400 sm:block">{human(m.size)}</span>
            </Link>
          ))}
        </div>
      )}
      {list.length > limit && <div className="mt-4 text-center"><Button onClick={() => setLimit(limit + 400)}>Show more ({list.length - limit})</Button></div>}
    </>
  );
}

export default function LibraryPage() {
  const [tab, setTab] = usePref("lib:tab", "shows");
  const qc = useQueryClient();
  const refresh = useMutation({ mutationFn: () => api("/api/library/refresh", { method: "POST" }), onSuccess: () => qc.invalidateQueries() });
  return (
    <>
      <PageHeader title="Library" sub="Plex's database plus anything on disk Plex hasn't picked up yet.">
        <Segmented value={tab} onChange={setTab} options={[["shows", "Shows"], ["movies", "Movies"]]} />
        <Button icon={refresh.isPending ? undefined : RefreshCw} onClick={() => refresh.mutate()} disabled={refresh.isPending}>{refresh.isPending ? "Rescanning…" : "Rescan"}</Button>
      </PageHeader>
      {tab === "shows" ? <Shows /> : <Movies />}
    </>
  );
}
