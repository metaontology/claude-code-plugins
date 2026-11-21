"""분류기 시험 — 손으로 지은 꼴만 쓴다(기록 원문은 넣지 않는다)."""
from classify import KINDS, classify


def kinds(cmd):
    return [h.kind for h in classify(cmd)]


def test_kinds_constant():
    assert KINDS == ("HEREDOC_EMPTY", "CAT_DEVNULL", "CAT_NOINPUT", "PY_DEVNULL", "PY_NOINPUT")


def test_empty_heredoc():
    assert kinds("python -X utf8 - <<'X'\nX") == ["HEREDOC_EMPTY"]
    assert kinds("python - <<'X'\n   \nX\necho ok") == ["HEREDOC_EMPTY"]


def test_empty_heredoc_into_file_has_target():
    [h] = classify("cat > __init__.py <<'EOF'\nEOF")
    assert (h.kind, h.target) == ("HEREDOC_EMPTY", "__init__.py")


def test_cat_devnull():
    assert kinds("cat > /dev/null < /dev/null; true") == ["CAT_DEVNULL"]
    assert kinds("cd x && cat >> t.py < /dev/null; tail -n 3 t.py") == ["CAT_DEVNULL"]
    assert kinds("cat > /dev/null 2>&1 <&-; ls") == ["CAT_DEVNULL"]
    [h] = classify("cat >> t.py < /dev/null")
    assert h.target == "t.py"


def test_cat_noinput():
    assert kinds("ls; cat > ts.py") == ["CAT_NOINPUT"]
    assert kinds("cat > /dev/null; printf a > m.txt") == ["CAT_NOINPUT"]


def test_python_stdin():
    assert kinds("python -X utf8 - < /dev/null") == ["PY_DEVNULL"]
    assert kinds("uv run --with x python -") == ["PY_NOINPUT"]
    assert kinds("py -3 -") == ["PY_NOINPUT"]


def test_several_hits_in_one_call():
    assert kinds("cat > /dev/null < /dev/null; python -") == ["CAT_DEVNULL", "PY_NOINPUT"]


def test_normal_commands_pass():
    for cmd in [
        "cat file.txt", "cat a b > c", "echo x | cat", "cat < in.txt > out.txt",
        "git log | cat", "echo hi | python -", "python - <<'X'\nprint(1)\nX",
        "python -c \"print(1)\"", "python script.py -", "python -m pytest -",
        "cat <<'EOF' > f.txt\nhello\nEOF", ": > empty.txt", "touch a",
    ]:
        assert classify(cmd) == [], cmd


def test_quoted_operators_are_not_split():
    for cmd in ["echo 'a && cat > b'", "python -c \"x; cat\"", "# cat > x",
                "grep \" - \" f", "echo \"a <<EOF\"", "echo 'python -'"]:
        assert classify(cmd) == [], cmd


def test_heredoc_in_command_substitution():
    cmd = "git commit -m \"$(cat <<'EOF'\n제목\n\n본문\nEOF\n)\""
    assert classify(cmd) == []


def test_crlf_delimiter():
    assert classify("python - <<'X'\r\nprint(1)\r\nX\r\n") == []
    assert kinds("python - <<'X'\r\nX\r\n") == ["HEREDOC_EMPTY"]


def test_unclosed_heredoc_is_not_blocked():
    assert classify("python - <<'X'\nprint(1)") == []


def test_unclosed_heredoc_without_any_body_is_empty():
    # 닫는 줄도 몸도 없으면 bash 는 빈 몸으로 읽는다
    assert kinds("python - \"a b\" <<'EOF' 2>&1 | head -0; echo") == ["HEREDOC_EMPTY"]


def test_fragment_is_truncated():
    [h] = classify("cat > " + "a" * 300)
    assert h.kind == "CAT_NOINPUT" and len(h.fragment) <= 200


def test_group_inherits_stdin_not_blocked():
    # 묶음({ } · ( ) · do … done)은 바깥 파이프 · redirect 를 stdin 으로 물려받는다
    for cmd in ["git diff | { echo header; cat; }", "echo x | (cat)", "{ echo header; cat; } < body.txt",
                "git log | { head -n 1; cat > rest.txt; }", "while read f; do cat; done < list.txt",
                "ls | while read f; do python - \"$f\"; done"]:
        assert classify(cmd) == [], cmd


def test_group_still_blocks_self_contained_forms():
    assert kinds("{ cat > /dev/null < /dev/null; }") == ["CAT_DEVNULL"]
    assert kinds("(python - <<'X'\nX\n)") == ["HEREDOC_EMPTY"]


def test_case_patterns_not_blocked():
    assert classify("case \"$c\" in\n  cat) echo meow ;;\nesac") == []
    assert classify("case \"$c\" in\n  cat|dog) echo pet ;;\n  *) echo other ;;\nesac") == []


def test_arithmetic_command_not_heredoc():
    assert classify("(( x = 1 << 3 )); echo $x") == []
    assert classify("(( 1 << 3 ))") == []


def test_quoted_or_escaped_heads_are_not_judged():
    # 거르기(run.sh)는 글자 그대로 본다 — 분류기도 따옴표 · 이스케이프 · 대문자 꼴은 판정하지 않는다
    for cmd in ["c\\at > x", "ca''t > x", "'cat' > x", "python '-' < /dev/null", "PYTHON - < /dev/null"]:
        assert classify(cmd) == [], cmd


def test_empty_here_string_counts_as_dev_null():
    # 빈 here-string 은 `< /dev/null` 과 같다 — cat · python - 에 그것뿐이면 할 일 없음(기록 6건 · 2026-11-21)
    assert kinds("cat > /dev/null <<< \"\" ; uv run python -c 'x'") == ["CAT_DEVNULL"]
    assert kinds("mkdir -p t && cat > /dev/null <<<''") == ["CAT_DEVNULL"]
    assert kinds("python -X utf8 - \"$S\" <<< \"\" 2>/dev/null") == ["PY_DEVNULL"]


def test_here_string_with_data_or_on_other_commands_is_not_blocked():
    # 묻는 도구에 빈 입력을 주는 정상 쓰임 · 진짜 스크립트에 빈 입력 · 내용이 있는 here-string
    for cmd in ["git commit -q -F - <<< \"\"", "timeout 10 python -X utf8 -c \"$dump\" f <<< ''",
                "npm init <<< \"\"", "read x <<< \"\"", "cat <<< \"hello\"", "python - <<< \"print(1)\"",
                "cat <<< \"$body\" > f.txt"]:
        assert classify(cmd) == [], cmd


def test_empty_heredoc_only_blocks_cat_or_python_stdin():
    # 빈 heredoc · 빈 here-string · < /dev/null 을 한 기준으로 — cat · python - 에 빈 입력뿐일 때만(2026-11-21)
    # 기록의 진단 2건(빈 heredoc 의 stdin 을 들여다본 실험)은 정상이다
    for cmd in ["ls -l /proc/self/fd/0 <<'EOF'\nEOF",
                "python -c \"import sys;print(sys.stdin.isatty())\" <<'EOF'\nEOF",
                "mysql db <<'EOF'\nEOF", "cat a.txt <<'EOF'\nEOF",
                "timeout 5 python - <<'EOF'\nEOF"]:  # 마지막은 받아들인 놓침(머리가 timeout)
        assert classify(cmd) == [], cmd
    assert kinds("uv run python -X utf8 - <<'X'\nX") == ["HEREDOC_EMPTY"]
    assert kinds("cat <<'EOF'\nEOF") == ["HEREDOC_EMPTY"]


def test_non_string():
    assert classify(None) == [] and classify(123) == []
