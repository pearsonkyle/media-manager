import { Heart, Check, Star, Tv, Film } from "lucide-react";
import { Link } from "react-router-dom";
import { cx, detailPath, img, useFavorites } from "../lib";

export function FavButton({ item, className, size = 16 }) {
  const { isFav, toggle } = useFavorites();
  const on = isFav(item);
  return (
    <button aria-label={on ? "Unfavorite" : "Favorite"}
      onClick={(e) => { e.preventDefault(); e.stopPropagation(); toggle(item); }}
      className={cx("grid place-items-center rounded-full backdrop-blur transition active:scale-90", on ? "bg-rose-500/90 text-white" : "bg-black/50 text-white/80 hover:text-white", className)}>
      <Heart size={size} fill={on ? "currentColor" : "none"} />
    </button>
  );
}

export function PosterCard({ c, to, sub }) {
  const meta = sub ?? [c.year, c.network, c.kind === "movie" ? null : c.status].filter(Boolean).join(" · ");
  return (
    <Link to={to || detailPath(c)} className="group block min-w-0">
      <div className="relative aspect-[2/3] overflow-hidden rounded-xl bg-zinc-900 ring-1 ring-white/5">
        {c.image ? (
          <img loading="lazy" src={img(c.image)} alt="" className="h-full w-full object-cover transition duration-300 group-hover:scale-105" />
        ) : (
          <div className="grid h-full place-items-center p-3 text-center text-xs text-zinc-500">
            {c.kind === "movie" ? <Film /> : <Tv />}<span className="mt-2">{c.title}</span>
          </div>
        )}
        <div className="absolute inset-x-0 bottom-0 h-16 bg-gradient-to-t from-black/70 to-transparent" />
        {c.in_library && (
          <span className="absolute left-1.5 top-1.5 inline-flex items-center gap-0.5 rounded-md bg-emerald-500 px-1.5 py-0.5 text-[10px] font-bold text-emerald-950">
            <Check size={11} strokeWidth={3} />IN LIBRARY
          </span>
        )}
        <FavButton item={c} className="absolute right-1.5 top-1.5 h-8 w-8" size={15} />
        {c.rating ? (
          <span className="absolute bottom-1.5 left-1.5 inline-flex items-center gap-0.5 text-[11px] font-semibold text-amber-300">
            <Star size={11} fill="currentColor" />{c.rating}
          </span>
        ) : null}
        <span className="absolute bottom-1.5 right-1.5 rounded bg-black/60 px-1 text-[10px] uppercase text-zinc-300">{c.kind === "movie" ? "Movie" : "TV"}</span>
      </div>
      <div className="mt-1.5 truncate text-sm font-semibold" title={c.title}>{c.title}</div>
      <div className="truncate text-xs text-zinc-500">{meta}</div>
      {c.episode && <div className="truncate text-xs text-zinc-500">{c.episode}</div>}
    </Link>
  );
}

export function PosterGrid({ items, render }) {
  return (
    <div className="grid grid-cols-3 gap-x-3 gap-y-4 sm:grid-cols-4 sm:gap-4 md:grid-cols-5 lg:grid-cols-6 xl:grid-cols-7 2xl:grid-cols-8">
      {items.map((c, i) => (render ? render(c, i) : <PosterCard key={`${c.kind}-${c.id}-${i}`} c={c} />))}
    </div>
  );
}
