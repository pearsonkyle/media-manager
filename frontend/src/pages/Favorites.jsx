import { Link } from "react-router-dom";
import { usePref, useFavorites, img } from "../lib";
import { Empty, FilterRow, PageHeader, Segmented, Select } from "../components/ui";
import { FavButton, PosterCard, PosterGrid } from "../components/Poster";

export default function Favorites() {
  const { list } = useFavorites();
  const [kind, setKind] = usePref("fav:kind", "");
  const [sort, setSort] = usePref("fav:sort", "added");
  let items = list.map((f) => ({ ...f.data, kind: f.kind, title: f.title, year: f.year, image: f.image || f.data?.image, ts: f.ts, ref: f.ref }));
  if (kind) items = items.filter((c) => (kind === "tv" ? c.kind === "tv" || c.kind === "libshow" : c.kind === kind));
  if (sort === "title") items.sort((a, b) => a.title.localeCompare(b.title));
  if (sort === "year") items.sort((a, b) => (parseInt(b.year) || 0) - (parseInt(a.year) || 0));
  return (
    <>
      <PageHeader title="Favorites" sub="Synced across every device that uses this dashboard." />
      <FilterRow>
        <Segmented size="sm" value={kind} onChange={setKind} options={[["", "All"], ["tv", "TV"], ["movie", "Movies"]]} />
        <Select label="Sort" value={sort} onChange={setSort} options={[["added", "Recently added"], ["title", "A–Z"], ["year", "Newest"]]} />
      </FilterRow>
      {!items.length ? <Empty>Tap the ♥ on any poster to save it here.</Empty> : (
        <PosterGrid items={items} render={(c) => c.kind === "libshow" ? (
          <Link key={c.ref} to={`/lib/${encodeURIComponent(c.key)}`} className="group min-w-0">
            <div className="relative aspect-[2/3] overflow-hidden rounded-xl bg-zinc-900 ring-1 ring-white/5">
              {c.image ? <img src={img(c.image)} className="h-full w-full object-cover" alt="" /> : <div className="grid h-full place-items-center p-2 text-center text-xs text-zinc-500">{c.title}</div>}
              <FavButton item={c} className="absolute right-1.5 top-1.5 h-8 w-8" size={15} />
            </div>
            <div className="mt-1.5 truncate text-sm font-semibold">{c.title}</div><div className="text-xs text-zinc-500">{c.year} · in library</div>
          </Link>
        ) : <PosterCard key={`${c.kind}${c.ref}`} c={c} />} />
      )}
    </>
  );
}
