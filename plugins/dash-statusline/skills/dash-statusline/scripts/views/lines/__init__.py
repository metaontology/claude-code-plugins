from dataclasses import replace

from views.lines.style import default as style
from views.lines.lines import line1, line_turn, line2, line3, line_session, line4, line5


def _pad_fe0f_leading_icon(line: str) -> str:
    """agy TUI에서 FE0F variation-selector 이모지(🗃️, Ⓜ️ 등)의 폭이 1셀로 계산되는 문제를 보정한다.

    줄 맨 앞 토큰에 U+FE0F가 포함되어 있고 바로 뒤가 단일 공백이면 공백을 1칸 추가해
    모든 줄의 아이콘 뒤 텍스트 시작 열을 맞춘다.
    """
    idx = line.find(' ')
    if idx > 0 and '\ufe0f' in line[:idx] and not line[idx:].startswith('  '):
        return line[:idx] + '  ' + line[idx + 1:]
    return line


def assemble(context, turn, lang, model, effort, thinking, path, git, tools, report, telemetry='',
             session='Ⓜ️ ...', is_agy: bool = False) -> str:
    effective_style = replace(style, indent='') if is_agy else style
    lines = [
        line1.compose(context),
        line_turn.compose(turn),
        line2.compose(model, effort, thinking, lang, telemetry),
        line3.compose(path, git),
        line_session.compose(session),
        line4.compose(tools, effective_style),
    ]
    if report:
        lines.append(line5.compose(report, effective_style))
    if is_agy:
        lines = ['  ' + _pad_fe0f_leading_icon(ln) for ln in lines]
    return '\n'.join(lines)
