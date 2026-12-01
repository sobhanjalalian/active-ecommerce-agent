"""Language-model client used by the agent (optional; off unless configured in `.env`).

Two wire formats, standard library only (no SDK to install):
  anthropic   Anthropic Messages API (Claude)
  ollama      a local Ollama server, native /api/chat (tool calling is more reliable there than on its /v1 URL)
  openai      any OpenAI-compatible chat API: OpenAI, OpenRouter, or a local Ollama server
              (LLM_BASE_URL=http://localhost:11434/v1) as the spare.

Settings (environment or `.env`):
  LLM_PROVIDER     off | anthropic | openai                 (default off)
  LLM_API_KEY      the key (ANTHROPIC_API_KEY / OPENAI_API_KEY are read too)
  LLM_MODEL        model name                               (default per provider)
  LLM_BASE_URL     API address for the openai format        (default https://api.openai.com/v1)
  LLM_MODE         live | fresh | replay                    (default live)
  LLM_FALLBACK_MODELS  comma list tried in order when the model is overloaded or unreachable
  LLM_LOCAL_MODEL  last resort: a local Ollama model used when every cloud model failed (e.g. gemma4:e4b)
  LLM_LOCAL_URL    Ollama address (default http://localhost:11434)
  LLM_NUM_CTX      context window for Ollama (default 16384)
  LLM_THINK        off (default) | default: for Ollama thinking models, `off` skips the slow thinking phase
  LLM_TIMEOUT      seconds per request                      (default 90)
  LLM_MAX_CASES    cases per agent run sent to the model    (default 5)
  LLM_MAX_STEPS    tool steps per case                      (default 8)
  LLM_MAX_CALLS    model requests per agent run (cost cap)  (default 60)

Every answer is saved under results/llm_cache/ keyed by the exact request (model + messages + tools).
  live    an identical request is answered from the saved copy (free, same text), otherwise the API is called
  fresh   always call the API (and overwrite the saved copy)
  replay  never call the API; answers only from saved copies, so a demo runs with no network
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

try:                                    # reads .env, same as the rest of the application
    from app.config import _load_dotenv  # noqa: F401  (import has the side effect)
except Exception:                       # pragma: no cover - core can run without app/
    pass

ROOT = Path(__file__).resolve().parents[1]
CACHE_DIR = ROOT / "results" / "llm_cache"

DEFAULT_MODEL = {"anthropic": "claude-sonnet-5-5", "openai": "gpt-4o-mini", "ollama": "gemma4:e4b"}


class LLMError(Exception):
    """The model could not be used (no key, network, refused, budget). The caller falls back to rules.
    `retriable` = overloaded / timed out / connection lost: another model may still answer."""

    def __init__(self, msg: str = "", retriable: bool = False):
        super().__init__(msg)
        self.retriable = retriable


@dataclass
class Settings:
    provider: str = "off"
    api_key: str = ""
    model: str = ""
    base_url: str = ""
    mode: str = "live"
    timeout: float = 60.0
    max_cases: int = 5
    max_steps: int = 8
    max_calls: int = 60
    fallbacks: tuple = ()
    local_model: str = ""
    local_url: str = "http://localhost:11434"
    num_ctx: int = 16384
    think: str = "off"

    @property
    def enabled(self) -> bool:
        if self.provider not in ("anthropic", "openai", "ollama"):
            return False
        return self.mode == "replay" or bool(self.api_key) or self._local() or self.provider == "ollama"

    def _local(self) -> bool:
        return "localhost" in self.base_url or "127.0.0.1" in self.base_url

    def public(self) -> dict:
        """What the panel may show: never the key."""
        return {"provider": self.provider, "model": self.model, "mode": self.mode, "enabled": self.enabled,
                "base_url": self.base_url if self.provider == "openai" else "",
                "key_set": bool(self.api_key), "fallbacks": list(self.fallbacks), "local_model": self.local_model,
                "max_cases": self.max_cases, "max_steps": self.max_steps,
                "max_calls": self.max_calls}


def _int(name, default):
    try:
        return int(os.environ.get(name, "") or default)
    except ValueError:
        return default


def settings() -> Settings:
    """Read at call time, so a changed .env or a test's monkeypatch takes effect without a restart."""
    e = lambda k, d="": os.environ.get(k, d).strip()  # noqa: E731
    p = e("LLM_PROVIDER", "off").lower()
    key = e("LLM_API_KEY") or (e("ANTHROPIC_API_KEY") if p == "anthropic" else e("OPENAI_API_KEY") if p == "openai" else "")
    try:
        timeout = float(e("LLM_TIMEOUT") or 90)
    except ValueError:
        timeout = 90.0
    return Settings(provider=p, api_key=key, model=e("LLM_MODEL") or DEFAULT_MODEL.get(p, ""),
                    base_url=(e("LLM_BASE_URL") or ("http://localhost:11434" if p == "ollama" else "https://api.openai.com/v1")).rstrip("/"),
                    mode=e("LLM_MODE", "live").lower() or "live", timeout=timeout,
                    max_cases=_int("LLM_MAX_CASES", 5), max_steps=_int("LLM_MAX_STEPS", 8),
                    max_calls=_int("LLM_MAX_CALLS", 60),
                    fallbacks=tuple(m.strip() for m in e("LLM_FALLBACK_MODELS").split(",") if m.strip()),
                    local_model=e("LLM_LOCAL_MODEL"),
                    local_url=(e("LLM_LOCAL_URL") or "http://localhost:11434").rstrip("/"),
                    num_ctx=_int("LLM_NUM_CTX", 16384), think=(e("LLM_THINK") or "off").lower())


# ---------------------------------------------------------------- neutral message format
# {"role": "user", "content": str}
# {"role": "assistant", "content": str, "tool_calls": [{"id", "name", "args"}]}
# {"role": "tool", "tool_call_id": str, "name": str, "content": str}
# tools: [{"name", "description", "parameters": <JSON schema>}]


@dataclass
class Reply:
    text: str = ""
    tool_calls: list = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    ms: float = 0.0
    cached: bool = False


class Client:
    """One client per agent run: counts requests and tokens and enforces LLM_MAX_CALLS."""

    def __init__(self, s: Settings | None = None, transport=None):
        self.s = s or settings()
        self.calls = 0
        self.used_model = self.s.model
        self.input_tokens = 0
        self.output_tokens = 0
        self.transport = transport or _http_post       # tests pass a fake transport

    @property
    def tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    def chat(self, system: str, messages: list[dict], tools: list[dict] | None = None,
             max_tokens: int = 1500) -> Reply:
        s = self.s
        if not s.enabled:
            raise LLMError("مدل زبانی تنظیم نشده است (LLM_PROVIDER یا کلید).")
        if self.calls >= s.max_calls:
            raise LLMError(f"سقف {s.max_calls} درخواست به مدل در این اجرا پر شد.")
        t0 = time.perf_counter()
        raw, cached, last, used = None, False, None, s
        cands = [dataclasses.replace(s, model=m) for m in [s.model, *[m for m in s.fallbacks if m != s.model]]]
        if s.local_model and not (s.provider == "ollama" and s.model == s.local_model):
            cands.append(dataclasses.replace(s, provider="ollama", model=s.local_model, base_url=s.local_url,
                                             timeout=max(s.timeout, 300.0)))
        for c in cands:
            url, headers, body = _BUILD[c.provider](c, system, messages, tools or [], max_tokens)
            key = hashlib.sha256(json.dumps([c.provider, url, body], ensure_ascii=False, sort_keys=True)
                                 .encode("utf-8")).hexdigest()[:32]
            path = CACHE_DIR / f"{key}.json"
            if s.mode in ("replay", "live") and path.exists():
                raw, cached, used = json.loads(path.read_text(encoding="utf-8")), True, c
                break
            if s.mode == "replay":
                last = LLMError("جواب ضبط‌شده‌ای برای این درخواست نیست (حالت replay).")
                continue
            try:
                raw = self.transport(url, headers, body, c.timeout)
            except LLMError as e:
                last = e
                if e.retriable:
                    continue                      # overloaded / unreachable: try the next model
                raise
            used = c
            try:
                CACHE_DIR.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
            except OSError:
                pass
            break
        if raw is None:
            raise last or LLMError("سرویس مدل جواب نداد.")
        self.used_model = f"{used.provider}:{used.model}"
        self.calls += 0 if cached else 1
        r = _PARSE[used.provider](raw)
        r.ms, r.cached = round((time.perf_counter() - t0) * 1000, 1), cached
        self.input_tokens += r.input_tokens
        self.output_tokens += r.output_tokens
        return r


def _http_post(url: str, headers: dict, body: dict, timeout: float) -> dict:
    """POST JSON; up to 4 tries (waits 3, 6, 12 s) on rate limit / overloaded / network errors.
    System proxy settings are honoured."""
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    tries = 4
    for attempt in range(tries):
        req = urllib.request.Request(url, data=data, method="POST",
                                     headers={"content-type": "application/json", **headers})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:300]
            if e.code in (401, 403):
                raise LLMError(f"کلید API پذیرفته نشد ({e.code}). {detail}") from None
            if e.code in (429, 500, 502, 503, 504, 529) and attempt < tries - 1:
                time.sleep(3 * 2 ** attempt)
                continue
            raise LLMError(f"سرویس مدل خطای {e.code} داد. {detail}",
                           retriable=e.code in (404, 429, 500, 502, 503, 504, 529)) from None
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            if attempt < tries - 1:
                time.sleep(2 * (attempt + 1))
                continue
            raise LLMError(f"اتصال به سرویس مدل برقرار نشد: {e}", retriable=True) from None
    raise LLMError("سرویس مدل جواب نداد.")


# ---------------------------------------------------------------- Anthropic Messages API

def _anthropic_request(s: Settings, system, messages, tools, max_tokens):
    out: list[dict] = []
    for m in messages:
        if m["role"] == "user":
            out.append({"role": "user", "content": m["content"]})
        elif m["role"] == "assistant":
            blocks = [{"type": "text", "text": m["content"]}] if m.get("content") else []
            blocks += [{"type": "tool_use", "id": c["id"], "name": c["name"], "input": c["args"]}
                       for c in m.get("tool_calls", [])]
            out.append({"role": "assistant", "content": blocks})
        else:                                   # tool results go back as one user turn
            block = {"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": m["content"]}
            if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list):
                out[-1]["content"].append(block)
            else:
                out.append({"role": "user", "content": [block]})
    body = {"model": s.model, "max_tokens": max_tokens, "system": system, "messages": out}
    if tools:
        body["tools"] = [{"name": t["name"], "description": t["description"], "input_schema": t["parameters"]}
                         for t in tools]
    headers = {"x-api-key": s.api_key, "anthropic-version": "2023-06-01"}
    return "https://api.anthropic.com/v1/messages", headers, body


def _anthropic_parse(raw: dict) -> Reply:
    if raw.get("type") == "error":
        raise LLMError(f"خطای سرویس مدل: {raw.get('error')}")
    r = Reply()
    for b in raw.get("content", []):
        if b.get("type") == "text":
            r.text += b.get("text", "")
        elif b.get("type") == "tool_use":
            r.tool_calls.append({"id": b["id"], "name": b["name"], "args": b.get("input") or {}})
    u = raw.get("usage") or {}
    r.input_tokens, r.output_tokens = int(u.get("input_tokens", 0)), int(u.get("output_tokens", 0))
    return r


# ---------------------------------------------------------------- OpenAI-compatible chat API

def _openai_request(s: Settings, system, messages, tools, max_tokens):
    out: list[dict] = [{"role": "system", "content": system}]
    for m in messages:
        if m["role"] == "assistant":
            x = {"role": "assistant", "content": m.get("content") or None}
            if m.get("tool_calls"):
                # the provider's own tool-call object is sent back unchanged when we have it (Gemini 3 needs the
                # thought signature it carries); otherwise it is rebuilt from the neutral format
                x["tool_calls"] = [c.get("raw") or {"id": c["id"], "type": "function",
                                                    "function": {"name": c["name"], "arguments": json.dumps(c["args"], ensure_ascii=False)}}
                                   for c in m["tool_calls"]]
            out.append(x)
        elif m["role"] == "tool":
            out.append({"role": "tool", "tool_call_id": m["tool_call_id"], "content": m["content"]})
        else:
            out.append({"role": "user", "content": m["content"]})
    body = {"model": s.model, "max_tokens": max_tokens, "messages": out}
    if tools:
        body["tools"] = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                           "parameters": t["parameters"]}} for t in tools]
    headers = {"authorization": f"Bearer {s.api_key}"} if s.api_key else {}
    return f"{s.base_url}/chat/completions", headers, body


def _openai_parse(raw: dict) -> Reply:
    if "error" in raw:
        raise LLMError(f"خطای سرویس مدل: {raw['error']}")
    msg = (raw.get("choices") or [{}])[0].get("message") or {}
    r = Reply(text=msg.get("content") or "")
    for c in msg.get("tool_calls") or []:
        try:
            args = json.loads(c["function"].get("arguments") or "{}")
        except json.JSONDecodeError:
            args = {"_unparsed": c["function"].get("arguments")}
        r.tool_calls.append({"id": c.get("id") or c["function"]["name"], "name": c["function"]["name"], "args": args,
                             "raw": c})
    u = raw.get("usage") or {}
    r.input_tokens, r.output_tokens = int(u.get("prompt_tokens", 0)), int(u.get("completion_tokens", 0))
    return r


# ---------------------------------------------------------------- Ollama native API (/api/chat)

def _ollama_request(s: Settings, system, messages, tools, max_tokens):
    out: list[dict] = [{"role": "system", "content": system}]
    for m in messages:
        if m["role"] == "assistant":
            x = {"role": "assistant", "content": m.get("content") or ""}
            if m.get("tool_calls"):
                x["tool_calls"] = [{"function": {"name": c["name"], "arguments": c["args"]}} for c in m["tool_calls"]]
            out.append(x)
        elif m["role"] == "tool":
            out.append({"role": "tool", "tool_name": m.get("name", ""), "content": m["content"]})
        else:
            out.append({"role": "user", "content": m["content"]})
    body = {"model": s.model, "messages": out, "stream": False, "keep_alive": "30m",
            "options": {"num_ctx": s.num_ctx, "num_predict": max_tokens, "temperature": 0}}
    if s.think == "off":
        body["think"] = False
    if tools:
        body["tools"] = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                           "parameters": t["parameters"]}} for t in tools]
    return f"{s.base_url}/api/chat", {}, body


def _ollama_parse(raw: dict) -> Reply:
    if raw.get("error"):
        raise LLMError(f"خطای Ollama: {raw['error']}")
    msg = raw.get("message") or {}
    r = Reply(text=msg.get("content") or "")
    for i, c in enumerate(msg.get("tool_calls") or []):
        f = c.get("function") or {}
        args = f.get("arguments") or {}
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                args = {"_unparsed": args}
        r.tool_calls.append({"id": c.get("id") or f"call_{i}", "name": f.get("name", ""), "args": args})
    r.input_tokens, r.output_tokens = int(raw.get("prompt_eval_count") or 0), int(raw.get("eval_count") or 0)
    return r


_BUILD = {"anthropic": _anthropic_request, "openai": _openai_request, "ollama": _ollama_request}
_PARSE = {"anthropic": _anthropic_parse, "openai": _openai_parse, "ollama": _ollama_parse}
