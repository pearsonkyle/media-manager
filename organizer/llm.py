"""Tiny OpenAI-compatible client for the local models. Answers are parsed as JSON."""
import hashlib, json, os, re, urllib.request
from pathlib import Path

CACHE = Path(os.environ.get("ORGANIZER_DATA", Path(__file__).resolve().parent)) / "out" / "llm-cache"

# Replaced at startup from config.toml [llm] endpoints (app/llmcfg.py); this is only the standalone default.
ENDPOINTS = [("http://127.0.0.1:1234/v1", "")]


def ask_json(prompt, system="Reply with JSON only.", max_tokens=4000):
    key = CACHE / (hashlib.sha256((system + prompt).encode()).hexdigest() + ".json")
    if key.exists():
        return json.loads(key.read_text())
    ans = _ask(prompt, system, max_tokens)
    CACHE.mkdir(parents=True, exist_ok=True)
    key.write_text(json.dumps(ans))
    return ans


REASONING_BUDGET = 3000
_up = {}


def _alive(base):
    """Quick reachability check, remembered per run, so a stopped Qwen costs ~2s once, not a timeout per call."""
    if base not in _up:
        try:
            urllib.request.urlopen(base + "/models", timeout=2)
            _up[base] = True
        except Exception:
            _up[base] = False
    return _up[base]


def _ask(prompt, system, max_tokens):
    last = None
    for base, model in [e for e in ENDPOINTS if _alive(e[0])]:
        try:
            # reasoning models (gemma4 on vLLM) think even when asked not to, and the thinking counts against
            # max_tokens: leave room for it so the answer isn't cut off (content would be None)
            body = {"model": model, "temperature": 0, "max_tokens": max_tokens + REASONING_BUDGET,
                    "reasoning_effort": "low",
                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                    "chat_template_kwargs": {"enable_thinking": False}}
            req = urllib.request.Request(base + "/chat/completions", json.dumps(body).encode(),
                                         {"Content-Type": "application/json"})
            out = json.load(urllib.request.urlopen(req, timeout=300))["choices"][0]["message"]["content"]
            if not out:
                raise RuntimeError(f"{model} returned no answer (reasoning used the whole token budget)")
            out = re.sub(r"<think>.*?</think>", "", out, flags=re.S)
            m = re.search(r"(\[.*\]|\{.*\})", out, re.S)
            return json.loads(m.group(1))
        except Exception as e:
            last = e
    raise RuntimeError(f"no model answered: {last}")
