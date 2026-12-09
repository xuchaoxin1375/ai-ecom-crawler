"""Provider definitions, validation and response parsers for subscription usage."""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

PROVIDER_OPENCODE_GO = "opencode-go"
PROVIDER_COMMANDCODE_GOAT = "commandcode-goat"

PROVIDERS: tuple[dict[str, Any], ...] = (
    {
        "id": PROVIDER_OPENCODE_GO,
        "label": "OpenCode Go",
        "description": "5 小时、每周、每月三个滚动窗口。",
        "docs_url": "https://opencode.ai/docs/go",
        "windows": [
            {"key": "five_hour", "label": "5 小时"},
            {"key": "weekly", "label": "本周"},
            {"key": "monthly", "label": "本月"},
        ],
    },
    {
        "id": PROVIDER_COMMANDCODE_GOAT,
        "label": "CommandCode GOAT",
        "description": "5 小时、每周滚动窗口和每月 credits。",
        "docs_url": "https://commandcode.ai/docs/plans/goat",
        "windows": [
            {"key": "five_hour", "label": "5 小时"},
            {"key": "weekly", "label": "本周"},
            {"key": "monthly", "label": "本月"},
        ],
    },
)

PROVIDER_IDS = frozenset(str(item["id"]) for item in PROVIDERS)
WINDOW_LABELS = {
    "five_hour": "5 小时",
    "weekly": "本周",
    "monthly": "本月",
}

OPENCODE_WINDOW_SOURCES = (
    ("five_hour", "rolling"),
    ("weekly", "weekly"),
    ("monthly", "monthly"),
)
COMMANDCODE_WINDOW_SOURCES = (
    ("five_hour", "fiveHour"),
    ("weekly", "weekly"),
)

# Model health probes only call chat-style protocols. The catalog still lists
# decision and embedding models, but those need different request shapes and
# are intentionally reported as unsupported instead of being probed blindly.
OPENCODE_PROTOCOLS = ("chat-completions", "responses", "messages")
COMMANDCODE_ENDPOINTS = {
    "/chat/completions": "chat-completions",
    "/responses": "responses",
    "/messages": "messages",
}
COMMANDCODE_BASE_URL = "https://api.commandcode.ai/provider/v1"
TRUSTED_MODEL_HOSTS = frozenset({"opencode.ai", "api.commandcode.ai"})

MAX_LABEL_LENGTH = 60
MAX_KEY_LENGTH = 500
MIN_KEY_LENGTH = 8

# CommandCode reports balances in credits, not dollars. A credit is worth a
# model-dependent amount of usage: GOAT grants 70 credits, which the provider
# prices as up to $100 of usage on a $100-allowance model such as DeepSeek
# V4.1 Flash. The grant field is absent from the alpha credits endpoint, so
# these fallbacks keep the monthly percentage meaningful without turning
# credits into dollars or inventing usage. Keep them in sync with the public
# plan page when the plan catalog changes.
COMMANDCODE_PLAN_CREDITS = {
    "individual-go-v1": 10.0,
    "individual-go": 10.0,
    "individual-goat-v1": 70.0,
    "individual-goat": 70.0,
    "individual-pro-v1": 80.0,
    "individual-pro": 80.0,
    "individual-max-10x-v1": 150.0,
    "individual-max-10x": 150.0,
    "individual-max-20x-v1": 300.0,
    "individual-max-20x": 300.0,
    "team-pro": 40.0,
}


class SubscriptionError(Exception):
    """A validation, storage or upstream failure for subscription usage."""

    def __init__(
        self,
        kind: str,
        message: str,
        *,
        status_code: int | None = None,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.status_code = status_code
        self.retry_after = retry_after

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "message": self.message,
            "status_code": self.status_code,
            "retry_after": self.retry_after,
            "at": utc_now(),
        }


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def provider_definition(provider: str) -> dict[str, Any]:
    for item in PROVIDERS:
        if item["id"] == provider:
            return dict(item)
    raise SubscriptionError("invalid_provider", "未知的订阅供应商")


def validate_provider(value: str) -> str:
    provider = str(value or "").strip()
    if provider not in PROVIDER_IDS:
        raise SubscriptionError("invalid_provider", "未知的订阅供应商")
    return provider


def validate_label(value: str) -> str:
    label = " ".join(str(value or "").split())
    if not label:
        raise SubscriptionError("invalid_label", "账号名称不能为空")
    if len(label) > MAX_LABEL_LENGTH:
        raise SubscriptionError("invalid_label", f"账号名称不能超过 {MAX_LABEL_LENGTH} 个字符")
    return label


def validate_key(value: str, provider: str) -> str:
    key = str(value or "").strip()
    if not key:
        raise SubscriptionError("invalid_key", "API key 不能为空")
    if len(key) < MIN_KEY_LENGTH or len(key) > MAX_KEY_LENGTH:
        raise SubscriptionError(
            "invalid_key",
            f"API key 长度必须在 {MIN_KEY_LENGTH}–{MAX_KEY_LENGTH} 个字符之间",
        )
    if any(char in key for char in "\r\n\t"):
        raise SubscriptionError("invalid_key", "API key 不能包含换行或制表符")
    # The upstream owns the prefix; do not reject a key by shape.
    return key


def mask_key(key: str) -> str:
    text = str(key or "")
    if not text:
        return ""
    if len(text) <= 8:
        return "••••"
    return f"••••{text[-4:]}"


def _as_mapping(value: object) -> dict[str, Any] | None:
    return value if isinstance(value, dict) else None


def _as_number(value: object) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            number = float(text)
        except ValueError:
            return None
    else:
        return None
    return number if math.isfinite(number) else None


def _clamp_percent(value: object) -> float | None:
    number = _as_number(value)
    if number is None:
        return None
    return round(max(0.0, min(100.0, number)), 1)


def _used_percent(used: float | None, limit: float | None) -> float | None:
    if used is None or limit is None or limit <= 0:
        return None
    return _clamp_percent(used / limit * 100)


def parse_timestamp(value: object) -> str | None:
    """Normalize an ISO string or Unix seconds/milliseconds to a UTC ISO string."""

    number = _as_number(value)
    if number is not None:
        seconds = number / 1000 if abs(number) > 10_000_000_000 else number
        try:
            return (
                datetime.fromtimestamp(seconds, UTC)
                .isoformat(timespec="seconds")
                .replace("+00:00", "Z")
            )
        except (OverflowError, OSError, ValueError):
            return None
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _window(
    key: str,
    *,
    used_percent: float | None,
    resets_at: str | None,
    status: str,
    used: float | None = None,
    limit: float | None = None,
    unit: str | None = None,
) -> dict[str, Any]:
    return {
        "key": key,
        "label": WINDOW_LABELS.get(key, key),
        "used_percent": used_percent,
        "resets_at": resets_at,
        "status": status,
        "used": used,
        "limit": limit,
        "unit": unit,
    }


def parse_opencode_usage(payload: object, captured_at: str) -> dict[str, Any]:
    root = _as_mapping(payload)
    usage = _as_mapping(root.get("usage")) if root else None
    if usage is None:
        raise SubscriptionError("invalid_response", "OpenCode 用量响应缺少 usage")

    windows: list[dict[str, Any]] = []
    for key, source in OPENCODE_WINDOW_SOURCES:
        window = _as_mapping(usage.get(source))
        if window is None:
            raise SubscriptionError("invalid_response", f"OpenCode 用量响应缺少 {source} 窗口")
        percent = _clamp_percent(window.get("percent"))
        if percent is None:
            raise SubscriptionError("invalid_response", f"OpenCode {source} 窗口缺少 percent")
        windows.append(
            _window(
                key,
                used_percent=percent,
                resets_at=parse_timestamp(window.get("resetsAt", window.get("resets_at"))),
                status=str(window.get("status") or "unknown")[:40],
            )
        )

    return {
        "captured_at": captured_at,
        "provider": PROVIDER_OPENCODE_GO,
        "windows": windows,
        "credits": None,
        "plan": None,
        "billing_period_end": None,
    }


def _parse_commandcode_subscription(
    payload: object,
) -> tuple[str | None, str | None, str | None]:
    root = _as_mapping(payload)
    if not root or root.get("success") is False:
        return None, None, None
    data = _as_mapping(root.get("data"))
    if data is None and "planId" in root:
        data = root
    if data is None:
        return None, None, None
    plan_id = str(data.get("planId") or data.get("plan_id") or "").strip() or None
    status = str(data.get("status") or "").strip() or None
    period_end = parse_timestamp(data.get("currentPeriodEnd") or data.get("current_period_end"))
    return plan_id, status, period_end


def commandcode_plan_label(plan_id: str | None) -> str:
    if not plan_id:
        return ""
    text = plan_id.lower()
    if "goat" in text:
        return "GOAT"
    if "max-20" in text:
        return "Max 20×"
    if "max-10" in text:
        return "Max 10×"
    if "team" in text:
        return "Team Pro"
    if "pro" in text:
        return "Pro"
    if text.endswith(("-go", "-go-v1")) or text == "go":
        return "Go"
    return plan_id


def commandcode_plan_credits(plan_id: str | None) -> float | None:
    if not plan_id:
        return None
    if plan_id in COMMANDCODE_PLAN_CREDITS:
        return COMMANDCODE_PLAN_CREDITS[plan_id]
    text = plan_id.lower()
    if "goat" in text:
        return 70.0
    if "max-20" in text:
        return 300.0
    if "max-10" in text:
        return 150.0
    if "team" in text:
        return 40.0
    if "pro" in text:
        return 80.0
    if text.endswith(("-go", "-go-v1")) or text == "go":
        return 10.0
    return None


def parse_commandcode_usage(
    credits_payload: object,
    subscription_payload: object | None,
    captured_at: str,
) -> dict[str, Any]:
    root = _as_mapping(credits_payload)
    credits = _as_mapping(root.get("credits")) if root else None
    if credits is None:
        raise SubscriptionError("invalid_response", "CommandCode 响应缺少 credits")
    monthly_remaining = _as_number(credits.get("monthlyCredits"))
    if monthly_remaining is None:
        raise SubscriptionError("invalid_response", "CommandCode 响应缺少 monthlyCredits")

    plan_id, plan_status, period_end = _parse_commandcode_subscription(subscription_payload)
    monthly_granted = _as_number(credits.get("monthlyCreditsGranted"))
    if monthly_granted is None:
        monthly_granted = commandcode_plan_credits(plan_id)

    window_limits = _as_mapping(root.get("windowLimits")) if root else None
    if window_limits is None:
        window_limits = _as_mapping(credits.get("windowLimits")) or {}

    windows: list[dict[str, Any]] = []
    for key, source in COMMANDCODE_WINDOW_SOURCES:
        limit_payload = _as_mapping(window_limits.get(source))
        if limit_payload is None:
            windows.append(
                _window(
                    key,
                    used_percent=None,
                    resets_at=None,
                    status="unknown",
                    used=None,
                    limit=None,
                    unit="credits",
                )
            )
            continue
        used = _as_number(limit_payload.get("used"))
        limit = _as_number(limit_payload.get("cap"))
        status = "exhausted" if used is not None and limit is not None and used >= limit else "ok"
        windows.append(
            _window(
                key,
                used_percent=_used_percent(used, limit),
                resets_at=parse_timestamp(
                    limit_payload.get("resetAt", limit_payload.get("resetsAt"))
                ),
                status=status,
                used=round(used, 2) if used is not None else None,
                limit=round(limit, 2) if limit is not None else None,
                unit="credits",
            )
        )

    monthly_used = (
        max(0.0, monthly_granted - monthly_remaining) if monthly_granted is not None else None
    )
    monthly_status = "unknown"
    if monthly_granted is not None:
        monthly_status = "exhausted" if monthly_remaining <= 0 else "ok"
    windows.append(
        _window(
            "monthly",
            used_percent=_used_percent(monthly_used, monthly_granted),
            resets_at=period_end,
            status=monthly_status,
            used=round(monthly_used, 2) if monthly_used is not None else None,
            limit=round(monthly_granted, 2) if monthly_granted is not None else None,
            unit="credits",
        )
    )

    return {
        "captured_at": captured_at,
        "provider": PROVIDER_COMMANDCODE_GOAT,
        "windows": windows,
        "credits": {
            "monthly_remaining": round(monthly_remaining, 2),
            "monthly_granted": (round(monthly_granted, 2) if monthly_granted is not None else None),
            "purchased": round(_as_number(credits.get("purchasedCredits")) or 0.0, 2),
            "premium": round(_as_number(credits.get("premiumMonthlyCredits")) or 0.0, 2),
            "opensource": round(_as_number(credits.get("opensourceMonthlyCredits")) or 0.0, 2),
            "unit": "credits",
        },
        "plan": (
            {
                "id": plan_id,
                "label": commandcode_plan_label(plan_id),
                "status": plan_status,
                "monthly_grant": (
                    round(monthly_granted, 2) if monthly_granted is not None else None
                ),
            }
            if plan_id
            else None
        ),
        "billing_period_end": period_end,
    }


def _trusted_base_url(value: object) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    parsed = urlsplit(text)
    if (
        parsed.scheme != "https"
        or parsed.hostname not in TRUSTED_MODEL_HOSTS
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        return None
    return text.rstrip("/")


def _opencode_probe_metadata(
    row: dict[str, Any],
) -> tuple[dict[str, Any] | None, str | None, list[str]]:
    kind = str(row.get("type") or "chat").strip() or "chat"
    api = _as_mapping(row.get("api")) or {}
    names = [str(key) for key in api]
    if kind != "chat":
        return None, f"非聊天模型（{kind}），暂不发送测试请求", names

    recommended = str(row.get("recommended_api") or "").strip()
    order: list[str] = []
    if recommended in OPENCODE_PROTOCOLS:
        order.append(recommended)
    order.extend(item for item in OPENCODE_PROTOCOLS if item not in order)
    for protocol in order:
        spec = _as_mapping(api.get(protocol))
        if spec is None:
            continue
        base_url = _trusted_base_url(spec.get("base_url"))
        if base_url is None:
            return None, "模型目录返回的 API 地址不在受信任范围", names
        return {"protocol": protocol, "base_url": base_url}, None, names
    if names:
        return None, f"暂不支持 {' / '.join(names)} 协议", names
    return None, "模型目录缺少 API 协议信息", names


def _commandcode_probe_metadata(
    endpoints: list[str],
) -> tuple[dict[str, Any] | None, str | None]:
    for endpoint, protocol in COMMANDCODE_ENDPOINTS.items():
        if endpoint in endpoints:
            return {"protocol": protocol, "base_url": COMMANDCODE_BASE_URL}, None
    if endpoints:
        return None, f"暂不支持 {' / '.join(endpoints)} 端点"
    return None, "模型目录没有声明可用端点"


def _model_base(
    model_id: str,
    name: object,
    *,
    context: object = None,
    output: object = None,
    variants: list[str] | None = None,
    description: object = "",
    monthly_usage: dict[str, float] | None = None,
    supported_endpoints: list[str] | None = None,
    kind: str = "chat",
    probe: dict[str, Any] | None = None,
    test_reason: str | None = None,
    subscription_enabled: bool | None = None,
) -> dict[str, Any]:
    return {
        "id": model_id,
        "name": str(name or model_id).strip() or model_id,
        "context": _as_number(context),
        "output": _as_number(output),
        "variants": variants or [],
        "description": str(description or "").strip(),
        "monthly_usage": monthly_usage or {},
        "supported_endpoints": supported_endpoints or [],
        "kind": kind,
        "testable": probe is not None,
        "test_protocol": (probe or {}).get("protocol"),
        "test_reason": test_reason,
        "subscription_enabled": subscription_enabled,
        # Internal request target. The API layer strips keys prefixed with "_"
        # before returning the catalog to the browser.
        "_probe": probe,
    }


def public_model(model: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in model.items() if not key.startswith("_")}


def placeholder_model(
    model_id: str,
    *,
    name: str | None = None,
    reason: str = "缺少模型元数据",
) -> dict[str, Any]:
    """Build a catalog row for a subscription model without public metadata."""

    return _model_base(model_id, name or model_id, test_reason=reason)


def parse_opencode_models(payload: object) -> list[dict[str, Any]]:
    root = _as_mapping(payload)
    data = root.get("data") if root else None
    if not isinstance(data, list):
        raise SubscriptionError("invalid_response", "OpenCode 模型目录缺少 data")

    models: list[dict[str, Any]] = []
    for item in data:
        row = _as_mapping(item)
        if not row:
            continue
        model_id = str(row.get("id") or "").strip()
        if not model_id:
            continue
        limits = _as_mapping(row.get("limit")) or {}
        capabilities = _as_mapping(row.get("capabilities")) or {}
        reasoning = _as_mapping(capabilities.get("reasoning")) or {}
        efforts = reasoning.get("effort")
        variants = (
            [str(value) for value in efforts if isinstance(value, str)]
            if isinstance(efforts, list)
            else []
        )
        go = _as_mapping(row.get("go")) or {}
        raw_monthly = _as_mapping(go.get("monthly_usage")) or {}
        monthly_usage: dict[str, float] = {}
        for key, value in raw_monthly.items():
            number = _as_number(value)
            if number is not None:
                monthly_usage[str(key)] = round(number, 2)
        probe, test_reason, endpoints = _opencode_probe_metadata(row)
        models.append(
            _model_base(
                model_id,
                row.get("name"),
                context=limits.get("context"),
                output=limits.get("output"),
                variants=variants,
                description=row.get("description"),
                monthly_usage=monthly_usage,
                supported_endpoints=endpoints,
                kind=str(row.get("type") or "chat"),
                probe=probe,
                test_reason=test_reason,
            )
        )
    return sorted(models, key=lambda item: (item["name"].lower(), item["id"]))


def parse_commandcode_models(payload: object) -> list[dict[str, Any]]:
    root = _as_mapping(payload)
    data = root.get("data") if root else None
    if not isinstance(data, list):
        raise SubscriptionError("invalid_response", "CommandCode 模型目录缺少 data")

    models: list[dict[str, Any]] = []
    for item in data:
        row = _as_mapping(item)
        if not row:
            continue
        model_id = str(row.get("id") or "").strip()
        if not model_id:
            continue
        endpoints = row.get("supported_endpoints")
        supported = (
            [str(value) for value in endpoints if isinstance(value, str)]
            if isinstance(endpoints, list)
            else []
        )
        probe, test_reason = _commandcode_probe_metadata(supported)
        models.append(
            _model_base(
                model_id,
                row.get("name"),
                context=row.get("context_length"),
                supported_endpoints=supported,
                probe=probe,
                test_reason=test_reason,
            )
        )
    return sorted(models, key=lambda item: (item["name"].lower(), item["id"]))
