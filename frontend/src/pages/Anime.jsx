import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { CalendarClock, Check, ExternalLink, Library, Magnet, Play, Star, Tv } from "lucide-react";
import { api, cx, img } from "../lib";
import { Chip, ErrorBox, SkeletonRows } from "../components/ui";
import { FavButton } from "../components/Poster";

export function countdown(at) {
  const s = at - Date.now() / 1000;
  if (s <= 0) return "now";
  const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
  return d ? `${d}d ${h}h` : h ? `${h}h ${m}m` : `${m}m`;
}

const clean = (html) => (html || "").replace(/<br\s*\/?>/gi, "\n").replace(/<[^>]+>/g, "").replace(/\n{3,}/g, "\n\n").trim();

export default function Anime() {
  const { id } = useParams();
  const [more, setMore] = useState(false);
  const q = useQuery({ queryKey: ["anilist", id], queryFn: () => api(`/api/anilist/${id}`) });
  if (q.isError) return <ErrorBox error={q.error} />;
  if (!q.data) return <div className="grid gap-6 sm:grid-cols-[220px_1fr]"><div className="shimmer aspect-[2/3] rounded-2xl" /><SkeletonRows n={5} /></div>;
  const a = q.data;
  const desc = clean(a.description);
  const torrent = (title) => `/torrents?${new URLSearchParams({ q: title, cat: a.kind === "movie" ? "movies" : "anime" })}`;
  const showPath = a.match ? (a.match.kind === "movie" ? `/movie/${a.match.tmdb_id}` : `/show/${a.match.tvmaze_id}`) : null;
  return (
    <div>
      {a.banner && (
        <div className="relative -mx-4 -mt-5 mb-4 h-36 overflow-hidden sm:-mx-6 sm:h-52 lg:-mx-8">
          <img src={img(a.banner)} alt="" className="h-full w-full object-cover opacity-60" />
          <div className="absolute inset-0 bg-gradient-to-t from-zinc-950 via-zinc-950/30 to-transparent" />
        </div>
      )}
      <div className={cx("grid gap-5 sm:grid-cols-[200px_1fr] lg:grid-cols-[240px_1fr]", a.banner && "-mt-20 sm:-mt-28 relative")}>
        <div className="mx-auto w-40 sm:w-full">
          <div className="relative aspect-[2/3] overflow-hidden rounded-2xl bg-zinc-900 shadow-2xl ring-1 ring-white/10">
            {a.image && <img src={img(a.image)} alt="" className="h-full w-full object-cover" />}
            <FavButton item={a} className="absolute right-2 top-2 h-9 w-9" />
          </div>
        </div>
        <div className="min-w-0">
          <h1 className="text-2xl font-extrabold tracking-tight sm:text-3xl">{a.title}</h1>
          {(a.romaji && a.romaji !== a.title) || a.native ? <div className="mt-0.5 text-sm text-zinc-400">{[a.romaji !== a.title && a.romaji, a.native].filter(Boolean).join(" · ")}</div> : null}
          <div className="mt-3 flex flex-wrap gap-1.5">
            {a.in_library && (typeof a.in_library === "string"
              ? <Link to={`/lib/${encodeURIComponent(a.in_library)}`}><Chip tone="ok"><Check size={11} />In library</Chip></Link>
              : <Chip tone="ok"><Check size={11} />In library</Chip>)}
            {a.rating && <Chip tone="warn"><Star size={11} fill="currentColor" />{a.rating}</Chip>}
            {a.network && <Chip>{a.network}</Chip>}
            {a.year && <Chip>{a.year}</Chip>}
            {a.status && <Chip tone={a.status === "Releasing" ? "blue" : "default"}>{a.status}</Chip>}
            {a.episodes && <Chip>{a.episodes} ep{a.episodes > 1 ? "s" : ""}{a.duration ? ` · ${a.duration} min` : ""}</Chip>}
            {a.source_material && <Chip>{a.source_material}</Chip>}
          </div>
          {a.next_episode && (
            <div className="mt-3 inline-flex items-center gap-2 rounded-xl bg-sky-500/10 px-3 py-2 text-sm text-sky-200 ring-1 ring-sky-500/30">
              <CalendarClock size={16} />Episode {a.next_episode} in {countdown(a.next_airing)} · {new Date(a.next_airing * 1000).toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" })}
            </div>
          )}
          {a.genres.length > 0 && <div className="mt-3 flex flex-wrap gap-1.5">{a.genres.map((g) => <span key={g} className="rounded-full bg-zinc-800 px-2.5 py-0.5 text-xs text-zinc-300">{g}</span>)}</div>}

          <div className="mt-4 flex flex-wrap gap-2">
            {showPath && <Link to={showPath} className="inline-flex items-center gap-1.5 rounded-xl bg-accent px-3.5 py-2 text-sm font-semibold text-zinc-950 hover:bg-amber-400">{a.kind === "movie" ? <Play size={16} /> : <Tv size={16} />}{a.kind === "movie" ? "Movie page" : "Episodes & missing"}</Link>}
            <Link to={torrent(a.romaji || a.title)} className="inline-flex items-center gap-1.5 rounded-xl bg-zinc-800 px-3.5 py-2 text-sm font-medium hover:bg-zinc-700"><Magnet size={16} />Torrents{a.romaji && a.romaji !== a.title ? " (romaji)" : ""}</Link>
            {a.romaji && a.romaji !== a.title && <Link to={torrent(a.title)} className="inline-flex items-center gap-1.5 rounded-xl bg-zinc-800 px-3.5 py-2 text-sm font-medium hover:bg-zinc-700"><Magnet size={16} />Torrents (English)</Link>}
            {typeof a.in_library === "string" && <Link to={`/lib/${encodeURIComponent(a.in_library)}`} className="inline-flex items-center gap-1.5 rounded-xl bg-zinc-800 px-3.5 py-2 text-sm font-medium hover:bg-zinc-700"><Library size={16} />Your copy</Link>}
          </div>

          {a.streaming.length > 0 && (
            <div className="mt-5">
              <div className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-zinc-500">Where to watch</div>
              <div className="flex flex-wrap gap-2">
                {a.streaming.map((s, i) => (
                  <a key={i} href={s.url} target="_blank" rel="noreferrer noopener" className="inline-flex items-center gap-1.5 rounded-xl bg-zinc-900 px-3 py-1.5 text-sm ring-1 ring-white/10 hover:ring-white/30">
                    <i className="h-2.5 w-2.5 rounded-full" style={{ background: s.color || "#71717a" }} />{s.site}{s.language && s.language !== "English" ? <span className="text-xs text-zinc-500">{s.language}</span> : null}<ExternalLink size={12} className="text-zinc-500" />
                  </a>
                ))}
              </div>
            </div>
          )}

          {desc && (
            <div className="mt-5">
              <p className={cx("whitespace-pre-line text-sm leading-relaxed text-zinc-300", !more && "line-clamp-6")}>{desc}</p>
              {desc.length > 420 && <button onClick={() => setMore(!more)} className="mt-1 py-1 text-xs font-medium text-accent">{more ? "Less" : "More"}</button>}
            </div>
          )}
          <div className="mt-4 flex flex-wrap items-center gap-x-4 text-xs text-zinc-500">
            {a.studios.length > 0 && <span>Studio: {a.studios.join(", ")}</span>}
            {a.trailer && <a href={a.trailer} target="_blank" rel="noreferrer noopener" className="inline-flex min-h-8 items-center text-zinc-400 hover:text-zinc-200">Trailer ↗</a>}
            {a.url && <a href={a.url} target="_blank" rel="noreferrer noopener" className="inline-flex min-h-8 items-center text-zinc-400 hover:text-zinc-200">AniList ↗</a>}
            {a.mal_id && <a href={`https://myanimelist.net/anime/${a.mal_id}`} target="_blank" rel="noreferrer noopener" className="inline-flex min-h-8 items-center text-zinc-400 hover:text-zinc-200">MyAnimeList ↗</a>}
          </div>
        </div>
      </div>

      {a.relations.length > 0 && (
        <section className="mt-8">
          <h2 className="mb-3 text-lg font-bold">Related</h2>
          <div className="-mx-4 flex gap-3 overflow-x-auto px-4 pb-2 scrollbar-none sm:mx-0 sm:px-0">
            {a.relations.map((r) => (
              <Link key={r.id} to={`/anime/${r.id}`} className="w-28 shrink-0 sm:w-32">
                <div className="aspect-[2/3] overflow-hidden rounded-xl bg-zinc-900 ring-1 ring-white/5">{r.image && <img loading="lazy" src={img(r.image)} alt="" className="h-full w-full object-cover" />}</div>
                <div className="mt-1 text-[11px] font-semibold uppercase tracking-wide text-accent">{r.type}</div>
                <div className="line-clamp-2 text-xs font-medium">{r.title}</div>
                <div className="text-[11px] text-zinc-500">{[r.format, r.year].filter(Boolean).join(" · ")}</div>
              </Link>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
