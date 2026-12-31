"""A free AI model reads the web pages. Any one of these is enough; the lab uses whichever is set and working.

    GEMINI_API_KEY   free key from https://aistudio.google.com/apikey
    GROQ_API_KEY     free key from https://console.groq.com/keys
    LAB_OLLAMA=true  a model on this PC through Ollama (no key, no limits, needs a strong PC)

Model names are not written down here on purpose: companies retire them. The lab asks each service what it offers today
and picks the best free one. Keys go in Backend/engine/.env, are sent only to their own service and are never printed.
Only the text of public web pages is sent: no account, trade or balance.
"""
import json
import os
import re
import time
from pathlib import Path

import requests

SERVICES = {
    "Gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_API_KEY", 7),
    "Groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY", 45),        # the free plan allows few words a minute
    "Ollama": ("http://127.0.0.1:11434/v1", None, 0),
}
NOT_CHAT = re.compile(r"image|audio|tts|live|embed|vision|whisper|guard|robotics|native|orpheus|computer|safeguard|preview", re.I)


ENV = Path(__file__).resolve().parents[2] / ".env"              # Backend/engine/.env
FROM_FILE = ("GEMINI_API_KEY", "GROQ_API_KEY", "TAVILY_API_KEY", "LAB_OLLAMA", "LAB_GEMINI_MODEL", "LAB_GROQ_MODEL")
_read = None


def refresh():
    """Take over AI settings added to .env while TradeForge was already running. Only these names, never logged."""
    global _read
    try:
        changed = ENV.stat().st_mtime
        if changed == _read:
            return
        from dotenv import dotenv_values
        found = dotenv_values(ENV, encoding="utf-8-sig")
    except (OSError, ImportError, UnicodeDecodeError):
        return
    _read = changed
    for name in FROM_FILE:
        if (found.get(name) or "").strip():
            os.environ[name] = found[name].strip()


class NoAI(RuntimeError):
    """No AI service can be used right now. The message is safe to show."""


def services():
    refresh()
    out = []
    for name, (_, env, _) in SERVICES.items():
        if (os.getenv("LAB_OLLAMA", "").lower() in ("1", "true", "yes")) if env is None else os.getenv(env, "").strip():
            out.append(name)
    return out


def rank(name, ids):
    """Best models first, judged by their names only."""
    ids = [i.removeprefix("models/") for i in ids if not NOT_CHAT.search(i)]
    want = os.getenv(f"LAB_{name.upper()}_MODEL", "").strip()
    if name == "Gemini":                                                   # newest Flash first: Flash is the free family
        def key(i):
            m = re.fullmatch(r"gemini-(\d+(?:\.\d+)?)-flash(-lite)?", i)
            return (float(m[1]), m[2] is None) if m else None
        ids = sorted((i for i in ids if key(i)), key=key, reverse=True)
    else:                                                                  # biggest first: "120b" before "20b"
        def size(i):
            m = re.findall(r"(\d+(?:\.\d+)?)b\b", i.lower())
            return max(map(float, m)) if m else 0
        ids = sorted(ids, key=size, reverse=True)
    return ([want] if want else []) + [i for i in ids if i != want][:4]


class Reader:
    def __init__(self, sleep=time.sleep, clock=time.monotonic):
        self.sleep, self.clock, self.last, self.models, self.out, self.used = sleep, clock, {}, {}, {}, None

    def _headers(self, name):
        env = SERVICES[name][1]
        return {"Authorization": f"Bearer {os.getenv(env, '').strip()}"} if env else {}

    def _models(self, name):
        if name not in self.models:
            r = requests.get(SERVICES[name][0] + "/models", headers=self._headers(name), timeout=30)
            if r.status_code in (400, 401, 403):
                raise NoAI("the key was refused")
            r.raise_for_status()
            self.models[name] = rank(name, [m["id"] for m in r.json().get("data", [])])
            if not self.models[name]:
                raise NoAI("it offers no usable model")
        return self.models[name]

    def _post(self, name, model, messages):
        wait = self.last.get(name, -1e9) + SERVICES[name][2] - self.clock()
        if wait > 0:
            self.sleep(wait)
        self.last[name] = self.clock()
        return requests.post(SERVICES[name][0] + "/chat/completions", headers=self._headers(name), timeout=300,
                             json={"model": model, "messages": messages, "temperature": 0.1, "max_tokens": 3000,
                                   "response_format": {"type": "json_object"}})

    def ask(self, messages):
        """The model's answer as a dict. Tries every model of every service before giving up."""
        why = {}
        for name in services():
            if name in self.out:
                continue
            try:
                for model in list(self._models(name)):
                    r = self._post(name, model, messages)
                    if r.status_code == 429:                               # too fast: wait once as asked, then try again
                        try:
                            pause = float(r.headers.get("retry-after", 60))
                        except ValueError:
                            pause = 60.0
                        if pause <= 120:
                            self.sleep(pause)
                            r = self._post(name, model, messages)
                    if r.status_code in (401, 403):
                        raise NoAI("the key was refused")
                    if r.status_code != 200:                               # retired, busy or used up for today: next model
                        why[name] = f"error {r.status_code} from {model}"
                        self.models[name] = [m for m in self.models[name] if m != model]
                        continue
                    self.used = f"{name} {model}"
                    got = to_json((r.json()["choices"][0]["message"].get("content") or ""))
                    if got is None:
                        why[name] = "the answer wasn't readable"
                        continue
                    return got
                self.out[name] = why.get(name, "no model answered")
            except NoAI as e:
                self.out[name] = str(e)
            except (requests.RequestException, KeyError, IndexError, ValueError, TypeError) as e:
                self.out[name] = "it could not be reached" if isinstance(e, requests.RequestException) else "it sent an odd answer"
        if not services():
            raise NoAI("No AI key is set. Add a free GEMINI_API_KEY or GROQ_API_KEY to Backend/engine/.env")
        raise NoAI("No AI service answered: " + "; ".join(f"{n}: {self.out.get(n, why.get(n, 'no answer'))}" for n in services()))


def to_json(text):
    """The first complete JSON object in the text, or None."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    at = text.find("{")
    while at >= 0:
        try:
            x, _ = json.JSONDecoder().raw_decode(text[at:])
            return x if isinstance(x, dict) else None
        except ValueError:
            at = text.find("{", at + 1)
    return None
