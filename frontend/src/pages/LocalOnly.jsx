import { ExternalLink, Laptop } from "lucide-react";
import { REPO_URL } from "../demo";
import { PageHeader } from "../components/ui";

// Screenshots of the real pages (docs/media), bundled only into the demo build.
const shots = import.meta.glob("../../../docs/media/desktop-*.jpg", { eager: true, query: "?url", import: "default" });
const shot = (name) => shots[`../../../docs/media/desktop-${name}.jpg`];

const PAGES = {
  library: ["Library", "Every show and movie on your drive, read from Plex plus a disk scan, with sizes and resolutions.", "library"],
  missing: ["What's missing", "Aired episodes you don't have yet, per show and season, each one tap from a torrent search.", "missing"],
  upgrades: ["Upgrades", "Everything below 720p, 1080p or 4K in your library, measured from the files themselves.", "upgrades-shows"],
  downloads: ["Downloads", "Your qBittorrent queue, speed limits and the history of filed downloads, each with Undo.", "downloads"],
  review: ["Review", "Downloads that couldn't be filed automatically: fix the title, compare quality, choose what to keep.", "organizer"],
  organizer: ["Organizer", "Plans a cleanup of your whole library into Plex's layout, shows every move and deletion, applies on your OK.", "organizer"],
  settings: ["Settings", "Phone access with a QR code, service status, and which devices reached the dashboard.", null],
};

export default function LocalOnly({ page }) {
  const [title, what, img] = PAGES[page] || ["This page", "", null];
  return (
    <div>
      <PageHeader title={title} sub={what} />
      <div className="mb-5 flex flex-col gap-3 rounded-2xl bg-amber-500/10 p-4 ring-1 ring-amber-500/30 sm:flex-row sm:items-center">
        <Laptop className="shrink-0 text-accent" />
        <p className="flex-1 text-sm text-zinc-300">This works with your own media, so it runs on your computer, not in the demo.
          Setup is one script on Linux.</p>
        <a href={REPO_URL} target="_blank" rel="noreferrer" className="inline-flex min-h-10 items-center justify-center gap-2 rounded-xl bg-accent px-4 text-sm font-semibold text-zinc-950">
          <ExternalLink size={16} />Install it</a>
      </div>
      {img && shot(img) && (
        <figure>
          <img src={shot(img)} alt={`${title} in the installed app`} className="w-full rounded-2xl ring-1 ring-white/10" loading="lazy" />
          <figcaption className="mt-2 text-xs text-zinc-500">Screenshot from an installed dashboard.</figcaption>
        </figure>
      )}
    </div>
  );
}
