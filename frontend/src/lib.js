import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { DEMO } from "./demo";

// Sub-path this page was opened under (`tailscale serve --set-path /media`), else "".
export const BASE = /^\/media(\/|$)/.test(window.location.pathname) ? "/media" : "";

export async function api(path, opts = {}) {
  if (import.meta.env.VITE_DEMO === "1") return (await import("./demoApi")).demoApi(path, opts);
  const r = await fetch(BASE + path, {
    ...opts,
    headers: opts.body ? { "Content-Type": "application/json", ...(opts.headers || {}) } : opts.headers,
    body: opts.body && typeof opts.body !== "string" ? JSON.stringify(opts.body) : opts.body,
  });
  let body = null;
  try { body = await r.json(); } catch { /* not json */ }
  if (!r.ok) throw new Error(body?.detail || body?.error || `${r.status} ${r.statusText}`);
  return body;
}

// "/api/..." is a poster served by this computer; anything else goes through the image cache
export const img = (u) => (u ? (DEMO ? u : u.startsWith("/api/") ? BASE + u : `${BASE}/img?u=${encodeURIComponent(u)}`) : null);
export const pad = (n) => String(n).padStart(2, "0");
export const stripTags = (s) => (s || "").replace(/<[^>]+>/g, "");
export function human(n) {
  if (n == null) return "";
  if (n < 0) return "?";
  const u = ["B", "KB", "MB", "GB", "TB"];
  let i = 0;
  while (n >= 1024 && i < 4) { n /= 1024; i++; }
  return `${n.toFixed(i > 2 ? 1 : 0)} ${u[i]}`;
}
export const cx = (...a) => a.filter(Boolean).join(" ");

/** useState persisted in localStorage (per-device UI preferences: sort, filters, view mode). */
export function usePref(key, initial) {
  const [v, setV] = useState(() => {
    try { const s = localStorage.getItem("pref:" + key); return s != null ? JSON.parse(s) : initial; } catch { return initial; }
  });
  useEffect(() => { localStorage.setItem("pref:" + key, JSON.stringify(v)); }, [key, v]);
  return [v, setV];
}

export function useDebounced(value, ms = 300) {
  const [v, setV] = useState(value);
  useEffect(() => { const t = setTimeout(() => setV(value), ms); return () => clearTimeout(t); }, [value, ms]);
  return v;
}

// ---- favorites (stored on the server, shared by phone + desktop)
export const favRef = (c) =>
  c.kind === "movie" ? ["movie", String(c.tmdb_id ?? c.id)]
    : c.kind === "libshow" ? ["libshow", c.key]
    : ["tv", c.tvmaze_id ? String(c.tvmaze_id) : `tmdb:${c.tmdb_id}`];

export function useFavorites() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["favorites"], queryFn: () => api("/api/favorites"), staleTime: 60_000 });
  const set = new Set((q.data || []).map((f) => `${f.kind}:${f.ref}`));
  const toggle = useMutation({
    mutationFn: async (c) => {
      const [kind, ref] = favRef(c);
      if (set.has(`${kind}:${ref}`)) return api(`/api/favorites/${kind}/${encodeURIComponent(ref)}`, { method: "DELETE" });
      return api("/api/favorites", { method: "POST", body: { kind, ref, title: c.title, year: c.year, image: c.image, data: c } });
    },
    onMutate: async (c) => {
      const [kind, ref] = favRef(c);
      await qc.cancelQueries({ queryKey: ["favorites"] });
      const prev = qc.getQueryData(["favorites"]) || [];
      const has = prev.some((f) => f.kind === kind && f.ref === ref);
      qc.setQueryData(["favorites"], has ? prev.filter((f) => !(f.kind === kind && f.ref === ref))
        : [{ kind, ref, title: c.title, year: c.year, image: c.image, data: c, ts: Date.now() / 1000 }, ...prev]);
      return { prev };
    },
    onError: (_e, _c, ctx) => qc.setQueryData(["favorites"], ctx.prev),
    onSettled: () => qc.invalidateQueries({ queryKey: ["favorites"] }),
  });
  return { list: q.data || [], isFav: (c) => set.has(favRef(c).join(":")), toggle: (c) => toggle.mutate(c) };
}

/** Client-side sort for card lists. */
export function sortCards(list, sort) {
  const a = [...list];
  const by = {
    rating: (x) => -(x.rating || 0),
    year: (x) => -(parseInt(x.year) || 0),
    title: (x) => (x.title || "").toLowerCase(),
  }[sort];
  if (!by) return a;
  return a.sort((x, y) => (by(x) < by(y) ? -1 : by(x) > by(y) ? 1 : 0));
}

export const detailPath = (c) =>
  c.source === "anilist" ? `/anime/${c.anilist_id}` : c.kind === "movie" ? `/movie/${c.tmdb_id ?? c.id}` : c.tvmaze_id ? `/show/${c.tvmaze_id}` : `/tmdbtv/${c.tmdb_id}`;
