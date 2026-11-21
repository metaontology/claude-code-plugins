"""UserPromptSubmit hook — 입력 전체가 `placeholder-report` 일 때만 집계를 모델 없이 보여 준다.

`{"decision": "block", "reason": <요약>}` 을 stdout 으로 내면 프롬프트가 모델에 안 가고 까닭 글이 보인다.
다른 입력 · 깨진 입력은 아무것도 내지 않고 exit 0.

집계는 `~/.claude/projects/**/*.jsonl` 의 Bash 호출에서 낸다 — 명령 원문 · 프로젝트 이름 · 경로는 담지 않는다.
"""
import datetime
import glob
import hashlib
import json
import math
import os
import re
import sys
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, Optional, Tuple

from classify import KINDS, classify
from guard import HEAD as BLOCKED_MARK

TRIGGER = "placeholder-report"
DETAIL_PATH = Path.home() / ".claude" / "placeholder-guard" / "report.md"
CACHE_PATH = Path.home() / ".claude" / "placeholder-guard" / "cache.json"  # 파일별 집계만 · 명령 원문은 없다
# 🛑 _file_summary · _read_file 처럼 파일별 집계가 달라지는 고침이면 올린다(캐시를 버린다) — 문구 · 표 꼴만이면 그대로
SCAN_VERSION = 3  # 2: 대화 항목만 · 전체 id 중복 거르기 · 3: 호출마다 실행 초
SCAN_BUDGET_SECONDS = 180
# 첫 실행 예상 시간의 읽기 속도 — 이 컴퓨터(Windows · 기록 79GB)에서 캐시 없이 350초였다 · 컴퓨터마다 다르다
READ_BYTES_PER_SECOND = 225e6  # hooks.json 의 timeout 300 보다 넉넉히 짧게 — 파일 하나가 오래 걸려도 넘지 않게

KIND_LABEL = {
    "HEREDOC_EMPTY": "빈 heredoc",
    "CAT_DEVNULL": "cat /dev/null",
    "CAT_NOINPUT": "입력 없는 cat",
    "PY_DEVNULL": "python - /dev/null",
    "PY_NOINPUT": "입력 없는 python -",
}
_BACKGROUNDED = re.compile(r"running in background|moved to (?:the )?background|backgrounded|timed out after", re.I)


def is_trigger(prompt: object) -> bool:
    return isinstance(prompt, str) and prompt.strip() == TRIGGER


def hook_main(stdin_text: str, summarize: Callable[[], str]) -> Tuple[int, str]:
    """(exit 코드, stdout 글)."""
    try:
        data = json.loads(stdin_text)
    except ValueError:
        return 0, ""
    if not isinstance(data, dict) or not is_trigger(data.get("prompt")):
        return 0, ""
    return 0, json.dumps({"decision": "block", "reason": summarize()}, ensure_ascii=False)


# ── 집계 ─────────────────────────────────────────────────────────

@dataclass
class Stats:
    bash_total: int = 0
    days: int = 1
    first_day: str = ""
    last_day: str = ""
    hit_calls: int = 0
    by_kind: Dict[str, int] = field(default_factory=lambda: {k: 0 for k in KINDS})
    main_hits: int = 0
    sub_hits: int = 0
    wasted_seconds: float = 0.0
    backgrounded: int = 0
    blocked: int = 0
    weekly: Dict[str, Tuple[int, int, float]] = field(default_factory=dict)
    files_total: int = 0
    files_done: int = 0
    bash_seconds: float = 0.0  # 모든 Bash 호출의 tool_use → tool_result 시간 합


def _parse_ts(ts: object):
    if not isinstance(ts, str):
        return None
    try:
        return datetime.datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


def _week(t: datetime.datetime) -> str:
    y, w, _ = t.isocalendar()
    return "%d-W%02d" % (y, w)


def _result_text(content: object) -> str:
    if isinstance(content, list):
        return " ".join(x.get("text", "") for x in content if isinstance(x, dict) and isinstance(x.get("text"), str))
    return content if isinstance(content, str) else ""


_BASH_MARKS = (b'"name":"Bash"', b'"name": "Bash"')
_TOOL_USE_ID = re.compile(rb'"tool_use_id":\s*"([^"]+)"')
_TIMESTAMP = re.compile(rb'(?<!\\)"timestamp":\s*"([^"]+)"')


def _lines_with(data: bytes, needle: bytes, start_from: int = 0):
    """needle 이 든 줄의 (시작, 끝) 자리를 앞에서부터 낸다(한 줄은 한 번만)."""
    pos, last_start = data.find(needle, start_from), -1
    while pos >= 0:
        s = data.rfind(b"\n", 0, pos) + 1
        e = data.find(b"\n", pos)
        e = len(data) if e < 0 else e
        if s != last_start:
            yield s, e
            last_start = s
        pos = data.find(needle, e)


def _entries(data: bytes, spans):
    for s, e in sorted(set(spans)):
        try:
            entry = json.loads(data[s:e].decode("utf-8", "replace"))
        except ValueError:
            continue
        msg = entry.get("message") if isinstance(entry, dict) else None
        content = msg.get("content") if isinstance(msg, dict) else None
        if isinstance(content, list):
            yield entry, [c for c in content if isinstance(c, dict)]


def _read_file(fp: str):
    """(Bash 사용 {id: (시각, 명령, sidechain)}, 걸린 호출 id 집합, 걸린 호출 결과 {id: (시각, 글)}).

    기록이 수십 GB 라 줄마다 글자로 풀면 수 분이 걸린다 — 파일을 바이트로 통째로 읽고
    `"name":"Bash"` 가 든 줄과 걸린 호출 id 가 든 줄만 잘라 JSON 으로 푼다.

    🛑 대화 항목만 센다 — tool_use 는 type "assistant", tool_result 는 type "user".
    새 기록 꼴의 API 요청 사본(type "api-request-blob")은 앞선 대화를 같은 id · 시각 없이 되풀이해,
    섞어 세면 진짜 항목의 시각이 지워진다(2026-11-21 실측 · Bash 의 58%).
    같은 id 가 여러 번 나오면(스트리밍 조각) 마지막 하나만 남는다.
    """
    uses, hit_ids, results = {}, set(), {}
    try:
        with open(fp, "rb") as fh:
            data = fh.read()
    except OSError:
        return uses, hit_ids, results
    spans = [sp for mark in _BASH_MARKS for sp in _lines_with(data, mark)]
    for entry, content in _entries(data, spans):
        if entry.get("type") != "assistant":
            continue
        for c in content:
            if c.get("type") == "tool_use" and c.get("name") == "Bash":
                inp = c.get("input")
                cmd = inp.get("command") if isinstance(inp, dict) else None
                uid = c.get("id")
                uses[uid] = (entry.get("timestamp"), cmd, bool(entry.get("isSidechain")))
                if isinstance(uid, str) and classify(cmd):
                    hit_ids.add(uid)
    # 결과 줄 — 모든 Bash 호출의 결과 시각(「총 Bash 실행」)과 걸린 호출의 결과 글.
    # 줄에 든 tool_use_id 를 바이트에서 뽑아 Bash id 가 있는 줄만 JSON 으로 푼다(다른 도구의 큰 결과는 안 푼다).
    bash_ids = {u.encode("utf-8") for u in uses if isinstance(u, str)}
    hit_bytes = {u.encode("utf-8") for u in hit_ids}
    if bash_ids:
        spans = []  # 걸린 호출의 결과 줄 — 결과 글이 필요해 JSON 으로 푼다
        for s, e in _lines_with(data, b'"tool_use_id"'):
            found = [m.group(1) for m in _TOOL_USE_ID.finditer(data, s, e) if m.group(1) in bash_ids]
            if not found:
                continue
            if any(f in hit_bytes for f in found):
                spans.append((s, e))
                continue
            # 걸리지 않은 호출은 시각만 있으면 된다 — JSON 으로 풀지 않고 줄의 첫 "timestamp" 를 읽는다.
            # 대화 항목(user)은 message 다음에 최상위 timestamp 가 오고 message 안에는 timestamp 키가 없다.
            # 요청 사본(api-request-blob)은 timestamp 가 없어 저절로 빠진다.
            ts = _TIMESTAMP.search(data, s, e)
            if ts and data.find(b'"type":"user"', s, e) >= 0:
                for f in found:
                    results[f.decode("utf-8")] = (ts.group(1).decode("ascii", "replace"), "")
        for entry, content in _entries(data, spans):
            if entry.get("type") != "user":
                continue
            for c in content:
                uid = c.get("tool_use_id")
                if c.get("type") == "tool_result" and uid in uses:
                    text = _result_text(c.get("content")) if uid in hit_ids else ""
                    results[uid] = (entry.get("timestamp"), text)
    return uses, hit_ids, results


def _key(uid: object) -> str:
    """tool_use id 를 캐시에 담을 짧은 열쇠로(명령 원문은 아니지만 짧게 · 48비트면 충돌은 무시할 만하다)."""
    return hashlib.blake2b(str(uid).encode("utf-8"), digest_size=6).hexdigest()


def _file_summary(fp: str) -> dict:
    """기록 파일 하나에서 뽑은 호출 목록(캐시에 그대로 담기는 꼴 · JSON 으로 오간다).

    합계는 여기서 내지 않는다 — fork · resume 으로 같은 호출이 여러 파일에 옮겨 적히므로
    scan 이 모든 파일을 모은 뒤 id 로 한 번만 센다.
      calls  [[열쇠, 날짜 'YYYY-MM-DD' 또는 '', 실행 초], …]  Bash 호출 전부(결과가 없으면 실행 초 0)
      hits   [{key, day, kinds, sub, waste, bg, blocked}, …]  걸린 호출
    """
    in_sub_dir = "subagents" in Path(fp).parts
    uses, hit_ids, results = _read_file(fp)
    calls, hits = [], []
    for uid, (ts, cmd, sidechain) in uses.items():
        t = _parse_ts(ts)
        day = str(t.date()) if t else ""
        r_ts, r_text = results.get(uid, (None, ""))
        rt = _parse_ts(r_ts)
        seconds = (rt - t).total_seconds() if t and rt and rt >= t else 0.0
        calls.append([_key(uid), day, seconds])
        found = classify(cmd) if uid in hit_ids else []
        if not found:
            continue
        h = {"key": _key(uid), "day": day, "kinds": sorted({x.kind for x in found}),
             "sub": in_sub_dir or sidechain, "waste": 0.0, "bg": False, "blocked": False}
        if BLOCKED_MARK in r_text:
            h["blocked"] = True
        else:
            h["waste"] = seconds
            h["bg"] = bool(_BACKGROUNDED.search(r_text))
        hits.append(h)
    return {"calls": calls, "hits": hits}


def _code_version() -> str:
    """캐시 판본 — 분류기(classify.py) 해시와 SCAN_VERSION.

    report.py 전체를 해시하면 문구 한 줄만 고쳐도 캐시가 무효가 되어 다음 리포트가 다시 몇 분 걸린다.
    """
    h = hashlib.sha1((Path(__file__).resolve().parent / "classify.py").read_bytes())
    h.update(("scan-%d" % SCAN_VERSION).encode("ascii"))
    return h.hexdigest()


def _load_cache(path: Optional[Path], version: str) -> dict:
    if not path:
        return {}
    try:
        data = json.loads(path.read_bytes().decode("utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or data.get("classifier") != version or not isinstance(data.get("files"), dict):
        return {}
    return data["files"]


def _save_cache(path: Optional[Path], version: str, files: dict) -> bool:
    """캐시를 쓴다 · 썼으면 True. 못 써도 리포트는 낸다."""
    if not path:
        return False
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_bytes(json.dumps({"classifier": version, "files": files}, ensure_ascii=False).encode("utf-8"))
        os.replace(str(tmp), str(path))
        return True
    except OSError:
        return False


def _size_text(n: int) -> str:
    if n >= 1e9:
        return "%.0fGB" % (n / 1e9)
    if n >= 1e6:
        return "%.0fMB" % (n / 1e6)
    return "%.0fKB" % max(1, n / 1e3)


def cold_start_notice(root: Path, cache_path: Path) -> Optional[str]:
    """캐시가 없거나 낡았으면(첫 실행) 기록을 읽기 전에 예상 시간을 알리는 글 · 아니면 None.

    hook 은 다 마친 뒤에야 글을 낸다 — 몇 분 읽은 뒤의 안내는 늦다. 그래서 읽지 않고 곧바로 알리고,
    현재 판본의 빈 캐시를 저장해 다음 Enter 는 이 안내 없이 읽기를 시작하게 한다.
    """
    version = _code_version()
    try:
        data = json.loads(cache_path.read_bytes().decode("utf-8"))
        if isinstance(data, dict) and data.get("classifier") == version:
            return None
    except (OSError, ValueError):
        pass
    paths = glob.glob(os.path.join(str(root), "**", "*.jsonl"), recursive=True)
    if not paths:
        return None
    size = 0
    for fp in paths:
        try:
            size += os.path.getsize(fp)
        except OSError:
            pass
    if not _save_cache(cache_path, version, {}):
        return None  # 「안내함」을 못 남기면 Enter 마다 안내만 나온다 — 안내 없이 읽는다
    est = size / READ_BYTES_PER_SECOND
    est_text = "1분 안" if est < 60 else "%d분" % math.ceil(est / 60)
    # 엔터마다 SCAN_BUDGET_SECONDS 씩 읽는다 — 중간 안내는 필요한 엔터 수보다 하나 적다
    middle = math.ceil(est / SCAN_BUDGET_SECONDS) - 1
    action = "   입력창의 placeholder-report 에서 엔터를 눌러 주세요."
    if middle > 0:
        action += " (중간 안내가 %d번쯤 나온 뒤 결과가 나옵니다)" % middle
    return "\n".join([
        "placeholder-report",
        "사용자님의 Claude Code 기록 (파일 {:,}개 · {})".format(len(paths), _size_text(size)),
        "",
        "⏳ 처음 실행은 캐싱이 필요합니다. (예상 시간 %s)" % est_text,  # ⚠️ 는 VS16 이라 폭이 흔들린다
        action,
    ])


def scan(root: Path, cache_path: Optional[Path] = None, budget_seconds: Optional[float] = None) -> Stats:
    """root 아래 기록 전체의 집계.

    cache_path 가 있으면 크기 · 수정 시각이 같은 파일은 캐시의 집계를 쓴다.
    budget_seconds 가 다하면 새 파일을 더 읽지 않고 읽은 데까지 저장한다(다음 실행이 이어서 읽는다).
    """
    started = time.monotonic()
    version = _code_version()
    old = _load_cache(cache_path, version)
    files = {}
    paths = glob.glob(os.path.join(str(root), "**", "*.jsonl"), recursive=True)
    for fp in paths:
        try:
            st = os.stat(fp)
        except OSError:
            continue
        key = [st.st_size, st.st_mtime_ns]
        hit = old.get(fp)
        if isinstance(hit, dict) and hit.get("key") == key:
            files[fp] = hit
        elif budget_seconds is None or time.monotonic() - started < budget_seconds:
            files[fp] = dict(_file_summary(fp), key=key)
    _save_cache(cache_path, version, files)

    s = Stats(files_total=len(paths), files_done=len(files))
    days = set()
    seen_calls, seen_hits = set(), set()
    weekly: Dict[str, list] = {}

    def week_of(day: str) -> Optional[str]:
        return _week(datetime.datetime.fromisoformat(day)) if day else None

    for fp in sorted(files):  # 같은 호출이 여러 파일에 있으면 경로 순으로 먼저 나온 것 하나만
        f = files[fp]
        for key, day, seconds in f["calls"]:
            if key in seen_calls:
                continue
            seen_calls.add(key)
            s.bash_total += 1
            s.bash_seconds += seconds
            if day:
                days.add(day)
                weekly.setdefault(week_of(day), [0, 0, 0.0])[0] += 1
        for h in f["hits"]:
            if h["key"] in seen_hits:
                continue
            seen_hits.add(h["key"])
            s.hit_calls += 1
            for k in h["kinds"]:
                s.by_kind[k] = s.by_kind.get(k, 0) + 1
            if h["sub"]:
                s.sub_hits += 1
            else:
                s.main_hits += 1
            s.blocked += h["blocked"]
            s.backgrounded += h["bg"]
            s.wasted_seconds += h["waste"]
            if h["day"]:
                w = weekly.setdefault(week_of(h["day"]), [0, 0, 0.0])
                w[1] += 1
                w[2] += h["waste"]
    s.weekly = {w: (b, n, waste) for w, (b, n, waste) in weekly.items()}
    if days:
        first, last = min(days), max(days)
        s.first_day, s.last_day = first, last
        s.days = (datetime.date.fromisoformat(last) - datetime.date.fromisoformat(first)).days + 1
    return s


def _hm(seconds: float) -> str:
    m = int(round(seconds / 60))
    return "%d시간 %d분" % (m // 60, m % 60)


# ── 화면 꼴 ───────────────────────────────────────────────────────
# hook 글은 마크다운으로 안 그려지고 폭 고정 글꼴로 그대로 찍힌다 — 화면 폭(한글 · 이모지 2칸)으로 줄을 맞춘다.
# 세로 표 선(│ ┼)은 한글 글꼴에서 폭이 흔들려 쓰지 않는다 · 위 요약은 굵은 ━, 자세히는 가는 ─ 로 위계를 준다.
TLDR_RULE = "━" * 46
TABLE_WIDTH = 66
LABEL_W, COUNT_W, RATIO_W = 48, 10, 8  # 자세히 표 — 호출 수는 58칸째에서 끝난다
KIND_NAME_W, KIND_EXAMPLE_W, KIND_COUNT_W = 24, 27, 7  # 이름 뒤에 두 칸 이상 띄운다(`cat cat` 처럼 붙지 않게)
TLDR_LABEL_W = 18

KIND_ROWS = (  # (꼴, 쉬운 이름, 명령 예) — 화면에 내부 용어를 안 쓴다
    ("HEREDOC_EMPTY", "몸이 빈 heredoc", "python - <<'X' 다음 줄 X"),
    ("CAT_DEVNULL", "아무것도 안 옮기는 cat", "cat > /dev/null < /dev/null"),
    ("CAT_NOINPUT", "입력을 기다리는 cat", "cat > 파일"),
    ("PY_DEVNULL", "빈 python 실행", "python - < /dev/null"),
    ("PY_NOINPUT", "입력을 기다리는 python", "python -"),
)


def _width(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in text)


def _ljust(text: str, width: int) -> str:
    return text + " " * max(0, width - _width(text))


def _rjust(text: str, width: int) -> str:
    return " " * max(0, width - _width(text)) + text


def _period(s: Stats) -> str:
    if not s.first_day:
        return "기록 없음"
    last = s.last_day[5:] if s.last_day[:4] == s.first_day[:4] else s.last_day
    return "%s ~ %s (%d일)" % (s.first_day, last, s.days)


def _pct(part: float, whole: float, digits: int) -> str:
    return "%.*f%%" % (digits, 100.0 * part / whole if whole else 0.0)


def render_summary(s: Stats, detail_path: Path) -> str:
    if s.files_done < s.files_total:
        # 캐싱 도중 — 반쪽 숫자는 오해를 낳아 진행률만 보인다.
        # 막힌 프롬프트는 입력창에 되돌아온다 — 다시 치면 글이 두 번 붙어 트리거가 안 맞고 모델로 가니 엔터만 누르게 한다
        return "\n".join([
            "placeholder-report",
            "⏳ 캐싱 중입니다 — 기록 파일 {:,}개 중 {:,}개 ({}%)".format(
                s.files_total, s.files_done, 100 * s.files_done // s.files_total),
            "   입력창의 placeholder-report 에서 엔터를 한 번 더 눌러 주세요.",
        ])
    lines = []

    def tldr(label: str, value: str) -> str:
        return _ljust(label, TLDR_LABEL_W) + value

    lines += [
        "placeholder-report",
        TLDR_RULE,
        tldr("📅 기간", _period(s)),
        tldr("🕒 총 Bash 실행", _hm(s.bash_seconds)),
        tldr("💸 낭비실행시간", "%s (%s)" % (_hm(s.wasted_seconds), _pct(s.wasted_seconds, s.bash_seconds, 1))),
        TLDR_RULE,
        "",
    ]

    def row(label: str, count: int, ratio: str = "") -> str:
        return (_ljust(label, LABEL_W) + _rjust("{:,}".format(count), COUNT_W) + _rjust(ratio, RATIO_W)).rstrip()

    lines += [
        _ljust("자세히", LABEL_W) + _rjust("호출 수", COUNT_W) + _rjust("비율", RATIO_W),
        "─" * TABLE_WIDTH,
        row("Claude 가 Bash 를 부름", s.bash_total),
        row("할 일 없는 명령이 섞임", s.hit_calls, _pct(s.hit_calls, s.bash_total, 2)),
        row("  · 직접 대화한 세션에서", s.main_hits),
        row("  · Claude 가 띄운 하위 에이전트에서", s.sub_hits),
        row("입력을 기다리다 120초 뒤 배경으로 밀림", s.backgrounded),
        row("placeholder-guard 가 막음(켠 뒤부터)", s.blocked),
        "",
        _ljust("어떤 명령이었나", KIND_NAME_W + KIND_EXAMPLE_W) + _rjust("호출 수", KIND_COUNT_W),
        "─" * TABLE_WIDTH,
    ]
    for kind, name, example in KIND_ROWS:
        lines.append(_ljust(name, KIND_NAME_W) + _ljust(example, KIND_EXAMPLE_W)
                     + _rjust("{:,}".format(s.by_kind.get(kind, 0)), KIND_COUNT_W))
    lines += ["", "주별 표: %s" % detail_path]
    return "\n".join(lines)


def render_detail(s: Stats) -> str:
    lines = ["## 주별", "",
             "| 주 | Bash 호출 | 할 일 없는 명령 | 비율 | 낭비 실행(분) |", "| --- | ---: | ---: | ---: | ---: |"]
    for week in sorted(s.weekly):
        n_bash, n_hit, waste = s.weekly[week]
        lines.append("| %s | %s | %s | %s | %.1f |" % (
            week, "{:,}".format(n_bash), "{:,}".format(n_hit), _pct(n_hit, n_bash, 2), waste / 60))
    lines += ["",
              "- 하루 평균 낭비 실행 %.1f분(%d일)." % (s.wasted_seconds / 60 / s.days, s.days),
              "- 실행 시간은 Bash 호출을 보낸 시각부터 결과가 온 시각까지다(결과가 기록에 없으면 0).",
              "- 낭비 실행은 할 일 없는 명령이 섞인 호출의 실행 시간이다 — 같은 호출의 진짜 작업 시간도 들어간다 · "
              "placeholder-guard 가 막은 호출은 실행되지 않아 넣지 않는다.",
              "- 날짜 · 주는 UTC 기준이다.", ""]
    return "\n".join(lines)


def _summarize() -> str:
    try:
        notice = cold_start_notice(Path.home() / ".claude" / "projects", CACHE_PATH)
        if notice:
            return notice
        s = scan(Path.home() / ".claude" / "projects", CACHE_PATH, budget_seconds=SCAN_BUDGET_SECONDS)
        DETAIL_PATH.parent.mkdir(parents=True, exist_ok=True)
        summary = render_summary(s, DETAIL_PATH)
        # 마크다운 파일 — 폭을 맞춘 텍스트 표가 안 깨지게 코드 블록으로 감싼다
        page = "# placeholder-report\n\n```text\n%s\n```\n\n%s" % (summary, render_detail(s))
        DETAIL_PATH.write_bytes(page.encode("utf-8"))
        return summary
    except Exception as e:
        return "placeholder-report: 집계 중 오류가 났습니다 — %s" % type(e).__name__


if __name__ == "__main__":
    code, out = hook_main(sys.stdin.buffer.read().decode("utf-8", "replace"), _summarize)
    if out:
        sys.stdout.buffer.write(out.encode("utf-8"))
        sys.stdout.flush()
    sys.exit(code)
