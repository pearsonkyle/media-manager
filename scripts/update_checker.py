"""Update the file checker from https://huggingface.co/pearsonkyle/magika-safety

    python scripts/update_checker.py            download the newest version, then review `git diff` and run the tests
    python scripts/update_checker.py REVISION   a certain version (a commit id on Hugging Face)
    python scripts/update_checker.py --check    is there a newer version? Changes nothing

The files are kept in this repo, not fetched while the app runs: it works offline, and nobody who gets into the Hugging
Face account can change what the app trusts. checker.lock.json records the version and each file's SHA-256, and
tests/test_checker.py fails if a file no longer matches."""
import hashlib, json, sys, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCK = ROOT / "checker.lock.json"
REPO = "pearsonkyle/magika-safety"
PY, JS = "app/checker/", "frontend/src/check/"
FILES = {
    "formats.py": PY, "embedded.py": PY, "suspect.py": PY, "suspect_rules.json": PY, "js/magika_safety.mjs": JS, "js/suspect.mjs": JS,
    "js/suspect_rules.mjs": JS, "js/config.json": JS, "js/model_fp16.onnx": JS, "NOTICE": JS, "tests/samples.json": "tests/checker_samples.json",
}


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "media-manager"}), timeout=60) as r:
        return r.read()


def main(arg=None):
    now = json.loads(LOCK.read_text())["revision"] if LOCK.exists() else None
    info = json.loads(get(f"https://huggingface.co/api/models/{REPO}/revision/{arg if arg and arg != '--check' else 'main'}?blobs=true"))
    new, large = info["sha"], {f["rfilename"]: f.get("lfs", {}).get("sha256") for f in info["siblings"]}
    if arg == "--check":
        old = json.loads(LOCK.read_text())["files"]
        changed = [n for n in FILES if hashlib.sha256(get(f"https://huggingface.co/{REPO}/resolve/{new}/{n}")).hexdigest() != old[n]["sha256"]]
        print("Newer files: " + ", ".join(changed) if changed else "Up to date")
        return bool(changed)
    got = {}
    for name in FILES:                                   # everything first, so a failed download changes nothing
        b = got[name] = get(f"https://huggingface.co/{REPO}/resolve/{new}/{name}")
        if large.get(name) and hashlib.sha256(b).hexdigest() != large[name]:
            sys.exit(f"{name}: damaged download, nothing was changed")
    files = {}
    for name, b in got.items():
        to = FILES[name] + (Path(name).name if FILES[name].endswith("/") else "")
        out = b.replace(b"\nimport embedded\n", b"\nfrom . import embedded\n") if name == "formats.py" else b
        (ROOT / to).write_bytes(out)
        files[name] = dict(path=to, sha256=hashlib.sha256(b).hexdigest(), installed=hashlib.sha256(out).hexdigest())
    LOCK.write_text(json.dumps(dict(repo=REPO, revision=new, files=files), indent=1) + "\n")
    print(f"{now and now[:8]} -> {new[:8]}. Now run the tests, rebuild the frontend and review the changes.")


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:2]))
