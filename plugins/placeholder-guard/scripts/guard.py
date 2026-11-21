"""PreToolUse(Bash) hook — Placeholder Command 가 든 호출을 막고 까닭을 stderr 로 돌려준다.

입력은 hook JSON(stdin). 꼴이 없거나 입력이 깨졌으면 exit 0. 스크립트 예외는 exit 1(비차단).
막을 때는 전용 코드 BLOCK_EXIT(3)를 낸다 — run.sh 가 그것만 hook 의 2 로 바꾼다. python 은 스크립트를 못 열거나
옵션을 모를 때 스스로 2 를 내므로, 2 를 그대로 넘기면 고장이 「막음」이 된다.
"""
import json
import sys
from typing import List, Tuple

from classify import Hit, classify

KIND_TEXT = {
    "HEREDOC_EMPTY": "몸이 빈 heredoc 입니다",
    "CAT_DEVNULL": "입력이 /dev/null 뿐인 cat 입니다",
    "CAT_NOINPUT": "입력 없는 cat 은 표준입력을 기다리다 멈춥니다",
    "PY_DEVNULL": "입력이 /dev/null 뿐인 python - 입니다",
    "PY_NOINPUT": "입력 없는 python - 은 표준입력을 기다리다 멈춥니다",
}

BLOCK_EXIT = 3

# 리포트가 「막힌 호출」을 세는 표지 — 바꾸지 않는다
HEAD = "placeholder-guard: 이 호출에 할 일 없는 조각이 있어 막았습니다."


def build_reason(hits: List[Hit]) -> str:
    """모델에게 돌려줄 까닭 글."""
    lines = [HEAD]
    lines += ["- `%s` — %s" % (h.fragment, KIND_TEXT[h.kind]) for h in hits]
    lines.append("그 조각만 빼고 나머지를 다시 보내십시오. 보낼 것이 없으면 도구를 부르지 않습니다.")
    if any(h.target for h in hits):
        lines.append("빈 파일이 목적이면 `: > 파일` 이나 Write 도구를 쓰십시오.")
    return "\n".join(lines)


def main(stdin_text: str) -> Tuple[int, str]:
    """(exit 코드, stderr 글)."""
    try:
        data = json.loads(stdin_text)
    except ValueError:
        return 0, ""
    if not isinstance(data, dict) or data.get("tool_name") != "Bash":
        return 0, ""
    tool_input = data.get("tool_input")
    cmd = tool_input.get("command") if isinstance(tool_input, dict) else None
    hits = classify(cmd)
    if not hits:
        return 0, ""
    return BLOCK_EXIT, build_reason(hits)


if __name__ == "__main__":
    try:
        code, err = main(sys.stdin.buffer.read().decode("utf-8", "replace"))
    except Exception as e:  # 가드가 고장 나도 작업은 막지 않는다
        code, err = 1, "placeholder-guard: 내부 오류입니다 — %s" % type(e).__name__
    if err:
        sys.stderr.buffer.write(err.encode("utf-8"))
        sys.stderr.flush()
    sys.exit(code)
