"""Bounded model availability probes for subscription accounts.

The probe deliberately sends one small chat-style request straight to the
provider. It does not reuse the OpenCode model-pool probe because that path
reads credentials from OpenCode's own configuration; subscription accounts keep
their key in this service and must be tested against the key that will actually
be used by the account.
"""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import httpx2

from .models import SubscriptionError, utc_now

PROBE_MAX_TOKENS = 256
PROBE_PROMPT = "Reply with OK."
PROBE_TIMEOUT_SECONDS = 30.0
PROBE_CONNECT_TIMEOUT_SECONDS = 5.0
PROBE_TEXT_LIMIT = 500
PROBE_ERROR_LIMIT = 800

PROTOCOL_PATHS = {
    "chat-completions": "/chat/completions",
    "responses": "/responses",
    "messages": "/messages",
}
OPENAI_MAX_TOKEN_FIELDS = ("max_tokens", "max_completion_tokens")
ANTHROPIC_THINKING_BUDGETS = {
    "minimal": 1024,
    "low": 2048,
    "medium": 4096,
    "high": 8192,
    "xhigh": 16384,
    "max": 24576,
}
REQUEST_ID_HEADERS = (
    "x-request-id",
    "request-id",
    "openai-request-id",
    "anthropic-request-id",
    "cf-ray",
    "x-amzn-requestid",
)


def _as_mapping(value: object) -> dict[str, Any] | None:
    return value if isinstance(value, dict) else None


def _as_int(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = int(value)
    return number if number >= 0 else None


def _text(value: object, limit: int = PROBE_TEXT_LIMIT) -> str:
    return str(value or "").strip()[:limit]


def _scrub(value: object, key: str) -> str:
    text = str(value or "")
    if key and key in text:
        text = text.replace(key, "••••")
    return text[:PROBE_ERROR_LIMIT]


def _provider_error(payload: object, key: str = "") -> dict[str, str] | None:
    root = _as_mapping(payload)
    if root is None:
        return None
    error = _as_mapping(root.get("error"))
    if error is None:
        # Anthropic success payloads use ``type: "message"`` at the root and
        # include content/usage; only treat a root object as an error when it
        # looks like an error envelope without a successful body.
        successful_body = any(
            name in root for name in ("choices", "content", "output", "usage")
        )
        if root.get("type") == "error" or (
            not successful_body
            and any(name in root for name in ("message", "detail", "code"))
        ):
            error = root
    if error is None:
        return None
    message = error.get("message") or error.get("detail") or error.get("msg")
    if not any(
        isinstance(value, str) and value.strip()
        for value in (message, error.get("type"), error.get("code"))
    ):
        return None
    return {
        "type": _text(error.get("type"), 120),
        "code": _text(error.get("code"), 120),
        "message": _scrub(message, key),
    }


def _retry_after(headers: httpx2.Headers) -> float | None:
    value = headers.get("retry-after")
    if not value:
        return None
    text = value.strip()
    try:
        seconds = float(text)
    except ValueError:
        try:
            moment = parsedate_to_datetime(text)
        except (TypeError, ValueError):
            return None
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=UTC)
        seconds = (moment - datetime.now(UTC)).total_seconds()
    return max(0.0, min(seconds, 600.0))


def _request_id(headers: httpx2.Headers) -> str | None:
    for name in REQUEST_ID_HEADERS:
        value = headers.get(name)
        if value:
            return _text(value, 200)
    return None


def _classify_error(status: int, payload: object) -> str:
    error = _provider_error(payload) or {}
    haystack = " ".join(
        str(error.get(name) or "") for name in ("type", "code", "message")
    ).lower()
    if status == 401:
        return "INVALID_KEY"
    if status == 429:
        return "RATE_LIMITED"
    if status == 404:
        return "MODEL_UNAVAILABLE"
    if status == 403:
        if any(word in haystack for word in ("credit", "quota", "upgrade", "billing", "exhaust")):
            return "QUOTA_EXHAUSTED"
        if any(word in haystack for word in ("model", "not available", "no access")):
            return "MODEL_UNAVAILABLE"
        return "FORBIDDEN"
    if status in {400, 422}:
        if any(
            phrase in haystack
            for phrase in ("model_not_found", "model not found", "unsupported model", "model unavailable")
        ):
            return "MODEL_UNAVAILABLE"
        return "INVALID_REQUEST"
    return f"HTTP_{status}"


def _extract_chat_text(payload: object) -> tuple[str, str | None]:
    root = _as_mapping(payload) or {}
    choices = root.get("choices")
    if not isinstance(choices, list) or not choices:
        return "", None
    choice = _as_mapping(choices[0]) or {}
    message = _as_mapping(choice.get("message")) or {}
    content = message.get("content")
    parts: list[str] = []
    if isinstance(content, str):
        parts.append(content)
    elif isinstance(content, list):
        for part in content:
            item = _as_mapping(part)
            if item and isinstance(item.get("text"), str):
                parts.append(item["text"])
    refusal = message.get("refusal")
    if isinstance(refusal, str) and refusal.strip():
        parts.append(refusal)
    finish = choice.get("finish_reason")
    return "\n".join(item for item in parts if item).strip(), (
        str(finish) if finish else None
    )


def _extract_responses_text(payload: object) -> tuple[str, str | None]:
    root = _as_mapping(payload) or {}
    direct = root.get("output_text")
    if isinstance(direct, str) and direct.strip():
        status = root.get("status")
        return direct, str(status) if status else None
    output = root.get("output")
    parts: list[str] = []
    if isinstance(output, list):
        for item in output:
            block = _as_mapping(item)
            if not block:
                continue
            content = block.get("content")
            if isinstance(content, str):
                parts.append(content)
                continue
            if not isinstance(content, list):
                continue
            for part in content:
                entry = _as_mapping(part)
                if entry and isinstance(entry.get("text"), str):
                    parts.append(entry["text"])
    status = root.get("status")
    if not status:
        details = _as_mapping(root.get("incomplete_details")) or {}
        status = details.get("reason")
    return "\n".join(item for item in parts if item).strip(), (
        str(status) if status else None
    )


def _extract_messages_text(payload: object) -> tuple[str, str | None]:
    root = _as_mapping(payload) or {}
    content = root.get("content")
    parts: list[str] = []
    if isinstance(content, list):
        for part in content:
            entry = _as_mapping(part)
            if entry and entry.get("type") in {None, "text"}:
                text = entry.get("text")
                if isinstance(text, str):
                    parts.append(text)
    stop = root.get("stop_reason")
    return "\n".join(item for item in parts if item).strip(), (
        str(stop) if stop else None
    )


def _usage(payload: object, protocol: str) -> dict[str, int | None]:
    root = _as_mapping(payload) or {}
    usage = _as_mapping(root.get("usage")) or {}
    if protocol == "chat-completions":
        input_tokens = _as_int(usage.get("prompt_tokens"))
        output_tokens = _as_int(usage.get("completion_tokens"))
        details = _as_mapping(usage.get("completion_tokens_details")) or {}
        reasoning = _as_int(details.get("reasoning_tokens"))
        if reasoning is None:
            reasoning = _as_int(usage.get("reasoning_tokens"))
    elif protocol == "responses":
        input_tokens = _as_int(usage.get("input_tokens"))
        output_tokens = _as_int(usage.get("output_tokens"))
        details = _as_mapping(usage.get("output_tokens_details")) or {}
        reasoning = _as_int(details.get("reasoning_tokens"))
    else:
        input_tokens = _as_int(usage.get("input_tokens"))
        output_tokens = _as_int(usage.get("output_tokens"))
        reasoning = _as_int(usage.get("reasoning_tokens"))
    return {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "reasoning_tokens": reasoning,
    }


def _variant_body(
    protocol: str, variant: str, variant_style: str, body: dict[str, Any]
) -> dict[str, Any]:
    if not variant:
        return body
    if variant == "none":
        if protocol == "chat-completions":
            body["reasoning_effort"] = "none"
        elif protocol == "responses":
            body["reasoning"] = {"effort": "none"}
        return body
    if protocol == "chat-completions":
        body["reasoning_effort"] = variant
    elif protocol == "responses":
        body["reasoning"] = {"effort": variant}
    elif variant_style == "adaptive":
        # Current Anthropic-compatible endpoints use adaptive thinking plus an
        # effort knob; older models still need the enabled/budget form below.
        body["thinking"] = {"type": "adaptive"}
        body["output_config"] = {"effort": variant}
    else:
        budget = ANTHROPIC_THINKING_BUDGETS.get(variant)
        if budget is not None:
            body["thinking"] = {"type": "enabled", "budget_tokens": budget}
            body["max_tokens"] = max(
                int(body.get("max_tokens") or PROBE_MAX_TOKENS), budget + 512
            )
    return body


def _request_body(
    protocol: str,
    model_id: str,
    variant: str,
    *,
    variant_style: str = "",
    max_tokens_field: str | None = None,
) -> dict[str, Any]:
    if protocol == "chat-completions":
        field = max_tokens_field or "max_tokens"
        body: dict[str, Any] = {
            "model": model_id,
            "messages": [{"role": "user", "content": PROBE_PROMPT}],
            "stream": False,
            field: PROBE_MAX_TOKENS,
        }
    elif protocol == "responses":
        body = {
            "model": model_id,
            "input": PROBE_PROMPT,
            "max_output_tokens": PROBE_MAX_TOKENS,
        }
    else:
        body = {
            "model": model_id,
            "max_tokens": PROBE_MAX_TOKENS,
            "messages": [{"role": "user", "content": PROBE_PROMPT}],
        }
    return _variant_body(protocol, variant, variant_style, body)


def _headers(
    provider: str, protocol: str, key: str, session_id: str
) -> dict[str, str]:
    headers = {
        "Accept": "application/json",
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "User-Agent": "ai-ecom-crawler-model-health/0.1",
    }
    if provider == "opencode-go":
        # Go routes requests by conversation; a stable per-probe value keeps
        # retries on the same route and satisfies the documented header.
        headers["x-opencode-session"] = session_id
    if protocol == "messages":
        headers["anthropic-version"] = "2023-06-01"
    return headers


def _attempts_for(
    protocol: str, variant: str
) -> list[dict[str, Any]]:
    """Build bounded fallback attempts.

    Provider schemas differ on the token-limit field, and some compatible
    endpoints reject reasoning parameters. Each fallback is recorded so the
    detail panel can show exactly which request produced the verdict.
    """
    if protocol == "chat-completions":
        attempts = [
            {
                "protocol": protocol,
                "max_tokens_field": field,
                "variant": variant,
                "variant_style": "",
            }
            for field in OPENAI_MAX_TOKEN_FIELDS
        ]
        if variant:
            attempts.extend(
                {
                    "protocol": protocol,
                    "max_tokens_field": field,
                    "variant": "",
                    "variant_style": "",
                }
                for field in OPENAI_MAX_TOKEN_FIELDS
            )
        return attempts
    if protocol == "messages":
        attempts = [
            {
                "protocol": protocol,
                "max_tokens_field": None,
                "variant": variant,
                "variant_style": "adaptive" if variant else "",
            }
        ]
        if variant:
            attempts.append(
                {
                    "protocol": protocol,
                    "max_tokens_field": None,
                    "variant": variant,
                    "variant_style": "budget",
                }
            )
            attempts.append(
                {
                    "protocol": protocol,
                    "max_tokens_field": None,
                    "variant": "",
                    "variant_style": "",
                }
            )
        return attempts
    attempts = [
        {
            "protocol": protocol,
            "max_tokens_field": None,
            "variant": variant,
            "variant_style": "",
        }
    ]
    if variant:
        attempts.append(
            {
                "protocol": protocol,
                "max_tokens_field": None,
                "variant": "",
                "variant_style": "",
            }
        )
    return attempts


def _transport_error(
    code: str, message: str, started: float, variant: str = "", protocol: str = ""
) -> dict[str, Any]:
    return {
        "status": "failed",
        "code": code,
        "checked_at": utc_now(),
        "latency_ms": max(0, round((time.monotonic() - started) * 1000)),
        "protocol": protocol,
        "http_status": None,
        "request_id": None,
        "provider_error": None,
        "attempts": [],
        "usage": None,
        "output_text": "",
        "finish_reason": None,
        "variant": variant,
        "variant_style": "",
        "variant_applied": False,
        "variant_note": None,
        "error": _text(message),
    }


def probe_model(
    *,
    provider: str,
    key: str,
    model: dict[str, Any],
    variant: str = "",
) -> dict[str, Any]:
    """Send one bounded request and return a detailed health result."""
    target = _as_mapping(model.get("_probe"))
    if target is None:
        raise SubscriptionError("model_unsupported", "该模型暂不支持测试")
    protocol = str(target.get("protocol") or "")
    base_url = str(target.get("base_url") or "").rstrip("/")
    path = PROTOCOL_PATHS.get(protocol)
    model_id = str(model.get("id") or "").strip()
    if not base_url or not path or not model_id:
        raise SubscriptionError("model_unsupported", "模型缺少可用的测试目标")

    attempts = _attempts_for(protocol, variant)
    started = time.monotonic()
    session_id = uuid.uuid4().hex
    attempt_results: list[dict[str, Any]] = []
    last: dict[str, Any] | None = None
    variant_note: str | None = None
    variant_fallback_used = False

    timeout = httpx2.Timeout(
        PROBE_TIMEOUT_SECONDS, connect=PROBE_CONNECT_TIMEOUT_SECONDS
    )
    with httpx2.Client(timeout=timeout, follow_redirects=False) as client:
        for index, attempt in enumerate(attempts):
            attempt_variant = str(attempt.get("variant") or "")
            attempt_style = str(attempt.get("variant_style") or "")
            field = attempt.get("max_tokens_field")
            body = _request_body(
                protocol,
                model_id,
                attempt_variant,
                variant_style=attempt_style,
                max_tokens_field=field if isinstance(field, str) else None,
            )
            attempt_started = time.monotonic()
            try:
                response = client.post(
                    f"{base_url}{path}",
                    headers=_headers(provider, protocol, key, session_id),
                    json=body,
                )
            except httpx2.TimeoutException:
                attempt_results.append(
                    {
                        **attempt,
                        "status": "failed",
                        "code": "TIMEOUT",
                        "http_status": None,
                        "latency_ms": round((time.monotonic() - attempt_started) * 1000),
                    }
                )
                last = _transport_error(
                    "TIMEOUT", "模型请求超时", started, variant, protocol
                )
                last["attempts"] = attempt_results
                return last
            except (httpx2.HTTPError, OSError) as exc:
                attempt_results.append(
                    {
                        **attempt,
                        "status": "failed",
                        "code": "CONNECTION_ERROR",
                        "http_status": None,
                        "latency_ms": round((time.monotonic() - attempt_started) * 1000),
                    }
                )
                last = _transport_error(
                    "CONNECTION_ERROR",
                    f"连接失败：{type(exc).__name__}",
                    started,
                    variant,
                    protocol,
                )
                last["attempts"] = attempt_results
                return last

            latency_ms = round((time.monotonic() - attempt_started) * 1000)
            try:
                payload: object = response.json()
            except ValueError:
                payload = None
            status = response.status_code
            provider_error = _provider_error(payload, key)
            request_id = _request_id(response.headers)
            usage = _usage(payload, protocol) if payload is not None else None
            if protocol == "chat-completions":
                output_text, finish_reason = _extract_chat_text(payload)
            elif protocol == "responses":
                output_text, finish_reason = _extract_responses_text(payload)
            else:
                output_text, finish_reason = _extract_messages_text(payload)

            if 200 <= status < 300 and provider_error is None:
                activity = bool(output_text.strip()) or bool(
                    usage
                    and ((usage.get("output_tokens") or 0) + (usage.get("reasoning_tokens") or 0))
                )
                code = None if activity else "NO_OUTPUT"
                attempt_results.append(
                    {
                        **attempt,
                        "status": "ok" if activity else "failed",
                        "code": code,
                        "http_status": status,
                        "request_id": request_id,
                        "latency_ms": latency_ms,
                    }
                )
                last = {
                    "status": "ok" if activity else "failed",
                    "code": code,
                    "checked_at": utc_now(),
                    "latency_ms": max(0, round((time.monotonic() - started) * 1000)),
                    "protocol": protocol,
                    "http_status": status,
                    "request_id": request_id,
                    "provider_error": None,
                    "attempts": list(attempt_results),
                    "usage": usage,
                    "output_text": _scrub(_text(output_text), key),
                    "finish_reason": finish_reason,
                    "variant": attempt_variant,
                    "variant_style": attempt_style,
                    "variant_applied": bool(attempt_variant),
                    "variant_note": variant_note,
                    "error": None,
                }
                if activity:
                    return last
                # A 2xx with no activity is a real failure, not a schema
                # mismatch; do not spend more requests on fallback shapes.
                return last

            code = "PROVIDER_ERROR" if 200 <= status < 300 else _classify_error(status, payload)
            attempt_results.append(
                {
                    **attempt,
                    "status": "failed",
                    "code": code,
                    "http_status": status,
                    "request_id": request_id,
                    "provider_error": provider_error,
                    "latency_ms": latency_ms,
                }
            )
            last = {
                "status": "failed",
                "code": code,
                "checked_at": utc_now(),
                "latency_ms": max(0, round((time.monotonic() - started) * 1000)),
                "protocol": protocol,
                "http_status": status,
                "request_id": request_id,
                "provider_error": provider_error,
                "attempts": list(attempt_results),
                "usage": usage,
                "output_text": _scrub(_text(output_text), key),
                "finish_reason": finish_reason,
                "variant": attempt_variant,
                "variant_style": attempt_style,
                "variant_applied": bool(attempt_variant),
                "variant_note": variant_note,
                "error": _text((provider_error or {}).get("message") or ""),
                "retry_after": _retry_after(response.headers) if status == 429 else None,
            }
            retryable = status in {400, 422}
            if not retryable or index + 1 >= len(attempts):
                break
            if attempt_variant and not attempts[index + 1].get("variant"):
                variant_note = "供应商拒绝了思考档位参数，本次只验证默认档位"
                variant_fallback_used = True
            continue

    if last is None:
        last = _transport_error(
            "CONNECTION_ERROR", "没有发出模型请求", started, variant, protocol
        )
    if variant_fallback_used:
        last["variant_note"] = variant_note
    return last
