import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { Flame, Radio, Tv, Sparkles, Trophy, Clapperboard } from "lucide-react";
import { api, cx, img, usePref } from "../lib";
import { Button, Empty, ErrorBox, FilterRow, Note, PageHeader, Segmented, Select, SkeletonGrid, Spinner } from "../components/ui";
import { PosterGrid } from "../components/Poster";
import { useCardFilters } from "../components/CardFilters";

function Results({ q, prefKey, extra, loadMore }) {
  const items = q.data?.pages ? q.data.pages.flatMap((p) => p.results) : q.data?.results;
  const [controls, list] = useCardFilters(prefKey, items);
  return (
    <>
      <FilterRow>{extra}{controls}</FilterRow>
      {q.isError ? <ErrorBox error={q.error} /> : q.isLoading ? <SkeletonGrid /> : !list.length ? <Empty>Nothing matches these filters.</Empty> : <PosterGrid items={list} />}
      {loadMore}
    </>
  );
}

function Trending() {
  const [media, setMedia] = usePref("trend:media", "all");
  const [win, setWin] = usePref("trend:win", "week");
  const q = useInfiniteQuery({
    queryKey: ["trending", media, win],
    queryFn: ({ pageParam }) => api(`/api/discover/trending?media=${media}&window=${win}&page=${pageParam}`),
    initialPageParam: 1, getNextPageParam: (_l, all) => (all.length < 10 ? all.length + 1 : undefined),
  });
  return <Results q={q} prefKey="trending"
    extra={<><Segmented size="sm" value={media} onChange={setMedia} options={[["all", "All"], ["tv", "TV"], ["movie", "Movies"]]} />
      <Segmented size="sm" value={win} onChange={setWin} options={[["day", "Today"], ["week", "This week"]]} /></>}
    loadMore={q.hasNextPage && !q.isLoading && <div className="mt-6 text-center"><Button onClick={() => q.fetchNextPage()} disabled={q.isFetchingNextPage}>{q.isFetchingNextPage ? <Spinner /> : "Load more"}</Button></div>} />;
}

function Streaming() {
  const prov = useQuery({ queryKey: ["providers"], queryFn: () => api("/api/providers"), staleTime: Infinity });
  const [service, setService] = usePref("stream:service", "netflix");
  const [media, setMedia] = usePref("stream:media", "tv");
  const [sort, setSort] = usePref("stream:sort", "popularity");
  const q = useInfiniteQuery({
    queryKey: ["streaming", service, media, sort],
    queryFn: ({ pageParam }) => api(`/api/discover/streaming?service=${service}&media=${media}&sort=${sort}&page=${pageParam}`),
    initialPageParam: 1, getNextPageParam: (l) => (l.page < Math.min(l.pages, 20) ? l.page + 1 : undefined),
  });
  return (
    <>
      <div className="-mx-4 mb-3 flex gap-2 overflow-x-auto px-4 pb-1 scrollbar-none sm:mx-0 sm:flex-wrap sm:px-0">
        {(prov.data || []).map((p) => (
          <button key={p.key} onClick={() => setService(p.key)}
            className={cx("flex shrink-0 items-center gap-2 rounded-2xl py-1.5 pl-1.5 pr-3 text-sm font-medium ring-1 transition",
              service === p.key ? "bg-white/10 text-white ring-accent" : "bg-zinc-900 text-zinc-400 ring-white/10 hover:text-zinc-200")}>
            {p.logo ? <img src={img(p.logo)} alt="" className="h-7 w-7 rounded-lg bg-white object-contain" /> : <span className="h-7 w-7 rounded-lg bg-zinc-700" />}{p.name}
          </button>
        ))}
      </div>
      <Results q={q} prefKey="streaming"
        extra={<><Segmented size="sm" value={media} onChange={setMedia} options={[["tv", "TV"], ["movie", "Movies"]]} />
          <Select label="Order" value={sort} onChange={setSort} options={[["popularity", "Popular"], ["rating", "Top rated"], ["newest", "Newest"]]} /></>}
        loadMore={q.hasNextPage && !q.isLoading && <div className="mt-6 text-center"><Button onClick={() => q.fetchNextPage()} disabled={q.isFetchingNextPage}>{q.isFetchingNextPage ? <Spinner /> : "Load more"}</Button></div>} />
      <p className="mt-6 text-xs text-zinc-600">Streaming availability for the US from JustWatch via TMDB.</p>
    </>
  );
}

function TVmaze({ tab }) {
  const [english, setEnglish] = usePref("tvmaze:english", true);
  const q = useQuery({
    queryKey: ["tvmaze", tab, english],
    queryFn: () => api(`/api/discover/tvmaze?tab=${tab}&english=${english}`),
    refetchInterval: (query) => (query.state.data?.building ? 4000 : false),
  });
  const ix = q.data?.index;
  return (
    <>
      {q.data?.building && <div className="mb-4"><Note>Building the TVmaze show index ({ix?.pages || 0} of ~350 pages, paced for TVmaze's rate limit). Once a day.</Note></div>}
      <Results q={q} prefKey={`tvmaze-${tab}`}
        extra={<Segmented size="sm" value={english ? "en" : "all"} onChange={(v) => setEnglish(v === "en")} options={[["en", "English"], ["all", "All languages"]]} />} />
    </>
  );
}

export default function Discover() {
  const [tab, setTab] = usePref("discover:tab", "trending");
  const tabs = [["trending", "Trending", Flame], ["streaming", "Streaming", Clapperboard], ["airing", "Airing today", Radio],
    ["popular", "Popular TV", Tv], ["top", "Top rated", Trophy], ["new", "New shows", Sparkles]];
  return (
    <>
      <PageHeader title="Discover" sub="Trending and popular from TMDB and TVmaze, marked with what you already own." />
      <div className="-mx-4 mb-4 overflow-x-auto px-4 scrollbar-none sm:mx-0 sm:px-0"><Segmented value={tab} onChange={setTab} options={tabs} /></div>
      {tab === "trending" ? <Trending /> : tab === "streaming" ? <Streaming /> : <TVmaze key={tab} tab={tab} />}
    </>
  );
}
