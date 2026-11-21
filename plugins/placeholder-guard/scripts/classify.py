"""Bash 명령 글에서 Placeholder Command 다섯 꼴을 찾는다 — 가드와 리포트가 함께 쓰는 유일한 판정.

꼴
  HEREDOC_EMPTY  몸이 빈(공백뿐인) heredoc
  CAT_DEVNULL    cat 의 입력이 `< /dev/null` · `<&-` 뿐이다
  CAT_NOINPUT    cat 에 파일 인자 · `<` · heredoc · 파이프 입력이 없다(표준입력을 기다린다)
  PY_DEVNULL     `python … -` 의 입력이 `< /dev/null` 뿐이다
  PY_NOINPUT     `python … -` 에 입력이 없다

방법 — 따옴표 · `$( )` · 백틱 · `${ }` 를 아는 낱말 나누기로 명령을 단계(stage)로 나누고, 단계마다
첫 낱말과 redirect 로 판다. `$( )` · 백틱 · 프로세스 치환 안은 낱말 하나로 보고 판정하지 않는다.
"""
import re
from typing import List, NamedTuple, Optional, Tuple

KINDS: Tuple[str, ...] = ("HEREDOC_EMPTY", "CAT_DEVNULL", "CAT_NOINPUT", "PY_DEVNULL", "PY_NOINPUT")

FRAGMENT_MAX = 200


class Hit(NamedTuple):
    kind: str
    fragment: str
    target: Optional[str]


class _Tok:
    """낱말(W) · 구분자(OP) · redirect(R) 하나."""

    __slots__ = ("kind", "value", "raw", "op", "target", "heredoc")

    def __init__(self, kind, value="", raw="", op="", target=None, heredoc=None):
        self.kind = kind
        self.value = value  # 따옴표를 푼 글(W) · 구분자 글(OP) · 앞에 붙은 fd 숫자(R)
        self.raw = raw  # 원래 글(조각 표시용)
        self.op = op  # redirect 연산자(R)
        self.target = target  # redirect 대상의 풀린 글(R)
        self.heredoc = heredoc  # heredoc 이면 {"empty": bool, "closed": bool}


_WORD_END = set(" \t\r\n;&|<>()")
_DEVNULL = "/dev/null"


class _Lexer:
    def __init__(self, s: str):
        self.s = s
        self.n = len(s)

    # ── 낱말 안의 묶음(따옴표 · 치환)을 건너뛰는 도우미 ──────────────────

    def skip_single(self, i: int) -> int:
        """s[i] == "'" — 닫는 따옴표 다음 자리."""
        j = self.s.find("'", i + 1)
        return self.n if j < 0 else j + 1

    def skip_double(self, i: int) -> int:
        """s[i] == '"' — 닫는 따옴표 다음 자리. 안의 `$( )` · 백틱은 재귀로 건넌다."""
        s, n = self.s, self.n
        i += 1
        while i < n:
            c = s[i]
            if c == "\\":
                i += 2
            elif c == '"':
                return i + 1
            elif c == "$" and i + 1 < n and s[i + 1] in "({":
                i = self.skip_dollar(i)
            elif c == "`":
                i = self.skip_backtick(i)
            else:
                i += 1
        return n

    def skip_backtick(self, i: int) -> int:
        s, n = self.s, self.n
        i += 1
        while i < n:
            if s[i] == "\\":
                i += 2
            elif s[i] == "`":
                return i + 1
            else:
                i += 1
        return n

    def skip_dollar(self, i: int) -> int:
        """s[i] == '$' 이고 다음이 `(` 나 `{` — 짝이 맞는 닫는 괄호 다음 자리."""
        if self.s[i + 1] == "(":
            _, j = self.lex(i + 2, sub=True)
            return j
        # ${ … } — 중괄호 짝만 센다(따옴표는 건넌다)
        s, n = self.s, self.n
        depth, j = 1, i + 2
        while j < n and depth:
            c = s[j]
            if c == "\\":
                j += 2
                continue
            if c == "'":
                j = self.skip_single(j)
                continue
            if c == '"':
                j = self.skip_double(j)
                continue
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
            j += 1
        return j

    def skip_arith(self, i: int) -> int:
        """s[i:i+2] == '((' — 괄호 짝이 다 닫히는 자리 다음."""
        s, n = self.s, self.n
        depth, j = 0, i
        while j < n:
            c = s[j]
            if c == "'":
                j = self.skip_single(j)
                continue
            if c == '"':
                j = self.skip_double(j)
                continue
            if c == "(":
                depth += 1
            elif c == ")":
                depth -= 1
                if depth == 0:
                    return j + 1
            j += 1
        return n

    # ── 낱말 하나 ───────────────────────────────────────────────

    def read_word(self, i: int) -> Tuple[str, str, int]:
        """(풀린 글, 원래 글, 다음 자리)."""
        s, n = self.s, self.n
        start = i
        val = []
        while i < n:
            c = s[i]
            if c in "<>" and i + 1 < n and s[i + 1] == "(":
                j = self.lex(i + 2, sub=True)[1]  # 프로세스 치환
                val.append(s[i:j])
                i = j
                continue
            if c in _WORD_END:
                break
            if c == "\\":
                if i + 1 < n and s[i + 1] == "\n":
                    i += 2
                    continue
                val.append(s[i + 1:i + 2])
                i += 2
            elif c == "'":
                j = self.skip_single(i)
                val.append(s[i + 1:j - 1])
                i = j
            elif c == '"':
                j = self.skip_double(i)
                val.append(s[i + 1:j - 1])
                i = j
            elif c == "`":
                j = self.skip_backtick(i)
                val.append(s[i:j])
                i = j
            elif c == "$" and i + 1 < n and s[i + 1] in "({":
                j = self.skip_dollar(i)
                val.append(s[i:j])
                i = j
            else:
                val.append(c)
                i += 1
        return "".join(val), s[start:i], i

    def skip_blank(self, i: int) -> int:
        s, n = self.s, self.n
        while i < n:
            if s[i] in " \t\r":
                i += 1
            elif s[i] == "\\" and i + 1 < n and s[i + 1] == "\n":
                i += 2
            else:
                break
        return i

    # ── heredoc 몸 ─────────────────────────────────────────────

    def read_bodies(self, i: int, pending: List[Tuple[_Tok, str, bool]]) -> int:
        """i 는 줄바꿈 다음 자리. 쌓인 heredoc 몸을 차례로 읽고 다음 자리를 돌려준다."""
        s, n = self.s, self.n
        for tok, delim, strip_tabs in pending:
            body_nonblank = False
            closed = False
            while i < n:
                e = s.find("\n", i)
                line = s[i:] if e < 0 else s[i:e]
                i = n if e < 0 else e + 1
                cmp = line.rstrip("\r")
                if strip_tabs:
                    cmp = cmp.lstrip("\t")
                if cmp == delim:
                    closed = True
                    break
                if line.strip():
                    body_nonblank = True
            # 닫히지 않았어도 남은 줄이 다 비었으면 bash 는 빈 몸으로 읽는다
            tok.heredoc = {"empty": not body_nonblank, "closed": closed}
        pending.clear()
        return i

    # ── 본체 ────────────────────────────────────────────────────

    def lex(self, i: int = 0, sub: bool = False) -> Tuple[List[_Tok], int]:
        """토큰 목록과 끝 자리. sub=True 면 짝 없는 `)` 에서 멈추고 그 다음 자리를 돌려준다."""
        s, n = self.s, self.n
        toks: List[_Tok] = []
        pending: List[Tuple[_Tok, str, bool]] = []
        depth = 0
        at_word_start = True
        while i < n:
            i = self.skip_blank(i)
            if i >= n:
                break
            c = s[i]
            if c == "\n":
                toks.append(_Tok("OP", "\n", "\n"))
                i += 1
                if pending:
                    i = self.read_bodies(i, pending)
                continue
            if c == "#":
                e = s.find("\n", i)
                i = n if e < 0 else e
                continue
            if c == ")":
                if sub and depth == 0:
                    return toks, i + 1
                depth = max(0, depth - 1)
                toks.append(_Tok("OP", ")", ")"))
                i += 1
                continue
            if c == "(" and s[i + 1:i + 2] == "(":  # 산술 명령 (( … )) — 안의 << 는 heredoc 이 아니다
                j = self.skip_arith(i)
                toks.append(_Tok("W", s[i:j], s[i:j]))
                i = j
                continue
            if c == "(":
                depth += 1
                toks.append(_Tok("OP", "(", "("))
                i += 1
                continue
            # 구분자
            m = re.match(r";;&?|;&|;|&&|\|\||\|&|\|", s[i:i + 3])
            if m:
                toks.append(_Tok("OP", m.group(0), m.group(0)))
                i += len(m.group(0))
                continue
            # redirect — 앞의 숫자 fd 도 함께
            m = re.match(r"(\d*)(&>>|&>|<<<|<<-|<<|<>|<&|>>|>\||>&|<(?!\()|>(?!\())", s[i:i + 8])
            if m:
                op = m.group(2)
                start = i
                i += len(m.group(0))
                i = self.skip_blank(i)
                val, raw, i = self.read_word(i)
                tok = _Tok("R", value=m.group(1), op=op, target=val, raw=s[start:i].strip())
                if op in ("<<", "<<-"):
                    pending.append((tok, val, op == "<<-"))
                toks.append(tok)
                continue
            if c == "&":
                toks.append(_Tok("OP", "&", "&"))
                i += 1
                continue
            val, raw, j = self.read_word(i)
            if j == i:  # 읽을 것이 없으면 한 글자 건넌다(무한 반복 막기)
                i += 1
                continue
            toks.append(_Tok("W", val, raw))
            i = j
        if pending:  # 여는 줄 뒤에 줄바꿈조차 없다 — 몸이 없다
            for tok, _, _ in pending:
                tok.heredoc = {"empty": True, "closed": False}
        return toks, n


# ── 단계 판정 ───────────────────────────────────────────────────

_SEPARATORS = {";", ";;", ";&", ";;&", "&&", "||", "|", "|&", "&", "\n", "(", ")"}
_LEAD_WORDS = {"then", "do", "else", "elif", "if", "while", "until", "!", "{", "}", "time", "command", "nohup"}
_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\[[^]]*\])?\+?=")
# 대소문자를 가린다 — run.sh 거르기가 글자 그대로 `python` · `py` 를 찾는다(상위 집합 조건)
_PY = re.compile(r"^(?:.*[/\\])?(?:python(?:3(?:\.\d+)?)?|py)(?:\.exe)?$")
_OPENERS = {"{", "do", "then"}  # 이 낱말로 시작하는 단계부터 묶음 안이다
_CLOSERS = {"}", "done", "fi"}  # 이 낱말로 시작하는 단계에서 묶음이 끝난다
_UV_OPTS_WITH_ARG = {"--with", "--python", "-p", "--project", "--directory", "--with-requirements", "--env-file", "--group", "--extra"}


def _first_raw(stage: List[_Tok]) -> str:
    for t in stage:
        if t.kind == "W":
            return t.raw
    return ""


def _stages(toks: List[_Tok]):
    """(토큰 목록, 파이프 뒤인가, 묶음 깊이) 를 차례로 낸다.

    묶음({ } · ( ) · do … done · then … fi) 안의 단계는 바깥의 파이프 · redirect 를 stdin 으로
    물려받을 수 있어 깊이를 함께 낸다. 깊이 0 에서 짝 없는 `)` 로 끝나는 파이프라인은 case 패턴이라 버린다.
    """
    depth = 0
    line: list = []  # 마지막 파이프 아닌 구분자 뒤로 모인 단계들(파이프라인 하나)
    cur: List[_Tok] = []
    piped = False

    def close_stage():
        nonlocal depth
        if not cur:
            return
        head = _first_raw(cur)
        if head in ("else", "elif"):
            judged = depth
        elif head in _OPENERS:
            depth += 1
            judged = depth
        else:
            judged = depth
        line.append((list(cur), piped, judged))
        if head in _CLOSERS or head == "elif":
            depth = max(0, depth - 1)

    for t in toks:
        if not (t.kind == "OP" and t.value in _SEPARATORS):
            cur.append(t)
            continue
        close_stage()
        cur = []
        if t.value == ")" and depth == 0:
            line.clear()  # case 패턴(`cat)` · `cat|dog)`)
        elif t.value not in ("|", "|&"):  # 파이프면 파이프라인이 이어진다 — 쌓아 둔다
            for item in line:
                yield item
            line.clear()
        if t.value == "(":
            depth += 1
        elif t.value == ")":
            depth = max(0, depth - 1)
        piped = t.value in ("|", "|&")
    close_stage()
    for item in line:
        yield item


def _inputs(redirs: List[_Tok]):
    """(입력 종류 목록) — 'devnull' · 'file' · 'data'(heredoc 몸 · here-string · fd 복제)."""
    out = []
    for r in redirs:
        if r.op in ("<<", "<<-"):
            out.append("data")
        elif r.op == "<<<":
            # 빈 here-string(`<<< ""` · `<<<''`)은 `< /dev/null` 과 같다 — 내용이 있으면 진짜 입력
            out.append("devnull" if r.target.strip() == "" else "data")
        elif r.op == "<&":
            out.append("devnull" if r.target == "-" else "data")
        elif r.op in ("<", "<>"):
            out.append("devnull" if r.target == _DEVNULL else "file")
    return out


def _stdout_target(redirs: List[_Tok]) -> Optional[str]:
    """표준출력이 가는 파일(마지막 redirect 기준) · `/dev/null` 이나 redirect 가 없으면 None."""
    target = None
    for r in redirs:
        to_stdout = r.op in ("&>", "&>>") or (r.op in (">", ">>", ">|") and r.value in ("", "1"))
        if to_stdout:
            target = None if r.target == _DEVNULL else r.target
    return target


def _python_stdin_script(words: List[str]) -> Optional[bool]:
    """python 꼴이면 첫 위치 인자가 `-` 인지(True/False) · python 이 아니면 None."""
    k = 0
    if len(words) >= 2 and words[0] == "uv" and words[1] == "run":
        k = 2
        while k < len(words) and words[k].startswith("-"):
            k += 2 if words[k] in _UV_OPTS_WITH_ARG else 1
    if k >= len(words) or not _PY.match(words[k]):
        return None
    k += 1
    while k < len(words):
        w = words[k]
        if w == "-":
            return True
        if w in ("-c", "-m") or w.startswith("-c") and len(w) > 2:
            return False
        if w in ("-X", "-W", "-Q"):
            k += 2
            continue
        if w.startswith("-"):
            k += 1
            continue
        return False  # 스크립트 파일 이름
    return False


def _fragment(stage: List[_Tok]) -> str:
    text = " ".join(t.raw for t in stage).strip()
    return text[:FRAGMENT_MAX]


def _judge(stage: List[_Tok], piped: bool, depth: int) -> Optional[Hit]:
    """단계 하나의 판정. depth > 0(묶음 안)이면 바깥에서 stdin 을 물려받을 수 있어 「입력 없음」 꼴은 내지 않는다."""
    redirs = [t for t in stage if t.kind == "R"]
    # 머리 낱말 · `-` 는 원래 글자(raw)로 본다 — 따옴표 · 이스케이프가 섞인 꼴은 판정하지 않는다(run.sh 거르기와 맞춘다)
    words = [t.raw for t in stage if t.kind == "W"]
    target = _stdout_target(redirs)
    while words and (words[0] in _LEAD_WORDS or words[0] in ("else", "elif") or _ASSIGN.match(words[0])):
        words = words[1:]
    if not words:
        return None
    head = words[0]
    stdin_script = _python_stdin_script(words)
    cat_reads_stdin = head == "cat" and not any(
        a in ("--help", "--version") or (a != "-" and not a.startswith("-")) for a in words[1:])
    # 빈 heredoc 은 cat · python - 의 입력일 때만 — 다른 명령에 빈 입력을 주는 것은 정상 쓰임일 수 있다
    # (기록의 진단 2건 · 빈 here-string · < /dev/null 과 같은 기준). heredoc 은 파이프보다 앞서 stdin 이 된다.
    if (cat_reads_stdin or stdin_script) and any(r.heredoc and r.heredoc["empty"] for r in redirs):
        return Hit("HEREDOC_EMPTY", _fragment(stage), target)
    inputs = _inputs(redirs)
    no_input_ok = depth == 0
    if head == "cat":
        if not cat_reads_stdin or piped:
            return None
        if "data" in inputs or "file" in inputs:
            return None
        if not inputs:
            return Hit("CAT_NOINPUT", _fragment(stage), target) if no_input_ok else None
        return Hit("CAT_DEVNULL", _fragment(stage), target)
    if stdin_script:
        if piped or "data" in inputs or "file" in inputs:
            return None
        if not inputs:
            return Hit("PY_NOINPUT", _fragment(stage), target) if no_input_ok else None
        return Hit("PY_DEVNULL", _fragment(stage), target)
    return None


def classify(cmd: object) -> List[Hit]:
    """명령 글에 든 Placeholder Command 조각들. 없거나 문자열이 아니면 빈 목록."""
    if not isinstance(cmd, str) or not cmd:
        return []
    toks, _ = _Lexer(cmd).lex()
    hits = []
    for stage, piped, depth in _stages(toks):
        h = _judge(stage, piped, depth)
        if h:
            hits.append(h)
    return hits
