import { lazy, Suspense, useState } from "react";
import { NavLink, Route, Routes, useLocation } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Compass, Search, Library, ListX, Heart, Magnet, Download, Inbox, FolderCog, Settings, MoreHorizontal, X, ArrowUpCircle, FileSearch } from "lucide-react";
import { SkeletonRows } from "./components/ui";
import { api, cx } from "./lib";
import { DEMO, REPO_URL } from "./demo";
// only the demo build includes the placeholder page (and its screenshots)
const LocalOnly = import.meta.env.VITE_DEMO === "1" ? lazy(() => import("./pages/LocalOnly")) : null;
const Discover = lazy(() => import("./pages/Discover"));
const SearchPage = lazy(() => import("./pages/Search"));
const LibraryPage = lazy(() => import("./pages/Library"));
const Missing = lazy(() => import("./pages/Missing"));
const Favorites = lazy(() => import("./pages/Favorites"));
const ShowByTvmaze = lazy(() => import("./pages/Show").then((m) => ({ default: m.ShowByTvmaze })));
const ShowByLibrary = lazy(() => import("./pages/Show").then((m) => ({ default: m.ShowByLibrary })));
const ShowByTmdb = lazy(() => import("./pages/Show").then((m) => ({ default: m.ShowByTmdb })));
const Movie = lazy(() => import("./pages/Movie"));
const SettingsPage = lazy(() => import("./pages/Settings"));
const Review = lazy(() => import("./pages/Review"));
const Organizer = lazy(() => import("./pages/Organizer"));
const Torrents = lazy(() => import("./pages/Torrents"));
const Downloads = lazy(() => import("./pages/Downloads"));
const Upgrades = lazy(() => import("./pages/Upgrades"));
const CheckFile = lazy(() => import("./pages/CheckFile"));
const Anime = lazy(() => import("./pages/Anime"));

// [path, label, icon, on the phone's bottom bar]
const NAV = DEMO ? [
  ["/", "Discover", Compass, true], ["/search", "Search", Search, true], ["/torrents", "Torrents", Magnet, true],
  ["/favorites", "Favorites", Heart, true], ["/library", "Library", Library], ["/missing", "Missing", ListX],
  ["/upgrades", "Upgrades", ArrowUpCircle], ["/downloads", "Downloads", Download], ["/review", "Review", Inbox],
  ["/organizer", "Organizer", FolderCog], ["/check", "Check a file", FileSearch], ["/settings", "Settings", Settings],
] : [
  ["/", "Discover", Compass, true], ["/search", "Search", Search, true], ["/library", "Library", Library, true],
  ["/missing", "Missing", ListX, true], ["/upgrades", "Upgrades", ArrowUpCircle], ["/favorites", "Favorites", Heart],
  ["/torrents", "Torrents", Magnet], ["/downloads", "Downloads", Download], ["/review", "Review", Inbox],
  ["/organizer", "Organizer", FolderCog], ["/check", "Check a file", FileSearch], ["/settings", "Settings", Settings],
];
const local = (page, el) => (DEMO ? <LocalOnly page={page} /> : el);

function DemoBanner() {
  return (
    <div className="mb-4 flex flex-wrap items-center gap-x-3 gap-y-1 rounded-xl bg-white/5 px-3 py-1.5 text-xs text-zinc-400 ring-1 ring-white/5">
      <span className="rounded-md bg-accent px-1.5 py-0.5 font-bold text-zinc-950">DEMO</span>
      <span className="min-w-0 flex-1">Browse, search and favorite. Your library, downloads and the organizer run on your own computer.</span>
      <a href={REPO_URL} target="_blank" rel="noreferrer" className="inline-flex min-h-8 items-center rounded-lg px-2 font-medium text-accent ring-1 ring-accent/30 hover:bg-accent/10">Get it →</a>
    </div>
  );
}

// The demo has no computer behind it, so every connection shows as down.
const DEMO_DOTS = ["Drive", "Plex", "qBit", "LLM", "TMDB", "VPN"].map((n) => [n, "bad", "Not connected in the demo"]);

function StatusDots() {
  if (DEMO) return (
    <div className="space-y-1">
      <Dots items={DEMO_DOTS} />
      <div className="text-xs text-zinc-500">Demo · runs in your browser</div>
    </div>
  );
  return <LiveStatusDots />;
}

function Dots({ items }) {
  return (
    <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-zinc-500">
      {items.map(([n, s, t]) => (
        <span key={n} title={t} className="inline-flex items-center gap-1.5">
          <i className={cx("h-2 w-2 rounded-full", s === "ok" ? "bg-emerald-500" : s === "warn" ? "bg-amber-500" : "bg-red-500")} />{n}
        </span>
      ))}
    </div>
  );
}

function LiveStatusDots() {
  const { data, isError } = useQuery({ queryKey: ["status"], queryFn: () => api("/api/status"), refetchInterval: 30_000, staleTime: 10_000 });
  if (isError) return <div className="flex items-center gap-1.5 text-xs text-red-400"><i className="h-2 w-2 rounded-full bg-red-500" />backend down</div>;
  if (!data) return null;
  const llm = (data.llm || []).filter((x) => x.up).map((x) => x.model);
  const items = [
    ["Drive", data.drive?.mounted ? "ok" : "bad", data.drive?.mounted ? `${data.drive.path} mounted` : `${data.drive?.path} is not mounted`],
    ["Plex", data.plex.ok ? (data.plex.fresh ? "ok" : "warn") : "bad", data.plex.ok ? `${data.plex.on_disk}/${data.plex.indexed} indexed files on disk` : data.plex.error],
    ["qBit", data.qbittorrent.ok ? "ok" : "bad", data.qbittorrent.version || data.qbittorrent.error],
    ["LLM", llm.length ? "ok" : "bad", llm.join(", ") || "no model reachable"],
    ["TMDB", data.tmdb ? "ok" : "warn", data.tmdb ? "configured" : "no API key"],
    ...(data.vpn ? [["VPN", data.vpn.connected ? "ok" : "bad", data.vpn.connected ? `NordVPN: ${data.vpn.server}` : "NordVPN is disconnected"]] : []),
  ];
  return <Dots items={items} />;
}

function useReviewCount() {
  const { data } = useQuery({ queryKey: ["pipeline"], queryFn: () => api("/api/pipeline"), refetchInterval: 15_000, staleTime: 10_000, enabled: !DEMO });
  return (data?.counts?.review || 0) + (data?.counts?.failed || 0);
}
const Badge = ({ n }) => (n ? <span className="ml-auto rounded-full bg-amber-500 px-1.5 text-[10px] font-bold text-zinc-950">{n}</span> : null);

function Sidebar() {
  const reviewN = useReviewCount();
  return (
    // tablets (md): a compact icon rail with every page; desktop (lg): the full sidebar
    <aside className="sticky top-0 hidden h-screen w-[76px] shrink-0 flex-col overflow-y-auto border-r border-white/5 bg-zinc-950 px-1.5 py-4 scrollbar-none md:flex lg:w-56 lg:px-3 lg:py-5">
      <div className="mb-4 flex items-center justify-center gap-2 text-lg font-extrabold tracking-tight lg:mb-6 lg:justify-start lg:px-2">
        <span className="grid h-8 w-8 place-items-center rounded-lg bg-accent text-zinc-950">▶</span><span className="hidden lg:inline">media</span>
      </div>
      <nav className="flex flex-1 flex-col gap-0.5">
        {NAV.map(([to, label, Icon]) => (
          <NavLink key={to} to={to} end={to === "/"} title={label} className={({ isActive }) => cx(
            "relative flex flex-col items-center gap-1 rounded-xl px-1 py-2 text-[10px] font-medium transition lg:flex-row lg:gap-3 lg:px-3 lg:text-sm",
            isActive ? "bg-white/10 text-white" : "text-zinc-400 hover:bg-white/5 hover:text-zinc-200")}>
            <Icon size={20} className="lg:h-[18px] lg:w-[18px]" /><span className="max-w-full truncate">{label}</span>
            {to === "/review" && reviewN > 0 && <><span className="hidden lg:contents"><Badge n={reviewN} /></span><i className="absolute right-3 top-1.5 h-2 w-2 rounded-full bg-amber-500 lg:hidden" /></>}
          </NavLink>
        ))}
      </nav>
      <div className="hidden px-2 lg:block"><StatusDots /></div>
    </aside>
  );
}

function BottomBar() {
  const [more, setMore] = useState(false);
  const reviewN = useReviewCount();
  const loc = useLocation();
  const main = NAV.filter((n) => n[3]);
  const extra = NAV.filter((n) => !n[3]);
  const extraActive = extra.some(([to]) => loc.pathname.startsWith(to));
  return (
    <>
      {more && (
        <div className="fixed inset-0 z-40 bg-black/60 backdrop-blur-sm md:hidden" onClick={() => setMore(false)}>
          <div className="pb-safe absolute inset-x-0 bottom-0 rounded-t-3xl bg-zinc-900 p-4 ring-1 ring-white/10" onClick={(e) => e.stopPropagation()}>
            <div className="mb-3 flex items-center justify-between"><StatusDots /><button onClick={() => setMore(false)} className="p-1 text-zinc-400"><X /></button></div>
            <div className="grid grid-cols-3 gap-2 pb-16">
              {extra.map(([to, label, Icon]) => (
                <NavLink key={to} to={to} onClick={() => setMore(false)} className={({ isActive }) => cx("flex flex-col items-center gap-1.5 rounded-2xl p-3 text-xs", isActive ? "bg-white/10 text-white" : "bg-zinc-800/60 text-zinc-300")}>
                  <Icon size={22} />{label}{to === "/review" && reviewN > 0 && <span className="rounded-full bg-amber-500 px-1.5 text-[10px] font-bold text-zinc-950">{reviewN}</span>}
                </NavLink>
              ))}
            </div>
          </div>
        </div>
      )}
      <nav className="pb-safe fixed inset-x-0 bottom-0 z-50 grid grid-cols-5 border-t border-white/5 bg-zinc-950/90 backdrop-blur-xl md:hidden">
        {main.map(([to, label, Icon]) => (
          <NavLink key={to} to={to} end={to === "/"} onClick={() => setMore(false)} className={({ isActive }) => cx("flex flex-col items-center gap-0.5 py-2 text-[10px] font-medium", isActive ? "text-accent" : "text-zinc-500")}>
            <Icon size={22} />{label}
          </NavLink>
        ))}
        <button onClick={() => setMore((m) => !m)} className={cx("flex flex-col items-center gap-0.5 py-2 text-[10px] font-medium", extraActive || more ? "text-accent" : "text-zinc-500")}>
          <span className="relative"><MoreHorizontal size={22} />{reviewN > 0 && <i className="absolute -right-1 -top-0.5 h-2 w-2 rounded-full bg-amber-500" />}</span>More
        </button>
      </nav>
    </>
  );
}

export default function App() {
  return (
    <div className="flex min-h-screen">
      <Sidebar />
      <main className="min-w-0 flex-1 px-4 pb-28 pt-5 sm:px-6 md:pb-10 lg:px-8">
        <div className="mx-auto max-w-[1700px]">
          {DEMO && <DemoBanner />}
          <Suspense fallback={<SkeletonRows n={6} />}>
          <Routes>
            <Route path="/" element={<Discover />} />
            <Route path="/search" element={<SearchPage />} />
            <Route path="/library" element={local("library", <LibraryPage />)} />
            <Route path="/missing" element={local("missing", <Missing />)} />
            <Route path="/upgrades" element={local("upgrades", <Upgrades />)} />
            <Route path="/favorites" element={<Favorites />} />
            <Route path="/show/:id" element={<ShowByTvmaze />} />
            <Route path="/lib/:key" element={<ShowByLibrary />} />
            <Route path="/tmdbtv/:id" element={<ShowByTmdb />} />
            <Route path="/movie/:id" element={<Movie />} />
            <Route path="/anime/:id" element={<Anime />} />
            <Route path="/settings" element={local("settings", <SettingsPage />)} />
            <Route path="/torrents" element={<Torrents />} />
            <Route path="/downloads" element={local("downloads", <Downloads />)} />
            <Route path="/review" element={local("review", <Review />)} />
            <Route path="/organizer" element={local("organizer", <Organizer />)} />
            <Route path="/check" element={<CheckFile />} />
            <Route path="*" element={<Discover />} />
          </Routes>
          </Suspense>
        </div>
      </main>
      <BottomBar />
    </div>
  );
}
