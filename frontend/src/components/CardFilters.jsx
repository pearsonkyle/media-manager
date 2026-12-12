import { useMemo } from "react";
import { EyeOff, Heart } from "lucide-react";
import { sortCards, useFavorites, usePref } from "../lib";
import { Select, ToggleChip } from "./ui";

/** Shared sort + filter controls for poster lists. Prefs persist per page on each device. */
export function useCardFilters(key, items, { sorts = [["default", "Default"], ["rating", "Rating"], ["year", "Newest"], ["title", "A–Z"]], genreFilter = true } = {}) {
  const [sort, setSort] = usePref(`${key}:sort`, "default");
  const [hideLib, setHideLib] = usePref(`${key}:hideLib`, false);
  const [onlyFav, setOnlyFav] = usePref(`${key}:onlyFav`, false);
  const [genre, setGenre] = usePref(`${key}:genre`, "");
  const [kind, setKind] = usePref(`${key}:kind`, "");
  const { isFav } = useFavorites();
  const genres = useMemo(() => {
    const g = {};
    (items || []).forEach((c) => (c.genres || []).forEach((x) => (g[x] = (g[x] || 0) + 1)));
    return Object.keys(g).sort((a, b) => g[b] - g[a]);
  }, [items]);
  const kinds = new Set((items || []).map((c) => c.kind));
  const out = useMemo(() => {
    let l = items || [];
    if (hideLib) l = l.filter((c) => !c.in_library);
    if (onlyFav) l = l.filter((c) => isFav(c));
    if (genre && genreFilter) l = l.filter((c) => (c.genres || []).includes(genre));
    if (kind) l = l.filter((c) => c.kind === kind);
    return sortCards(l, sort);
  }, [items, hideLib, onlyFav, genre, kind, sort, isFav, genreFilter]);
  const controls = (
    <>
      <Select label="Sort" value={sort} onChange={setSort} options={sorts} />
      {genreFilter && genres.length > 1 && <Select name="Genre" value={genres.includes(genre) ? genre : ""} onChange={setGenre} options={[["", "All genres"], ...genres]} />}
      {kinds.size > 1 && <Select name="TV or movies" value={kind} onChange={setKind} options={[["", "TV + Movies"], ["tv", "TV only"], ["movie", "Movies only"]]} />}
      <ToggleChip on={hideLib} onClick={() => setHideLib(!hideLib)} icon={EyeOff}>Hide owned</ToggleChip>
      <ToggleChip on={onlyFav} onClick={() => setOnlyFav(!onlyFav)} icon={Heart}>Favorites</ToggleChip>
    </>
  );
  return [controls, out];
}
