import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, Eye, EyeOff, Film, Magnet, Search, Tv } from "lucide-react";
import { api, cx, human, pad, usePref } from "../lib";
import { Chip, Empty, ErrorBox, FilterRow, Input, PageHeader, Segmented, Select, SkeletonRows, ToggleChip } from "../components/ui";

const RES_ORDER = ["4K", "1080p", "720p", "576p", "540p", "SD", "?"];
const RANK = { "4K": 5, "1080p": 4, "720p": 3, "576p": 2, "540p": 2, SD: 1, "": 9, "?": 9 }; // unknown sorts last
const RES_COLOR = { "4K": "bg-violet-500", "1080p": "bg-emerald-500", "720p": "bg-amber-400", "576p": "bg-orange-500", "540p": "bg-orange-500", SD: "bg-red-500", "?": "bg-zinc-600" };
const RES_TONE = { "720p": "warn", "576p": "bad", "540p": "bad", SD: "bad", "": "default" };

export const ResChip = ({ res }) => <Chip tone={RES_TONE[res] ?? "default"} className="min-w-[3.25rem] justify-center tabular-nums">{res || "?"}</Chip>;

function HistBar({ hist, total, className }) {
  return (
    <div className={cx("flex h-2 overflow-hidden rounded-full bg-zinc-800", className)} title={RES_ORDER.filter((r) => hist[r]).map((r) => `${r}: ${hist[r]}`).join(" · ")}>
      {RES_ORDER.filter((r) => hist[r]).map((r) => <div key={r} className={RES_COLOR[r]} style={{ width: `${(hist[r] / total) * 100}%` }} />)}
    </div>
  );
}

function Legend({ hist }) {
  return (
    <div className="flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-zinc-400">
      {RES_ORDER.filter((r) => hist[r]).map((r) => <span key={r} className="inline-flex items-center gap-1"><i className={cx("h-2 w-2 rounded-full", RES_COLOR[r])} />{r} {hist[r]}</span>)}
    </div>
  );
}

function useDismiss() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ ref, on }) => api("/api/upgrades/dismiss", { method: "POST", body: { ref, on } }),
    onSettled: () => qc.invalidateQueries({ queryKey: ["upgrades"] }),
  });
}

function MovieRow({ m }) {
  const dis = useDismiss();
  const q = new URLSearchParams({ q: `${m.title} ${m.year || ""}`.trim(), cat: "movies", title: m.title, ...(m.year ? { year: m.year } : {}), ...(m.tmdb_id ? { tmdb: m.tmdb_id } : {}) });
  return (
    <div className={cx("flex items-center gap-3 rounded-xl bg-zinc-900/70 px-3 py-2.5 ring-1 ring-white/5", m.dismissed && "opacity-50")}>
      <ResChip res={m.res} />
      <div className="min-w-0 flex-1">
        {m.tmdb_id ? <Link to={`/movie/${m.tmdb_id}`} className="font-medium hover:text-accent">{m.title}</Link> : <span className="font-medium">{m.title}</span>}
        <span className="text-zinc-500"> {m.year}</span>
        <div className="truncate text-xs text-zinc-500">
          {human(m.size)} · {m.width ? `${m.width}×${m.height}` : m.from_name ? "res from filename" : "unreadable"}{m.codec ? ` · ${m.codec}` : ""}{m.bitrate ? ` · ${(m.bitrate / 1e6).toFixed(1)} Mb/s` : ""}{!m.in_plex ? " · not in Plex" : ""}
        </div>
      </div>
      <Link to={`/torrents?${q}`} title="Find an upgrade" className="rounded-lg p-2 text-accent hover:bg-white/5"><Magnet size={18} /></Link>
      <button onClick={() => dis.mutate({ ref: m.ref, on: !m.dismissed })} title={m.dismissed ? "Show again" : "Hide (I'm fine with this one)"} className="rounded-lg p-2 text-zinc-500 hover:bg-white/5 hover:text-zinc-300">
        {m.dismissed ? <Eye size={18} /> : <EyeOff size={18} />}
      </button>
    </div>
  );
}

function ShowCard({ s, below }) {
  const [open, setOpen] = useState(false);
  const dis = useDismiss();
  const link = (season) => `/torrents?${new URLSearchParams({ q: `${s.title} S${pad(season)}`, cat: "tv", show: s.title, season, ...(s.tvmaze_id ? { tvmaze: s.tvmaze_id } : {}) })}`;
  return (
    <div className={cx("rounded-2xl bg-zinc-900/70 p-3 ring-1 ring-white/5 sm:p-4", s.dismissed && "opacity-50")}>
      <div className="flex items-start gap-3">
        <button onClick={() => setOpen(!open)} className="min-w-0 flex-1 text-left">
          <div className="flex items-baseline gap-2">
            <span className="font-semibold">{s.title}</span><span className="text-sm text-zinc-500">{s.year}</span>
          </div>
          <div className="mt-0.5 text-xs text-zinc-400">
            <b className="text-zinc-200">{s.below}</b> of {s.total} episodes below {below} · {human(s.size_below)}
          </div>
          <HistBar hist={s.hist} total={s.total} className="mt-2" />
          <div className="mt-1.5"><Legend hist={s.hist} /></div>
        </button>
        <div className="flex shrink-0 items-center">
          <Link to={`/lib/${encodeURIComponent(s.key)}`} title="Open show" className="rounded-lg p-2 text-zinc-400 hover:bg-white/5"><Tv size={18} /></Link>
          <button onClick={() => dis.mutate({ ref: s.ref, on: !s.dismissed })} title={s.dismissed ? "Show again" : "Hide"} className="rounded-lg p-2 text-zinc-500 hover:bg-white/5 hover:text-zinc-300">{s.dismissed ? <Eye size={18} /> : <EyeOff size={18} />}</button>
          <button onClick={() => setOpen(!open)} className="rounded-lg p-2 text-zinc-500 hover:bg-white/5"><ChevronDown size={18} className={cx("transition", open && "rotate-180")} /></button>
        </div>
      </div>
      {open && (
        <div className="mt-3 space-y-1.5 border-t border-white/5 pt-3">
          {s.seasons.map((d) => (
            <div key={d.season} className="flex items-center gap-3 text-sm">
              <span className="w-12 shrink-0 font-medium tabular-nums">{d.season === 0 ? "Spec." : `S${pad(d.season)}`}</span>
              <HistBar hist={d.hist} total={d.total} className="flex-1" />
              <span className="w-24 shrink-0 text-right text-xs text-zinc-500 tabular-nums">{d.below}/{d.total} · {human(d.size_below)}</span>
              {d.season !== 0 ? <Link to={link(d.season)} title={`Search S${pad(d.season)}`} className="rounded-lg p-1.5 text-accent hover:bg-white/5"><Magnet size={16} /></Link> : <span className="w-7" />}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

const MOVIE_SORTS = [["res", "Lowest res"], ["size", "Largest file"], ["bitrate", "Lowest bitrate"], ["title", "Title"], ["year", "Newest"]];
const SHOW_SORTS = [["below", "Most episodes"], ["share", "Highest share"], ["size", "Most GB"], ["title", "Title"]];

export default function Upgrades() {
  const [below, setBelow] = usePref("up_below", "1080p");
  const [tab, setTab] = usePref("up_tab", "movies");
  const [msort, setMsort] = usePref("up_msort", "res");
  const [ssort, setSsort] = usePref("up_ssort", "below");
  const [res, setRes] = usePref("up_res", "any");
  const [showHidden, setShowHidden] = useState(false);
  const [notPlex, setNotPlex] = useState(false);
  const [text, setText] = useState("");
  const q = useQuery({ queryKey: ["upgrades", below], queryFn: () => api(`/api/upgrades?below=${below}`),
    refetchInterval: (qq) => (qq.state.data?.probe?.running ? 5000 : false), staleTime: 60_000 });
  const d = q.data;
  const needle = text.trim().toLowerCase();
  const movies = useMemo(() => {
    let l = (d?.movies || []).filter((m) => (showHidden || !m.dismissed) && (!notPlex || !m.in_plex) && (res === "any" || (m.res || "?") === res) && (!needle || m.title.toLowerCase().includes(needle)));
    const by = { res: (a, b) => RANK[a.res] - RANK[b.res] || (b.size || 0) - (a.size || 0), size: (a, b) => (b.size || 0) - (a.size || 0),
      bitrate: (a, b) => (a.bitrate || 1e12) - (b.bitrate || 1e12), title: (a, b) => a.title.localeCompare(b.title), year: (a, b) => (b.year || 0) - (a.year || 0) }[msort];
    return [...l].sort(by);
  }, [d, showHidden, notPlex, res, needle, msort]);
  const shows = useMemo(() => {
    let l = (d?.shows || []).filter((s) => (showHidden || !s.dismissed) && (!needle || s.title.toLowerCase().includes(needle)));
    const by = { below: (a, b) => b.below - a.below, share: (a, b) => b.below / b.total - a.below / a.total || b.below - a.below,
      size: (a, b) => b.size_below - a.size_below, title: (a, b) => a.title.localeCompare(b.title) }[ssort];
    return [...l].sort(by);
  }, [d, showHidden, needle, ssort]);
  const epsBelow = (d?.shows || []).filter((s) => !s.dismissed).reduce((n, s) => n + s.below, 0);
  const resCounts = useMemo(() => {
    const c = {};
    for (const m of d?.movies || []) if (!m.dismissed) c[m.res || "?"] = (c[m.res || "?"] || 0) + 1;
    return c;
  }, [d]);

  return (
    <div>
      <PageHeader title="Upgrades" sub={d ? `${d.movies.filter((m) => !m.dismissed).length} movies and ${epsBelow.toLocaleString()} episodes below ${below}` : "What in your library is below a resolution"}>
        <Segmented value={below} onChange={setBelow} options={[["720p", "< 720p"], ["1080p", "< 1080p"], ["4K", "< 4K"]]} />
      </PageHeader>
      {d?.probe?.running && <div className="mb-3 text-xs text-zinc-400">Reading resolution of files Plex hasn't analysed: {d.probe.done}/{d.probe.total}</div>}
      <FilterRow>
        <Segmented value={tab} onChange={setTab} options={[["movies", `Movies${d ? ` ${movies.length}` : ""}`, Film], ["shows", `Shows${d ? ` ${shows.length}` : ""}`, Tv]]} />
        <Input icon={Search} value={text} onChange={(e) => setText(e.target.value)} placeholder="Filter" className="w-40 shrink-0" />
        {tab === "movies" ? (
          <>
            <Select label="Sort" value={msort} onChange={setMsort} options={MOVIE_SORTS} />
            <Select label="Res" value={res} onChange={setRes} options={[["any", "Any"], ...RES_ORDER.filter((r) => resCounts[r]).map((r) => [r, `${r} (${resCounts[r]})`])]} />
            <ToggleChip on={notPlex} onClick={() => setNotPlex(!notPlex)}>Not in Plex</ToggleChip>
          </>
        ) : <Select label="Sort" value={ssort} onChange={setSsort} options={SHOW_SORTS} />}
        <ToggleChip on={showHidden} onClick={() => setShowHidden(!showHidden)} icon={EyeOff}>Hidden</ToggleChip>
      </FilterRow>
      {q.isError && <ErrorBox error={q.error} />}
      {!d && !q.isError && <SkeletonRows n={8} />}
      {d && tab === "movies" && (movies.length ? <div className="grid grid-cols-1 gap-2 xl:grid-cols-2">{movies.map((m) => <MovieRow key={m.ref} m={m} />)}</div> : <Empty>Nothing below {below}{needle ? " matches" : ""}.</Empty>)}
      {d && tab === "shows" && (shows.length ? <div className="grid grid-cols-1 gap-2 xl:grid-cols-2">{shows.map((s) => <ShowCard key={s.ref} s={s} below={below} />)}</div> : <Empty>Nothing below {below}{needle ? " matches" : ""}.</Empty>)}
    </div>
  );
}
