---
name: dash-statusline
description: Use when installing, configuring, or updating the dash-statusline status line for Claude Code and Antigravity (agy) — registering it in ~/.claude/settings.json (and ~/.gemini/antigravity-cli/settings.json when present), fixing a missing execution permission, or repointing it after a plugin version update.
disable-model-invocation: true
---

# dash-statusline

Claude Code 및 Antigravity(agy) 응답 완료 시 컨텍스트·토큰·비용·모델·경로·세션 주소·도구 활동을 6~7줄로 출력하는 statusline 렌더러. 설치·갱신·검증은 모두 `scripts/install.py` 스크립트가 OS별(Windows / macOS / Linux·Ubuntu)로 처리한다.

## 서브커맨드

| 호출 | 용도 |
|------|------|
| `/dash-statusline setup` | 최초 설정: 안정 링크 생성 + Claude/agy `settings.json` 등록 + 동작 확인 |
| `/dash-statusline update` | 플러그인 새 버전으로 링크 갱신 + Claude/agy `settings.json` 점검·등록 + 동작 확인 |

`/dash-statusline start`는 `setup`과 동일하게 처리한다.

## 실행 절차 (`setup` / `update` 공통)

1. **최신 버전의 `install.py`로 상태 점검** — 먼저 `~/.claude/plugins/cache/metaontology-claude-code-plugins/dash-statusline/` 아래 최신 버전의 `skills/dash-statusline/scripts/install.py`(없으면 `~/.claude/dash-statusline/scripts/install.py`)를 찾아 점검한다:
   - Windows:
     ```powershell
     python -X utf8 "<install.py 경로>" update --json
     ```
   - macOS / Linux(Ubuntu):
     ```bash
     python3 "<install.py 경로>" update --json
     ```
   (`setup` 호출이면 `update` 대신 `setup` 인자를 넘긴다.)

2. **충돌 확인 및 적용** — 1단계 JSON의 `claude.status`와 `agy.status`를 확인한다:
   - 둘 중 하나라도 `"conflict"`이면(예: 기존 `statusline.mjs` 등이 등록됨), 현재 `current_command`를 사용자에게 보여주고 교체 여부를 확인한다.
   - 사용자가 승인하면 `--apply --force`로 실행한다(기존 `settings.json`은 자동으로 `.json.bak`으로 백업된다).
   - 충돌이 없으면 `--apply`로 실행한다:
     - Windows: `python -X utf8 "<install.py 경로>" <setup|update> --apply --json`
     - macOS / Linux(Ubuntu): `python3 "<install.py 경로>" <setup|update> --apply --json`

3. **결과 보고** — `install.py`가 반환한 JSON의 아래 항목을 확인해 사용자에게 보고한다:
   - `latest_target` 및 `link_kind` (`symlink` 또는 Windows `junction`)
   - `claude` / `agy` 각각의 등록 상태 (`applied` / `ok` / `skipped` / `conflict`)
   - `verify.ok` 및 출력 줄 수 (`6~7줄`)

## Common Mistakes

- **구버전 `SKILL.md`로 수동 처리하지 말 것** — 항상 cache 최신 버전의 `scripts/install.py`를 실행해 Claude와 agy 양쪽을 함께 점검·적용한다.
- **`agy` 설정을 건너뛰지 말 것** — `~/.gemini/antigravity-cli/settings.json`이 존재하면 `install.py`가 자동으로 점검·등록한다.
- **`settings.json`에 cache 버전 경로를 직접 넣지 말 것** — `install.py`가 항상 안정 링크(`~/.claude/dash-statusline/scripts/main.py`)를 등록한다.
