# Changelog

## [1.11.2] - 2026-12-28

### Fixed
- `views/lines`: Antigravity(agy) TUI에서도 Claude Code와 동일하게 1~7줄 전체 앞에 공백 2칸 왼쪽 여백(`  `)을 추가

## [1.11.1] - 2026-12-28

### Fixed
- Antigravity(agy) TUI 출력 정렬 깨짐 수정 (Claude Code 기존 출력은 무변경):
  - `views/lines`: agy 세션(`conversation_id` 또는 `quota` 존재)일 때 6~7줄(`🔧`·`🔔`) 앞 `style.indent` 들여쓰기를 제거해 1~7줄 아이콘 세로 정렬을 맞춤
  - `views/lines`: agy TUI에서 FE0F variation-selector 이모지(`🗃️`, `Ⓜ️`)가 1셀로 계산되어 뒤 텍스트가 붙어 보이던 문제를 공백 1칸 보정(`icon  `)으로 해결
- `tests/test_view_lines.py`: Claude 유지 및 agy 정렬 보정 테스트 추가 (전체 156 passed)

## [1.11.0] - 2026-12-28

### Added
- `scripts/install.py`: `/dash-statusline setup` 및 `/dash-statusline update`를 코드 기반으로 실행하는 설치·갱신 도구 신설
  - OS별(Windows / macOS / Linux·Ubuntu) 분기 지원: Windows 심볼릭 링크 실패 시 디렉토리 정션(`mklink /J`) 자동 폴백, Windows `-X utf8` 절대 경로 명령 생성, Unix `python`/`python3` 자동 판별 및 `chmod +x` 처리
  - Claude Code(`~/.claude/settings.json`)와 Antigravity(`~/.gemini/antigravity-cli/settings.json`) 양쪽 상태를 일괄 점검하고, 기존 `statusLine`과 충돌 시 확인 후 `.json.bak` 백업 및 교체(`--apply --force`), `main.py` 6~7줄 출력 검증까지 자동 수행
- `tests/test_install.py`: OS별 분기·링크·충돌·백업·미설치 스킵 테스트 13개 추가 (전체 154 passed)

### Changed
- `SKILL.md`: 마크다운 수동 절차 대신 최신 cache 버전의 `scripts/install.py`를 호출해 점검 → 충돌 확인 → 적용·검증하도록 단순화

## [1.10.0] - 2026-12-28

### Added
- Antigravity(agy) 전체 상태줄 호환 지원 (Claude Code 기존 동작 100% 유지):
  - `statuses/context`: `cost.total_usd` 폴백, `transcript` 첫 4KB `created_at` 경과 시간, `used_percentage` 스냅샷 폴백
  - `statuses/rate_limits`: agy `quota` (`3p`/`gemini` 접두사, `5h`/`7d`, `disabled` 제외) 폴백
  - `statuses/model`·`effort`·`thinking`: 모델명 끝 `(Low)` 등 effort 접미사 정리, agy effort·thinking 추론 (Claude `settings.json` 보정 비간섭)
  - `statuses/cross_session_name`: `conversation_title` / `conversation_id[:6]` 폴백
  - `statuses/path`·`git`·`telemetry`: `cwd` 폴백, 브랜치를 표시 중인 폴더 기준으로 읽음, agy 세션에서 Claude telemetry 배지 비표시
  - `statuses/tools/_reader.py`·`tasks.py`: agy `USER_INPUT`/`PLANNER_RESPONSE` 도구 이벤트 파싱(`update_steps` 제외), 1MB 초과 시 256KB tail 스캔
- `SKILL.md`: `disable-model-invocation: true` 추가 (세션 시작 시 frontmatter 컨텍스트 미주입), `setup`/`update` 시 `~/.gemini/antigravity-cli/settings.json` 자동 등록 절차 추가
- 테스트 141 passed (M1~M6 교차 검증 통과)

## [1.9.0] - 2026-12-28

### Changed
- 📋가 진행 중인 작업의 순번을 가리킨다. 진행 중인 작업이 있으면 `▶`를 붙이고 분자에 포함한다 — 3개 중 첫 작업을 하는 동안 `0/3`이 아니라 `▶1/3`이다. 🔔에 나오는 제목과 같은 작업을 가리키게 하기 위해서다. 진행 중인 작업이 없으면 종전대로 `완료/전체`, 전부 완료되면 `✓ n/n`이다
- 여러 작업이 동시에 진행 중이면 분자는 완료와 진행 중의 합이다

## [1.8.0] - 2026-12-28

### Added
- `statuses/tools/tasks.py`: Antigravity(agy) 세션의 할 일 진행 상황을 📋 · 🔔에 표시한다. 출처는 agy transcript의 마지막 `update_steps` 호출이다. agy 여부는 첫 이벤트의 `step_index` 유무로 판별한다
- `tests/test_tasks.py` 신규 16개 (전체 99 → 115)

### Fixed
- 현행 Claude Code에서 📋가 항상 비어 있던 문제. 레거시 `TodoWrite`만 처리하고 있었다. 이제 Task 도구(`TaskCreate`·`TaskUpdate`)의 저장소 `~/.claude/tasks/<session_id>/*.json`을 읽는다. `TaskUpdate`는 바뀐 값만 싣는 증분 이벤트라 transcript 마지막 500줄로는 목록을 복원할 수 없다
- Task 목록 도구 4종(`TaskCreate`·`TaskUpdate`·`TaskList`·`TaskGet`)이 일반 도구(🔧)로 집계되던 문제

### Changed
- 모든 Task가 완료되면 Claude Code가 약 5초 뒤 저장소를 비우므로, `✓ n/n`은 잠깐 보인 뒤 다음 갱신에서 `📋`로 돌아간다

### Removed
- transcript의 `TodoWrite` 파싱

## [1.7.0] - 2026-10-01

### Added
- `statuses/cross_session_name`: 5줄에 이 세션의 교차 세션 주소 `Ⓜ️ 이름 [ref]`를 표시한다. 다른 Claude 세션이 SendMessage로 이 세션을 부를 때 쓰는 값으로, ListAgents 출력과 같다. 출처는 세션 등록부 `~/.claude/sessions/<pid>.json` — stdin `session_id`와 `sessionId`가 같은 항목의 `name`(없으면 cwd 폴더 이름), ref는 sha256(`session:<messagingSocketPath>`) 앞 6자리(Claude Code 2.1.286 기준)
- stdin의 `session_name`(`/rename` 제목)과는 다른 값이다
- 못 찾으면 `Ⓜ️ ...`로 줄을 지킨다 — `/clear`·`/resume` 직후 등록부 갱신이 늦으면 한 번 보일 수 있고 다음 갱신에서 맞춰진다. 주소 자체는 `/clear`로 바뀌지 않는다
- `tests/test_cross_session_name.py` 신규 14개 (전체 85 → 99)

### Changed
- 출력이 5~6줄에서 6~7줄로 늘었다. 🔧 도구 · 🔔 report가 6 · 7줄로 한 칸씩 내려간다. 세션 주소를 경로 줄에 붙이지 않은 것은 경로·브랜치 길이에 따라 줄바꿈되면 주소가 끊기기 때문이다

## [1.6.0] - 2026-09-16

### Fixed
- `statuses/telemetry`: 수집이 정상 동작하는데도 `📡 telemetry on` 배지가 표시되지 않던 문제. 판정이 개발자 개인의 설정 스냅샷(9개 항목 전부 정확 일치)을 요구했기 때문이다. 이제 Claude Code 본체와 같은 기준으로 판정한다 — `CLAUDE_CODE_ENABLE_TELEMETRY`가 truthy이고, `OTEL_{LOGS,METRICS,TRACES}_EXPORTER` 중 `none`이 아닌 익스포터가 하나 이상이면 on
- `CLAUDE_CODE_ENHANCED_TELEMETRY_BETA`를 판정에서 제외. 이 키는 세션 트레이싱(BETA) 전용이고 OTLP 익스포터 생성과 무관하다 — 이것 하나 때문에 나머지 설정이 모두 정상인데도 off로 표시됐다
- 판정에 박혀 있던 특정 엔드포인트(`OTEL_EXPORTER_OTLP_ENDPOINT`) 제거. 다른 백엔드를 쓰는 사용자는 영구 off였다. `OTEL_EXPORTER_OTLP_PROTOCOL`·`OTEL_LOG_USER_PROMPTS`도 같은 이유로 제외 — 수집의 범위와 전송 방식을 정할 뿐 활성 여부를 가르지 않는다
- mTLS 인증서(`CLAUDE_CODE_CLIENT_CERT`/`_KEY`)의 파일 존재 검사 제거. mTLS는 특정 엔드포인트의 요구사항이지 텔레메트리 활성 조건이 아니므로, 쓰지 않는 사용자가 영구 off였다
- truthy 판정을 `'1'` 정확 일치에서 `1`·`true`·`yes`·`on`으로 확대 — 본체의 `isEnvTruthy()`와 같다
- 설정 경로에 `CLAUDE_CONFIG_DIR` 반영 (`~/.claude` 고정 해제). 1.5.0에서 `_reader.py`에만 적용됐던 것을 맞춘다

### Added
- `tests/test_telemetry.py` 신규 33개 — `telemetry`를 덮는 첫 테스트 (전체 52 → 85)

## [1.5.0] - 2026-08-03

### Changed
- `statuses/tools/_reader.py`: skill 내장(`𓌜`)/비내장(`🪓`) 판정을 열거(allowlist)에서 **여집합**으로 전환. 이름의 네임스페이스와 `skills/`·`commands/`의 실물 파일 유무로 판정하므로, Claude Code에 새 내장 skill이 추가되어도 목록을 갱신할 필요가 없다
- `BUILTIN_SKILLS`의 역할 변경: 판정 기준 → `cwd`가 소실돼 파일 탐색이 불가능할 때만 쓰는 fallback
- `SkillParser`가 `cwd`를 받는다 — project scope 조회에 필요

### Fixed
- `BUILTIN_SKILLS` 목록 교정 (13개 추가·3개 제거, 9 → 19). `verify`·`stuck`이 내장인데 `🪓`로, `init`이 내장이 아닌데 `𓌜`로 표시되던 문제. 제거한 `init`·`review`·`security-review`는 skill이 아니라 `src/commands/`의 슬래시 커맨드다
- `commands/` 디렉토리의 skill을 비내장으로 인식. `loadSkillsFromCommandsDir()`가 같은 엔진으로 등록하므로 그것도 skill이다 — 디렉토리(`<name>/SKILL.md`)와 단일 파일(`<name>.md`) 두 형식 모두
- project scope 상향 탐색이 git root(없으면 home)에서 멈춘다. 경계를 넘으면 Claude Code가 로드하지 않는 것까지 비내장으로 오판한다. worktree의 `.git` 파일도 경계로 취급
- user scope 기준 디렉토리에 `CLAUDE_CONFIG_DIR` 반영 (`~/.claude` 고정 해제)
- 중첩 skill 이름은 슬래시가 아니라 콜론이다 — `.claude/skills/git/git-commit/`은 `git:git-commit`

### Added
- `tests/test_reader.py` 신규 40개 — `_reader.py`를 덮는 첫 테스트 (전체 12 → 52)
- `docs/guides/스킬-내장-구분.md` 신규 — 판정의 근거·알고리즘·한계 전문

## [1.4.1] - 2026-07-19

### Fixed
- `statuses/context`: line 2 라벨을 regional indicator 글자(🇵🇷🇪🇻/🇮🇳/🇴🇺🇹)에서 ASCII `prev`/`in`/`out`으로 교체 — Windows 11 기본 터미널의 regional indicator 너비 계산 버그로 line 2가 깨지던 문제 해결

### Added
- 테마에 `turn_label`(#B1B9F9, periwinkle) 색상 추가 — line 2 `prev`/`in`/`out` 라벨 전용

## [1.4.0] - 2026-07-19

### Added
- `statuses/context`: 직전 턴 usage 스냅샷 전용 라인 신설 (line 2). `🗃️ 🇵🇷🇪🇻`(응답 직후 현재 컨텍스트 4합) + `📥 🇮🇳 read/creation/uncached` + `📤 🇴🇺🇹` output, 각 그룹에 턴 비용 참고치($) 표기. `cache_read == 0 && cache_creation > 0`일 때만 `🥶 cache-cold` 인디케이터 노출
- `statuses/context/pricing`: 모델별 단가표(prefix 매칭) × 배율(cache read 0.1× / creation 1.25×)로 턴 비용 계산. 모델 미등록 시 $ 생략
- 테마에 `orange_soft`(#38;5;179, tan) 색상 추가 — line 2 $ 전용(line 1 `orange`보다 얕은 톤)

### Changed
- `statuses/context`: line 1 재설계 — 토큰 나열(`in/out/cache/total`) 제거, 스냅샷 3합을 대괄호 `[393.4k/1m]`로 축약하고 누적 비용은 `$` 라벨로만 표기. `_fmt_tok`으로 k/m 단위 소수 1자리 표시
- 출력 줄 수 4~5줄 → 5~6줄 (line 2에 턴 라인 삽입)

### Fixed
- line 1 `total 1m/1m` 오표기 수정: 누적 계열(`total_input/output_tokens`)과 스냅샷 계열(`current_usage.*`)을 혼합 합산해 window와 비교하던 이중 계산 제거 — 토큰 표시를 `current_usage` 스냅샷 기준으로 통일

## [1.3.1] - 2026-07-10

### Added
- `statuses/telemetry`: OTEL 텔레메트리 활성화 시 line 2 `🌍 EN` 뒤에 `📡 telemetry on` 표시. `~/.claude/settings.json`의 `env`에서 상위 7개 KEY의 VALUE 일치 + 하위 2개(CLIENT_CERT/KEY) 경로의 파일 존재를 모두 만족할 때만 노출

### Changed
- `statuses/context`: line 1 소요시간(🕒)이 60분 이상이면 시간 단위를 포함해 표시 (`2h 3m 4s`), 60분 미만은 기존 `Xm Ys` 유지

## [1.3.0] - 2026-06-26

### Added
- skill 승격: `SKILL.md` 추가, `/dash-statusline setup`·`update` 커맨드로 설치·갱신 자동화 (수동 symlink·settings.json 절차 대행)

### Changed
- marketplace 표준 구조로 재배치: `plugins/dash-statusline/skills/dash-statusline/` (Python 소스를 `scripts/` 하위로 이동)

## [1.2.0] - 2026-06-16

### Changed
- `statuses/effort`: effort level 우측에 정량 점수 표시 (`low x0` / `medium x25` / `high x50` / `xhigh x75` / `max 🔥100`)

## [1.1.0] - 2026-06-16

### Added
- `statuses/rate_limits`: 구독(Anthropic login) 사용자에게 5시간/7일 rate limit 소비율 표시 (line 1 suffix `| 𝟓hr X% | 𝟕day Y%`)
- `statuses/effort`: 현재 추론 노력(effort level) 표시 (line 2, `effort high` 형식)
- `statuses/thinking`: 확장 사고 활성화 여부 표시 (line 2, `thinking on` 형식)
- 테마에 `effort`(#9de494), `thinking`(#d9f585), `blue`(#5fafd7), `purple_red` 색상 추가

## [1.0.0] - 2026-06-01

### Added
- 최초 릴리스
- line 1: 컨텍스트 사용률 바·토큰(in/out/cache/total)·비용·소요시간
- line 2: 모델명·언어(IME)
- line 3: 작업 경로·git 브랜치
- line 4: 도구 요약 (tool / agent / mcp / skill / task)
- line 5: 도구 상세 + permission mode + 모델 short name
