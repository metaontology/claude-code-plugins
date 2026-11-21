"""가드 hook 시험 — PreToolUse 입출력 · 까닭 글 · 실행기."""
import json
import pathlib
import shutil
import subprocess
import sys

from classify import classify
from guard import build_reason, main

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "scripts"


def payload(cmd, tool="Bash"):
    return json.dumps({"tool_name": tool, "tool_input": {"command": cmd}})


def test_blocks_with_reason():
    code, err = main(payload("cat > /dev/null < /dev/null; ls"))
    assert code == 3  # BLOCK_EXIT — run.sh 가 2 로 바꾼다
    assert err.startswith("placeholder-guard: 이 호출에 할 일 없는 조각이 있어 막았습니다.")
    assert "입력이 /dev/null 뿐인 cat 입니다" in err
    assert "그 조각만 빼고 나머지를 다시 보내십시오." in err


def test_empty_file_hint_only_with_target():
    assert "Write 도구" in build_reason(classify("cat > a.py <<'EOF'\nEOF"))
    assert "Write 도구" not in build_reason(classify("cat > /dev/null < /dev/null"))


def test_passes_normal_and_other_tools():
    assert main(payload("ls -la")) == (0, "")
    assert main(payload("cat > /dev/null < /dev/null", tool="PowerShell")) == (0, "")


def test_malformed_input_never_blocks():
    for text in ["", "not json", json.dumps({"tool_name": "Bash", "tool_input": {"command": 3}}),
                 json.dumps({"tool_name": "Bash"}), json.dumps([1, 2]),
                 payload("python - <<'X'\nprint(1)")]:
        code, _ = main(text)
        assert code == 0, text


def test_process_exit_code_and_utf8():
    # guard.py 는 막을 때 전용 코드 3 을 낸다 — run.sh 만 그것을 hook 의 2 로 바꾼다
    r = subprocess.run([sys.executable, "-X", "utf8", str(SCRIPTS / "guard.py")],
                       input=payload("python -"), capture_output=True, encoding="utf-8")
    assert r.returncode == 3 and "표준입력을 기다리다 멈춥니다" in r.stderr


def test_interpreter_exit_2_never_becomes_block(tmp_path):
    # python 이 스크립트를 못 열거나 옵션을 모르면 스스로 exit 2 를 낸다 — 그것이 「막음」이 되면 안 된다
    env = _fake_python_env(tmp_path, body="echo 'Unknown option: -X' >&2\nexit 2\n")
    for name in ("guard", "report"):
        text = payload("cat a.txt") if name == "guard" else json.dumps({"prompt": "placeholder-report"})
        r = subprocess.run([BASH, str(SCRIPTS / "run.sh"), name], input=text,
                           capture_output=True, encoding="utf-8", env=env)
        assert r.returncode != 2, name


def test_prefilter_lets_through_every_form_the_classifier_blocks():
    # 거르기는 분류기의 상위 집합이어야 한다 — 진짜 run.sh · 진짜 python 으로 막히는지 본다
    for cmd in ["python -\r\necho hi", "python\t- < /dev/null", "(python - < /dev/null)","py.exe - < /dev/null",
                "echo a;\rcat", "echo a;\tcat > x", "python3.12 - < /dev/null"]:
        assert classify(cmd), cmd
        r = subprocess.run([BASH, str(SCRIPTS / "run.sh"), "guard"], input=payload(cmd),
                           capture_output=True, encoding="utf-8")
        assert r.returncode == 2, cmd


BASH = shutil.which("bash")  # Windows 의 System32 WSL bash 가 아니라 PATH 의 bash(Git Bash)


def _fake_python_env(tmp_path, body="echo FAKE >&2\nexit 1\n"):
    """불리면 body 를 도는 가짜 python3 · python 을 PATH 맨 앞에 둔다(기본: stderr 에 FAKE)."""
    for name in ("python3", "python"):
        f = tmp_path / name
        f.write_text("#!/usr/bin/env bash\n" + body, encoding="utf-8")
        f.chmod(0o755)
    import os
    env = dict(os.environ)
    env["PATH"] = str(tmp_path) + os.pathsep + env.get("PATH", "")
    return env


def _reaches_python(tmp_path, cmd):
    r = subprocess.run([BASH, str(SCRIPTS / "run.sh"), "guard"], input=payload(cmd),
                       capture_output=True, encoding="utf-8", env=_fake_python_env(tmp_path))
    if "FAKE" not in r.stderr:
        assert r.returncode == 0 and r.stderr == ""
    return "FAKE" in r.stderr


def test_run_sh_prefilter_passes_plain_commands(tmp_path):
    # 꼴의 글자가 없으면 python 을 띄우지 않고 곧바로 통과한다
    for cmd in ["ls -la && git status", "concat a b", "python script.py", "uv run python -m pytest",
                "/bin/cat x", "grep -r category ."]:
        assert not _reaches_python(tmp_path, cmd), cmd


def test_run_sh_prefilter_still_runs_python_for_candidates(tmp_path):
    for cmd in ["cat a.txt", "ls\ncat > x", "a;cat", "python -X utf8 -", "py -3 -",
                "python - < /dev/null", "python -\nls", "echo <<X\nX", "(cat)"]:
        assert _reaches_python(tmp_path, cmd), cmd


def test_run_sh_is_checked_out_with_lf():
    # Windows 의 core.autocrlf=true 가 run.sh 를 CRLF 로 꺼내면 bash 가 `$'\r'` 로 죽는다
    root = SCRIPTS.parent
    attrs = (root / ".gitattributes").read_text(encoding="utf-8")
    assert "*.sh text eol=lf" in attrs
    assert b"\r" not in (SCRIPTS / "run.sh").read_bytes()


def test_run_sh_execs_guard_once():
    r = subprocess.run([BASH, str(SCRIPTS / "run.sh"), "guard"],
                       input=payload("cat > /dev/null < /dev/null"), capture_output=True, encoding="utf-8")
    assert r.returncode == 2 and r.stderr.count("placeholder-guard:") == 1
