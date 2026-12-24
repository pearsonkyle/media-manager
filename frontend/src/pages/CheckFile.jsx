import { useRef, useState } from "react";
import { FileSearch, ShieldAlert, ShieldCheck, Trash2 } from "lucide-react";
import { cx, human } from "../lib";
import { Button, Note, PageHeader } from "../components/ui";
import modelUrl from "../check/model_fp16.onnx?url";
import configUrl from "../check/config.json?url";

// The checker (and its WebAssembly runtime) loads on first use, then stays for the session.
let ready;
const checker = () => (ready ??= Promise.all([import("onnxruntime-web/wasm"), import("../check/magika_safety.mjs")])
  .then(([ort, m]) => { ort.env.wasm.numThreads = 1; return m.load(ort, { modelUrl, configUrl }); })
  .catch((e) => { ready = undefined; throw e; }));

export default function CheckFile() {
  const [rows, setRows] = useState([]);
  const [over, setOver] = useState(false);
  const queue = useRef(Promise.resolve());
  const patch = (id, p) => setRows((l) => l.map((r) => (r.id === id ? { ...r, ...p } : r)));

  function add(files) {
    for (const file of files) {
      const id = crypto.randomUUID?.() ?? `${Date.now()}${Math.random()}`;
      setRows((l) => [{ id, name: file.name, size: file.size, progress: 0 }, ...l]);
      queue.current = queue.current.then(async () => {
        try {
          const { check } = await checker();
          patch(id, { result: await check(file, { onProgress: (progress) => patch(id, { progress }) }) });
        } catch (e) { patch(id, { error: e.message }); }
      });
    }
  }

  return (
    <>
      <PageHeader title="Check a file" sub="Is it really a video or subtitle? Does it show signs of malware?" />
      <label onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); add([...e.dataTransfer.files]); }}
        className={cx("mb-4 flex cursor-pointer flex-col items-center gap-2 rounded-2xl border-2 border-dashed p-8 text-center transition focus-within:border-accent",
          over ? "border-accent bg-accent/10" : "border-white/15 hover:border-white/30")}>
        <FileSearch size={28} className="text-accent" />
        <span className="font-semibold">Choose files, or drop them here</span>
        <span className="text-sm text-zinc-400">They're checked in this browser and never uploaded.</span>
        <input type="file" multiple className="sr-only" onChange={(e) => { add([...e.target.files]); e.target.value = ""; }} />
      </label>
      {rows.length > 0 && <div className="mb-2 flex justify-end"><Button variant="ghost" icon={Trash2} onClick={() => setRows((l) => l.filter((r) => !r.result && !r.error))}>Clear</Button></div>}
      <ul className="space-y-2" aria-live="polite">{rows.map((r) => <Row key={r.id} r={r} />)}</ul>
      <div className="mt-6"><Note>These are the checks every download gets before it's filed, plus a small file-type model. It isn't a virus scanner:
        a genuine video built to exploit a bug in a player would pass, so keep your players updated.</Note></div>
    </>
  );
}

function Row({ r }) {
  const ok = r.result?.ok, done = r.result || r.error;
  const Icon = ok ? ShieldCheck : ShieldAlert;
  return (
    <li className={cx("rounded-2xl p-4 ring-1", !done ? "bg-zinc-900/60 ring-white/5" : ok ? "bg-emerald-500/10 ring-emerald-500/30" : "bg-red-500/10 ring-red-500/30")}>
      <div className="flex items-start gap-3">
        {done && <Icon size={20} className={cx("mt-0.5 shrink-0", ok ? "text-emerald-400" : "text-red-400")} />}
        <div className="min-w-0 flex-1">
          <div className="break-words font-medium">{r.name} <span className="text-xs font-normal text-zinc-500">{human(r.size)}</span></div>
          <div className="text-sm text-zinc-300">
            {r.error ? `Couldn't be checked: ${r.error}` : !r.result ? `Checking… ${Math.round(r.progress * 100)}%`
              : ok ? "Nothing wrong found" : `Don't open it: ${r.result.reason}`}
          </div>
          {r.result?.signs?.length > 0 && <ul className="mt-1 list-disc pl-5 text-sm text-zinc-400">{r.result.signs.map((s) => <li key={s.id}>{s.why}</li>)}</ul>}
          {!done && <div className="mt-2 h-1 overflow-hidden rounded-full bg-white/10"><div className="h-full bg-accent transition-all" style={{ width: `${r.progress * 100}%` }} /></div>}
        </div>
      </div>
    </li>
  );
}
