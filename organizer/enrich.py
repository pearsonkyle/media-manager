#!/usr/bin/env python3
"""Second pass for files Plex won't index, using the local LLM where names need interpreting.

    enrich.py plan   -> out/plan.tsv + out/report-enrich.md   (then `organize.py apply`)

1. Extras: files under `Extras/` folders go to Plex's local-extras folder names, classified by the LLM.
2. Golden Collection: Warner shorts -> "Looney Tunes (1929)" seasons-by-year, matched to TVmaze's list by
   release date (encoded in the filename, MMDDYY) and title. The LLM may only choose among real titles.
3. Ken Burns + stragglers: LLM proposes film / series episode / extra; episodes must check out on TVmaze.
Nothing is deleted except macOS "._" stubs. Every move goes through organize.py apply (journaled, undoable).
"""
import collections, json, os, re, sys
from pathlib import Path

import organize as O
import llm

MOVIES, TV, OUT = O.MOVIES, O.TV, O.OUT
CATS = ["Behind The Scenes", "Deleted Scenes", "Featurettes", "Interviews", "Scenes", "Shorts", "Trailers", "Other"]
VIDEO = O.VIDEO
LT = "Looney Tunes (1929)"

rows, notes, review = [], [], []
taken = set()


def claim(dst):
    base, n = dst, 2
    while str(dst).lower() in taken or dst.exists():
        dst = base.with_name(f"{base.stem} ({n}){base.suffix}")
        n += 1
    taken.add(str(dst).lower())
    return dst


def move(src, dst, note=""):
    dst = claim(dst)
    rows.append(("move", str(src), str(dst), note))
    # subtitles sitting beside the video with the same stem follow it
    for s in src.parent.glob(src.stem + ".*"):
        if s != src and s.suffix.lower() in O.SUBS:
            rows.append(("move", str(s), str(claim(dst.with_name(dst.stem + s.suffix.lower()))), "subtitle"))


def as_list(x):
    if isinstance(x, dict):
        x = next((v for v in x.values() if isinstance(v, list)), [])
    return x


# ------------------------------------------------------------------ 1. extras
def canonical_owner():
    """Leftover TV folder -> canonical show folder, from the first run's report."""
    m = {}
    rep = OUT / "report.applied-1.md"
    for line in rep.read_text().splitlines():
        mm = re.match(r"- \*\*(.+?)\*\* <- (.*)", line)
        if mm:
            for top in re.findall(r"`([^`]+)`", mm.group(2)):
                m[top] = mm.group(1)
    m["Golden Collection"] = LT
    return m


def plan_extras():
    owners = canonical_owner()
    items = []
    for lib in (MOVIES, TV):
        for d in lib.rglob("Extras"):
            if not d.is_dir():
                continue
            top = d.relative_to(lib).parts[0]
            owner_name = owners.get(top, top) if lib == TV else top
            if lib == TV and not re.search(r" \(\d{4}\)$", owner_name):
                review.append((d, "extras folder whose show isn't known; left in place"))
                continue
            owner = lib / owner_name
            # extras of a Ken Burns film are handled with that film
            if "Ken Burns" in str(d):
                continue
            for f in sorted(d.rglob("*")):
                if f.is_file() and f.suffix.lower() in VIDEO and not f.name.startswith("._"):
                    items.append((f, owner, str(f.relative_to(d))))
    print(f"extras: {len(items)} files, classifying with the LLM...", file=sys.stderr)
    for i in range(0, len(items), 60):
        batch = items[i:i + 60]
        listing = "\n".join(f"{j}: {owner.name} :: {relp}" for j, (f, owner, relp) in enumerate(batch))
        ans = as_list(llm.ask_json(
            "Each line is a bonus video from a movie/show's DVD extras: '<index>: <movie or show> :: <path inside "
            "its Extras folder>'. Classify each into exactly one Plex extras category: " + ", ".join(CATS) +
            ". Commentaries, music videos, audiobooks and anything unclear go in Other. Return a JSON array of "
            '{"i": index, "cat": category} covering every index.\n' + listing))
        got = {a["i"]: a["cat"] for a in ans if isinstance(a, dict) and a.get("cat") in CATS}
        for j, (f, owner, relp) in enumerate(batch):
            cat = got.get(j, "Other")
            move(f, owner / cat / (O.safe(f.stem) + f.suffix.lower()), f"extra -> {cat}")
        print(f"  {min(i + 60, len(items))}/{len(items)}", file=sys.stderr)


# ------------------------------------------------------------------ 2. Golden Collection
def plan_golden():
    gc = TV / "Golden Collection"
    eps = json.loads(open(OUT / "tvmaze" / "lt4533.json").read()) if (OUT / "tvmaze" / "lt4533.json").exists() else None
    if eps is None:
        import urllib.request
        eps = json.load(urllib.request.urlopen("https://api.tvmaze.com/shows/4533/episodes", timeout=30))
        eps = [{"season": e["season"], "number": e["number"], "name": e["name"], "airdate": e["airdate"]} for e in eps]
        (OUT / "tvmaze" / "lt4533.json").write_text(json.dumps(eps))
    by_season = collections.defaultdict(list)
    for e in eps:
        by_season[e["season"]].append(e)
    used = set()
    pending = []
    for yd in sorted(gc.iterdir()):
        if not (yd.is_dir() and re.fullmatch(r"\d{4}", yd.name)):
            continue
        year = int(yd.name)
        for f in sorted(yd.iterdir()):
            if f.suffix.lower() not in VIDEO or f.name.startswith("._"):
                continue
            stem = f.stem
            code = re.match(r"^(\d{2})(\d{2})(\d{2})\w*\s+", stem)
            date = None
            if code:
                mo, dd, yy = code.groups()
                date = f"19{yy}-{mo}"
            title = re.sub(r"^\d{5,6}\w*\s+", "", stem)
            title = re.sub(r"\s+(LT|MM|BR)$", "", title).strip()
            cands = [e for s in (year - 1, year, year + 1) for e in by_season.get(s, [])]
            exact = [e for e in cands if O.norm(e["name"]) == O.norm(title)]
            if len(exact) == 1:
                pick(f, exact[0], used, "title match")
            else:
                pending.append((f, title, date, year, cands))
    # LLM: choose among the real titles for that period, never invent
    print(f"golden: {len(pending)} need the LLM", file=sys.stderr)
    for f, title, date, year, cands in pending:
        options = [e for e in cands if (e["season"], e["number"]) not in used]
        listing = "\n".join(f"{k}: {e['name']} (released {e['airdate']})" for k, e in enumerate(options))
        ans = llm.ask_json(
            f"A classic Warner Bros. cartoon file is titled '{title}'" + (f", released around {date}" if date else "") +
            f" (filed under {year}). Which of these official titles is it? Spelling and punctuation may differ. "
            'If none is clearly the same cartoon, answer -1. Reply {"k": index}.\n' + listing)
        k = ans.get("k", -1) if isinstance(ans, dict) else -1
        if not isinstance(k, int) or not (0 <= k < len(options)):
            review.append((f, f"Golden Collection: no matching Looney Tunes episode for '{title}'; left in place"))
            continue
        e = options[k]
        ok_title = O.titles_match(title, e["name"])
        ok_date = bool(date and e["airdate"] and e["airdate"].startswith(date))
        if not (ok_title or ok_date):
            review.append((f, f"Golden Collection: LLM suggested '{e['name']}' for '{title}' but neither title nor "
                              f"date agree; left in place"))
            continue
        pick(f, e, used, f"LLM pick ({'title' if ok_title else 'date'} agrees)")
    if (gc / "Extras").exists():
        pass  # handled by plan_extras (owner = Looney Tunes)


def pick(f, e, used, how):
    key = (e["season"], e["number"])
    if key in used:
        review.append((f, f"Golden Collection: '{e['name']}' already taken by another file; left in place"))
        return
    used.add(key)
    fn = O.safe(f"{LT} - S{e['season']}E{e['number']:02d} - {e['name']}")
    move(f, TV / LT / f"Season {e['season']}" / (fn + f.suffix.lower()), f"Looney Tunes: {how}")


# ------------------------------------------------------------------ 3. Ken Burns + stragglers
UNINDEXED = "/tmp/claude-1000/s/315401629113/scratchpad/unindexed.txt"
STRAGGLERS = [
    "TV Shows/Ken Burns", "TV Shows/Monty Python", "TV Shows/Fairly Odd Parents", "TV Shows/Family Guy",
    "TV Shows/SpongeBob SquarePants S01-S12 (1999-)", "TV Shows/The Simpsons", "TV Shows/Marco Polo",
    "TV Shows/Robot Chicken",
]


def plan_misc():
    S = OUT.parent / "out"
    # every Ken Burns file, plus only the straggler files Plex has not indexed
    unindexed = {l.rstrip("\n") for l in open(UNINDEXED)}
    files = [f for f in sorted((TV / "Ken Burns").rglob("*"))
             if f.is_file() and f.suffix.lower() in VIDEO and not f.name.startswith("._")]
    for top in STRAGGLERS[1:]:
        files += [Path(p) for p in sorted(unindexed) if p.startswith(str(O.ROOT / top) + "/") and "/Extras/" not in p]
    files += sorted(TV.glob("BBC.Spy.in.the.Wild*"))
    listing = "\n".join(f"{i}: {f.relative_to(O.ROOT)}" for i, f in enumerate(files))
    print(f"misc: {len(files)} files, asking the LLM...", file=sys.stderr)
    ans = as_list(llm.ask_json(
        "Each line is a video file path on a Plex server. For each, say what it is so it can be filed:\n"
        '- a standalone film or documentary film: {"i":n,"kind":"film","title":"Official Title","year":YYYY,"part":null or 1/2}\n'
        '- an episode of a TV series or documentary MINISERIES (anything released as 3+ numbered episodes/parts/innings, '
        'e.g. Ken Burns\' The Civil War, Baseball, Jazz, The West, The War, The National Parks, The Vietnam War): '
        '{"i":n,"kind":"episode","show":"Official Show Title","show_year":YYYY,"season":n,"episode":n,"episode_title":"..." or null}\n'
        '- a bonus feature/making-of belonging to a film above: {"i":n,"kind":"extra","of":index of that film}\n'
        '- a TV special, sketch compilation or anything you are unsure about: {"i":n,"kind":"skip"}\n'
        "Use years written in the path when present. Ken Burns films that came in 2 parts are one film with part 1/2. "
        "Return a JSON array covering every index.\n" + listing, max_tokens=8000))
    by_i = {a.get("i"): a for a in ans if isinstance(a, dict)}
    film_dst = {}
    for i, f in enumerate(files):
        a = by_i.get(i, {"kind": "skip"})
        k = a.get("kind")
        if k == "film" and a.get("part") not in (None, 1, 2):
            review.append((f, f"LLM called this part {a.get('part')} of a film - looks like a series; left in place"))
        elif k == "film" and a.get("title") and isinstance(a.get("year"), int):
            name = O.titled(a["title"], a["year"])
            pt = f" - pt{a['part']}" if a.get("part") in (1, 2, 3) else ""
            film_dst[i] = MOVIES / name
            yr_in_path = str(a["year"]) in str(f)
            move(f, MOVIES / name / (name + pt + f.suffix.lower()),
                 "LLM: film" + ("" if yr_in_path else " (year from the model, not the filename - check Plex's match)"))
        elif k == "episode":
            show = O.titled(a.get("show", ""), a.get("show_year"))
            eps = O.tvmaze_episodes(show)
            s, e = a.get("season"), a.get("episode")
            hit = [x for x in eps if x["season"] == s and x["number"] == e]
            if not hit:
                review.append((f, f"LLM says {show} S{s}E{e}, but TVmaze has no such episode; left in place"))
                continue
            et = a.get("episode_title")
            if et and not O.titles_match(et, hit[0]["name"]):
                review.append((f, f"LLM says {show} S{s}E{e} '{et}', TVmaze calls it '{hit[0]['name']}'; left in place"))
                continue
            fn = O.safe(f"{show} - S{s:02d}E{e:02d} - {hit[0]['name']}")
            move(f, TV / show / f"Season {s:02d}" / (fn + f.suffix.lower()), "LLM: episode, confirmed on TVmaze")
        elif k == "extra" and a.get("of") in film_dst:
            move(f, film_dst[a["of"]] / "Featurettes" / (O.safe(f.stem) + f.suffix.lower()), "LLM: extra of a film")
        else:
            review.append((f, "LLM: special / unsure; left in place"))


def plan_junk():
    for f in O.ROOT.rglob("._*"):
        if f.is_file():
            rows.append(("delete_junk", str(f), "", "macOS resource-fork stub"))


if __name__ == "__main__":
    plan_junk()
    plan_misc()
    plan_golden()
    plan_extras()
    with open(OUT / "plan.tsv", "w") as fh:
        fh.write("action\tsrc\tdst\tnote\n")
        for r in rows:
            fh.write("\t".join(r) + "\n")
    c = collections.Counter(r[3].split(" (")[0].split(" ->")[0] for r in rows)
    L = ["# Enrich plan (dry run)", "", f"- actions: **{len(rows)}**  (moves {sum(r[0]=='move' for r in rows)}, "
         f"junk deletes {sum(r[0]=='delete_junk' for r in rows)})", f"- left in place: **{len(review)}**", ""]
    L += [f"  - {n} x {k}" for k, n in c.most_common()]
    L += ["", "## Moves", ""] + [f"- `{O.rel(Path(r[1]))}` -> `{O.rel(Path(r[2]))}`  _{r[3]}_" if r[2] else
                                 f"- DELETE `{O.rel(Path(r[1]))}`  _{r[3]}_" for r in rows]
    L += ["", "## Left in place", ""] + [f"- `{O.rel(p)}` - {why}" for p, why in review]
    (OUT / "report-enrich.md").write_text("\n".join(L) + "\n")
    print("\n".join(L[:12 + len(c)]))
