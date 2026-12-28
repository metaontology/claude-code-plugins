import re

from domain.monitor.status.rate_limits import RateLimitsData

_3P_MODEL_RE = re.compile(r'claude|opus|sonnet|haiku|gpt|\bo[134]\b', re.IGNORECASE)
_FIVE_HR_RE = re.compile(r'5h|five', re.IGNORECASE)
_WEEKLY_RE = re.compile(r'week|7d', re.IGNORECASE)


def _pct(raw_rl: dict, key: str) -> int | None:
    try:
        v = (raw_rl.get(key) or {}).get('used_percentage')
        return int(v) if v is not None else None
    except Exception:
        return None


def _agy_quota_pct(bucket: dict | None) -> int | None:
    if not isinstance(bucket, dict):
        return None
    rem = bucket.get('remaining_fraction')
    if isinstance(rem, (int, float)):
        clamped = max(0.0, min(1.0, float(rem)))
        return round((1.0 - clamped) * 100)
    return None


def _parse_agy_quota(raw: dict) -> RateLimitsData:
    quota = raw.get('quota')
    if not isinstance(quota, dict) or not quota:
        return RateLimitsData(five_hour_pct=None, seven_day_pct=None)
    entries = [(k, v) for k, v in quota.items() if isinstance(v, dict) and not v.get('disabled')]
    if not entries:
        return RateLimitsData(five_hour_pct=None, seven_day_pct=None)
    model = raw.get('model') or {}
    model_name = str(model.get('display_name') or model.get('id') or '')
    prefix = '3p' if _3P_MODEL_RE.search(model_name) else 'gemini'

    def pick(pattern):
        for k, v in entries:
            if k.lower().startswith(prefix) and pattern.search(k):
                return v
        for k, v in entries:
            if pattern.search(k):
                return v
        return None

    return RateLimitsData(
        five_hour_pct=_agy_quota_pct(pick(_FIVE_HR_RE)),
        seven_day_pct=_agy_quota_pct(pick(_WEEKLY_RE)),
    )


def _pct_color(pct: int, palette) -> str:
    if pct >= 90:
        return palette.crit
    if pct >= 70:
        return palette.warn
    return palette.ok


def parse(raw: dict) -> RateLimitsData:
    rl = raw.get('rate_limits')
    if rl:
        return RateLimitsData(
            five_hour_pct=_pct(rl, 'five_hour'),
            seven_day_pct=_pct(rl, 'seven_day'),
        )
    return _parse_agy_quota(raw)


def render(data: RateLimitsData, palette, style) -> str:
    parts = []
    if data.five_hour_pct is not None:
        col = _pct_color(data.five_hour_pct, palette)
        parts.append(
            f'{palette.blue}\U0001d7d3hr{palette.reset}'
            f' {col}{data.five_hour_pct}%{palette.reset}'
        )
    if data.seven_day_pct is not None:
        col = _pct_color(data.seven_day_pct, palette)
        parts.append(
            f'{palette.purple_red}\U0001d7d5day{palette.reset}'
            f' {col}{data.seven_day_pct}%{palette.reset}'
        )
    if not parts:
        return ''
    return ' | ' + ' | '.join(parts)
