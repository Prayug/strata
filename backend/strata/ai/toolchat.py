"""Tool calling through the provider layer (V11).

`chat(llm, system, turns, tools)` sends one request that offers the model a set of typed tools and returns what the model
said and which tools it wants called. It works on the adapters of `strata.ai.llm` (the same keys, addresses, retries, usage
record and spending limit) and adds nothing of its own to how a provider is reached.

The transcript is provider-neutral, a list of turns:

    {"role": "user", "content": "..."}
    {"role": "assistant", "content": "...", "tool_calls": [{"id", "name", "arguments": {...}}], "raw": <as the provider sent it>}
    {"role": "tool", "id": "<the call's id>", "name": "<tool>", "content": "<result as text>", "is_error": False}

`ChatReply.turn()` gives the assistant turn to append. `raw` is the provider's own assistant message and is sent back
unchanged where the provider needs that (Claude's thinking blocks, Gemini's thought signatures).

What has been checked against a real server: Ollama (qwen3:8b and granite3.3:8b, 2026-12-04). The Anthropic adapter follows
the SDK's documented manual loop; the OpenAI-compatible and Gemini adapters follow the public wire formats. None of the
three hosted paths has been run against its provider from this code: no key was configured when it was written.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field

from strata.ai import llm as L
from strata.ai.llm import LLMError
from strata.api.settings import get_setting

GRANITE_TOOL_LINE = ("You are a helpful assistant with access to the following tools. When a tool is required to answer the user's query, "
                     "respond only with <|tool_call|> followed by a JSON list of tools used.")
THINKERS = r"(?:qwen3|deepseek-r1|qwq|magistral|cogito)"


@dataclass
class ChatReply:
    text: str = ""
    tool_calls: list = field(default_factory=list)  # [{"id": str, "name": str, "arguments": dict}]
    raw: object = None  # the provider's own assistant message (JSON-serialisable), for replay
    usage: dict = field(default_factory=dict)  # {"input_tokens", "output_tokens"}
    stop: str = "end"  # tool_calls | end | length | refusal
    seconds: float = 0.0
    thinking: str = ""
    again: str = ""  # why the request was sent a second time, when it was

    def turn(self) -> dict:
        return {"role": "assistant", "content": self.text, "tool_calls": list(self.tool_calls), "raw": self.raw}


_TOOL_CAPABLE: dict[tuple[str, str], bool] = {}  # (server address, model) -> whether Ollama says the model can use tools


def supports_tools(llm) -> bool:
    """Can this model be given tools? A hosted adapter always can. A local model can only if its server lists `tools` among the
    model's capabilities (gemma3, for one, answers a request with tools with an HTTP 400); the server is asked once per model."""
    if not isinstance(llm, L.LLM) or getattr(llm, "provider", "") not in _CHAT:
        return False
    if llm.provider != "ollama":
        return True
    key = (str(getattr(llm, "url", "")), str(llm.model or ""))
    if key not in _TOOL_CAPABLE:
        caps = _ollama_capabilities(*key)
        if caps is None:
            return False  # the server did not answer: not remembered, so that it is asked again once it is up
        _TOOL_CAPABLE[key] = "tools" in caps
    return _TOOL_CAPABLE[key]


def _ollama_capabilities(url: str, model: str) -> list[str] | None:
    import httpx
    try:
        r = httpx.post(f"{url}/api/show", json={"model": model}, timeout=5.0)
        if r.status_code != 200:
            return None
        caps = r.json().get("capabilities")
        return [str(c) for c in caps] if isinstance(caps, list) else []
    except Exception:  # noqa: BLE001
        return None


def chat_timeout(llm) -> float:
    """Seconds allowed for one tool-planning request. A local model reading a long tool list on a laptop needs minutes, not
    the 90 seconds that suit a short JSON reply (Settings: llm.agent.timeout_seconds)."""
    try:
        v = float(get_setting("llm.agent.timeout_seconds") or 0)
    except (TypeError, ValueError):
        v = 0
    return v if v > 0 else (300.0 if getattr(llm, "provider", "") == "ollama" else 180.0)


def _args(v) -> dict:
    """A tool call's arguments as an object. Some servers send a JSON string, and a small model sometimes sends none."""
    if isinstance(v, dict):
        return v
    if isinstance(v, str) and v.strip():
        try:
            j = json.loads(v)
            return j if isinstance(j, dict) else {"_value": j}
        except json.JSONDecodeError:
            return {"_unparsed": v}
    return {}


# ----------------------------------------------------------------------------- Ollama (checked against a real server)
def _ollama(llm, system: str, turns: list[dict], tools: list[dict], max_tokens: int) -> ChatReply:
    model = llm.model or ""
    sys_ = system + ("\n\n" + GRANITE_TOOL_LINE if re.match(r"granite", model) and tools else "")
    msgs: list[dict] = [{"role": "system", "content": sys_}]
    for t in turns:
        if t["role"] == "user":
            msgs.append({"role": "user", "content": t["content"]})
        elif t["role"] == "assistant":
            calls = t.get("tool_calls") or []
            if calls:
                # the chat templates of the models tested drop the calls of an assistant message that also carries text
                msgs.append({"role": "assistant", "content": "", "tool_calls": [{"function": {"name": c["name"], "arguments": c["arguments"]}} for c in calls]})
            else:
                msgs.append({"role": "assistant", "content": t.get("content") or ""})
        else:
            msgs.append({"role": "tool", "tool_name": t["name"], "content": t["content"]})
    body = {"model": model, "stream": False, "messages": msgs, "keep_alive": "30m",
            "options": {"temperature": 0, "num_predict": max_tokens, "num_ctx": int(getattr(llm, "agent_context_tokens", 0) or llm.context_tokens)}}
    if tools:
        body["tools"] = [{"type": "function", "function": {"name": x["name"], "description": x["description"], "parameters": x["parameters"]}} for x in tools]
    thinker = bool(re.match(THINKERS, model))
    if thinker:
        body["think"] = bool(getattr(llm, "think", False))
    t0 = time.monotonic()
    j = L._http("POST", f"{llm.url}/api/chat", headers={}, body=body, timeout=chat_timeout(llm), provider="Ollama", retries=0, cancel=llm.cancel)
    L.record_usage(llm, j.get("prompt_eval_count"), j.get("eval_count"))
    usage = dict(llm.last_usage or {})
    m = j.get("message") or {}
    again = ""
    if (thinker and not body["think"] and tools and not (m.get("content") or "").strip() and not m.get("tool_calls")
            and j.get("done_reason") != "length" and int(j.get("eval_count") or 0) > 1):
        # A reasoning model told not to reason sometimes does so anyway, and the server then returns none of what it wrote:
        # an empty message after a few hundred generated tokens (seen with qwen3:8b on Ollama 0.40 right after a long tool
        # result). Asked the same thing with its reasoning on, it answers. Once, and only when nothing at all came back.
        body["think"] = True
        j = L._http("POST", f"{llm.url}/api/chat", headers={}, body=body, timeout=chat_timeout(llm), provider="Ollama", retries=0, cancel=llm.cancel)
        L.record_usage(llm, j.get("prompt_eval_count"), j.get("eval_count"))
        usage = {k: int(usage.get(k) or 0) + int((llm.last_usage or {}).get(k) or 0) for k in ("input_tokens", "output_tokens")}
        m = j.get("message") or {}
        again = "the model's first reply came back empty; it was asked again with its reasoning turned on"
    calls = []
    for i, c in enumerate(m.get("tool_calls") or []):
        fn = c.get("function") or {}
        if fn.get("name"):
            calls.append({"id": str(c.get("id") or f"call_{i}"), "name": str(fn["name"]), "arguments": _args(fn.get("arguments"))})
    stop = "tool_calls" if calls else ("length" if j.get("done_reason") == "length" else "end")
    return ChatReply(text=m.get("content") or "", tool_calls=calls, raw=None, usage=usage, stop=stop, seconds=time.monotonic() - t0, thinking=m.get("thinking") or "", again=again)


# ----------------------------------------------------------------------------- OpenAI chat-completions format
def _openai(llm, system: str, turns: list[dict], tools: list[dict], max_tokens: int) -> ChatReply:
    L.spend_guard(llm)
    msgs: list[dict] = [{"role": "system", "content": system}]
    for t in turns:
        if t["role"] == "user":
            msgs.append({"role": "user", "content": t["content"]})
        elif t["role"] == "assistant":
            m: dict = {"role": "assistant", "content": t.get("content") or None}
            if t.get("tool_calls"):
                m["tool_calls"] = [{"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": json.dumps(c["arguments"])}} for c in t["tool_calls"]]
            msgs.append(m)
        else:
            msgs.append({"role": "tool", "tool_call_id": t["id"], "content": t["content"]})
    body = {"model": llm.model, "messages": msgs, "max_completion_tokens" if llm.provider == "openai" else "max_tokens": max_tokens}
    if tools:
        body["tools"] = [{"type": "function", "function": {"name": x["name"], "description": x["description"], "parameters": x["parameters"]}} for x in tools]
    t0 = time.monotonic()
    j = L._http("POST", f"{llm.base_url}/chat/completions", headers={"Authorization": f"Bearer {llm.key}"}, body=body, timeout=chat_timeout(llm), provider=L.PROVIDERS[llm.provider]["label"], cancel=llm.cancel)
    u = j.get("usage") or {}
    L.record_usage(llm, u.get("prompt_tokens"), u.get("completion_tokens"))
    try:
        ch = j["choices"][0]
        m = ch["message"]
    except (KeyError, IndexError, TypeError):
        raise LLMError(f"{llm.provider} returned an unexpected response shape") from None
    calls = [{"id": str(c.get("id") or f"call_{i}"), "name": str((c.get("function") or {}).get("name") or ""), "arguments": _args((c.get("function") or {}).get("arguments"))}
             for i, c in enumerate(m.get("tool_calls") or []) if (c.get("function") or {}).get("name")]
    fin = ch.get("finish_reason")
    stop = "tool_calls" if calls else ("length" if fin == "length" else "refusal" if fin == "content_filter" else "end")
    return ChatReply(text=m.get("content") or "", tool_calls=calls, raw=None, usage=dict(llm.last_usage or {}), stop=stop, seconds=time.monotonic() - t0)


# ----------------------------------------------------------------------------- Gemini
def gemini_schema(schema: dict, defs: dict | None = None, depth: int = 0) -> dict:
    """A JSON Schema reduced to what Gemini's function declarations take: references written out (a recursive type becomes a
    plain object below the sixth level), no `additionalProperties`, `title` or `default`, `const` as a one-value `enum`,
    `oneOf` as `anyOf`, and a nullable type as `nullable`. The reply is validated against the full schema by the caller."""
    defs = defs if defs is not None else (schema.get("$defs") or schema.get("definitions") or {})
    if "$ref" in schema:
        name = schema["$ref"].rsplit("/", 1)[-1]
        if depth >= 6 or name not in defs:
            return {"type": "object"}
        return gemini_schema(defs[name], defs, depth + 1)
    out: dict = {}
    for k, v in schema.items():
        if k in ("$defs", "definitions", "additionalProperties", "title", "default", "discriminator", "examples", "$schema"):
            continue
        if k == "const":
            out["enum"] = [v]
        elif k in ("oneOf", "anyOf", "allOf"):
            alts = [gemini_schema(a, defs, depth + 1) for a in v if a.get("type") != "null"]
            if any(a.get("type") == "null" for a in v):
                out["nullable"] = True
            if len(alts) == 1:
                out.update(alts[0])
            elif alts:
                out["anyOf"] = alts
        elif k == "type" and isinstance(v, list):
            kinds = [x for x in v if x != "null"]
            out["type"] = kinds[0] if kinds else "string"
            if "null" in v:
                out["nullable"] = True
        elif k == "properties":
            out["properties"] = {n: gemini_schema(p, defs, depth + 1) for n, p in v.items()}
        elif k in ("items", "prefixItems"):
            out["items"] = gemini_schema(v if isinstance(v, dict) else (v[0] if v else {}), defs, depth + 1)
        else:
            out[k] = v
    return out


def _gemini(llm, system: str, turns: list[dict], tools: list[dict], max_tokens: int) -> ChatReply:
    L.spend_guard(llm)
    contents: list[dict] = []
    for t in turns:
        if t["role"] == "user":
            contents.append({"role": "user", "parts": [{"text": t["content"]}]})
        elif t["role"] == "assistant":
            if t.get("raw"):
                contents.append(t["raw"])  # as returned, so a thought signature stays attached to its call
            else:
                parts = ([{"text": t["content"]}] if t.get("content") else []) + [{"functionCall": {"name": c["name"], "args": c["arguments"]}} for c in t.get("tool_calls") or []]
                contents.append({"role": "model", "parts": parts or [{"text": ""}]})
        else:
            part = {"functionResponse": {"name": t["name"], "response": {"result": t["content"]}}}
            if contents and contents[-1]["role"] == "user" and any("functionResponse" in p for p in contents[-1]["parts"]):
                contents[-1]["parts"].append(part)
            else:
                contents.append({"role": "user", "parts": [part]})
    body = {"systemInstruction": {"parts": [{"text": system}]}, "contents": contents, "generationConfig": {"maxOutputTokens": max_tokens, "temperature": 0}}
    if tools:
        body["tools"] = [{"functionDeclarations": [{"name": x["name"], "description": x["description"], "parameters": gemini_schema(x["parameters"])} for x in tools]}]
    t0 = time.monotonic()
    j = L._http("POST", f"https://generativelanguage.googleapis.com/v1beta/models/{llm.model}:generateContent", headers={"x-goog-api-key": llm.key}, body=body, timeout=chat_timeout(llm), provider="Google Gemini", cancel=llm.cancel)
    u = j.get("usageMetadata") or {}
    L.record_usage(llm, u.get("promptTokenCount"), u.get("candidatesTokenCount"))
    try:
        cand = j["candidates"][0]
        content = cand["content"]
        parts = content.get("parts") or []
    except (KeyError, IndexError, TypeError):
        reason = ((j.get("candidates") or [{}])[0] or {}).get("finishReason") or (j.get("promptFeedback") or {}).get("blockReason")
        raise LLMError(f"Gemini returned no content{' (' + str(reason) + ')' if reason else ''}") from None
    calls = [{"id": str((p["functionCall"].get("id")) or f"call_{i}"), "name": str(p["functionCall"].get("name") or ""), "arguments": _args(p["functionCall"].get("args"))}
             for i, p in enumerate(parts) if isinstance(p.get("functionCall"), dict) and p["functionCall"].get("name")]
    fin = cand.get("finishReason")
    stop = "tool_calls" if calls else ("length" if fin == "MAX_TOKENS" else "refusal" if fin in ("SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST") else "end")
    return ChatReply(text="".join(p.get("text", "") for p in parts if not p.get("thought")), tool_calls=calls, raw=content, usage=dict(llm.last_usage or {}), stop=stop, seconds=time.monotonic() - t0)


# ----------------------------------------------------------------------------- Anthropic (the SDK's manual tool loop)
def _anthropic(llm, system: str, turns: list[dict], tools: list[dict], max_tokens: int) -> ChatReply:
    L.spend_guard(llm)
    a = llm._sdk
    msgs: list[dict] = []
    results: list[dict] = []

    def flush(extra_text: str | None = None) -> None:
        # every result of one assistant turn goes back in ONE user message; text typed after them rides in the same message
        nonlocal results
        if results or extra_text is not None:
            content = list(results) + ([{"type": "text", "text": extra_text}] if extra_text is not None else [])
            msgs.append({"role": "user", "content": content if results else (extra_text or "")})
            results = []

    for t in turns:
        if t["role"] == "tool":
            r = {"type": "tool_result", "tool_use_id": t["id"], "content": t["content"]}
            if t.get("is_error"):
                r["is_error"] = True
            results.append(r)
        elif t["role"] == "user":
            flush(t["content"])
        else:
            flush()
            if t.get("raw"):
                msgs.append({"role": "assistant", "content": t["raw"]})  # unchanged: thinking blocks are only valid as sent
            else:
                blocks = ([{"type": "text", "text": t["content"]}] if t.get("content") else []) + [{"type": "tool_use", "id": c["id"], "name": c["name"], "input": c["arguments"]} for c in t.get("tool_calls") or []]
                msgs.append({"role": "assistant", "content": blocks or [{"type": "text", "text": "."}]})
    flush()
    if llm.cancel is not None and llm.cancel():
        raise LLMError("cancelled")
    kw = dict(model=llm.model, max_tokens=max(max_tokens, 16000), system=system, messages=msgs, output_config={"effort": llm.effort}, cache_control={"type": "ephemeral"})
    if tools:
        kw["tools"] = [{"name": x["name"], "description": x["description"], "input_schema": x["parameters"]} for x in tools]
    t0 = time.monotonic()
    try:
        # the client was built with the short timeout of one JSON reply; a tool-planning request is allowed chat_timeout()
        resp = llm.client.messages.create(**kw, timeout=chat_timeout(llm))
    except a.AuthenticationError:
        raise LLMError("Anthropic: the API key was rejected") from None
    except a.PermissionDeniedError:
        raise LLMError("Anthropic: the API key lacks permission for this model") from None
    except a.NotFoundError:
        raise LLMError(f"Anthropic: model {llm.model!r} was not found") from None
    except a.RateLimitError:
        raise LLMError("Anthropic: rate limited or out of credit") from None
    except a.APIStatusError as e:
        raise LLMError(f"Anthropic: HTTP {e.status_code} ({str(getattr(e, 'message', ''))[:240]})") from None
    except a.APIConnectionError:
        raise LLMError("could not reach Anthropic") from None
    u = getattr(resp, "usage", None)
    # input_tokens is only the part of the prompt that was neither read from nor written to the cache
    L.record_usage(llm, L.anthropic_input_tokens(u) if u is not None else 0, getattr(u, "output_tokens", 0) if u is not None else 0)
    raw = [b.model_dump(mode="json", exclude_none=True) if hasattr(b, "model_dump") else b for b in (resp.content or [])]
    calls = [{"id": str(b.get("id")), "name": str(b.get("name")), "arguments": _args(b.get("input"))} for b in raw if b.get("type") == "tool_use"]
    sr = getattr(resp, "stop_reason", None)
    stop = "refusal" if sr == "refusal" else "tool_calls" if calls else "length" if sr in ("max_tokens", "model_context_window_exceeded") else "end"
    return ChatReply(text="".join(b.get("text", "") for b in raw if b.get("type") == "text"), tool_calls=calls, raw=raw, usage=dict(llm.last_usage or {}), stop=stop, seconds=time.monotonic() - t0)


# ----------------------------------------------------------------------------- the scripted model (tests only)
RESULT_ID = re.compile(r'"result_id"\s*:\s*"([0-9a-f]{12})"')
RUN_TOOLS = ("run_study", "run_backtest", "run_waiting_plan")


def _last_result(turns: list[dict]) -> str | None:
    """The result id of the latest run of this turn (after the latest user message)."""
    found = None
    for t in turns:
        if t["role"] == "user":
            found = None
        elif t["role"] == "tool" and t.get("name") in RUN_TOOLS:
            m = RESULT_ID.search(t.get("content") or "")
            if m:
                found = m.group(1)
    return found


def _fill(v, rid: str | None):
    if isinstance(v, str):
        return v.replace("$LAST_RESULT", rid) if rid and "$LAST_RESULT" in v else v
    if isinstance(v, list):
        return [_fill(x, rid) for x in v]
    if isinstance(v, dict):
        return {k: _fill(x, rid) for k, x in v.items()}
    return v


def _scripted(llm, system: str, turns: list[dict], tools: list[dict], max_tokens: int) -> ChatReply:
    """The step of the script that answers this request. The file is read afresh every time: a test may rewrite it while the
    server runs. Script: {"turns": [{"when": text the latest user message contains, "steps": [{"text", "tool_calls": [...]}]}]}."""
    t0 = time.monotonic()
    try:
        script = json.loads(open(llm.path, encoding="utf-8").read())
    except OSError:
        raise LLMError(f"the script file of the scripted test model cannot be read ({llm.path})") from None
    except ValueError:
        raise LLMError("the script file of the scripted test model is not valid JSON") from None
    last = max((i for i, t in enumerate(turns) if t["role"] == "user" and not t.get("nudge")), default=-1)  # the user's message, not a note of the loop
    said = str(turns[last]["content"] if last >= 0 else "").lower()
    step_no = sum(1 for t in turns[last + 1:] if t["role"] == "assistant")
    entry = next((e for e in (script.get("turns") or []) if isinstance(e, dict) and str(e.get("when", "")).lower() in said), None)
    llm.last_usage = {"input_tokens": 0, "output_tokens": 0}
    if entry is None:
        return ChatReply(text="(no script for this message)", usage=dict(llm.last_usage), seconds=time.monotonic() - t0)
    steps = entry.get("steps") or []
    if step_no >= len(steps):
        return ChatReply(text="(the script has no further step)", usage=dict(llm.last_usage), seconds=time.monotonic() - t0)
    step, rid = steps[step_no] or {}, _last_result(turns)
    calls = [{"id": f"call_{step_no}_{i}", "name": str(c.get("name") or ""), "arguments": _fill(c.get("arguments") or {}, rid)}
             for i, c in enumerate(step.get("tool_calls") or []) if isinstance(c, dict)]
    return ChatReply(text=str(step.get("text") or ""), tool_calls=calls, usage=dict(llm.last_usage), stop="tool_calls" if calls else "end", seconds=time.monotonic() - t0)


_CHAT = {"ollama": _ollama, "openai": _openai, "openrouter": _openai, "gemini": _gemini, "anthropic": _anthropic, "scripted": _scripted}


def chat(llm, system: str, turns: list[dict], tools: list[dict], max_tokens: int = 4000) -> ChatReply:
    """One request offering `tools` ([{"name", "description", "parameters": <JSON Schema>}]). Raises LLMError."""
    fn = _CHAT.get(getattr(llm, "provider", ""))
    if fn is None:
        raise LLMError(f"{getattr(llm, 'name', 'this model')} cannot be given tools")
    return fn(llm, system, turns, tools, max_tokens)
