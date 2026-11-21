"""리포트 hook 시험 — 트리거 · 표시 · 집계."""
import json
import os
import pathlib
import re
import shutil
import subprocess

from report import hook_main, is_trigger, render_detail, render_summary, scan

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "scripts"
BASH = shutil.which("bash")


def test_trigger_exact_match_only():
    assert is_trigger("placeholder-report") and is_trigger("  placeholder-report\n")
    for p in ["placeholder-report 보여줘", "PLACEHOLDER-REPORT", "", None, "/placeholder-report"]:
        assert not is_trigger(p), p


def test_hook_main_blocks_with_summary():
    code, out = hook_main(json.dumps({"prompt": "placeholder-report"}), lambda: "요약입니다.")
    assert code == 0 and json.loads(out) == {"decision": "block", "reason": "요약입니다."}


def test_hook_main_passes_other_prompts_and_garbage():
    assert hook_main(json.dumps({"prompt": "안녕"}), lambda: "x") == (0, "")
    assert hook_main("not json", lambda: "x") == (0, "")
    assert hook_main(json.dumps([1]), lambda: "x") == (0, "")


def test_run_sh_skips_python_for_other_prompts(tmp_path):
    # 프롬프트마다 python 을 띄우지 않는다 — 트리거 글자가 없으면 실행기에서 끝난다
    fake = tmp_path / "python3"
    fake.write_text("#!/usr/bin/env bash\necho FAKE >&2\nexit 1\n", encoding="utf-8")
    fake.chmod(0o755)
    shutil.copy(fake, tmp_path / "python")
    env = dict(os.environ, PATH=str(tmp_path) + os.pathsep + os.environ.get("PATH", ""))
    r = subprocess.run([BASH, str(SCRIPTS / "run.sh"), "report"], input=json.dumps({"prompt": "안녕"}),
                       capture_output=True, encoding="utf-8", env=env)
    assert r.returncode == 0 and r.stderr == "" and r.stdout == ""
    r = subprocess.run([BASH, str(SCRIPTS / "run.sh"), "report"], input=json.dumps({"prompt": "placeholder-report"}),
                       capture_output=True, encoding="utf-8", env=env)
    assert "FAKE" in r.stderr


# ── 집계 ─────────────────────────────────────────────────────────

BLOCKED_TEXT = ("PreToolUse:Bash hook error: [bash run.sh guard]: placeholder-guard: "
                "이 호출에 할 일 없는 조각이 있어 막았습니다.\n- `python -` — …")


# 실제 기록 꼴 — 대화 항목은 type assistant(tool_use) · user(tool_result) 이고 timestamp 가 있다
def use(uid, ts, cmd):
    return {"type": "assistant", "timestamp": ts, "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": uid, "name": "Bash", "input": {"command": cmd}}]}}


def result(uid, ts, text):
    return {"type": "user", "timestamp": ts, "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": uid, "content": [{"type": "text", "text": text}]}]}}


def blob(*entries):
    """새 기록 꼴의 API 요청 사본 — 앞선 대화를 같은 id 로 되풀이하고 timestamp 가 없다."""
    return [{"type": "api-request-blob", "hash": "h%d" % i, "sessionId": "s",
             "message": {"role": e["message"]["role"], "content": e["message"]["content"]}}
            for i, e in enumerate(entries)]


def write_session(path, entries, raw_lines=()):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for e in entries:
            f.write(json.dumps(e, ensure_ascii=False, separators=(",", ":")) + "\n")
        for line in raw_lines:
            f.write(line + "\n")


def make_records(root, cmd_secret="ls", proj="proj-a"):
    write_session(root / proj / "s1.jsonl", [
        use("u1", "2026-11-01T00:00:00.000Z", cmd_secret),
        result("u1", "2026-11-01T00:00:01.000Z", "ok"),
        use("u2", "2026-11-01T00:01:00.000Z", "cat > /dev/null < /dev/null; true"),
        result("u2", "2026-11-01T00:01:10.000Z", ""),
        use("u3", "2026-11-03T00:00:00.000Z", "python - <<'X'\nX"),
        result("u3", "2026-11-03T00:02:00.000Z", "Command running in background with ID: b1"),
    ])
    write_session(root / proj / "s1" / "subagents" / "agent-1.jsonl", [
        use("u4", "2026-11-02T00:00:00.000Z", "python -"),
        result("u4", "2026-11-02T00:00:00.500Z", BLOCKED_TEXT),
    ])


def test_scan_counts_and_waste(tmp_path):
    make_records(tmp_path)
    s = scan(tmp_path)
    assert s.bash_total == 4 and s.hit_calls == 3
    assert (s.main_hits, s.sub_hits, s.blocked, s.backgrounded) == (2, 1, 1, 1)
    assert s.wasted_seconds == 130
    assert s.by_kind["CAT_DEVNULL"] == 1 and s.by_kind["HEREDOC_EMPTY"] == 1 and s.by_kind["PY_NOINPUT"] == 1
    assert (s.first_day, s.last_day, s.days) == ("2026-11-01", "2026-11-03", 3)
    assert s.weekly["2026-W44"][:2] == (2, 1) and s.weekly["2026-W45"][:2] == (2, 2)


def test_scan_counts_repeated_tool_use_once(tmp_path):
    # 한 기록 파일에 같은 tool_use id 가 여러 번 나온다 — 하나로 센다
    e = use("u1", "2026-11-01T00:00:00.000Z", "cat > /dev/null < /dev/null")
    write_session(tmp_path / "p" / "s.jsonl", [e, e, result("u1", "2026-11-01T00:00:02.000Z", "")])
    s = scan(tmp_path)
    assert (s.bash_total, s.hit_calls, s.wasted_seconds) == (1, 1, 2)


def test_request_copies_do_not_erase_timestamps(tmp_path):
    # 새 기록 꼴은 API 요청 사본(api-request-blob)이 tool_use · tool_result 를 시각 없이 되풀이한다 —
    # 마지막 것을 남기면 진짜 항목의 시각이 지워져 날짜 · 주별 표 · 낭비 시간이 빠진다(2026-11-21 · 58%)
    u = use("u1", "2026-11-03T00:00:00.000Z", "cat > /dev/null < /dev/null")
    r = result("u1", "2026-11-03T00:00:05.000Z", "")
    n = use("n1", "2026-11-03T00:01:00.000Z", "ls")
    write_session(tmp_path / "p" / "s.jsonl", [u, r, n] + blob(u, r, n))
    s = scan(tmp_path)
    assert (s.bash_total, s.hit_calls, s.wasted_seconds) == (2, 1, 5)
    assert (s.first_day, s.days) == ("2026-11-03", 1)
    assert s.weekly == {"2026-W45": (2, 1, 5.0)}


def test_same_call_in_forked_files_counted_once(tmp_path):
    # fork · resume 은 앞 대화를 새 기록 파일로 옮겨 적는다 — 같은 id 는 파일이 달라도 한 번만 센다
    entries = [use("u1", "2026-11-03T00:00:00.000Z", "cat > /dev/null < /dev/null"),
               result("u1", "2026-11-03T00:00:05.000Z", ""), use("n1", "2026-11-03T00:01:00.000Z", "ls")]
    write_session(tmp_path / "p" / "a.jsonl", entries)
    write_session(tmp_path / "p" / "b.jsonl", entries + [use("n2", "2026-11-04T00:00:00.000Z", "ls")])
    s = scan(tmp_path)
    assert (s.bash_total, s.hit_calls, s.wasted_seconds) == (3, 1, 5)
    assert sum(b for b, _, _ in s.weekly.values()) == s.bash_total


def test_scan_tolerates_broken_records(tmp_path):
    assert scan(tmp_path / "없음").bash_total == 0
    write_session(tmp_path / "p" / "s.jsonl", [
        {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": "a", "name": "Bash", "input": {"command": "python -"}}]}},
        use("b", "2026-11-01T00:00:00.000Z", "cat > /dev/null < /dev/null"),
        {"message": {"content": "그냥 글"}},
    ], raw_lines=["{깨진 JSON", "", "[1,2]"])
    s = scan(tmp_path)
    assert s.bash_total == 2 and s.hit_calls == 2 and s.wasted_seconds == 0


def test_summary_has_no_commands_or_paths(tmp_path):
    make_records(tmp_path, cmd_secret="echo SECRET-CMD", proj="SECRET-PROJ")
    s = scan(tmp_path)
    text = render_summary(s, tmp_path / "r.md") + render_detail(s)
    assert "SECRET-CMD" not in text and "SECRET-PROJ" not in text
    assert "주별 표:" in text and "2026-W45" in text


def _w(s):
    """터미널 화면 폭 — 한글 · 이모지(W/F)는 2칸."""
    import unicodedata
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in s)


def _row(lines, label):
    [line] = [x for x in lines if x.lstrip(" ·").startswith(label)]
    return line


def test_scan_sums_every_bash_execution_time(tmp_path):
    # 「총 Bash 실행」 — 모든 Bash 호출의 tool_use → tool_result 시간 합(1 + 10 + 120 + 0.5)
    make_records(tmp_path)
    assert scan(tmp_path).bash_seconds == 131.5


def test_summary_starts_with_tldr_block(tmp_path):
    make_records(tmp_path)
    lines = render_summary(scan(tmp_path), tmp_path / "r.md").split("\n")
    assert lines[0] == "placeholder-report"
    assert set(lines[1]) == {"━"} and lines[5] == lines[1]
    assert lines[2].startswith("📅 기간") and lines[2].endswith("2026-11-01 ~ 11-03 (3일)")
    assert lines[3].startswith("🕒 총 Bash 실행") and lines[3].endswith("0시간 2분")
    assert lines[4].startswith("💸 낭비실행시간") and lines[4].endswith("0시간 2분 (98.9%)")
    # 값이 시작하는 칸이 화면 폭으로 같다(한글 · 이모지 2칸)
    starts = {_w(x[:x.index(v)]) for x, v in zip(lines[2:5], ("2026", "0시간", "0시간"))}
    assert len(starts) == 1
    assert lines[6] == ""


def test_summary_detail_rows_are_plain_words_and_right_aligned(tmp_path):
    make_records(tmp_path)
    lines = render_summary(scan(tmp_path), tmp_path / "r.md").split("\n")
    rows = {
        "Claude 가 Bash 를 부름": "4", "할 일 없는 명령이 섞임": "3", "직접 대화한 세션에서": "2",
        "Claude 가 띄운 하위 에이전트에서": "1", "입력을 기다리다 120초 뒤 배경으로 밀림": "1",
        "placeholder-guard 가 막음(켠 뒤부터)": "1",
    }
    ends = set()
    for label, n in rows.items():
        line = _row(lines, label)
        assert line.split()[-1] == n or line.split()[-2] == n, line
        ends.add(_w(line[:line.rindex(n) + len(n)]))
    assert len(ends) == 1  # 호출 수가 같은 칸에서 끝난다
    assert "75.00%" in _row(lines, "할 일 없는 명령이 섞임")
    assert _row(lines, "몸이 빈 heredoc").split()[-1] == "1"
    assert all(_w(x) <= 66 for x in lines if not x.startswith("주별 표:"))
    assert "main" not in " ".join(lines) and "subagent" not in " ".join(lines)


def test_cache_skips_unchanged_files_and_rereads_changed(tmp_path, monkeypatch):
    import report
    root, cache = tmp_path / "projects", tmp_path / "cache.json"
    make_records(root)
    first = scan(root, cache)
    reads = []
    orig = report._read_file
    monkeypatch.setattr(report, "_read_file", lambda fp: reads.append(fp) or orig(fp))
    assert scan(root, cache) == first and reads == []  # 다 캐시에서
    write_session(root / "proj-a" / "s2.jsonl", [
        use("n1", "2026-11-05T00:00:00.000Z", "cat > x"), result("n1", "2026-11-05T00:00:03.000Z", "")])
    s = scan(root, cache)
    assert len(reads) == 1 and s.hit_calls == first.hit_calls + 1 and s.wasted_seconds == 133


def test_cache_corrupt_or_stale_is_ignored(tmp_path):
    root, cache = tmp_path / "projects", tmp_path / "cache.json"
    make_records(root)
    cache.write_text("{깨짐", encoding="utf-8")
    assert scan(root, cache).hit_calls == 3
    data = json.loads(cache.read_text(encoding="utf-8"))
    data["classifier"] = "옛판"  # 분류기가 바뀌면 캐시를 버린다
    for v in data["files"].values():
        v["hits"] = 999
    cache.write_text(json.dumps(data), encoding="utf-8")
    assert scan(root, cache).hit_calls == 3


def test_time_budget_saves_progress_and_resumes(tmp_path):
    # 첫 실행이 hook 제한 시간에 걸려 죽으면 매번 처음부터다 — 예산이 다하면 읽은 데까지 저장하고 알린다
    root, cache = tmp_path / "projects", tmp_path / "cache.json"
    make_records(root)
    part = scan(root, cache, budget_seconds=0)
    assert (part.files_done, part.files_total, part.hit_calls) == (0, 2, 0)
    # 막힌 프롬프트는 입력창에 되돌아온다 — 다시 치면 두 번 붙어 모델로 간다(2026-11-21 실측) · 엔터만 누르게 한다
    # 캐싱 도중에는 반쪽 숫자를 안 보이고 진행률만 보인다
    assert render_summary(part, tmp_path / "r.md").split("\n") == [
        "placeholder-report",
        "⏳ 캐싱 중입니다 — 기록 파일 2개 중 0개 (0%)",
        "   입력창의 placeholder-report 에서 엔터를 한 번 더 눌러 주세요.",
    ]
    full = scan(root, cache)
    assert (full.files_done, full.files_total, full.hit_calls) == (2, 2, 3)
    assert "캐싱 중" not in render_summary(full, tmp_path / "r.md")


def _version_of(scripts_dir):
    import sys
    # -B — 같은 초 · 같은 크기로 고친 사본에 낡은 .pyc 가 쓰이지 않게
    r = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", "import report; print(report._code_version())"],
                       cwd=str(scripts_dir), capture_output=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def test_cache_version_ignores_wording_but_follows_classifier_and_scan_version(tmp_path):
    # 문구만 고쳐도 캐시가 무효가 되면 다음 리포트가 다시 몇 분 걸린다
    copy = tmp_path / "scripts"
    shutil.copytree(str(SCRIPTS), str(copy), ignore=shutil.ignore_patterns("__pycache__"))
    base = _version_of(copy)
    rp = copy / "report.py"
    rp.write_text(rp.read_text(encoding="utf-8").replace("Enter 만 누르면", "Enter 를 누르면"), encoding="utf-8")
    assert _version_of(copy) == base
    t = rp.read_text(encoding="utf-8")
    assert t.count("SCAN_VERSION = ") == 1
    rp.write_text(re.sub(r"SCAN_VERSION = (\d+)", lambda m: "SCAN_VERSION = %d" % (int(m.group(1)) + 1), t),
                  encoding="utf-8")
    bumped = _version_of(copy)
    assert bumped != base
    cp = copy / "classify.py"
    cp.write_text(cp.read_text(encoding="utf-8") + "\n# 바뀜\n", encoding="utf-8")
    assert _version_of(copy) not in (base, bumped)


def test_cold_start_notice_first_then_reads(tmp_path):
    # hook 은 다 마친 뒤에야 글을 낸다 — 캐시가 없으면 읽기 전에 예상 시간부터 알리고 곧바로 끝낸다
    from report import cold_start_notice
    root, cache = tmp_path / "projects", tmp_path / "cache.json"
    make_records(root)
    note = cold_start_notice(root, cache)
    lines = note.split("\n")
    assert lines[0] == "placeholder-report"
    assert lines[1].startswith("사용자님의 Claude Code 기록 (파일 2개 · ") and lines[1].endswith("KB)")
    assert lines[2] == ""
    assert lines[3] == "⏳ 처음 실행은 캐싱이 필요합니다. (예상 시간 1분 안)"
    assert lines[4] == "   입력창의 placeholder-report 에서 엔터를 눌러 주세요."  # 짧으면 중간 안내 문장 없음
    assert len(lines) == 5
    assert cold_start_notice(root, cache) is None  # 안내는 한 번 — 다음 Enter 는 읽는다
    assert scan(root, cache).hit_calls == 3


def test_cold_start_notice_estimates_long_reads(tmp_path, monkeypatch):
    import report
    root, cache = tmp_path / "projects", tmp_path / "cache.json"
    make_records(root)
    monkeypatch.setattr(report, "READ_BYTES_PER_SECOND", 1.0)  # 아주 느린 컴퓨터 흉내 — 파일 크기(바이트) = 초
    size = sum(p.stat().st_size for p in root.rglob("*.jsonl"))
    note = report.cold_start_notice(root, cache)
    assert "⏳ 처음 실행은 캐싱이 필요합니다. (예상 시간 %d분)" % -(-size // 60) in note
    # 엔터마다 3분씩 읽는다 — 중간 안내는 필요한 엔터 수보다 하나 적다
    middle = -(-size // report.SCAN_BUDGET_SECONDS) - 1
    assert note.endswith("에서 엔터를 눌러 주세요. (중간 안내가 %d번쯤 나온 뒤 결과가 나옵니다)" % middle)


def test_cold_start_notice_again_when_cache_is_stale_and_not_without_records(tmp_path):
    from report import cold_start_notice
    root, cache = tmp_path / "projects", tmp_path / "cache.json"
    make_records(root)
    cache.write_text(json.dumps({"classifier": "옛판", "files": {}}), encoding="utf-8")
    assert cold_start_notice(root, cache) is not None
    assert cold_start_notice(tmp_path / "없음", tmp_path / "c2.json") is None  # 기록이 없으면 곧바로 리포트


def test_cold_start_skips_notice_when_cache_cannot_be_written(tmp_path):
    # 「안내함」 표시를 못 남기면 Enter 마다 안내만 나오고 영영 안 읽는다 — 그때는 안내 없이 읽는다
    from report import cold_start_notice
    root = tmp_path / "projects"
    make_records(root)
    cache = tmp_path / "cache-is-a-dir"
    cache.mkdir()
    assert cold_start_notice(root, cache) is None


def test_summary_when_no_records(tmp_path):
    text = render_summary(scan(tmp_path / "없음"), tmp_path / "r.md")
    assert "🕒 총 Bash 실행" in text and "(0.0%)" in text
