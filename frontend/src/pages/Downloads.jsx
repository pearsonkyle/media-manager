import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Check, CheckCircle2, CircleSlash, Gauge, Link2, MoreVertical, Network, Pause, Play, Plus, RefreshCw, ShieldAlert, Trash2, X } from "lucide-react";
import { api, cx, human, pad } from "../lib";
import { Button, Chip, Empty, ErrorBox, Input, Note, PageHeader, Segmented, Select, SkeletonRows } from "../components/ui";

const rate = (b) => (b ? `${human(b)}/s` : "0");
function eta(s) {
  if (s == null || s >= 8640000) return "∞";
  if (s < 60) return `${s}s`;
  if (s < 3600) return `${Math.round(s / 60)}m`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ${Math.round((s % 3600) / 60)}m`;
  return `${Math.floor(s / 86400)}d`;
}
const STATE = {
  downloading: ["Downloading", "ok"], forcedDL: ["Downloading", "ok"], metaDL: ["Getting metadata", "blue"], forcedMetaDL: ["Getting metadata", "blue"],
  stalledDL: ["Stalled", "warn"], pausedDL: ["Paused", "default"], queuedDL: ["Queued", "default"], checkingDL: ["Checking", "blue"],
  checkingResumeData: ["Checking", "blue"], moving: ["Moving", "blue"], error: ["Error", "bad"], missingFiles: ["Missing files", "bad"],
  uploading: ["Complete", "ok"], stalledUP: ["Complete", "ok"], pausedUP: ["Complete", "ok"], queuedUP: ["Complete", "ok"], forcedUP: ["Complete", "ok"], checkingUP: ["Checking", "blue"],
};
const intentLabel = (i) => !i ? null : i.kind === "movie" ? `${i.title || "?"}${i.year ? ` (${i.year})` : ""}`
  : i.show ? `${i.show}${i.season != null ? ` S${pad(i.season)}` : ""}${i.episode != null ? `E${pad(i.episode)}` : ""}` : null;

function useControl() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body) => api("/api/qb/control", { method: "POST", body }),
    onSettled: () => { qc.invalidateQueries({ queryKey: ["qb"] }); qc.invalidateQueries({ queryKey: ["history"] }); },
  });
}

function TorrentCard({ t }) {
  const ctl = useControl();
  const [menu, setMenu] = useState(false);
  const [confirmFiles, setConfirmFiles] = useState(false);
  const [st, tone] = STATE[t.state] || [t.state, "default"];
  const paused = t.state?.startsWith("paused");
  const pct = Math.round((t.progress || 0) * 1000) / 10;
  const label = intentLabel(t.intent);
  const act = (action, extra = {}) => ctl.mutate({ action, hashes: [t.hash], ...extra });
  return (
    <div className="rounded-2xl bg-zinc-900/70 p-3 ring-1 ring-white/5 sm:p-4">
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          {label && <div className="text-sm font-semibold">{label}</div>}
          <div className={cx("break-all", label ? "text-xs text-zinc-500" : "text-sm font-medium")}>{t.name}</div>
        </div>
        <button onClick={() => act(paused ? "resume" : "pause")} className="rounded-lg p-2 text-zinc-300 hover:bg-white/5" title={paused ? "Resume" : "Pause"}>{paused ? <Play size={18} /> : <Pause size={18} />}</button>
        <div className="relative">
          <button onClick={() => setMenu(!menu)} className="rounded-lg p-2 text-zinc-400 hover:bg-white/5"><MoreVertical size={18} /></button>
          {menu && (
            <div className="absolute right-0 z-30 mt-1 w-60 rounded-xl bg-zinc-800 p-1.5 text-sm shadow-xl ring-1 ring-white/10" onMouseLeave={() => { setMenu(false); setConfirmFiles(false); }}>
              <button className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 hover:bg-white/5" onClick={() => { act("recheck"); setMenu(false); }}><RefreshCw size={15} />Force recheck</button>
              <div className="flex items-center gap-2 px-2.5 py-2">
                <span className="text-zinc-400">Category</span>
                <select aria-label="Category" value={t.category || ""} onChange={(e) => { act("category", { category: e.target.value }); setMenu(false); }} className="min-h-8 flex-1 rounded bg-zinc-900 px-1.5 py-1 outline-none">
                  <option value="movies">movies</option><option value="tv">tv</option><option value="">(none: Incoming)</option>
                </select>
              </div>
              <div className="my-1 border-t border-white/10" />
              <button className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-red-300 hover:bg-red-500/10" onClick={() => { act("delete", { delete_files: false }); setMenu(false); }}><Trash2 size={15} />Remove torrent, keep files</button>
              {!confirmFiles ? (
                <button className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-red-400 hover:bg-red-500/10" onClick={() => setConfirmFiles(true)}><Trash2 size={15} />Remove torrent + files…</button>
              ) : (
                <div className="rounded-lg bg-red-500/10 p-2.5 text-xs text-red-200">
                  Delete the downloaded files of this torrent from disk? This can't be undone.
                  <div className="mt-2 flex gap-2">
                    <Button variant="danger" className="px-2.5 py-1 text-xs" onClick={() => { act("delete", { delete_files: true, confirm: "delete files" }); setMenu(false); }}>Delete files</Button>
                    <Button variant="ghost" className="px-2.5 py-1 text-xs" onClick={() => setConfirmFiles(false)}>Cancel</Button>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
      <div className="mt-2 h-2 overflow-hidden rounded-full bg-zinc-800">
        <div className={cx("h-full rounded-full transition-all", paused ? "bg-zinc-500" : pct >= 100 ? "bg-emerald-500" : "bg-accent")} style={{ width: `${pct}%` }} />
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-zinc-400">
        <Chip tone={tone}>{st}</Chip>
        <span className="font-medium text-zinc-200">{pct}%</span>
        <span>{human(t.downloaded)} / {human(t.size || t.total_size)}</span>
        <span><ArrowDown size={11} className="inline" /> {rate(t.dlspeed)}</span>
        <span><ArrowUp size={11} className="inline" /> {rate(t.upspeed)}</span>
        <span>ETA {eta(t.eta)}</span>
        <span>peers {t.num_seeds}/{t.num_complete} seeds · {t.num_leechs} leech</span>
        <Chip>{t.category || "no category"}</Chip>
        {(t.tags || "").split(",").filter(Boolean).map((g) => <Chip key={g} tone="blue">{g.trim()}</Chip>)}
      </div>
      {ctl.isError && <div className="mt-2"><ErrorBox error={ctl.error} /></div>}
    </div>
  );
}

function AddMagnet() {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [m, setM] = useState("");
  const [cat, setCat] = useState("movies");
  const add = useMutation({
    mutationFn: () => {
      const dn = new URLSearchParams(m.split("?")[1] || "").get("dn") || "";
      return api("/api/torrents/add", { method: "POST", body: { magnet: m.trim(), category: cat, name: dn, intent: {} } });
    },
    onSuccess: () => { setM(""); qc.invalidateQueries({ queryKey: ["qb"] }); },
  });
  if (!open) return <Button icon={Plus} onClick={() => setOpen(true)}>Add magnet</Button>;
  return (
    <div className="w-full rounded-2xl bg-zinc-900/70 p-3 ring-1 ring-white/5">
      <div className="flex flex-wrap items-center gap-2">
        <Input icon={Link2} value={m} onChange={(e) => setM(e.target.value)} placeholder="magnet:?xt=urn:btih:…" className="min-w-0 flex-1 basis-64" />
        <Segmented size="sm" value={cat} onChange={setCat} options={[["movies", "Movies"], ["tv", "TV"]]} />
        <Button variant="primary" disabled={!m.startsWith("magnet:?") || add.isPending} onClick={() => add.mutate()}>Add</Button>
        <button onClick={() => setOpen(false)} className="p-1 text-zinc-500"><X size={18} /></button>
      </div>
      {add.isError && <div className="mt-2"><ErrorBox error={add.error} /></div>}
      {add.isSuccess && <div className="mt-2"><Chip tone="ok"><Check size={12} />Added</Chip></div>}
    </div>
  );
}

const kib = (b) => (b ? Math.round(b / 1024) : 0);

function SpeedForm({ s }) {
  const qc = useQueryClient();
  const [v, setV] = useState({ dl_limit: kib(s.dl_limit), up_limit: kib(s.up_limit), alt_dl_limit: kib(s.alt_dl_limit), alt_up_limit: kib(s.alt_up_limit) });
  const save = useMutation({
    mutationFn: () => api("/api/qb/speed", { method: "POST", body: Object.fromEntries(Object.entries(v).map(([k, x]) => [k, Math.max(0, Number(x) || 0) * 1024])) }),
    onSuccess: (d) => qc.setQueryData(["qb", "settings"], d),
  });
  const alt = useMutation({ mutationFn: () => api("/api/qb/altmode", { method: "POST" }), onSuccess: (d) => qc.setQueryData(["qb", "settings"], d) });
  const F = ({ k, label }) => (
    <label className="flex flex-col gap-1 text-xs text-zinc-400">{label}
      <input type="number" min="0" value={v[k]} onChange={(e) => setV({ ...v, [k]: e.target.value })} className="w-full rounded-lg bg-zinc-950 px-2.5 py-1.5 text-base text-zinc-100 sm:text-sm ring-1 ring-white/10 outline-none focus:ring-accent/60" />
    </label>
  );
  return (
    <div>
      <div className="mb-2 flex items-center justify-between">
        <h3 className="flex items-center gap-2 text-sm font-semibold"><Gauge size={16} />Speed limits <span className="text-xs font-normal text-zinc-500">KiB/s, 0 = unlimited</span></h3>
        <button onClick={() => alt.mutate()} className={cx("rounded-full px-3 py-1 text-xs font-medium ring-1", s.alt_mode ? "bg-accent/15 text-accent ring-accent/50" : "bg-zinc-800 text-zinc-400 ring-white/10")}>
          Alternative speeds {s.alt_mode ? "ON" : "off"}
        </button>
      </div>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {F({ k: "dl_limit", label: "Download" })}{F({ k: "up_limit", label: "Upload" })}{F({ k: "alt_dl_limit", label: "Alt download" })}{F({ k: "alt_up_limit", label: "Alt upload" })}
      </div>
      <div className="mt-2 flex items-center gap-2">
        <Button onClick={() => save.mutate()} disabled={save.isPending}>Save limits</Button>
        {save.isSuccess && <Chip tone="ok"><Check size={12} />Saved</Chip>}
        {save.isError && <ErrorBox error={save.error} />}
      </div>
    </div>
  );
}

function InterfaceForm({ s }) {
  const qc = useQueryClient();
  const [pick, setPick] = useState(s.interface);
  const [confirm, setConfirm] = useState(false);
  const set = useMutation({
    mutationFn: () => api("/api/qb/interface", { method: "POST", body: { interface: pick, confirm: true } }),
    onSuccess: (d) => { qc.setQueryData(["qb", "settings"], d); setConfirm(false); },
  });
  const vpn = s.interfaces.filter((i) => /^(nordlynx|tun|wg)/.test(i));
  return (
    <div>
      <h3 className="mb-1 flex items-center gap-2 text-sm font-semibold"><Network size={16} />Network interface (VPN binding)</h3>
      <div className="mb-2 text-sm">
        Current: {s.interface ? <Chip tone="ok">{s.interface}</Chip> : <Chip tone="warn"><ShieldAlert size={11} />Any interface (not bound to the VPN)</Chip>}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Select name="Network interface for qBittorrent" value={pick} onChange={(x) => { setPick(x); setConfirm(false); }}
          options={[["", "Any interface"], ...s.interfaces.map((i) => [i, vpn.includes(i) ? `${i} (VPN)` : i])]} />
        {pick !== s.interface && !confirm && <Button onClick={() => setConfirm(true)}>Change…</Button>}
      </div>
      {confirm && (
        <div className="mt-2 rounded-xl bg-amber-500/10 p-3 text-sm text-amber-200 ring-1 ring-amber-500/30">
          Bind qBittorrent to <b>{pick || "any interface"}</b>?{" "}
          {pick && vpn.includes(pick) && "Torrents will stop transferring whenever the VPN is disconnected."}
          {!pick && "Traffic will be able to leave through any connection, not only the VPN."}
          <div className="mt-2 flex gap-2"><Button variant="primary" onClick={() => set.mutate()} disabled={set.isPending}>Yes, change it</Button><Button variant="ghost" onClick={() => { setConfirm(false); setPick(s.interface); }}>Cancel</Button></div>
        </div>
      )}
      {set.isError && <div className="mt-2"><ErrorBox error={set.error} /></div>}
    </div>
  );
}

function SettingsPanel() {
  const q = useQuery({ queryKey: ["qb", "settings"], queryFn: () => api("/api/qb/settings"), staleTime: 15_000 });
  if (q.isError) return <ErrorBox error={q.error} />;
  if (!q.data) return <SkeletonRows n={3} />;
  const s = q.data;
  const seed = s.seeding;
  const noSeed = seed.max_ratio_enabled && seed.max_ratio === 0 && seed.max_seeding_time_enabled && seed.max_seeding_time === 0 && seed.max_ratio_act === 1;
  return (
    <div className="space-y-5 rounded-2xl bg-zinc-900/70 p-4 ring-1 ring-white/5">
      <SpeedForm key={JSON.stringify([s.dl_limit, s.up_limit, s.alt_dl_limit, s.alt_up_limit])} s={s} />
      <InterfaceForm key={s.interface} s={s} />
      <PipelinePanel />
      <div>
        <h3 className="mb-1 text-sm font-semibold">Seeding policy <span className="text-xs font-normal text-zinc-500">read-only</span></h3>
        {noSeed ? <Chip tone="ok"><CircleSlash size={11} />No seeding: torrents are removed on completion, files kept</Chip>
          : <Note>Seeding policy differs from "no seeding": ratio {String(seed.max_ratio)}, time {String(seed.max_seeding_time)}, action {String(seed.max_ratio_act)}.</Note>}
        <div className="mt-2 text-xs text-zinc-500">Downloads go to {s.paths.temp_path || "(no temp folder)"}, then to the category folder. Uncategorized: {s.paths.save_path}.</div>
        <div className="mt-1 text-xs text-zinc-500">Connection: {s.transfer?.connection_status} · DHT nodes {s.transfer?.dht_nodes}</div>
      </div>
    </div>
  );
}

const HSTATE = { finished: ["Downloaded, waiting to be filed", "blue"], filing: ["Filing…", "blue"], filed: ["Filed", "ok"], review: ["Needs review", "warn"], removed: ["Removed", "default"], failed: ["Failed", "bad"], undone: ["Undone", "default"], skipped: ["Skipped", "default"] };
const short = (p) => (p || "").replace(/^\/mnt\/media\//, "");

function ItemDetail({ h }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["item", h.hash, h.state], queryFn: () => api(`/api/items/${h.hash}`) });
  const [confirmUndo, setConfirmUndo] = useState(false);
  const done = () => { qc.invalidateQueries({ queryKey: ["history"] }); qc.invalidateQueries({ queryKey: ["item", h.hash] }); };
  const undo = useMutation({ mutationFn: () => api(`/api/items/${h.hash}/undo`, { method: "POST" }), onSuccess: done });
  const retry = useMutation({ mutationFn: () => api(`/api/items/${h.hash}/retry`, { method: "POST" }), onSuccess: done });
  if (q.isError) return <ErrorBox error={q.error} />;
  if (!q.data) return <SkeletonRows n={2} />;
  const it = q.data, plan = it.plan;
  const hasMoves = it.actions.some((a) => a.action === "move" && !a.undone);
  return (
    <div className="mt-3 space-y-3 border-t border-white/5 pt-3 text-xs">
      {plan?.identity && (
        <div className="text-zinc-400">
          Identified as <b className="text-zinc-200">{plan.identity.kind === "movie" ? `${plan.identity.title} (${plan.identity.year})` : plan.identity.show ? `${plan.identity.show.name} (${plan.identity.show.year})` : "?"}</b>
          {plan.identity.how && <> via {plan.identity.how}</>}{plan.identity.confirmed ? "" : " (not confirmed)"}
        </div>
      )}
      {plan?.blockers?.length > 0 && (
        <ul className="list-disc space-y-0.5 pl-4 text-amber-300">{plan.blockers.map((b) => <li key={b}>{b}</li>)}</ul>
      )}
      {plan?.rows?.length > 0 && (
        <div>
          <div className="mb-1 font-semibold text-zinc-300">{it.state === "filed" ? "What was done" : "Proposed plan"}</div>
          <div className="space-y-1">
            {plan.rows.map((r, i) => (
              <div key={i} className="break-all rounded-lg bg-zinc-950/60 px-2 py-1.5">
                <Chip tone={r.action === "move" ? "blue" : "bad"} className="mr-1.5">{r.action === "move" ? "move" : "delete"}</Chip>
                <span className="text-zinc-400">{short(r.src)}</span>
                {r.dst && <><span className="mx-1 text-zinc-600">→</span><span className="text-zinc-200">{short(r.dst)}</span></>}
                {r.note && <span className="ml-1.5 text-zinc-500">({r.note})</span>}
              </div>
            ))}
          </div>
        </div>
      )}
      {it.actions.length > 0 && (
        <details className="text-zinc-500"><summary className="cursor-pointer">Journal ({it.actions.length})</summary>
          {it.actions.map((a) => <div key={a.id} className="break-all">{new Date(a.ts * 1000).toLocaleTimeString()} {a.action} {short(a.src)} {a.dst && `→ ${short(a.dst)}`} {a.undone ? "(undone)" : ""} {a.note}</div>)}
        </details>
      )}
      <div className="flex flex-wrap gap-2">
        {hasMoves && !confirmUndo && <Button variant="danger" className="px-3 py-1.5 text-xs" onClick={() => setConfirmUndo(true)}>Undo</Button>}
        {confirmUndo && (
          <div className="rounded-xl bg-red-500/10 p-2.5 text-red-200 ring-1 ring-red-500/30">
            Move these files back to where they were downloaded? Deleted junk (posters, NFOs, samples) can't be restored.
            <div className="mt-2 flex gap-2">
              <Button variant="danger" className="px-3 py-1 text-xs" onClick={() => { undo.mutate(); setConfirmUndo(false); }}>Yes, undo</Button>
              <Button variant="ghost" className="px-3 py-1 text-xs" onClick={() => setConfirmUndo(false)}>Cancel</Button>
            </div>
          </div>
        )}
        {["review", "failed", "undone", "skipped"].includes(it.state) && <Button className="px-3 py-1.5 text-xs" icon={RefreshCw} onClick={() => retry.mutate()}>Retry filing</Button>}
      </div>
      {undo.isError && <ErrorBox error={undo.error} />}
      {undo.isSuccess && <Chip tone="ok">Moved back {undo.data.moved_back} file(s)</Chip>}
      {retry.isError && <ErrorBox error={retry.error} />}
    </div>
  );
}

function History() {
  const q = useQuery({ queryKey: ["history"], queryFn: () => api("/api/history"), refetchInterval: 5_000 });
  const [open, setOpen] = useState(null);
  if (q.isError) return <ErrorBox error={q.error} />;
  if (!q.data) return <SkeletonRows n={3} />;
  if (!q.data.length) return <Empty>Nothing yet. Finished downloads appear here, because qBittorrent forgets them when they complete.</Empty>;
  return (
    <div className="space-y-2">
      {q.data.map((h) => {
        const [label, tone] = HSTATE[h.state] || [h.state, "default"];
        const il = intentLabel(h.intent);
        return (
          <div key={h.hash} className="rounded-2xl bg-zinc-900/70 p-3 ring-1 ring-white/5">
            <button className="flex w-full flex-wrap items-center gap-2 text-left" onClick={() => setOpen(open === h.hash ? null : h.hash)}>
              <div className="min-w-0 flex-1">
                {il && <div className="text-sm font-semibold">{il}</div>}
                <div className={cx("break-all", il ? "text-xs text-zinc-500" : "text-sm font-medium")}>{h.name}</div>
              </div>
              <Chip tone={tone}>{h.state === "filed" && <CheckCircle2 size={11} />}{label}</Chip>
            </button>
            <div className="mt-1 flex flex-wrap gap-x-3 text-xs text-zinc-500">
              <span>{new Date((h.finished_ts || h.updated_ts) * 1000).toLocaleString()}</span>
              <span>{h.category || "no category"}</span>
              {h.state === "filed" && h.filed_to ? <span className="break-all text-emerald-400/90">→ {short(h.filed_to)}</span>
                : h.content_path && <span className="break-all">{short(h.content_path)} {h.exists ? "" : "(not on disk)"}</span>}
            </div>
            {h.note && <div className="mt-1 text-xs text-zinc-400">{h.note}</div>}
            {open === h.hash && <ItemDetail h={h} />}
          </div>
        );
      })}
    </div>
  );
}

function PipelinePanel() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["pipeline"], queryFn: () => api("/api/pipeline"), refetchInterval: 10_000 });
  const inst = useMutation({ mutationFn: () => api("/api/pipeline/hook", { method: "POST", body: { confirm: true } }), onSuccess: () => qc.invalidateQueries({ queryKey: ["pipeline"] }) });
  if (!q.data) return null;
  const { hook, worker, auto_apply, stable_seconds, skip_junk } = q.data;
  return (
    <div>
      <h3 className="mb-1 text-sm font-semibold">Auto-filing</h3>
      <div className="flex flex-wrap items-center gap-2 text-sm">
        {hook.error ? <Chip tone="bad">{hook.error}</Chip> : hook.ours ? <Chip tone="ok"><Check size={11} />qBittorrent completion hook installed</Chip>
          : <Chip tone="warn">Completion hook not installed{hook.enabled && hook.program ? ` (another program is set: ${hook.program})` : ""}</Chip>}
        {!hook.ours && !hook.error && <Button className="px-3 py-1 text-xs" onClick={() => inst.mutate()} disabled={inst.isPending}>Install hook</Button>}
        <Chip tone={skip_junk ? "ok" : "default"}>{skip_junk ? <><Check size={11} />Only video + subtitles are downloaded</> : "Downloads every file in a torrent"}</Chip>
        <Chip tone={worker.error ? "bad" : "ok"}>{worker.error || (worker.current ? `filing ${worker.current}` : "worker idle")}</Chip>
      </div>
      <div className="mt-1 text-xs text-zinc-500">
        Auto-apply {auto_apply ? "on" : "off"} · waits until files are unchanged for {stable_seconds}s and qBittorrent has let go.
        The dashboard also watches qBittorrent itself, so the hook is a backup for when the dashboard isn't running.
        {skip_junk && " Samples, .nfo/.txt, images and ad clips are set to \u201cdon't download\u201d as soon as a torrent's file list arrives (RAR releases are left alone). Anything left over is deleted when the download is filed. Turn off with skip_junk_files = false in config.toml."}
      </div>
      {inst.isError && <div className="mt-2"><ErrorBox error={inst.error} /></div>}
    </div>
  );
}

export default function Downloads() {
  const [tab, setTab] = useState("active");
  const q = useQuery({ queryKey: ["qb", "torrents"], queryFn: () => api("/api/qb/torrents"), refetchInterval: 2500, retry: false });
  const tr = q.data?.transfer;
  return (
    <div>
      <PageHeader title="Downloads" sub={tr ? `↓ ${rate(tr.dl_info_speed)} · ↑ ${rate(tr.up_info_speed)}` : "qBittorrent"}>
        <AddMagnet />
      </PageHeader>
      <div className="mb-4"><Segmented value={tab} onChange={setTab} options={[["active", `Active${q.data ? ` (${q.data.torrents.length})` : ""}`], ["history", "History"], ["settings", "Settings"]]} /></div>
      {tab === "active" && (
        q.isError ? <ErrorBox error={q.error}><div className="mt-1 text-xs">Is qBittorrent running? Its Web UI must be on at 127.0.0.1:8080.</div></ErrorBox>
          : !q.data ? <SkeletonRows n={4} />
          : q.data.torrents.length ? <div className="space-y-2">{q.data.torrents.map((t) => <TorrentCard key={t.hash} t={t} />)}</div>
          : <Empty>Nothing downloading. Find something under Torrents, or use a missing episode's search link.</Empty>
      )}
      {tab === "history" && <History />}
      {tab === "settings" && <SettingsPanel />}
    </div>
  );
}
