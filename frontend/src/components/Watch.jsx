import { img } from "../lib";

export default function Watch({ watch }) {
  const subs = (watch?.providers || []).filter((p) => ["flatrate", "free", "ads"].includes(p.kind));
  const seen = new Set();
  const uniq = subs.filter((p) => !seen.has(p.name) && seen.add(p.name));
  if (!uniq.length) return null;
  return (
    <div className="mt-3">
      <div className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-zinc-500">Streaming on</div>
      <div className="flex flex-wrap gap-2">
        {uniq.map((p) => (
          <a key={p.id} href={watch.link} target="_blank" rel="noopener noreferrer" title={`${p.name} (${p.kind})`}
            className="flex items-center gap-1.5 rounded-xl bg-zinc-900 py-1 pl-1 pr-2.5 text-xs ring-1 ring-white/10 hover:ring-white/30">
            {p.logo && <img src={img(p.logo)} alt="" className="h-6 w-6 rounded-md bg-white object-contain" />}{p.name}
          </a>
        ))}
      </div>
    </div>
  );
}
