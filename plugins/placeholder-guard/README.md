# placeholder-guard

Claude Code 의 5.5 세대 모델이 Bash 도구로 보내는 **할 일 없는 명령(Placeholder Commands)** 을 실행 전에 막는 hook 플러그인입니다. 이런 명령은 아무것도 옮기지 않거나, 표준입력을 기다리다 120초 뒤 배경으로 밀려 작업을 멈춥니다.

## 막는 꼴

| 꼴 | 예 |
| --- | --- |
| 몸이 빈 heredoc(cat · `python -` 의 입력일 때) | `python -X utf8 - <<'X'` 다음 줄 `X` |
| 입력이 `/dev/null` 뿐인 cat | `cat > /dev/null < /dev/null; true` · `cat > /dev/null <<< ""`(빈 here-string 도 같다) |
| 입력 없는 cat | `cat > 파일` |
| 입력이 `/dev/null` 뿐인 `python -` | `python -X utf8 - < /dev/null` |
| 입력 없는 `python -` | `python -X utf8 -` |

막히면 모델은 「그 조각만 빼고 나머지를 다시 보내십시오」라는 까닭을 받습니다. 진짜 작업이 함께 든 호출이면 그 조각만 빼고 다시 보냅니다. 빈 파일을 만드는 `cat > 파일 <<'EOF'` 같은 꼴도 막으며, 이때는 `: > 파일` 이나 Write 도구를 쓰라고 안내합니다. Bash 도구만 봅니다(PowerShell 도구는 보지 않습니다).

## 요구사항

- **Python 3.8 이상이 `python3` 이나 `python` 으로 PATH 에 있어야 합니다.** 없으면 가드는 아무것도 막지 않고 통과시킵니다.
- bash(Windows 는 Claude Code 가 쓰는 Git Bash).

## 설치 · 끄기

```
/plugin install placeholder-guard@metaontology-claude-code-plugins
/plugin disable placeholder-guard
```

## placeholder-report

프롬프트에 `placeholder-report` 만 입력하면 모델을 거치지 않고(토큰 0) 이 컴퓨터 세션 기록의 집계를 보여 줍니다.

```
placeholder-report
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
📅 기간           2026-08-24 ~ 11-21 (90일)
🕒 총 Bash 실행   296시간 19분
💸 낭비실행시간   10시간 9분 (3.4%)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
(그 아래 「자세히」 — Bash 호출 수 · 할 일 없는 명령이 섞인 호출 수와 비율 · 직접 대화한 세션 / 하위 에이전트 ·
 120초 뒤 배경으로 밀린 수 · 가드가 막은 수 · 어떤 명령이었나)
```

- **총 Bash 실행** — 모든 Bash 호출을 보낸 시각부터 결과가 온 시각까지를 더한 시간입니다.
- **낭비실행시간** — 그중 할 일 없는 명령이 섞인 호출의 실행 시간과 그 비율입니다(같은 호출의 진짜 작업 시간도 들어갑니다).
- 주별 표는 `~/.claude/placeholder-guard/report.md` 에 씁니다. 집계만 내고 명령 원문은 내지 않습니다.

처음 실행은 기록 양에 따라 몇 분 걸릴 수 있습니다(파일별 집계를 `~/.claude/placeholder-guard/cache.json` 에 캐시해 다음부터는 몇 초입니다). 그래서 처음에는 읽기 전에 기록 크기와 예상 시간부터 알려 주고 곧바로 끝납니다 — Enter 를 누르면 읽기 시작합니다. 3분 안에 다 못 읽으면 읽은 데까지 보여 줍니다. 그때 입력창에 `placeholder-report` 가 되돌아와 있으니 **Enter 만 누르면** 이어서 읽습니다 — 글을 다시 치면 두 번 붙어(`placeholder-reportplaceholder-report`) 모델로 넘어갑니다.
