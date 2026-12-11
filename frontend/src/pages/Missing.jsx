import { useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Heart, RefreshCw, Search } from "lucide-react";
import { api, pad, useFavorites, usePref } from "../lib";
import { Button, Chip, Empty, ErrorBox, FilterRow, Input, Note, PageHeader, Progress, Select, SkeletonRows, ToggleChip } from "../components/ui";
import { FavButton } from "../components/Poster";

export const torrentLink = (show, season, ep, tvmaze) =>
  `/torrents?${new URLSearchParams({ q: `${show} S${pad(season)}${ep ? `E${pad(ep)}` : ""}`, cat: "tv", show, season, ...(ep ? { episode: ep } : {}), ...(tvmaze ? { tvmaze } : {}) })}`;

function Gaps({ c }) {
  const [all, setAll] = useState(false);
  const seasons = c.seasons.filter((d) => d.missing.length);
  const shown = all ? seasons : seasons.slice(0, 4);
  return (
    <div className="mt-3 space-y-1.5">
      {shown.map((d) => {
        const whole = d.have === 0;
        const max = all ? 200 : 18;
        return (
          <div key={d.season} className="flex flex-wrap items-center gap-1">
            <span className="w-12 shrink-0 text-xs font-bold text-zinc-400">{d.season === 0 ? "SP" : `S${pad(d.season)}`}</span>
            {whole ? <Chip tone="bad">whole season ({d.aired})</Chip> : d.missing.slice(0, max).map((e) => (
              typeof e === "number" ? <Link key={e} to={torrentLink(c.title, d.season, e, c.tvmaze_id)}><Chip tone="bad" className="hover:bg-red-500/25">E{pad(e)}</Chip></Link> : <Chip key={e} tone="bad">{e}</Chip>
            ))}
            {!whole && d.missing.length > max && <button onClick={() => setAll(true)} className="-my-1.5 py-1.5 text-xs text-zinc-500 hover:text-zinc-300">+{d.missing.length - max} more</button>}
            {d.season !== 0 && <Link to={torrentLink(c.title, d.season, null, c.tvmaze_id)}><Chip tone="blue" className="hover:bg-sky-500/25"><Search size={11} />S{pad(d.season)}</Chip></Link>}
          </div>
        );
      })}
      {seasons.length > shown.length && (
        <button onClick={() => setAll(true)} className="mt-1 py-1.5 text-xs font-medium text-accent hover:underline">Show {seasons.length - shown.length} more seasons</button>
      )}
      {all && seasons.length > 4 && <button onClick={() => setAll(false)} className="mt-1 text-xs text-zinc-500 hover:underline">Collapse</button>}
    </div>
  );
}

export default function Missing() {
  const [specials, setSpecials] = usePref("missing:specials", false);
  const [sort, setSort] = usePref("missing:sort", "missing");
  const [onlyFav, setOnlyFav] = usePref("missing:fav", false);
  const [hideEnded, setHideEnded] = usePref("missing:running", false);
  const [hideWhole, setHideWhole] = usePref("missing:hideWhole", false);
  const [text, setText] = useState("");
  const [refresh, setRefresh] = useState(0);
  const { isFav } = useFavorites();
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ["missing", specials, refresh],
    queryFn: () => api(`/api/missing?specials=${specials}&refresh=${refresh > 0}`),
    refetchInterval: (x) => (x.state.data?.state?.running ? 2500 : false),
  });
  const st = q.data?.state;
  const rows = useMemo(() => {
    let l = (q.data?.results || []).map((c) => ({ ...c, kind: "libshow" }));
    l = l.filter((c) => c.missing || c.error || c.warning);
    if (text) l = l.filter((c) => c.title.toLowerCase().includes(text.toLowerCase()));
    if (onlyFav) l = l.filter((c) => isFav(c));
    if (hideEnded) l = l.filter((c) => c.status === "Running");
    if (hideWhole) l = l.map((c) => ({ ...c, seasons: c.seasons.filter((d) => d.have > 0) })).filter((c) => c.seasons.some((d) => d.missing.length) || c.error || c.warning);
    const key = { missing: (c) => -(c.missing || 0), pct: (c) => (c.aired ? c.have_aired / c.aired : 2), title: (c) => c.title.toLowerCase() }[sort];
    return l.sort((a, b) => (key(a) < key(b) ? -1 : key(a) > key(b) ? 1 : 0));
  }, [q.data, text, onlyFav, hideEnded, hideWhole, sort, isFav]);
  const total = (q.data?.results || []).reduce((a, c) => a + (c.missing || 0), 0);
  return (
    <>
      <PageHeader title="What's missing" sub={q.data ? `${total} aired episodes missing across ${(q.data.results || []).filter((c) => c.missing).length} of ${(q.data.results || []).length} shows. Unaired episodes don't count.` : null}>
        <Button icon={RefreshCw} onClick={() => { setRefresh((r) => r + 1); qc.invalidateQueries({ queryKey: ["libshows"] }); }} disabled={st?.running}>Refresh</Button>
      </PageHeader>
      <FilterRow>
        <Input icon={Search} value={text} onChange={(e) => setText(e.target.value)} placeholder="Filter…" className="min-w-36 sm:w-52" />
        <Select label="Sort" value={sort} onChange={setSort} options={[["missing", "Most missing"], ["pct", "Least complete"], ["title", "A–Z"]]} />
        <ToggleChip on={onlyFav} onClick={() => setOnlyFav(!onlyFav)} icon={Heart}>Favorites</ToggleChip>
        <ToggleChip on={hideEnded} onClick={() => setHideEnded(!hideEnded)}>Still running</ToggleChip>
        <ToggleChip on={hideWhole} onClick={() => setHideWhole(!hideWhole)}>Hide seasons I have none of</ToggleChip>
        <ToggleChip on={specials} onClick={() => setSpecials(!specials)}>Include specials</ToggleChip>
      </FilterRow>
      {st?.running && <div className="mb-4"><Note tone="info">Checking shows against TVmaze: {st.done}/{st.total}…</Note></div>}
      {q.isError ? <ErrorBox error={q.error} /> : !q.data?.results?.length ? <SkeletonRows n={10} /> : !rows.length ? <Empty>Nothing missing here 🎉</Empty> : (
        <div className="space-y-3">
          {rows.map((c) => (
            <div key={c.key} className="rounded-2xl bg-zinc-900/60 p-4 ring-1 ring-white/5">
              <div className="flex items-start gap-3">
                <div className="min-w-0 flex-1">
                  <Link to={`/lib/${encodeURIComponent(c.key)}`} className="font-semibold hover:text-accent">{c.title}</Link> <span className="text-sm text-zinc-500">{c.year}</span>
                  <div className="mt-1 flex flex-wrap gap-1">
                    {c.status && <Chip>{c.status}</Chip>}{c.in_plex === false && <Chip tone="warn">not in Plex</Chip>}
                    {c.error && <Chip tone="bad">{c.error}</Chip>}
                  </div>
                  {c.warning && <p className="mt-1 text-xs text-amber-400">{c.warning}</p>}
                </div>
                {c.aired ? <div className="w-28 text-right text-xs text-zinc-400">{c.have_aired}/{c.aired}<Progress value={(100 * c.have_aired) / c.aired} className="mt-1" /></div> : null}
                <FavButton item={c} className="h-8 w-8 bg-transparent" />
              </div>
              <Gaps c={c} />
            </div>
          ))}
        </div>
      )}
    </>
  );
}
