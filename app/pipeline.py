"""Auto-file pipeline: completion detection -> wait until stable -> identify -> plan -> apply or review.

Item states (items.state):
  downloading  seen in qBittorrent
  finished     completed (hook line or watcher); waiting for files to settle and for qB to let go
  filing       being planned/applied right now
  filed        applied; Undo available
  review       needs a decision (plan stored in items.plan, reasons in items.note)
  failed       couldn't be planned/applied (note says why); nothing left half-done
  undone       a filed item that was moved back
  removed      left qBittorrent without completing
"""
import asyncio, hashlib, json, os, re, time
from pathlib import Path

from . import config, filing, library, qbit, store, tmdb, tvmaze, playtest
from .config import CFG, DATA
import organize as O

FINISHED = DATA / "finished.jsonl"
JOURNALS = DATA / "journals"
HOOK = Path(__file__).resolve().parent.parent / "hooks" / "qb-finished.sh"
HOOK_CMD = f'"{HOOK}" "%I" "%N" "%L" "%F" "%D" "%G"'
P = CFG["paths"]
ROOT, MOVIES, TV = Path(P["media_root"]), Path(P["movies"]), Path(P["tv"])
INCOMING, INCOMPLETE = Path(P["incoming"]), Path(P["incomplete"])
STOP_DIRS = [ROOT, MOVIES, TV, INCOMING, INCOMPLETE]
PCFG = CFG.get("pipeline", {})
STABLE_SECS = PCFG.get("stable_seconds", 10)
AUTO_APPLY = PCFG.get("auto_apply", True)

state = dict(running=False, last=None, error=None, current=None)
_sig = {}              # hash -> (signature, since)
_missing_since = {}


def _db():
    return store.db()


def _set(h, **kw):
    kw["updated_ts"] = time.time()
    cols = ", ".join(f"{k}=?" for k in kw)
    _db().execute(f"update items set {cols} where hash=?", (*kw.values(), h))
    _db().commit()


def item(h):
    r = _db().execute("select * from items where hash=?", (h,)).fetchone()
    return dict(r) if r else None


def intent(h):
    r = _db().execute("select * from intents where hash=?", (h,)).fetchone()
    return dict(r) if r else None


# ---------------------------------------------------------------- hook registration (qBittorrent autorun)
async def hook_status():
    p = await qbit.preferences()
    return dict(enabled=bool(p.get("autorun_enabled")), program=p.get("autorun_program") or "",
                ours=p.get("autorun_program") == HOOK_CMD and bool(p.get("autorun_enabled")), expected=HOOK_CMD)


async def install_hook():
    await qbit.set_preferences({"autorun_enabled": True, "autorun_program": HOOK_CMD})
    return await hook_status()


# ---------------------------------------------------------------- ingest
def ingest_finished_file():
    """Read new lines of finished.jsonl (the qB hook) and mark those items finished. Dedupe by hash."""
    if not FINISHED.exists():
        return 0
    off = store.kv_get("finished_offset", 0)
    size = FINISHED.stat().st_size
    if size < off:
        off = 0                          # file was truncated/rotated
    n = 0
    with open(FINISHED, "rb") as f:
        f.seek(off)
        for raw in f:
            if not raw.endswith(b"\n"):
                break                    # partial line: the hook is mid-write
            off += len(raw)
            try:
                d = json.loads(raw)
            except ValueError:
                continue
            h = (d.get("hash") or "").lower()
            if len(h) != 40:
                continue
            record_finished(h, d.get("name") or h, d.get("category") or "", d.get("content_path") or "",
                            d.get("save_path") or "", d.get("tags") or "", "hook", d.get("ts"))
            n += 1
    store.kv_set("finished_offset", off)
    return n


def record_finished(h, name, category, content_path, save_path, tags, source, ts=None):
    c = _db()
    now = time.time()
    r = c.execute("select state, source from items where hash=?", (h,)).fetchone()
    if r is None:
        c.execute("""insert into items (hash, name, category, content_path, save_path, tags, source, state,
                     finished_ts, updated_ts) values (?,?,?,?,?,?,?,?,?,?)""",
                  (h, name, category, content_path, save_path, tags, source, "finished", ts or now, now))
    elif r["state"] in ("downloading", "removed"):
        c.execute("""update items set state='finished', name=?, category=?, content_path=?, save_path=?, tags=?,
                     finished_ts=coalesce(finished_ts, ?), updated_ts=?, note=? where hash=?""",
                  (name, category, content_path, save_path, tags, ts or now, now, f"completed ({source})", h))
    else:
        if source not in (r["source"] or "").split("+"):
            c.execute("update items set source=? where hash=?", (f"{r['source']}+{source}", h))
    c.commit()


# ---------------------------------------------------------------- where are the files?
def content_root(it):
    """The download's own path (file or folder), only if it sits inside a media folder (not a media folder itself)."""
    cands = []
    if it.get("content_path"):
        cands.append(Path(it["content_path"]))
    if it.get("save_path") and it.get("name"):
        cands.append(Path(it["save_path"]) / it["name"])
    for p in cands:
        p = Path(os.path.abspath(p))
        if INCOMPLETE in p.parents or p == INCOMPLETE:
            continue
        if p in STOP_DIRS or not any(d in p.parents for d in (MOVIES, TV, INCOMING)):
            continue
        if p.exists():
            return p
    return None


def signature(root: Path):
    n = size = 0
    mt = 0.0
    for p in filing.files_of(root):
        try:
            st = p.stat()
        except FileNotFoundError:
            continue
        n += 1
        size += st.st_size
        mt = max(mt, st.st_mtime)
    return (n, size, mt)


def _busy(qlist, h, root):
    if any(t["hash"] == h for t in qlist):
        return "qBittorrent still lists this torrent"
    for t in qlist:
        cp = t.get("content_path") or ""
        if cp and (filing.under(Path(cp), root) or filing.under(root, Path(cp))):
            return f"qBittorrent still holds {cp}"
    return None


# ---------------------------------------------------------------- identity
def _norm(s):
    return O.norm(s or "")


def _names(root: Path):
    """Candidate strings to parse: the download's own name, then its largest video."""
    out = [root.name if root.is_dir() else root.name]
    vids = [p for p in filing.files_of(root) if p.suffix.lower() in O.VIDEO]
    if vids:
        out.append(max(vids, key=lambda p: p.stat().st_size).name)
    return out


async def _llm_guess(names):
    import llm
    prompt = ("A finished torrent download has these names:\n" + "\n".join(f"- {n}" for n in names) +
              '\nWhat is it? Reply JSON: {"kind": "movie" or "tv", "title": "...", "year": 1999 or null, '
              '"season": n or null, "episode": n or null}. Use the real title. If unsure, use null.')
    try:
        from . import llmcfg
        await asyncio.to_thread(llmcfg.refresh)
        return await asyncio.wait_for(asyncio.to_thread(llm.ask_json, prompt, "Reply with JSON only.", 300), 60)
    except Exception:
        return None


async def identify_movie(root, it, want):
    """-> dict(title, year, tmdb_id, confirmed, how, reasons)"""
    g = O.G(_names(root)[0] + ("" if root.is_file() else ".mkv"))
    ft, fy = g.get("title") or "", g.get("year")
    res = dict(title=None, year=None, tmdb_id=None, confirmed=False, how="", reasons=[], parsed=dict(title=ft, year=fy))
    if want and want.get("kind") == "movie" and want.get("title"):
        res.update(title=want["title"], year=want.get("year"), tmdb_id=want.get("tmdb_id"))
        if want.get("user") and res["year"]:
            res.update(confirmed=True, how="you (review)")
            return res
        if ft and not O.titles_match(ft, want["title"]) and not want.get("user"):
            res["reasons"].append(f"the download is named '{ft}', not '{want['title']}'")
            return res
        if fy and res["year"] and abs(fy - res["year"]) > 1:
            res["reasons"].append(f"the download says {fy}, you asked for {res['year']}")
            return res
        if res["year"]:
            res.update(confirmed=True, how="your download request")
            return res
        ft, fy = want["title"], fy
    if not ft:
        guess = await _llm_guess(_names(root))
        if guess and guess.get("kind") == "movie" and guess.get("title"):
            ft, fy = guess["title"], guess.get("year")
            res["how"] = "LLM proposal, "
        else:
            res["reasons"].append("couldn't read a title from the file names")
            return res
    if tmdb.enabled():
        try:
            hits = await tmdb.search(ft, "movie")
        except tmdb.TMDBError as e:
            res["reasons"].append(f"TMDB lookup failed: {e}")
            hits = None
        if hits is not None:
            exact = [h for h in hits if _norm(h["title"]) == _norm(ft) and h.get("year")]
            if fy:
                exact = [h for h in exact if abs(int(h["year"]) - fy) <= 1]
                exact.sort(key=lambda h: abs(int(h["year"]) - fy))
                if exact and (len(exact) == 1 or int(exact[0]["year"]) == fy and int(exact[1]["year"]) != fy):
                    h = exact[0]
                    res.update(title=h["title"], year=int(h["year"]), tmdb_id=h["tmdb_id"], confirmed=True,
                               how=res["how"] + "TMDB (title + year)")
                    return res
            elif len(exact) == 1:
                h = exact[0]
                res.update(title=h["title"], year=int(h["year"]), tmdb_id=h["tmdb_id"], confirmed=True,
                           how=res["how"] + "TMDB (only film with this title)")
                return res
            res["candidates"] = [dict(title=h["title"], year=h.get("year"), tmdb_id=h["tmdb_id"]) for h in hits[:8]]
            res["reasons"].append(f"TMDB has {len(exact)} films titled '{ft}'" + (f" around {fy}" if fy else "")
                                  if exact else f"TMDB has no film titled '{ft}'")
    if fy and not res["reasons"] and not res["how"].startswith("LLM"):
        res.update(title=ft, year=fy, confirmed=True, how="file name (title + year)")
        return res
    res.update(title=res["title"] or ft, year=res["year"] or fy)
    if not res["reasons"]:
        res["reasons"].append("no year in the name and no TMDB to confirm it")
    return res


async def _tvmaze_show(name, year=None, tid=None):
    if tid:
        return await tvmaze.get(f"/shows/{int(tid)}")
    res = await tvmaze.search(re.sub(r"\s*\((?:US|UK)\)$", "", name).replace(" - ", " "))
    exact = [s for s in res if _norm(s["name"]) == _norm(name)]
    if year:
        exact = [s for s in exact if s.get("premiered") and abs(int(s["premiered"][:4]) - year) <= 1]
    if len(exact) > 1:
        lib_ids = set(library.tvmaze_ids())
        owned = [s for s in exact if s["id"] in lib_ids]
        if len(owned) == 1:
            return owned[0]
        return None
    return exact[0] if exact else None


async def identify_tv(root, it, want):
    """-> dict(show (TVmaze), show_folder, episodes {(s,e): name}, confirmed, how, reasons)"""
    names = _names(root)
    g = O.G(names[0] + ("" if root.is_file() else ".mkv"), {"type": "episode"})
    ft, fy = g.get("title") or "", g.get("year")
    res = dict(show=None, show_folder=None, episodes={}, confirmed=False, how="", reasons=[],
               parsed=dict(title=ft, year=fy, season=g.get("season"), episode=g.get("episode")))
    tid, name = None, ft
    if want and want.get("show"):
        name, tid = want["show"], want.get("tvmaze_id")
        if ft and not O.titles_match(ft, name) and not want.get("user"):
            res["reasons"].append(f"the download is named '{ft}', not '{name}'")
            return res
        res["how"] = "you (review)" if want.get("user") else "your download request"
    if not name:
        guess = await _llm_guess(names)
        if guess and guess.get("kind") == "tv" and guess.get("title"):
            name, fy = guess["title"], guess.get("year")
            res["how"] = "LLM proposal, confirmed by TVmaze"
        else:
            res["reasons"].append("couldn't read a show name from the file names")
            return res
    try:
        sh = await _tvmaze_show(name, fy, tid)
    except tvmaze.TVmazeError as e:
        res["reasons"].append(f"TVmaze lookup failed: {e}")
        return res
    if not sh:
        res["reasons"].append(f"TVmaze has no single show named '{name}'")
        return res
    try:
        eps = await tvmaze.episodes_with_specials(sh["id"])
    except tvmaze.TVmazeError as e:
        res["reasons"].append(f"TVmaze episode list failed: {e}")
        return res
    res["episodes"] = {(e["season"], e["number"]): e["name"] for e in eps if e.get("number") is not None}
    year = int(sh["premiered"][:4]) if sh.get("premiered") else None
    res["show"] = dict(id=sh["id"], name=sh["name"], year=year)
    # reuse the library's folder for this show: Plex/TVmaze id first, then a matching folder name
    folder = None
    key = library.tvmaze_ids().get(sh["id"])
    if key:
        lsh = library.get()["shows"].get(key)
        tops = sorted((lsh or {}).get("folders") or [])
        if tops:
            folder = TV / (next((t for t in tops if filing.split_title_year(t)[1]), tops[0]))
    if folder is None:
        folder = filing.find_existing_dir(TV, sh["name"], year, year_tol=1)
    if folder is None:
        folder = TV / O.titled(sh["name"], year)
    res["show_folder"] = str(folder)
    res["library_key"] = key
    res["confirmed"] = True
    res["how"] = res["how"] or "file name, confirmed by TVmaze"
    return res


# ---------------------------------------------------------------- library duplicate checks
def _have_movie(title, year, tmdb_id=None):
    hits = library.in_library_movie(title, year, tmdb_id)
    return [dict(file=h["file"], res=h.get("res"), size=h.get("size")) for h in hits if os.path.exists(h["file"])]


def _have_episode_fn(ident):
    key = ident.get("library_key")
    folder = Path(ident["show_folder"])
    on_disk = {}
    if folder.is_dir():
        for p in filing.files_of(folder):
            if p.suffix.lower() not in O.VIDEO:
                continue
            if filing.in_extras_dir(p.relative_to(folder).parts[:-1]):
                continue
            r = filing.parse_ep(p, folder)
            if r:
                for e in r[1]:
                    on_disk.setdefault((r[0], e), []).append(dict(file=str(p), size=p.stat().st_size))
    lib_eps = (library.get()["shows"].get(key) or {}).get("eps", {}) if key else {}

    def have(s, e):
        out = list(on_disk.get((s, e), []))
        for f in lib_eps.get((s, e), []):
            if os.path.exists(f["file"]) and not any(x["file"] == f["file"] for x in out):
                out.append(dict(file=f["file"], res=f.get("res"), size=f.get("size")))
        return out
    return have


def _title_matcher(ident):
    show = Path(ident["show_folder"]).name
    O._tvm[show] = [dict(season=s, number=n, name=t) for (s, n), t in ident["episodes"].items()]  # fresh data

    def match(path, base):
        r = O.tvmaze_match(show, path, base)
        return (r[0], list(r[1])) if r else None
    return match


# ---------------------------------------------------------------- process one item
async def build(it, extracted=False, override=None):
    """Identify + plan. override: user-edited identity (from the review queue)."""
    root = content_root(it)
    if root is None:
        return None, dict(reasons=["the download's files weren't found"]), None
    want = override or intent(it["hash"]) or {}
    cat = it.get("category") or ""
    kind = (override or {}).get("kind") or ("movie" if cat == "movies" else "tv" if cat == "tv" else None)
    if kind is None:
        kind = want.get("kind") if want.get("kind") in ("movie",) else "tv" if want.get("show") else None
    if kind is None:
        g = O.G(_names(root)[0] + ("" if root.is_file() else ".mkv"))
        kind = "tv" if g.get("type") == "episode" else "movie"
    if want.get("kind") in ("episode", "season"):
        want = dict(want, kind="tv")
    if kind == "movie":
        ident = await identify_movie(root, it, want if want.get("kind") == "movie" else None)
        plan = await asyncio.to_thread(
            filing.plan_movie, root, ident["title"], ident["year"], MOVIES,
            (lambda t, y: _have_movie(t, y, ident.get("tmdb_id"))), extracted) if ident["title"] and ident["year"] else None
    else:
        ident = await identify_tv(root, it, want if want.get("show") else None)
        plan = None
        if ident["confirmed"]:
            expect = (want.get("season"), want.get("episode")) if want.get("show") else None
            force = expect if want.get("user") else None
            plan = await asyncio.to_thread(
                filing.plan_tv, root, Path(ident["show_folder"]), ident["episodes"], _have_episode_fn(ident),
                _title_matcher(ident), expect, extracted, force)
        ident = dict(ident, episodes=len(ident["episodes"]))
    ident["kind"] = kind
    if plan is None:
        plan = filing.Plan()
    for r in ident["reasons"]:
        plan.block(r)
    if not ident["confirmed"]:
        plan.block("identity not confirmed")
    if kind == "movie" and cat == "tv" or kind == "tv" and cat == "movies":
        plan.block(f"category is '{cat}' but this looks like a {'movie' if kind == 'movie' else 'TV show'}")
    if (not cat or filing.under(root, INCOMING)) and not (override or {}).get("user"):
        plan.block("uncategorized download (Incoming): always reviewed")
    return root, ident, plan


def journal_path(h):
    return JOURNALS / f"{h}.jsonl"


def _log_action(h):
    def on(r):
        c = _db()
        c.execute("insert into actions (hash, action, src, dst, note, ts) values (?,?,?,?,?,?)",
                  (h, r["action"], r["src"], r.get("dst") or "", r.get("note") or "", time.time()))
        c.commit()
    return on


def apply_plan(h, root, plan, replace_ok=()):
    done = filing.apply_rows(plan.rows, root, STOP_DIRS, journal_path(h), _log_action(h), replace_ok)
    library.invalidate()
    return done


def play_all(plan):
    """Last check before filing without you: every video has to play. True if one doesn't (it goes to Review)."""
    for r in plan.rows:
        if r["action"] == "move" and Path(r["src"]).suffix.lower() in filing.VIDEO_EXT:
            why = playtest.problem(Path(r["src"]))
            if why:
                plan.block(f"{Path(r['src']).name} may not play: {why}")
    return bool(plan.blockers)


async def process(it):
    h = it["hash"]
    state["current"] = it["name"]
    _set(h, state="filing", note="planning")
    try:
        root, ident, plan = await build(it)
        if root is not None and plan is not None and any("archives" in b for b in plan.blockers):
            c = await asyncio.to_thread(filing.classify, root)
            if c["archives"] and not c["videos"]:
                ok, msg, _ = await asyncio.to_thread(filing.extract_archives, c, root)
                if ok:
                    root, ident, plan = await build(it, extracted=True)
                else:
                    plan.block(msg)
        if root is None:
            _set(h, state="failed", note="; ".join(ident["reasons"]))
            return
        doc = dict(plan.to_json(), identity=ident, root=str(root))
        replace_ok, kept = [], ""
        if AUTO_APPLY and store.kv_get(f"replace:{h}") and plan.info.get("duplicates"):
            replace_ok, kept = await asyncio.to_thread(replace_lower, plan, ident["kind"], doc)
            doc = dict(plan.to_json(), identity=ident, root=str(root))
        if AUTO_APPLY and not plan.blockers and await asyncio.to_thread(play_all, plan):
            replace_ok = []
            doc = dict(plan.to_json(), identity=ident, root=str(root))
        if plan.blockers or not AUTO_APPLY or not plan.rows:
            why = plan.blockers or (["auto-apply is off"] if not AUTO_APPLY else ["nothing to do"])
            _set(h, state="review", plan=json.dumps(doc), note="; ".join(why + ([kept] if kept else [])))
            return
        q = await qbit.torrents()
        busy = _busy(q, h, root)
        if busy:
            _set(h, state="finished", note=f"waiting: {busy}")
            return
        await asyncio.to_thread(apply_plan, h, root, plan, replace_ok)
        _set(h, state="filed", plan=json.dumps(doc), filed_to=plan.info.get("main") or "",
             note=f"filed automatically ({ident.get('how')})"
                  + (f"; deleted {len(replace_ok)} lower-resolution file(s)" if replace_ok else ""))
    except filing.ApplyError as e:
        _set(h, state="failed", note=f"apply failed: {e}")
    except qbit.QbitError as e:
        _set(h, state="finished", note=f"waiting: {e}")
    except Exception as e:
        _set(h, state="failed", note=f"pipeline error: {e!r}")
    finally:
        state["current"] = None


async def tick():
    if not (MOVIES.is_dir() and TV.is_dir()):
        state["error"] = "media drive not mounted; waiting"
        return
    ingest_finished_file()
    rows = [dict(r) for r in _db().execute("select * from items where state='finished'")]
    if not rows:
        return
    try:
        q = await qbit.torrents()
    except qbit.QbitError as e:
        state["error"] = f"waiting for qBittorrent: {e}"
        return               # can't verify qB has let go of the files
    now = time.time()
    for it in rows:
        h = it["hash"]
        root = content_root(it)
        if root is None:
            first = _missing_since.setdefault(h, now)
            if now - first > 900:
                _set(h, state="failed", note="files not found at " + (it.get("content_path") or it.get("save_path") or "?"))
                _missing_since.pop(h, None)
            continue
        _missing_since.pop(h, None)
        busy = _busy(q, h, root)
        if busy:
            if it.get("note") != f"waiting: {busy}":
                _set(h, note=f"waiting: {busy}")
            continue
        sig = await asyncio.to_thread(signature, root)
        prev = _sig.get(h)
        if prev is None or prev[0] != sig:
            _sig[h] = (sig, now)
            continue
        if now - prev[1] < STABLE_SECS:
            continue
        _sig.pop(h, None)
        await process(it)


def recover():
    """Items interrupted mid-filing by a crash/restart."""
    for r in _db().execute("select hash from items where state='filing'").fetchall():
        h = r["hash"]
        n = _db().execute("select count(*) from actions where hash=? and undone=0", (h,)).fetchone()[0]
        if n:
            _set(h, state="review", note="interrupted while filing; some moves were made (Undo restores them)")
        else:
            _set(h, state="finished", note="retrying after restart")


async def worker(interval=3):
    state["running"] = True
    recover()
    while True:
        try:
            await tick()
            state.update(last=time.time(), error=None)
        except Exception as e:
            state["error"] = f"worker: {e!r}"
        await asyncio.sleep(interval)


# ---------------------------------------------------------------- undo / retry
def undo(h):
    it = item(h)
    if not it:
        raise ValueError("unknown item")
    rows = [dict(r) for r in _db().execute(
        "select * from actions where hash=? and undone=0 order by id", (h,))]
    moves = [r for r in rows if r["action"] == "move"]
    if not moves:
        raise ValueError("nothing to undo")
    back, problems = filing.undo_moves(moves, STOP_DIRS)
    c = _db()
    with open(journal_path(h), "a") as jf:
        for r in reversed(moves):
            jf.write(json.dumps({"action": "undo_move", "src": r["src"], "dst": r["dst"]}) + "\n")
    c.execute("update actions set undone=1 where hash=? and undone=0", (h,))
    c.execute("insert into actions (hash, action, src, dst, note, ts) values (?,?,?,?,?,?)",
              (h, "undo", "", "", f"moved back {back}" + (f"; {len(problems)} problem(s)" if problems else ""), time.time()))
    c.commit()
    deleted = sum(1 for r in rows if r["action"] == "delete_junk")
    note = f"undone: moved {back} file(s) back" + (f"; {deleted} junk file(s) can't be restored" if deleted else "")
    if problems:
        note += "; " + "; ".join(problems[:3])
    _set(h, state="undone", note=note, filed_to="")
    library.invalidate()
    return dict(moved_back=back, problems=problems, junk_not_restored=deleted)


def actions(h):
    return [dict(r) for r in _db().execute("select * from actions where hash=? order by id", (h,))]


# ---------------------------------------------------------------- review queue: preview, compare, apply, skip
DUP_BLOCK = re.compile(r"already has|already holds a video|already exists")


def _override(body):
    o = body.get("override") or None
    if not o:
        return None
    o = dict(o, user=True)
    for k in ("year", "season", "episode", "tvmaze_id", "tmdb_id"):
        if o.get(k) in ("", None):
            o[k] = None
        else:
            o[k] = int(o[k])
    if o.get("kind") == "tv" and not o.get("show"):
        raise ValueError("a show name is needed")
    if o.get("kind") == "movie" and not (o.get("title") and o.get("year")):
        raise ValueError("a movie title and year are needed")
    return o


async def _rebuild(h, body):
    it = item(h)
    if not it:
        raise ValueError("unknown item")
    o = _override(body)
    root, ident, plan = await build(it, override=o)
    if root is not None and plan is not None:
        c = await asyncio.to_thread(filing.classify, root)
        if c["archives"] and not c["videos"]:
            ok, msg, _ = await asyncio.to_thread(filing.extract_archives, c, root)
            if ok:
                root, ident, plan = await build(it, extracted=True, override=o)
            else:
                plan.block(msg)
    return it, root, ident, plan


def _spec(path):
    p = Path(path)
    if not p.exists():
        return dict(file=str(p), exists=False)
    size = p.stat().st_size
    dur, w, hgt, codec, br = O.probe(p)
    q = O.quality(dict(path=p, size=size))
    return dict(file=str(p), exists=True, size=size, width=w, height=hgt, codec=codec, bitrate=br,
                duration_min=round(dur / 60000) if dur else None, low_source=q[0] == 0, quality=list(q))


def compare(plan_doc):
    out = []
    for d in plan_doc.get("info", {}).get("duplicates", []):
        new, old = _spec(d["src"]), _spec(d["file"])
        better = "new" if new.get("quality", []) > old.get("quality", []) else "old" if old.get("quality") else "new"
        out.append(dict(src=d["src"], file=d["file"], season=d.get("season"), episode=d.get("episode"),
                        new=new, old=old, better=better))
    return out


def resolve(plan, kind, resolutions, labels):
    """Apply your per-duplicate choices to the plan rows. resolutions: {new src: replace|keep_old|both}."""
    dups = plan.info.get("duplicates", [])
    by_src = {}
    for d in dups:
        by_src.setdefault(d["src"], []).append(d)
    replace_ok = []
    for src, choice in (resolutions or {}).items():
        if src not in by_src:
            continue
        movie_srcs = {r["src"] for r in plan.rows if r["note"] == "movie"} if kind == "movie" else {src}
        if choice == "replace":
            for d in by_src[src]:
                if not any(r["action"] == "delete_dupe" and r["src"] == d["file"] for r in plan.rows):
                    plan.rows.insert(0, dict(action="delete_dupe", src=d["file"], dst="",
                                             note=f"replaced by the new download ({Path(src).name})"))
                    replace_ok.append(d["file"])
        elif choice == "keep_old":
            kill = [r for r in plan.rows if r["action"] == "move" and (r["src"] in movie_srcs or r.get("of") in movie_srcs)]
            for r in kill:
                plan.rows.remove(r)
                plan.rows.append(dict(action="delete_dupe", src=r["src"], dst="",
                                      note="you kept the library's copy"))
        elif choice == "both":
            label = O.safe((labels or {}).get(src) or "") or "2"
            tag = f" {{edition-{label}}}" if kind == "movie" else f" - {label}"
            orig = {x["src"]: Path(x["dst"]).stem for x in plan.rows if x["action"] == "move"}
            for r in plan.rows:
                if r["action"] != "move" or not (r["src"] in movie_srcs or r.get("of") in movie_srcs):
                    continue
                d = Path(r["dst"])
                if r.get("of"):           # subtitle: "<video stem><tag>.en.srt"
                    vs = orig[r["of"]]
                    r["dst"] = str(d.with_name(vs + tag + d.name[len(vs):]))
                else:
                    r["dst"] = str(d.with_name(d.stem + tag + d.suffix))
        else:
            raise ValueError(f"unknown choice {choice!r}")
    unresolved = [s for s in by_src if s not in (resolutions or {})]
    plan.blockers = [b for b in plan.blockers if not DUP_BLOCK.search(b)]
    if unresolved:
        plan.block("choose what to do with the copies your library already has")
    # 'both' renames need a fresh collision check
    for r in plan.rows:
        if r["action"] == "move":
            hit = filing.exists_ci(Path(r["dst"]))
            if hit and not filing._same(Path(r["src"]), hit) and str(hit) not in replace_ok:
                plan.block(f"{hit} already exists")
    return replace_ok


def why_not_replace(plan, comparisons):
    """"" if every library copy this download duplicates is safe to delete automatically, else the reason."""
    new_eps = {(x["season"], e) for x in plan.info.get("episodes", []) for e in x["episodes"]}
    for c in comparisons:
        new, old = c["new"], c["old"]
        name = Path(c["file"]).name
        if not new.get("exists") or not old.get("exists"):
            return f"couldn't measure {name}"
        # quality = (real source, resolution tier, modern codec, bitrate, size)
        nq, oq = new["quality"], old["quality"]
        if not nq[0]:
            return "the download is a CAM/TS source"
        if not nq[1] or not oq[1] or nq[1] <= oq[1]:
            return f"the download isn't a higher resolution than {name}"
        a, b = new.get("duration_min"), old.get("duration_min")
        if not a or not b or abs(a - b) > max(3, 0.1 * b):
            return f"running time differs from {name} ({a} vs {b} min)"
        if O.VERSION_TAG.search(Path(c["file"]).stem.replace(".", " ")):
            return f"{name} looks like a special edition"
        if c.get("season") is not None:
            r = filing.parse_ep(Path(c["file"]), Path(c["file"]).parent)
            if not r or not {(r[0], e) for e in r[1]} <= new_eps:
                return f"{name} holds episodes the download doesn't"
    return ""


def replace_lower(plan, kind, doc):
    """You asked for an upgrade: turn duplicate blockers into "delete the old copy", only if it is safe.
    Returns (paths that may be deleted, reason nothing was)."""
    comparisons = compare(doc)
    why = why_not_replace(plan, comparisons)
    if why:
        return [], "kept your copy: " + why
    ok = resolve(plan, kind, {c["src"]: "replace" for c in comparisons}, None)
    return ([] if plan.blockers else ok), ""


async def preview(h, body):
    it, root, ident, plan = await _rebuild(h, body)
    if root is None:
        return dict(ok=False, blockers=ident["reasons"])
    doc = dict(plan.to_json(), identity=ident, root=str(root))
    doc["compare"] = await asyncio.to_thread(compare, doc)
    if body.get("resolutions"):
        resolve(plan, ident["kind"], body["resolutions"], body.get("labels"))
        doc.update(plan.to_json())
    return doc


HARD = re.compile(r"already exists|two videos would both|two files are both|choose what to do|weren't found|"
                  r"incomplete parts|identity not confirmed|title and year are needed")


async def apply_reviewed(h, body):
    """Apply after your review: your edits + duplicate choices. Collisions and unconfirmed identity still refuse."""
    it, root, ident, plan = await _rebuild(h, body)
    if root is None:
        raise ValueError("; ".join(ident["reasons"]))
    replace_ok = resolve(plan, ident["kind"], body.get("resolutions"), body.get("labels"))
    hard = [b for b in plan.blockers if HARD.search(b)]
    if hard:
        raise ValueError("; ".join(hard))
    if not plan.rows:
        raise ValueError("nothing to do")
    if any(r["action"] == "delete_dupe" for r in plan.rows) and body.get("confirm") != "delete duplicates":
        raise ValueError("this deletes a copy of a video; confirm with confirm='delete duplicates'")
    q = await qbit.torrents()
    busy = _busy(q, h, root)
    if busy:
        raise ValueError(busy)
    doc = dict(plan.to_json(), identity=ident, root=str(root))
    _set(h, state="filing", note="applying your review")
    try:
        await asyncio.to_thread(lambda: filing.apply_rows(plan.rows, root, STOP_DIRS, journal_path(h), _log_action(h),
                                                         replace_ok))
    except filing.ApplyError as e:
        _set(h, state="review", note=f"apply failed: {e}")
        raise ValueError(str(e))
    library.invalidate()
    if ident.get("kind") == "movie" and (body.get("override") or {}).get("title"):
        pass
    gone = all(r["action"] == "delete_dupe" for r in plan.rows if r["action"] != "delete_junk")
    _set(h, state="filed", plan=json.dumps(doc), filed_to="" if gone else (plan.info.get("main") or ""),
         note="filed after review" + (" (kept the library's copy, deleted the download)" if gone else ""))
    return doc


def skip(h):
    it = item(h)
    if not it:
        raise ValueError("unknown item")
    _set(h, state="skipped", note="skipped: files left where they are")
