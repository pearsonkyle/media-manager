import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { AlertTriangle, ArrowUpCircle, Check, Download, ExternalLink, Magnet, Search, Sprout, X } from "lucide-react";
import { api, cx, human, pad, usePref } from "../lib";
import { DEMO } from "../demo";

const DEMO_FILMS = ["Big Buck Bunny", "Sintel", "Tears of Steel", "Elephants Dream"];   // Blender open movies (CC-BY)

// Demo only: torrent sites block searches from other web pages, so link to each site's own search instead.
const KNABEN_CAT = { movies: 3000000, tv: 2000000, anime: 6000000 };
const SITES = {
  knaben: ["Knaben", (q, c) => `https://knaben.org/search/${encodeURIComponent(q)}/${KNABEN_CAT[c] || 0}/1/seeders`],
  tpb: ["Pirate Bay", (q) => `https://thepiratebay.org/search.php?${new URLSearchParams({ q, cat: "200" })}`],
  nyaa: ["Nyaa", (q) => `https://nyaa.si/?${new URLSearchParams({ f: "0", c: "1_0", q })}`],
  animetosho: ["AnimeTosho", (q) => `https://animetosho.org/search?${new URLSearchParams({ q })}`],
};
const SITES_FOR = { all: ["knaben", "tpb", "nyaa"], movies: ["knaben", "tpb"], tv: ["knaben", "tpb"], anime: ["nyaa", "animetosho", "knaben"] };

function SearchElsewhere({ q, cat }) {
  return (
    <div className="mb-4 flex flex-wrap items-center gap-2 text-xs text-zinc-500">
      <span>Search “{q}” on</span>
      {(SITES_FOR[cat] || SITES_FOR.all).map((k) => {
        const [name, url] = SITES[k];
        return <a key={k} href={url(q, cat)} target="_blank" rel="noreferrer noopener"
          className="inline-flex min-h-8 items-center gap-1.5 rounded-full bg-zinc-800 px-3 text-zinc-200 hover:bg-zinc-700">{name}<ExternalLink size={12} /></a>;
      })}
    </div>
  );
}
import { Button, Chip, Empty, ErrorBox, FilterRow, Input, Note, PageHeader, Segmented, Select, SkeletonRows, Spinner, ToggleChip } from "../components/ui";

const CTX_KEYS = ["show", "season", "episode", "tvmaze", "title", "year", "tmdb", "kind", "ep_count"];
const SORTS = [["best", "Best fit"], ["seeders", "Seeders"], ["size_desc", "Largest"], ["size_asc", "Smallest"], ["new", "Newest"]];

function QualityChips({ q }) {
  return (
    <>
      {q.low && <Chip tone="bad"><AlertTriangle size={11} />CAM/TS</Chip>}
      {q.res && <Chip tone={q.res === "1080p" || q.res === "2160p" ? "ok" : "default"}>{q.res}</Chip>}
      {q.hdr && <Chip tone="warn">{q.hdr}</Chip>}
      {q.codec && <Chip>{q.codec}</Chip>}
      {q.source && <Chip>{q.source}</Chip>}
      {q.kind === "season" && <Chip tone="blue">season pack{q.season != null ? ` S${pad(q.season)}` : ""}</Chip>}
      {q.kind === "episode" && q.season != null && <Chip tone="blue">S{pad(q.season)}E{pad(q.episode)}</Chip>}
      {q.complete && q.kind !== "season" && <Chip tone="blue">complete</Chip>}
    </>
  );
}

function HaveLine({ have }) {
  if (!have) return null;
  const files = have.files || [];
  if (have.kind === "movie") return <span>You have {files.map((f) => `${f.res || "?"} · ${human(f.size)}`).join(", ")}</span>;
  if (have.episode != null) return <span>You have S{pad(have.season)}E{pad(have.episode)}: {files.map((f) => `${f.res || "?"} · ${human(f.size)}`).join(", ")}</span>;
  if (have.season != null) return <span>You have {have.episodes} episode{have.episodes === 1 ? "" : "s"} of S{pad(have.season)} ({(have.res || []).join("/")}, {human(have.size)})</span>;
  return <span>{have.show} is in your library ({have.episodes} episodes)</span>;
}

function AddSheet({ r, ctx, onClose }) {
  const qc = useQueryClient();
  const [cat, setCat] = useState(r.category);
  const [ok, setOk] = useState(!r.have);
  // only offer to delete the old copy when this release isn't known to be the same or lower resolution
  const replaces = !!r.have && r.upgrade !== false;
  const add = useMutation({
    mutationFn: () => api("/api/torrents/add", {
      method: "POST",
      body: {
        magnet: r.magnet, category: cat, name: r.name, replace: replaces && ok,
        intent: cat === "movies"
          ? { kind: "movie", title: ctx.title || r.q.title, year: Number(ctx.year) || r.q.year || null, tmdb_id: Number(ctx.tmdb) || null }
          : { kind: r.q.kind === "episode" ? "episode" : "season", show: ctx.show || r.q.title, season: r.q.season ?? (ctx.season != null ? Number(ctx.season) : null),
              episode: r.q.episode ?? (r.q.season == null && ctx.episode != null ? Number(ctx.episode) : null), tvmaze_id: Number(ctx.tvmaze) || null },
      },
    }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["tsearch"] }); qc.invalidateQueries({ queryKey: ["qb"] }); },
  });
  return (
    <div className="fixed inset-0 z-[60] flex items-end justify-center bg-black/60 backdrop-blur-sm sm:items-center" onClick={onClose}>
      <div className="pb-safe w-full max-w-lg rounded-t-3xl bg-zinc-900 p-5 ring-1 ring-white/10 sm:rounded-3xl" onClick={(e) => e.stopPropagation()}>
        <div className="mb-3 flex items-start gap-3">
          <h2 className="flex-1 break-all text-base font-semibold">{r.name}</h2>
          <button onClick={onClose} className="text-zinc-400"><X /></button>
        </div>
        <div className="mb-3 flex flex-wrap gap-1.5"><QualityChips q={r.q} /><Chip>{human(r.size)}</Chip><Chip tone={r.seeders ? "ok" : "bad"}>{r.seeders} seeders</Chip></div>
        {r.have && (
          <div className="mb-3 rounded-xl bg-amber-500/10 p-3 text-sm text-amber-200 ring-1 ring-amber-500/30">
            <b>Already in your library.</b> <HaveLine have={r.have} />
            {r.upgrade === true && <div className="mt-1 text-emerald-300">This release is a higher resolution, so it would be an upgrade.</div>}
            {r.upgrade === false && <div className="mt-1">This is not a higher resolution than what you have.</div>}
            <label className="mt-2 flex items-center gap-2"><input type="checkbox" checked={ok} onChange={(e) => setOk(e.target.checked)} className="accent-amber-500" />{replaces ? "Upgrade: download, then permanently delete my lower-resolution copy" : "Download anyway"}</label>
            {replaces && <div className="mt-1 text-xs text-amber-200/70">The old file is deleted only after the new one is filed and measures at a higher resolution. Otherwise it waits in Review.</div>}
          </div>
        )}
        <div className="mb-4 flex items-center gap-2 text-sm">
          <span className="text-zinc-400">Category</span>
          <Segmented size="sm" value={cat} onChange={setCat} options={[["movies", "Movies"], ["tv", "TV"]]} />
          <span className="text-xs text-zinc-500">→ your {cat === "movies" ? "Movies" : "TV"} library</span>
        </div>
        {add.isError && <div className="mb-3"><ErrorBox error={add.error} /></div>}
        {add.isSuccess ? (
          <div className="flex items-center gap-3">
            <Chip tone="ok"><Check size={12} />Sent to qBittorrent</Chip>
            <Link to="/downloads" className="text-sm text-accent hover:underline">Open Downloads</Link>
            <Button className="ml-auto" onClick={onClose}>Close</Button>
          </div>
        ) : (
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={onClose}>Cancel</Button>
            <Button variant="primary" icon={Download} disabled={!ok || add.isPending} onClick={() => add.mutate()}>{add.isPending ? "Adding…" : "Download"}</Button>
          </div>
        )}
        <p className="mt-3 text-xs text-zinc-500">Adds to qBittorrent with tag <code>dash</code> and automatic torrent management. It downloads into .incomplete and moves to the category folder when done.</p>
      </div>
    </div>
  );
}

function Row({ r, onAdd }) {
  return (
    <div className={cx("rounded-2xl bg-zinc-900/70 p-3 ring-1 ring-white/5 sm:p-4", !r.related && "opacity-60")}>
      <div className="flex items-start gap-3">
        <div className="min-w-0 flex-1">
          <div className="break-all text-sm font-medium leading-snug">{r.name}</div>
          <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
            <QualityChips q={r.q} />
            {!r.related && <Chip tone="warn">different title?</Chip>}
            {r.upgrade === true && <Chip tone="ok"><ArrowUpCircle size={11} />upgrade</Chip>}
            {r.in_qbit && <Chip tone="blue">downloading</Chip>}
            {r.known && !r.in_qbit && <Chip>{r.known}</Chip>}
          </div>
          <div className="mt-1.5 flex flex-wrap gap-x-3 gap-y-0.5 text-xs text-zinc-500">
            <span className="font-medium text-zinc-300">{human(r.size)}</span>
            <span className={r.seeders ? "text-emerald-400" : "text-red-400"}><Sprout size={11} className="inline" /> {r.seeders}</span>
            <span>{r.leechers} leech</span>
            {r.files > 1 && <span>{r.files} files</span>}
            <span>{srcName(r.source)}{r.copies > 1 && <span title="Same release uploaded more than once: the best-seeded copy is shown"> · {r.copies} copies</span>}</span>
            {r.added > 0 && <span>{new Date(r.added * 1000).getFullYear()}</span>}
            <span title="best-fit score">score {r.score}</span>
          </div>
          {r.have && <div className="mt-1.5 text-xs text-amber-300/90"><HaveLine have={r.have} /></div>}
        </div>
        {DEMO ? (
          <a href={r.magnet} title="Open in your own torrent client" className="inline-flex min-h-9 shrink-0 items-center gap-1.5 rounded-xl bg-accent px-3 text-sm font-semibold text-zinc-950">
            <Magnet size={16} /><span className="hidden sm:inline">Magnet</span></a>
        ) : (
        <Button variant={r.in_qbit ? "default" : "primary"} icon={Download} disabled={r.in_qbit} onClick={() => onAdd(r)} className="shrink-0 px-3">
          <span className="hidden sm:inline">{r.in_qbit ? "Added" : "Get"}</span>
        </Button>
        )}
      </div>
    </div>
  );
}

const SRC_NAMES = { yts: "YTS", "tpb-movies": "Pirate Bay", "tpb-tv": "Pirate Bay", eztv: "EZTV", nyaa: "Nyaa", subsplease: "SubsPlease",
  knaben: "Knaben", fitgirl: "FitGirl", "custom:animetosho": "AnimeTosho" };
const srcName = (id) => SRC_NAMES[id] || (id || "").replace(/^custom:/, "");

export default function Torrents() {
  const [sp, setSp] = useSearchParams();
  const [text, setText] = useState(sp.get("q") || "");
  const q = sp.get("q") || "";
  const cat = sp.get("cat") || "all";
  const ctx = useMemo(() => Object.fromEntries(CTX_KEYS.filter((k) => sp.get(k)).map((k) => [k, sp.get(k)])), [sp]);
  const [sort, setSort] = usePref("tsort", "best");
  const [res, setRes] = usePref("tres", "any");
  const [hideLow, setHideLow] = usePref("thidelow", true);
  const [hideDead, setHideDead] = usePref("thidedead", false);
  const [showUnrelated, setShowUnrelated] = useState(false);
  const [adding, setAdding] = useState(null);
  useEffect(() => setText(sp.get("q") || ""), [sp]);

  const params = new URLSearchParams({ q, cat });
  for (const [k, v] of Object.entries(ctx)) params.set(k === "tmdb" ? "tmdb_id" : k, v);
  const s = useQuery({ queryKey: ["tsearch", params.toString()], queryFn: () => api(`/api/torrents/search?${params}`), enabled: !!q.trim(), staleTime: 300_000, retry: false });

  const all = s.data?.results || [];
  // searching for one episode: season packs are opt-in
  const [packs, setPacks] = useState(false);
  const isPack = (r) => !!ctx.episode && r.q.kind !== "episode";
  const packCount = all.filter(isPack).length;
  const list = useMemo(() => {
    let l = all.filter((r) => (showUnrelated || r.related) && (!hideLow || !r.q.low) && (!hideDead || r.seeders > 0) && (res === "any" || r.q.res === res) && (packs || !isPack(r)));
    const by = { best: (a, b) => b.score - a.score, seeders: (a, b) => b.seeders - a.seeders, size_desc: (a, b) => b.size - a.size,
      size_asc: (a, b) => a.size - b.size, new: (a, b) => (b.added || 0) - (a.added || 0) }[sort];
    return [...l].sort(by);
  }, [all, sort, res, hideLow, hideDead, showUnrelated, packs, ctx.episode]);
  const unrelated = all.filter((r) => !r.related).length;
  const sources = Object.entries(s.data?.sources || {});

  const submit = (e) => {
    e.preventDefault();
    const n = new URLSearchParams({ q: text, cat });
    // keep context only if the query still names the same thing
    if (text === q) for (const [k, v] of Object.entries(ctx)) n.set(k, v);
    setSp(n);
  };
  const setCat = (c) => { const n = new URLSearchParams(sp); n.set("cat", c); setSp(n); };
  const ctxLabel = ctx.show ? `${ctx.show}${ctx.season ? ` S${pad(ctx.season)}` : ""}${ctx.episode ? `E${pad(ctx.episode)}` : ""}` : ctx.title ? `${ctx.title}${ctx.year ? ` (${ctx.year})` : ""}` : null;

  return (
    <div>
      <PageHeader title="Torrents" sub={DEMO ? "Live TV search on EZTV, plus links to search the big torrent sites" : "torlink's sources (plus your own indexers), sent to qBittorrent"} />
      <form onSubmit={submit} className="mb-3 flex gap-2">
        <Input icon={Search} value={text} onChange={(e) => setText(e.target.value)} placeholder="Show S02E05, Movie 1999…" className="flex-1" autoFocus={!q} />
        <Button variant="primary" type="submit" icon={Magnet}>Search</Button>
      </form>
      <FilterRow>
        <Segmented size="sm" value={cat} onChange={setCat} options={[["all", "All"], ["movies", "Movies"], ["tv", "TV"], ["anime", "Anime"]]} />
        <Select label="Sort" value={sort} onChange={setSort} options={SORTS} />
        <Select label="Res" value={res} onChange={setRes} options={[["any", "Any"], ["2160p", "4K"], ["1080p", "1080p"], ["720p", "720p"], ["", "Unknown"]]} />
        <ToggleChip on={hideLow} onClick={() => setHideLow(!hideLow)}>Hide CAM/TS</ToggleChip>
        <ToggleChip on={hideDead} onClick={() => setHideDead(!hideDead)}>Hide 0 seeders</ToggleChip>
        {unrelated > 0 && <ToggleChip on={showUnrelated} onClick={() => setShowUnrelated(!showUnrelated)}>Other titles ({unrelated})</ToggleChip>}
        {packCount > 0 && <ToggleChip on={packs} onClick={() => setPacks(!packs)}>Season packs ({packCount})</ToggleChip>}
      </FilterRow>
      {ctxLabel && <div className="mb-3 text-xs text-zinc-500">For <span className="text-zinc-300">{ctxLabel}</span>. Results are checked against your library.</div>}
      {DEMO && !q.trim() && (
        <div className="mb-4 rounded-xl bg-white/5 p-3 text-sm text-zinc-400 ring-1 ring-white/5">
          <p>In the demo, TV searches run live on EZTV, and Blender's open movies (free to share) have saved results. For anything
            else, open the search on a torrent site. Installed, it searches every source at once and sends the pick straight to qBittorrent.</p>
          <div className="mt-2 flex flex-wrap gap-1.5">{DEMO_FILMS.map((f) => (
            <Link key={f} to={`/torrents?${new URLSearchParams({ q: f, cat: "movies" })}`} className="rounded-full bg-zinc-800 px-3 py-1.5 text-xs text-zinc-200 hover:bg-zinc-700">{f}</Link>))}
          </div>
        </div>
      )}
      {DEMO && q.trim() && <SearchElsewhere q={q.trim()} cat={cat} />}
      {s.data?.demo && !s.data.results.length && <Empty>{s.data.live
        ? (s.data.show ? `EZTV has nothing for ${s.data.show} matching this search.` : "EZTV only knows TV shows, and none matched this name. Try the sites above.")
        : <>The demo can't search this live. Try the sites above, or an open movie: {DEMO_FILMS.map((f, i) => <span key={f}>{i ? ", " : ""}<Link className="text-accent hover:underline" to={`/torrents?${new URLSearchParams({ q: f, cat: "movies" })}`}>{f}</Link></span>)}.</>}</Empty>}
      {!q && <Empty>Search for a show episode (<code>Show S02E05</code>), a season (<code>Show S02</code>) or a movie. Missing episodes link here directly.</Empty>}
      {s.isError && <ErrorBox error={s.error} />}
      {s.isFetching && !s.data && <div className="space-y-3"><div className="flex items-center gap-2 text-sm text-zinc-500"><Spinner />Searching every source… (up to 30 s)</div><SkeletonRows n={6} /></div>}
      {s.data && (
        <>
          <div className="mb-3 flex flex-wrap gap-1.5 text-xs">
            {sources.filter(([, v]) => v.ok).map(([k, v]) => <Chip key={k} tone={v.count ? "ok" : "default"}>{srcName(k)} {v.count}</Chip>)}
            {sources.filter(([, v]) => !v.ok).map(([k, v]) => <span key={k} className="self-center text-zinc-600" title={`${v.code || ""} ${v.error || ""}`.trim()}>{srcName(k)} offline</span>)}
          </div>
          {sources.length > 0 && sources.filter(([, v]) => !v.ok).length * 2 > sources.length && <div className="mb-3"><Note>Most sources are offline right now (hover one for the reason). Check your connection or try again in a minute.</Note></div>}
          <div className="space-y-2">{list.map((r) => <Row key={r.hash} r={r} onAdd={setAdding} />)}</div>
          {!list.length && !(s.data.demo && !all.length) && <Empty>No results{all.length ? " match the filters" : ""}.</Empty>}
        </>
      )}
      {adding && <AddSheet r={adding} ctx={ctx} onClose={() => setAdding(null)} />}
    </div>
  );
}
