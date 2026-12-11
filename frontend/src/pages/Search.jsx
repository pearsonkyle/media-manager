import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { Search as SearchIcon, Sparkles, Tv, Film, Layers } from "lucide-react";
import { api } from "../lib";
import { Button, Chip, Empty, ErrorBox, FilterRow, Input, PageHeader, Segmented, SkeletonGrid } from "../components/ui";
import { PosterGrid } from "../components/Poster";
import { useCardFilters } from "../components/CardFilters";

function AiResults({ list }) {
  const [more, setMore] = useState(false);
  const picks = list.filter((c) => c.llm_pick), rest = list.filter((c) => !c.llm_pick);
  return (
    <>
      {picks.length ? <PosterGrid items={picks} /> : <Empty>The model didn't think any candidate fits. Other candidates below.</Empty>}
      {rest.length > 0 && (
        <div className="mt-8">
          <button onClick={() => setMore(!more)} className="mb-3 text-sm font-medium text-zinc-400 hover:text-zinc-200">
            {more ? "Hide" : "Show"} {rest.length} other candidates the model passed over
          </button>
          {more && <PosterGrid items={rest} />}
        </div>
      )}
    </>
  );
}

export default function SearchPage() {
  const [sp, setSp] = useSearchParams();
  const q = sp.get("q") || "";
  const mode = sp.get("mode") || "all";
  const [text, setText] = useState(q);
  useEffect(() => setText(q), [q]);
  const nl = mode === "nl";
  const res = useQuery({
    queryKey: ["search", mode, q], enabled: !!q, staleTime: 30 * 60_000,
    queryFn: () => (nl ? api(`/api/nlsearch?q=${encodeURIComponent(q)}`) : api(`/api/search?kind=${mode}&q=${encodeURIComponent(q)}`)),
  });
  const [controls, list] = useCardFilters("search", res.data?.results, { sorts: [["default", "Relevance"], ["rating", "Rating"], ["year", "Newest"], ["title", "A–Z"]] });
  const go = (m = mode) => setSp({ q: text, mode: m });
  const plan = res.data?.plan;
  return (
    <>
      <PageHeader title="Search" />
      <form onSubmit={(e) => { e.preventDefault(); go(); }} className="mb-3 flex flex-col gap-2 sm:flex-row">
        <Input autoFocus icon={nl ? Sparkles : SearchIcon} value={text} onChange={(e) => setText(e.target.value)} className="flex-1"
          placeholder={nl ? "e.g. 90s animated shows like Ren & Stimpy" : "Shows and movies…"} />
        <div className="flex gap-2 overflow-x-auto scrollbar-none">
          <Segmented value={mode} onChange={(m) => setSp({ q: text, mode: m })}
            options={[["all", "All", Layers], ["shows", "Shows", Tv], ["movies", "Movies", Film], ["nl", "Ask AI", Sparkles]]} />
          <Button variant="primary" type="submit">Go</Button>
        </div>
      </form>
      {q && res.data && <FilterRow>{controls}</FilterRow>}
      {plan && (
        <p className="mb-4 flex flex-wrap items-center gap-1 text-xs text-zinc-500">
          Searched TVmaze for {(plan.queries || []).map((x) => <Chip key={x}>{x}</Chip>)}
          {(plan.genres || []).map((x) => <Chip key={x} tone="blue">{x}</Chip>)}
          {plan.year_from && <Chip tone="warn">{plan.year_from}–{plan.year_to || ""}</Chip>}
          · {res.data.ranked ? "ranked by the local model" : "model ranking unavailable, by popularity"}. Every result is a real TVmaze show.
        </p>
      )}
      {!q ? <Empty>{nl ? "Describe what you're in the mood for. The local model plans the search; results always come from TVmaze." : "Search TVmaze shows and TMDB movies."}</Empty>
        : res.isError ? <ErrorBox error={res.error} />
        : res.isLoading ? <>{nl && <p className="mb-3 text-sm text-zinc-500">Asking the local model… usually 10–30 s.</p>}<SkeletonGrid n={12} /></>
        : !list.length ? <Empty>No matches.</Empty>
        : nl && res.data.ranked ? <AiResults list={list} />
        : <PosterGrid items={list} />}
    </>
  );
}
