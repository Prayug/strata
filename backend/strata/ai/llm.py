"""Provider-independent language-model access.

One small interface (`LLM.json` / `LLM.text`) with an adapter per provider: Anthropic (the
official SDK), OpenAI, OpenRouter, Google Gemini and a local Ollama server (plain HTTPS).
API keys are read server-side (OS keychain, protected file or environment) and never leave
the backend: they are not logged, not returned by any endpoint, not placed in prompts, and
any provider error message is scrubbed of them before it is shown.

A model here only ever produces *text or a JSON object*. It cannot execute code, query the
database or produce a financial result; everything it returns is validated by the caller.

Reliability
  * structured output: each adapter uses the provider's own JSON / JSON-schema output mode
    where it has one (Anthropic output_config.format, OpenAI and OpenRouter response_format,
    Gemini responseMimeType, Ollama format) and the reply is still validated by the caller
  * transient failures (timeouts, 429, 5xx) are retried with backoff; the timeout and the
    number of retries are settings
  * a call can be cancelled between attempts
  * token usage of every call is recorded (provider, model, purpose)
"""
from __future__ import annotations

import json
import math
import re
import time

import httpx

from strata.api.settings import get_secret, get_setting, redact
from strata.core import offline

PROVIDERS = {
    "anthropic": {"label": "Anthropic Claude", "secret": "ANTHROPIC_API_KEY", "default_model": "claude-opus-5-5"},
    "openai": {"label": "OpenAI", "secret": "OPENAI_API_KEY", "default_model": "gpt-4.1-mini"},
    "gemini": {"label": "Google Gemini", "secret": "GEMINI_API_KEY", "default_model": "gemini-2.5-flash"},
    "openrouter": {"label": "OpenRouter", "secret": "OPENROUTER_API_KEY", "default_model": "openai/gpt-4.1-mini"},
    "ollama": {"label": "Ollama (local)", "secret": None, "default_model": ""},
}
AUTO_ORDER = ["anthropic", "openai", "gemini", "openrouter"]


class LLMError(RuntimeError):
    """Any provider failure, with a message that is safe to show the user (never contains a key)."""

    def __init__(self, msg: str = ""):
        super().__init__(redact(str(msg)))


class NotAsked(LLMError, offline.Offline):
    """Offline mode: a model on another computer is not asked. The text is Strata's own, so it is not scrubbed as a provider's
    is: scrubbing looks up every stored key. (No full stop: other sentences put it in brackets.)"""

    def __init__(self, who: str):
        RuntimeError.__init__(self, offline.sentence(who, "was not asked").rstrip("."))


def _refuse_elsewhere(provider: str, url: str | None = None, model: str = "") -> None:
    """Offline mode: refused before the provider's key is looked up. A local server is asked, unless it stands on another
    computer or the model is one it only passes on (Ollama names those "...-cloud" or "...:cloud")."""
    if not offline.refused():
        return
    if provider in HOSTED:
        raise NotAsked(PROVIDERS[provider]["label"])
    if url is not None:
        from urllib.parse import urlsplit
        if not offline.here(urlsplit(url).hostname) or re.search(r"[:-]cloud$", model or ""):
            raise NotAsked("a model on another computer")


RETRYABLE = (408, 409, 425, 429, 500, 502, 503, 504, 529)


def _timeout(default: float) -> float:
    """Seconds allowed for one request: the setting when it holds a positive number, otherwise the default coded for the
    provider (a local model reading a long prompt needs longer than a hosted one). Settings: llm.timeout_seconds, 0 = unset."""
    try:
        v = float(get_setting("llm.timeout_seconds") or 0)
    except (TypeError, ValueError):
        v = 0.0
    return v if v > 0 else default


def _retries() -> int:
    try:
        return max(0, min(5, int(get_setting("llm.max_retries") if get_setting("llm.max_retries") is not None else 2)))
    except (TypeError, ValueError):
        return 2


def _ollama_context() -> int:
    """Context window asked of a local model, in tokens (Settings: llm.ollama.context_tokens)."""
    try:
        return max(2048, min(131072, int(get_setting("llm.ollama.context_tokens") or 12288)))
    except (TypeError, ValueError):
        return 12288


def record_usage(llm: "LLM", input_tokens, output_tokens) -> None:
    """Token usage of one call. Failing to record must never fail the call."""
    llm.last_usage = {"input_tokens": int(input_tokens or 0), "output_tokens": int(output_tokens or 0)}
    try:
        from strata.api import db
        db.add_usage(llm.provider, llm.model, getattr(llm, "purpose", "") or "", llm.last_usage["input_tokens"], llm.last_usage["output_tokens"])
    except Exception:  # noqa: BLE001
        pass


# ----------------------------------------------------------------------------- cost and the spending limit (V11)
# US dollars per million tokens (input, output): list prices as published by the provider when this was written (2026-11).
# They change; Settings can replace or add entries ("llm.prices": {"provider:model": [input, output]}). A hosted model that is
# not listed is costed at UNKNOWN_PRICE, on the high side, so that the limit cannot be passed by an unlisted model.
PRICES = {
    "anthropic:claude-fable-5-2": (8.0, 40.0), "anthropic:claude-opus-5-5": (4.0, 20.0), "anthropic:claude-opus-5": (5.0, 25.0),
    "anthropic:claude-sonnet-5-5": (2.0, 10.0), "anthropic:claude-sonnet-5": (2.0, 10.0), "anthropic:claude-haiku-5-5": (0.10, 0.50),
}
UNKNOWN_PRICE = (15.0, 75.0)
HOSTED = ("anthropic", "openai", "gemini", "openrouter")


PRICES_UNREADABLE = "the stored prices for hosted models (the setting llm.prices) could not be read"


def _custom_prices() -> tuple[dict | None, bool]:
    """(the stored table of prices, or None when none is stored; whether what is stored could be read).

    V11, after the evaluation. The setting llm.prices is {"provider:model": [input, output]}, stored as an object or as text
    that holds one. Nothing stored, empty or blank text, and null are no table. Anything else that is not an object cannot be
    read as a table: text Python's JSON parser does not accept (which includes JSON it refuses, such as an integer of
    thousands of digits or nesting too deep), and a list, a number, true or false, or text inside text. Most such settings
    used to be set aside without notice, and the listed prices were then used in place of the ones the user had stored."""
    custom = get_setting("llm.prices")
    if isinstance(custom, str):
        if not custom.strip():
            return None, True
        try:
            custom = json.loads(custom)
        except (ValueError, RecursionError):
            return None, False
    if custom is None:
        return None, True
    if isinstance(custom, dict):
        return custom, True
    return None, False


def price(provider: str, model: str) -> tuple[tuple[float, float], bool]:
    """((input, output) in US$ per million tokens, whether the price is known). A local model costs nothing per call.

    V11, after the evaluation: an entry of llm.prices is used only when it is a pair of prices that are both finite numbers of zero
    or more. Any other entry (NaN, infinity, a negative number, as numbers or as text, true or false, or not a pair) is not used,
    and the model is then a model without a usable price: it is costed, input and output each, at the larger of its listed price
    (if it is listed) and UNKNOWN_PRICE, so never below what it would cost without the entry, and spent_usd names it among the
    unpriced models. A NaN price used to make the amount spent NaN, which the guard's comparison let through; an unusable entry
    was then for a time set aside without notice. A model with no entry is priced at its listed price or, if it is not listed, at
    UNKNOWN_PRICE.

    When a table is stored and cannot be read at all (see _custom_prices), spent_usd gives no amount and spend_guard refuses
    every hosted call: what was spent cannot be worked out at prices nobody can read. price() itself then answers for every
    hosted model as for a model without a usable price, so that a cost shown beside a turn is never below the listed one."""
    if provider not in HOSTED:
        return (0.0, 0.0), True
    key = f"{provider}:{model}"
    table, readable = _custom_prices()
    if not readable or (table is not None and key in table):
        entry = table[key] if readable else None
        if isinstance(entry, (list, tuple)) and len(entry) == 2 and not any(isinstance(x, bool) for x in entry):
            try:
                a, b = float(entry[0]), float(entry[1])
                if math.isfinite(a) and math.isfinite(b) and a >= 0 and b >= 0:
                    return (a, b), True
            except (TypeError, ValueError, OverflowError):
                pass
        listed = PRICES.get(key, (0.0, 0.0))
        return (max(listed[0], UNKNOWN_PRICE[0]), max(listed[1], UNKNOWN_PRICE[1])), False
    if key in PRICES:
        return PRICES[key], True
    return UNKNOWN_PRICE, False


def cost_usd(provider: str, model: str, input_tokens, output_tokens) -> float:
    (pin, pout), _ = price(provider, model)
    return (int(input_tokens or 0) * pin + int(output_tokens or 0) * pout) / 1_000_000


def spend_limit() -> float:
    """US dollars of hosted-model use allowed in any 30 days (Settings: llm.spend_limit_usd). Zero, the default, allows none:
    a hosted model is paid for per call, and the amount is the user's to set.

    V11, after the evaluation: a value that is not a finite number (infinity, 1e999, NaN, as a number or as text) counts as no
    limit set, as does a negative one or one that is not a number at all: each gives 0, and every hosted call is refused. An
    infinite limit used to let every hosted call through while Settings, given it as null, said that no limit was set."""
    try:
        value = float(get_setting("llm.spend_limit_usd") or 0)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    return value if math.isfinite(value) and value > 0 else 0.0


def spent_usd(days: int = 30) -> dict:
    """Estimated spending on hosted models over the last `days` days, from the recorded token counts and the price table.

    "usd" is None when the record of use cannot be read (the database is locked, or any other error): the amount is then
    unknown, and spend_guard refuses every hosted call. (V11, after the evaluation: an unreadable record used to count as
    $0, which let hosted calls through.) A cost or total that is not a finite number of zero or more is treated the same way
    (V11, after the evaluation): it cannot be a true amount, and a NaN total used to let every hosted call through. "usd" is
    also None, with the error PRICES_UNREADABLE, when a table of prices is stored and cannot be read (V11, after the
    evaluation): the amount cannot be worked out at the prices the user stored. "limit" is the limit in whole cents, the same
    figure spend_guard compares with."""
    out = {"usd": None, "days": days, "limit": round(spend_limit(), 2), "unpriced_models": []}
    try:
        if not _custom_prices()[1]:
            out["error"] = PRICES_UNREADABLE
            return out
        from strata.api import db
        rows = db.usage_summary(days).get("rows") or []
        total, unknown = 0.0, []
        for r in rows:
            if r.get("provider") not in HOSTED:
                continue
            cost = cost_usd(r["provider"], r["model"], r.get("input_tokens"), r.get("output_tokens"))
            if not (math.isfinite(cost) and cost >= 0):
                raise ValueError(f"the cost of {r['provider']}:{r['model']} is not a finite amount of zero or more")
            total += cost
            if not price(r["provider"], r["model"])[1]:
                unknown.append(f"{r['provider']}:{r['model']}")
        if not (math.isfinite(total) and total >= 0):
            raise ValueError("the total is not a finite amount of zero or more")
    except Exception:  # noqa: BLE001
        out["error"] = "the record of hosted-model use could not be read"
        return out
    out["usd"], out["unpriced_models"] = round(total, 4), sorted(set(unknown))
    return out


def spend_guard(llm: "LLM") -> None:
    """Refuse a hosted call when no spending limit is set, the amount spent cannot be read, or the limit is used up. Called
    before every hosted request. The limit is compared in whole cents, as Settings shows it (V11, after the evaluation)."""
    if getattr(llm, "provider", "") not in HOSTED:
        return
    limit = round(spend_limit(), 2)
    label = PROVIDERS.get(llm.provider, {}).get("label", llm.provider)
    if limit <= 0:
        raise LLMError(f"no spending limit is set for hosted models, so {label} was not called (set one under Settings; a local model needs none)")
    spent = spent_usd()
    if spent.get("error") == PRICES_UNREADABLE:
        raise LLMError(f"{PRICES_UNREADABLE}, so the amount spent cannot be worked out and {label} was not called (correct or remove that setting; a local model needs no limit)")
    used = spent["usd"]
    # V11, after the evaluation: an amount that is not a finite number of zero or more is refused as unreadable too ("NaN >= limit"
    # is false, and a negative amount would leave room under any limit)
    if used is None or isinstance(used, bool) or not isinstance(used, (int, float)) or not math.isfinite(used) or used < 0:
        raise LLMError(f"the amount spent on hosted models in the last 30 days could not be read, so {label} was not called (a local model needs no limit)")
    if used >= limit:
        raise LLMError(f"the spending limit for hosted models is used up (about ${used:,.2f} of ${limit:,.2f} in the last 30 days), so {label} was not called")


def extract_json(text: str) -> dict:
    """First JSON object in a model reply (tolerates code fences and surrounding prose)."""
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", text).strip()
    try:
        v = json.loads(text)
        if isinstance(v, dict):
            return v
    except json.JSONDecodeError:
        pass
    start = text.find("{")
    while start != -1:
        depth, in_str, esc = 0, False, False
        for i in range(start, len(text)):
            ch = text[i]
            if in_str:
                esc = (ch == "\\") and not esc
                if ch == '"' and not esc:
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        v = json.loads(text[start:i + 1])
                        if isinstance(v, dict):
                            return v
                    except json.JSONDecodeError:
                        pass
                    break
        start = text.find("{", start + 1)
    raise LLMError("the model did not return a JSON object")


class LLM:
    provider = "base"
    model = ""
    purpose = "interpret"  # what the call is for (recorded with its token usage)
    cancel = None  # optional callable: return True to abandon the call before the next attempt
    last_usage: dict | None = None

    @property
    def name(self) -> str:
        return f"{self.provider}:{self.model}"

    def text(self, system: str, messages: list[dict], max_tokens: int = 1500) -> str:  # pragma: no cover - interface
        raise NotImplementedError

    def json(self, system: str, messages: list[dict], schema: dict | None = None, max_tokens: int = 4000) -> dict:
        return extract_json(self.text(system + "\n\nReply with a single JSON object and nothing else.", messages, max_tokens))


def _http(method: str, url: str, *, headers: dict, body: dict | None, timeout: float, provider: str, retries: int | None = None, cancel=None) -> dict:
    """One provider request with bounded retries. Timeouts, connection failures and
    transient statuses (429, 5xx) are retried with exponential backoff; anything else is
    reported at once. The error text never contains a credential."""
    attempts = (retries if retries is not None else _retries()) + 1
    last: LLMError | None = None
    for k in range(attempts):
        if cancel is not None and cancel():
            raise LLMError("cancelled")
        if k:
            time.sleep(min(8.0, 0.8 * (2 ** (k - 1))))
        try:
            r = httpx.request(method, url, headers=headers, timeout=timeout, **({"json": body} if body is not None else {}))
        except httpx.TimeoutException:
            last = LLMError(f"{provider} did not answer within {timeout:.0f}s")
            continue
        except httpx.HTTPError as e:
            last = LLMError(f"could not reach {provider}: {type(e).__name__}")
            continue
        if r.status_code >= 400:
            try:
                j = r.json()
                detail = (j.get("error") or {}).get("message") if isinstance(j.get("error"), dict) else j.get("error") or j.get("message")
            except Exception:  # noqa: BLE001
                detail = r.text[:200]
            hint = {401: "the API key was rejected", 403: "the API key lacks permission", 404: "model or endpoint not found", 429: "rate limited or out of quota"}.get(r.status_code, f"HTTP {r.status_code}")
            err = LLMError(f"{provider}: {hint}" + (f" ({str(detail)[:240]})" if detail else ""))
            err.status = r.status_code
            if r.status_code in RETRYABLE and k < attempts - 1:
                last = err
                continue
            raise err
        try:
            return r.json()
        except ValueError:
            raise LLMError(f"{provider} returned a non-JSON response") from None
    raise last or LLMError(f"{provider} request failed")


class OpenAICompat(LLM):
    """OpenAI chat-completions wire format (OpenAI and OpenRouter)."""

    def __init__(self, provider: str, base_url: str, key: str, model: str, timeout: float | None = None):
        self.provider, self.base_url, self.key, self.model, self.timeout = provider, base_url.rstrip("/"), key, model, timeout or _timeout(90)

    def _call(self, system, messages, max_tokens, fmt):
        spend_guard(self)
        body = {"model": self.model, "messages": [{"role": "system", "content": system}] + messages, "max_completion_tokens" if self.provider == "openai" else "max_tokens": max_tokens}
        if fmt is not None:
            body["response_format"] = fmt
        j = _http("POST", f"{self.base_url}/chat/completions", headers={"Authorization": f"Bearer {self.key}"}, body=body, timeout=self.timeout, provider=PROVIDERS[self.provider]["label"], cancel=self.cancel)
        u = j.get("usage") or {}
        record_usage(self, u.get("prompt_tokens"), u.get("completion_tokens"))
        try:
            return j["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError):
            raise LLMError(f"{self.provider} returned an unexpected response shape") from None

    def text(self, system, messages, max_tokens=1500):
        return self._call(system, messages, max_tokens, None)

    def json(self, system, messages, schema=None, max_tokens=4000):
        sys_ = system + "\n\nReply with a single JSON object and nothing else."
        if schema is not None:
            # the provider's JSON-schema output mode; models or routes without it fall back to plain JSON mode
            try:
                return extract_json(self._call(sys_, messages, max_tokens, {"type": "json_schema", "json_schema": {"name": "action", "schema": schema, "strict": False}}))
            except LLMError as e:
                if getattr(e, "status", None) not in (400, 404, 422):
                    raise
        return extract_json(self._call(sys_, messages, max_tokens, {"type": "json_object"}))


class Ollama(LLM):
    provider = "ollama"

    def __init__(self, url: str, model: str, timeout: float | None = None, context_tokens: int | None = None):
        self.url, self.model, self.timeout = url.rstrip("/"), model, timeout or _timeout(180)
        self.context_tokens = int(context_tokens or _ollama_context())

    def _call(self, system, messages, max_tokens, fmt):
        # the context is stated on every call. Left to the server it is the model's maximum (128k tokens for several current
        # models), which makes a 6 GB model occupy over 13 GB and answer in minutes on a 16 GB machine; one fixed size also
        # keeps the server from reloading the model between calls
        body = {"model": self.model, "stream": False, "messages": [{"role": "system", "content": system}] + messages,
                "options": {"temperature": 0, "num_predict": max_tokens, "num_ctx": self.context_tokens, **({"stop": list(self.stop)} if getattr(self, "stop", None) else {})}, "keep_alive": "30m"}
        if fmt is not None:
            body["format"] = fmt
        if re.match(r"(?:qwen3|deepseek-r1|qwq|magistral|cogito)", self.model or ""):
            body["think"] = False  # a reasoning model's thinking is spent before the JSON it is asked for; the reply is checked anyway
        j = _http("POST", f"{self.url}/api/chat", headers={}, body=body, timeout=self.timeout, provider="Ollama", retries=0, cancel=self.cancel)
        record_usage(self, j.get("prompt_eval_count"), j.get("eval_count"))
        return (j.get("message") or {}).get("content") or ""

    def text(self, system, messages, max_tokens=1500):
        return self._call(system, messages, max_tokens, None)

    def json(self, system, messages, schema=None, max_tokens=4000):
        sys_ = system + "\n\nReply with a single JSON object and nothing else."
        if schema is not None:
            try:  # Ollama accepts a JSON schema as `format`; older servers only know "json"
                return extract_json(self._call(sys_, messages, max_tokens, schema))
            except LLMError as e:
                if getattr(e, "status", None) not in (400, 404, 422):
                    raise
        return extract_json(self._call(sys_, messages, max_tokens, "json"))


class Gemini(LLM):
    provider = "gemini"

    def __init__(self, key: str, model: str, timeout: float | None = None):
        self.key, self.model, self.timeout = key, model, timeout or _timeout(90)

    def _call(self, system, messages, max_tokens, json_mode):
        spend_guard(self)
        contents = [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]} for m in messages]
        cfg = {"maxOutputTokens": max_tokens, "temperature": 0}
        if json_mode:
            cfg["responseMimeType"] = "application/json"
        j = _http("POST", f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent", headers={"x-goog-api-key": self.key},
                  body={"systemInstruction": {"parts": [{"text": system}]}, "contents": contents, "generationConfig": cfg}, timeout=self.timeout, provider="Google Gemini", cancel=self.cancel)
        u = j.get("usageMetadata") or {}
        record_usage(self, u.get("promptTokenCount"), u.get("candidatesTokenCount"))
        try:
            return "".join(p.get("text", "") for p in j["candidates"][0]["content"]["parts"])
        except (KeyError, IndexError, TypeError):
            reason = ((j.get("candidates") or [{}])[0] or {}).get("finishReason") or (j.get("promptFeedback") or {}).get("blockReason")
            raise LLMError(f"Gemini returned no text{' (' + str(reason) + ')' if reason else ''}") from None

    def text(self, system, messages, max_tokens=1500):
        return self._call(system, messages, max_tokens, False)

    def json(self, system, messages, schema=None, max_tokens=4000):
        return extract_json(self._call(system + "\n\nReply with a single JSON object and nothing else.", messages, max_tokens, True))


def anthropic_input_tokens(usage) -> int:
    """All the prompt tokens of one Anthropic response: uncached, read from the cache, and written to it."""
    return sum(int(getattr(usage, k, 0) or 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))


class Scripted(LLM):
    """A model for tests only: it answers from a script file instead of from a provider (strata.ai.toolchat._scripted). It is
    accepted only when the environment variable STRATA_SCRIPTED_LLM names the file, makes no network call and costs nothing."""
    provider = "scripted"

    def __init__(self, path: str):
        self.path, self.model = path, "script"

    def text(self, system, messages, max_tokens=1500):
        raise LLMError("the scripted test model answers only requests that offer tools")


class Anthropic(LLM):
    """Claude through the official SDK.

    Thinking is adaptive (the parameter is omitted) and depth is set with `output_config.effort`.
    Requests opt in to server-side refusal fallbacks (`fallbacks="default"`), so a declined
    request is retried on another Claude model inside the same call; a final refusal is
    reported as an error rather than read as an answer.
    """
    provider = "anthropic"
    FALLBACK_BETA = "server-side-fallback-2026-07-01"

    def __init__(self, key: str, model: str, timeout: float | None = None, effort: str = "medium"):
        import anthropic
        self._sdk = anthropic
        self.client = anthropic.Anthropic(api_key=key, timeout=timeout or _timeout(120), max_retries=_retries())
        self.model, self.effort = model, effort

    def _create(self, system, messages, max_tokens, schema):
        spend_guard(self)
        a = self._sdk
        if self.cancel is not None and self.cancel():
            raise LLMError("cancelled")
        out_cfg: dict = {"effort": self.effort}
        if schema is not None:
            out_cfg["format"] = {"type": "json_schema", "schema": schema}
        # the instructions and the worked examples are the same on every call (V9's reader sends about 3,000 tokens of them):
        # automatic prompt caching bills them at the cached rate after the first call of each few minutes
        cache = {"type": "ephemeral"}
        try:
            try:
                return self.client.beta.messages.create(model=self.model, max_tokens=max_tokens, system=system, messages=messages, output_config=out_cfg,
                                                        betas=[self.FALLBACK_BETA], fallbacks="default", cache_control=cache)
            except a.BadRequestError:
                # e.g. a schema the structured-output grammar cannot express, or a platform without
                # server-side fallbacks: retry as a plain request and validate the JSON ourselves
                return self.client.messages.create(model=self.model, max_tokens=max_tokens, system=system, messages=messages, output_config={"effort": self.effort}, cache_control=cache)
        except a.AuthenticationError:
            raise LLMError("Anthropic: the API key was rejected") from None
        except a.PermissionDeniedError:
            raise LLMError("Anthropic: the API key lacks permission for this model") from None
        except a.NotFoundError:
            raise LLMError(f"Anthropic: model {self.model!r} was not found") from None
        except a.RateLimitError:
            raise LLMError("Anthropic: rate limited or out of credit") from None
        except a.APIStatusError as e:
            raise LLMError(f"Anthropic: HTTP {e.status_code} ({str(getattr(e, 'message', ''))[:240]})") from None
        except a.APIConnectionError:
            raise LLMError("could not reach Anthropic") from None

    def _text_of(self, resp) -> str:
        u = getattr(resp, "usage", None)
        if u is not None:
            # input_tokens is only the part of the prompt that was neither read from nor written to the cache; every request
            # here asks for caching, so the cached parts must be counted too or the spending estimate is too low
            record_usage(self, anthropic_input_tokens(u), getattr(u, "output_tokens", 0))
        if getattr(resp, "stop_reason", None) == "refusal":
            cat = getattr(getattr(resp, "stop_details", None), "category", None)
            raise LLMError("Claude declined this request" + (f" ({cat})" if cat else ""))
        txt = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
        if getattr(resp, "stop_reason", None) == "max_tokens" and not txt.strip():
            raise LLMError("Claude ran out of output tokens before answering")
        return txt

    def text(self, system, messages, max_tokens=16000):
        return self._text_of(self._create(system, messages, max(max_tokens, 4000), None))

    def json(self, system, messages, schema=None, max_tokens=16000):
        return extract_json(self._text_of(self._create(system + "\n\nReply with a single JSON object and nothing else.", messages, max(max_tokens, 8000), schema)))


# ----------------------------------------------------------------------------- selection
def _model_for(provider: str) -> str:
    return str(get_setting(f"llm.model.{provider}") or PROVIDERS[provider]["default_model"])


def local_model_url(url: str) -> str:
    """The address of a model server on this machine or this network, or ValueError. The server itself makes requests to this
    address, so it must not be usable to reach somewhere else: only http(s), no credentials in the URL, and a host that is
    loopback, a private network address or the Docker host. Link-local addresses (cloud metadata services) are refused."""
    import ipaddress
    from urllib.parse import urlsplit
    u = urlsplit((url or "").strip())
    host = (u.hostname or "").lower()
    if u.scheme not in ("http", "https") or not host or u.username or u.password:
        raise ValueError("the local model address must be an http(s) URL with a host and no credentials in it")
    if host in ("localhost", "host.docker.internal") or host.endswith(".localhost") or host.endswith(".local"):
        return url.rstrip("/")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        raise ValueError(f"the local model address must be on this machine or this network; '{host}' is a public name") from None
    if ip.is_link_local or ip.is_multicast or ip.is_unspecified or not (ip.is_loopback or ip.is_private):
        raise ValueError(f"the local model address must be on this machine or a private network; {host} is not")
    return url.rstrip("/")


def ollama_models(url: str | None = None, timeout: float = 2.5) -> list[str]:
    try:
        url = local_model_url(url or str(get_setting("llm.ollama_url") or "http://127.0.0.1:11434"))
        _refuse_elsewhere("ollama", url)
    except (ValueError, NotAsked):
        return []
    try:
        r = httpx.get(f"{url}/api/tags", timeout=timeout)
        return [m["name"] for m in r.json().get("models", [])] if r.status_code == 200 else []
    except Exception:  # noqa: BLE001
        return []


def list_models(provider: str) -> list[str]:
    """Models the configured account can use, asked from the provider itself."""
    if provider not in PROVIDERS:
        raise LLMError(f"unknown provider {provider!r}")
    _refuse_elsewhere(provider)
    if provider == "ollama":
        return ollama_models()
    key = get_secret(PROVIDERS[provider]["secret"])
    label = PROVIDERS[provider]["label"]
    if provider == "openrouter":  # the catalogue is public
        j = _http("GET", "https://openrouter.ai/api/v1/models", headers={}, body=None, timeout=20, provider=label, retries=1)
        return sorted(m["id"] for m in j.get("data", []) if m.get("id"))
    if not key:
        raise LLMError(f"no API key is configured for {label}")
    if provider == "openai":
        j = _http("GET", "https://api.openai.com/v1/models", headers={"Authorization": f"Bearer {key}"}, body=None, timeout=20, provider=label, retries=1)
        ids = sorted(m["id"] for m in j.get("data", []) if m.get("id"))
        return [i for i in ids if re.match(r"(gpt-|o\d|chatgpt)", i) and not re.search(r"audio|realtime|tts|transcribe|image|embedding|moderation|search", i)] or ids
    if provider == "gemini":
        j = _http("GET", "https://generativelanguage.googleapis.com/v1beta/models", headers={"x-goog-api-key": key}, body=None, timeout=20, provider=label, retries=1)
        return sorted(m["name"].split("/", 1)[-1] for m in j.get("models", []) if "generateContent" in (m.get("supportedGenerationMethods") or []))
    import anthropic
    try:
        return [m.id for m in anthropic.Anthropic(api_key=key, timeout=20, max_retries=1).models.list(limit=100)]
    except anthropic.APIError as e:
        raise LLMError(f"Anthropic: could not list models ({type(e).__name__})") from None


def build(provider: str) -> LLM:
    if provider == "scripted":
        import os
        path = os.environ.get("STRATA_SCRIPTED_LLM", "").strip()
        if not path:
            raise LLMError("the scripted model is for tests only: start the server with STRATA_SCRIPTED_LLM naming a script file, or choose another model under Settings")
        return Scripted(path)
    if provider not in PROVIDERS:
        raise LLMError(f"unknown provider {provider!r}")
    _refuse_elsewhere(provider)
    if provider == "ollama":
        url = local_model_url(str(get_setting("llm.ollama_url") or "http://127.0.0.1:11434"))
        model = _model_for("ollama")
        _refuse_elsewhere(provider, url, model)
        if not model:
            found = ollama_models(url)
            if not found:
                raise LLMError(f"no Ollama server with a model was found at {url}")
            model = found[0]
            _refuse_elsewhere(provider, url, model)
        return Ollama(url, model)
    key = get_secret(PROVIDERS[provider]["secret"])
    if not key:
        raise LLMError(f"no API key is configured for {PROVIDERS[provider]['label']} (add one under Settings)")
    model = _model_for(provider)
    if provider == "anthropic":
        return Anthropic(key, model)
    if provider == "gemini":
        return Gemini(key, model)
    if provider == "openai":
        return OpenAICompat("openai", "https://api.openai.com/v1", key, model)
    return OpenAICompat("openrouter", "https://openrouter.ai/api/v1", key, model)


def active() -> LLM | None:
    """The model the AI Lab should use, or None for the offline interpreter.

    'auto' picks the first cloud provider with a key. A local Ollama model is only used when selected explicitly: it adds
    several seconds to every request and holds gigabytes of memory while loaded, which is the user's choice to make. Once
    selected it reads beside the built-in readers, not instead of them (see `Agent.interpret`).
    """
    choice = str(get_setting("llm.provider") or "auto")
    if choice == "offline":
        return None
    if choice == "auto":
        if offline.refused():
            return None  # no key is looked up to find a model that is not asked anyway: the built-in reader answers
        for p in AUTO_ORDER:
            if get_secret(PROVIDERS[p]["secret"]):
                return build(p)
        return None
    return build(choice)


def status() -> dict:
    """What the Settings page shows: which providers are usable, and which one is active. No secrets."""
    choice = str(get_setting("llm.provider") or "auto")
    out = {"choice": choice, "providers": [], "active": None, "error": None}
    out["spend"] = spent_usd()
    for p, info in PROVIDERS.items():
        ready = bool(get_secret(info["secret"])) if info["secret"] else None
        out["providers"].append({"id": p, "label": info["label"], "model": _model_for(p) or None, "default_model": info["default_model"], "configured": ready, "needs_key": bool(info["secret"])})
    try:
        m = active()
        out["active"] = m.name if m else None
    except LLMError as e:
        out["error"] = str(e)
    return out
