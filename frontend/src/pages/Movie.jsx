import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { ExternalLink, Magnet, Play, Star, Clock } from "lucide-react";
import { api, human, img } from "../lib";
import { Button, Chip, ErrorBox, SkeletonRows } from "../components/ui";
import { FavButton } from "../components/Poster";
import Watch from "../components/Watch";

export default function Movie() {
  const { id } = useParams();
  const q = useQuery({ queryKey: ["movie", id], queryFn: () => api(`/api/movie/${id}`) });
  if (q.isError) return <ErrorBox error={q.error} />;
  if (q.isLoading) return <div className="grid gap-6 sm:grid-cols-[220px_1fr]"><div className="shimmer aspect-[2/3] rounded-2xl" /><SkeletonRows n={5} /></div>;
  const m = q.data;
  return (
    <div className="relative">
      {m.backdrop && <div className="pointer-events-none absolute -inset-x-8 -top-5 h-72 opacity-25 [mask-image:linear-gradient(to_bottom,black,transparent)]"><img src={img(m.backdrop)} className="h-full w-full object-cover" alt="" /></div>}
      <div className="relative grid grid-cols-[110px_1fr] gap-4 sm:grid-cols-[240px_1fr] sm:gap-8">
        {m.image ? <img src={img(m.image_hd || m.image)} className="w-full rounded-2xl shadow-2xl ring-1 ring-white/10" alt="" /> : <div className="aspect-[2/3] rounded-2xl bg-zinc-900" />}
        <div className="min-w-0">
          <div className="flex items-start gap-3">
            <h1 className="flex-1 text-2xl font-bold tracking-tight sm:text-4xl">{m.title} <span className="font-normal text-zinc-500">{m.year}</span></h1>
            <FavButton item={m} className="h-10 w-10 shrink-0 bg-zinc-800" size={18} />
          </div>
          {m.tagline && <p className="mt-1 italic text-zinc-400">{m.tagline}</p>}
          <div className="mt-2 flex flex-wrap gap-1.5">
            {m.rating && <Chip tone="warn"><Star size={11} fill="currentColor" />{m.rating}</Chip>}
            {m.runtime && <Chip><Clock size={11} />{m.runtime} min</Chip>}
            {(m.genres || []).map((g) => <Chip key={g} tone="blue">{g}</Chip>)}
          </div>
          <p className="mt-3 text-sm text-zinc-400">{m.summary}</p>
          {m.director?.length > 0 && <p className="mt-2 text-sm text-zinc-500">Directed by {m.director.join(", ")}</p>}
          {m.cast?.length > 0 && <p className="text-sm text-zinc-500">With {m.cast.join(", ")}</p>}
          <div className="mt-3">
            {m.in_library ? (
              <div className="rounded-xl bg-emerald-500/10 p-3 text-sm ring-1 ring-emerald-500/30">
                <b className="text-emerald-400">In your library</b>
                {m.have.map((h) => <div key={h.file} className="truncate text-xs text-zinc-400">{h.res || "?"} · {human(h.size)} · {h.file.replace("/mnt/media/Movies/", "")}</div>)}
              </div>
            ) : <Chip>Not in library</Chip>}
          </div>
          <Watch watch={m.watch} />
          <div className="mt-4 flex flex-wrap gap-2">
            <Link to={`/torrents?${new URLSearchParams({ q: `${m.title} ${m.year}`, cat: "movies", title: m.title, year: m.year, tmdb: m.tmdb_id })}`}><Button icon={Magnet}>{m.in_library ? "Search for an upgrade" : "Search torrents"}</Button></Link>
            {m.trailer && <a href={m.trailer} target="_blank" rel="noopener noreferrer"><Button icon={Play} variant="ghost">Trailer</Button></a>}
            <a href={`https://www.themoviedb.org/movie/${m.tmdb_id}`} target="_blank" rel="noopener noreferrer"><Button icon={ExternalLink} variant="ghost">TMDB</Button></a>
            {m.imdb_id && <a href={`https://www.imdb.com/title/${m.imdb_id}`} target="_blank" rel="noopener noreferrer"><Button icon={ExternalLink} variant="ghost">IMDb</Button></a>}
          </div>
        </div>
      </div>
    </div>
  );
}
