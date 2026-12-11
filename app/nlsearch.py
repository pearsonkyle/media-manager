"""Natural-language show search. The LLM only proposes queries/filters and ranks ids it was given;
every result is a real TVmaze show, and ids it invents are dropped."""
import asyncio, re, json, time
from . import config, discover, tvmaze  # noqa: F401
import llm

GENRES = ["Action", "Adult", "Adventure", "Anime", "Children", "Comedy", "Crime", "DIY", "Drama", "Espionage",
          "Family", "Fantasy", "Food", "History", "Horror", "Legal", "Medical", "Music", "Mystery", "Nature",
          "Romance", "Science-Fiction", "Sports", "Supernatural", "Thriller", "Travel", "War", "Western"]
TYPES = ["Scripted", "Animation", "Reality", "Talk Show", "Documentary", "Game Show", "News", "Sports", "Variety"]
_last_reset = 0


class LLMDown(Exception):
    pass


async def _ask(prompt, system, timeout):
    global _last_reset
    if time.time() - _last_reset > 60:         # re-probe endpoints (Qwen may have come up)
        from . import llmcfg
        await asyncio.to_thread(llmcfg.refresh)
        _last_reset = time.time()
    try:
        return await asyncio.wait_for(asyncio.to_thread(llm.ask_json, prompt, system, 800), timeout)
    except asyncio.TimeoutError:
        raise LLMDown(f"LLM didn't answer within {timeout}s")
    except Exception as e:
        raise LLMDown(f"LLM unavailable: {e}")


async def search(q, timeout=60):
    plan = await _ask(
        f"Request: {q!r}\n\nReturn JSON: {{\"queries\": [up to 8 TVmaze search strings: mostly exact titles of "
        f"real, well-known shows that fit (for 'camping anime' that would be 'Laid-Back Camp'), plus at most 2 "
        f"title keywords], \"genres\": [subset of {GENRES}], \"types\": [subset of {TYPES}], "
        f"\"year_from\": int or null, \"year_to\": int or null}}",
        "You turn a TV request into search parameters for the TVmaze API. Reply with JSON only.", timeout)
    queries = [str(x) for x in (plan.get("queries") or [])][:8]
    genres = set(plan.get("genres") or []) & set(GENRES)
    types = set(plan.get("types") or []) & set(TYPES)
    y0, y1 = plan.get("year_from"), plan.get("year_to")

    def fits(c):
        y = int(c["year"]) if c.get("year") else None
        if y and isinstance(y0, int) and y < y0 - 1:
            return False
        if y and isinstance(y1, int) and y > y1 + 1:
            return False
        if types and c.get("type") not in types:
            return False
        return True
    cands = {}
    res = await asyncio.gather(*(tvmaze.search(x) for x in queries), return_exceptions=True)
    for r in res:
        if isinstance(r, Exception):
            continue
        for s in r[:5]:
            c = tvmaze.card(s)
            if fits(c):
                cands[c["id"]] = dict(c, direct=True)       # a show the model named (or a title-word hit)
    # genre/era candidates from the popularity index (real shows only)
    if genres:
        for s in discover._index:
            if s["id"] in cands or s["weight"] < 70 or not fits(s):
                continue
            if genres & set(s.get("genres") or []):
                cands[s["id"]] = s
            if len(cands) >= 60:
                break
    if not cands:
        return dict(plan=plan, results=[])
    # shows the model named come first; genre filler (by popularity) only fills the remaining slots
    lst = sorted(cands.values(), key=lambda c: (not c.get("direct"), -(c.get("weight") or 0)))[:45]
    cands = {c["id"]: c for c in lst}
    ranked_ids = []
    try:
        brief = [dict(id=c["id"], name=c["name"], year=c["year"], genres=c["genres"], type=c.get("type"))
                 for c in lst]
        r = await _ask(f"Request: {q!r}\nCandidates: {json.dumps(brief)}\n\nReturn JSON {{\"ids\": [every "
                       f"candidate that reasonably fits the request, best first - usually 5 to 20]}}. Use only ids "
                       f"from the list.",
                       "You rank TV shows. Reply with JSON only.", timeout)
        ranked_ids = [i for i in r.get("ids", []) if i in cands]
    except LLMDown:
        pass
    # a show the model named by its exact title in the plan is a pick too (small models rank stingily)
    from difflib import SequenceMatcher
    def named(c):
        n = re.sub(r"[^a-z0-9]+", " ", c["name"].lower()).strip()
        return c.get("direct") and any(SequenceMatcher(None, n, re.sub(r"[^a-z0-9]+", " ", x.lower()).strip()).ratio() >= 0.85
                                       for x in queries)
    if ranked_ids or any(named(c) for c in lst):
        ranked_ids += [c["id"] for c in lst if c["id"] not in ranked_ids and named(c)]
    order = ranked_ids + [c["id"] for c in lst if c["id"] not in ranked_ids]     # lst is already direct-first
    out = []
    for i in order:
        c = dict(cands[i], llm_pick=i in ranked_ids)
        out.append(c)
    return dict(plan=plan, results=out, ranked=bool(ranked_ids))
