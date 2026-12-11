import { useQuery } from "@tanstack/react-query";
import { Smartphone, Copy, ShieldAlert, Power, Check } from "lucide-react";
import { api } from "../lib";
import { Button, Chip, Note, PageHeader } from "../components/ui";

export default function SettingsPage() {
  const acc = useQuery({ queryKey: ["access"], queryFn: () => api("/api/access") });
  const st = useQuery({ queryKey: ["status"], queryFn: () => api("/api/status") });
  const s = st.data;
  return (
    <>
      <PageHeader title="Settings" />
      <section className="mb-6 rounded-2xl bg-zinc-900/60 p-5 ring-1 ring-white/5">
        <h2 className="mb-2 flex items-center gap-2 font-semibold"><Smartphone size={18} />Open on your phone</h2>
        {!acc.data ? null : !acc.data.local ? <p className="text-sm text-zinc-400">You're already connected from another device.</p>
          : !acc.data.lan.length ? <Note>The dashboard is only listening on this computer{acc.data.all_interfaces ? " (no wifi address found)" : ""}. Start it with <code>./start.sh</code> to allow phones on your network.</Note>
          : <>
          {acc.data.vpn?.blocks_phone && (
            <div className="mb-4 rounded-xl bg-red-500/10 p-3 text-sm text-red-200 ring-1 ring-red-500/30">
              <div className="flex items-center gap-2 font-semibold"><ShieldAlert size={16} />NordVPN is blocking your phone</div>
              <p className="mt-1">NordVPN is connected with its firewall on and LAN Discovery off, so devices on your wifi can't reach this computer. Run this in a terminal:</p>
              <div className="mt-2 flex items-center gap-2">
                <code className="rounded-lg bg-zinc-950 px-2.5 py-1.5 font-mono text-xs text-zinc-100">nordvpn set lan-discovery on</code>
                <Button className="px-2.5 py-1 text-xs" icon={Copy} onClick={() => navigator.clipboard?.writeText("nordvpn set lan-discovery on")}>Copy</Button>
              </div>
            </div>
          )}
          {acc.data.vpn && !acc.data.vpn.blocks_phone && acc.data.vpn.connected && <div className="mb-3"><Chip tone="ok"><Check size={11} />NordVPN allows LAN access</Chip></div>}
          {acc.data.lan.map((l) => (
            <div key={l.url} className="flex flex-col gap-4 sm:flex-row sm:items-center">
              <div className="w-44 shrink-0 rounded-xl bg-white p-2 [&_svg]:h-auto [&_svg]:w-full" dangerouslySetInnerHTML={{ __html: l.qr }} />
              <div className="min-w-0 text-sm text-zinc-400">
                {acc.data.trust_lan
                  ? <p>Open this address on any phone or tablet on your wifi: no login needed ({acc.data.lan_nets.join(", ")} is trusted). Or scan the code.</p>
                  : <p>Scan with your phone's camera while it's on the same wifi. The link carries your access token once and then the phone remembers it.</p>}
                <p className="mt-2 break-all font-mono text-xs text-zinc-300">{l.url}</p>
                <Button className="mt-2" icon={Copy} onClick={() => navigator.clipboard?.writeText(l.link)}>Copy phone link</Button>
                <p className="mt-3 text-xs text-zinc-500">Listening on {acc.data.all_interfaces ? "all interfaces" : "this computer and the wifi address"}; {acc.data.trust_lan ? "devices on your wifi are let in without a token; anything else needs it." : "other devices need the token."} Tip: "Add to Home Screen" gives it an app icon.</p>
              </div>
            </div>
          ))}
          <SeenDevices seen={acc.data.seen || []} refetch={acc.refetch} />
          </>}
      </section>
      <section className="rounded-2xl bg-zinc-900/60 p-5 text-sm ring-1 ring-white/5">
        <h2 className="mb-3 font-semibold">Services</h2>
        {s && (
          <div className="space-y-2 text-zinc-400">
            <div>Plex DB: {s.plex.ok ? <>{s.plex.shows} shows, {s.plex.movies} movies · {s.plex.on_disk}/{s.plex.indexed} indexed files on disk {s.plex.fresh ? <Chip tone="ok">fresh</Chip> : <Chip tone="warn">stale — rescan in Plex</Chip>}</> : <Chip tone="bad">{s.plex.error}</Chip>}</div>
            <div>qBittorrent: {s.qbittorrent.ok ? <Chip tone="ok">{s.qbittorrent.version}</Chip> : <Chip tone="bad">{s.qbittorrent.error}</Chip>}</div>
            <div>LLM: {(s.llm || []).map((l) => <Chip key={l.base} tone={l.up ? "ok" : "bad"} className="mr-1">{l.model} {l.up ? "up" : "down"}</Chip>)}</div>
            <div>TMDB: {s.tmdb ? <Chip tone="ok">configured</Chip> : <Chip tone="warn">no key</Chip>}</div>
            {acc.data?.service && (
              <div className="flex flex-wrap items-center gap-1.5"><Power size={14} />Start at boot:
                {acc.data.service.enabled === "enabled" ? <Chip tone="ok">service enabled</Chip> : <Chip tone="warn">service {acc.data.service.enabled || "not installed"}</Chip>}
                <Chip tone={acc.data.service.active === "active" ? "ok" : "warn"}>{acc.data.service.active || "?"}</Chip>
                {acc.data.service.linger ? <Chip tone="ok">runs without login (linger)</Chip> : <Chip tone="warn">only while logged in</Chip>}
              </div>
            )}
            <div>Media drive: {s.drive?.mounted ? <Chip tone="ok">{s.drive.path} mounted</Chip> : <Chip tone="bad">{s.drive?.path} not mounted</Chip>}</div>
            <div>TVmaze index: {s.index.done ? `${s.index.pages} pages` : s.index.running ? `building (${s.index.pages} pages)` : "not built"}</div>
            {acc.data?.config && <div className="pt-2 text-xs text-zinc-500">Config: <code>{acc.data.config}</code></div>}
          </div>
        )}
      </section>
    </>
  );
}

function device(ua) {
  const m = /iPhone|iPad|Android|Macintosh|Windows|Linux/.exec(ua || "");
  const b = /CriOS|Chrome|FxiOS|Firefox|EdgiOS|Edg|Safari/.exec(ua || "");
  const names = { CriOS: "Chrome", FxiOS: "Firefox", EdgiOS: "Edge", Edg: "Edge", Macintosh: "Mac" };
  return [m && (names[m[0]] || m[0]), b && (names[b[0]] || b[0])].filter(Boolean).join(" · ") || "unknown";
}

function SeenDevices({ seen, refetch }) {
  const ago = (t) => { const s = Date.now() / 1000 - t; return s < 60 ? "just now" : s < 3600 ? `${Math.round(s / 60)} min ago` : `${Math.round(s / 3600)} h ago`; };
  return (
    <div className="mt-5 border-t border-white/5 pt-4 text-sm">
      <div className="mb-2 flex items-center justify-between gap-2">
        <h3 className="font-medium text-zinc-300">Devices seen since the last restart</h3>
        <Button onClick={() => refetch()}>Refresh</Button>
      </div>
      {seen.length === 0
        ? <p className="text-xs text-zinc-500">No other device has reached the server yet.</p>
        : <ul className="space-y-1.5">
            {seen.map((d) => (
              <li key={d.ip} className="flex flex-wrap items-center gap-2 text-xs text-zinc-400">
                <span className="font-mono text-zinc-200">{d.ip}</span><span>{device(d.ua)}</span><span>{ago(d.at)}</span>
                {d.ok ? <Chip tone="ok">let in</Chip> : <Chip tone="bad">refused: not on a trusted network, no token</Chip>}
              </li>))}
          </ul>}
      <p className="mt-2 text-xs text-zinc-500">A phone that can't load the page and isn't listed here never reached this computer: the block is on the phone or the router (see the README's phone checklist).</p>
    </div>
  );
}
