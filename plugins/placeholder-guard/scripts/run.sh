#!/usr/bin/env bash
# python 을 찾아 scripts/<이름>.py 를 한 번만 실행한다.
# python3 → python 순 · Windows Store 바로가기(WindowsApps)는 건너뛴다 · 못 찾으면 막지 않고 통과(exit 0).
#
# hook 의 exit 2 는 「막음」이다. python 은 스크립트를 못 열거나 옵션을 모를 때 스스로 2 를 내므로 그대로 넘기지 않는다 —
# guard.py 가 막을 때 내는 전용 코드 3 만 2 로 바꾸고, 0 은 0, 나머지는 1(비차단 오류)로 낸다.
#
# python 을 띄우는 데 Windows 에서 약 170ms 가 들어, 판정할 글자가 없는 입력은 여기서 곧바로 통과시킨다.
# bash 내장만 쓴다(바깥 명령을 부르면 그것도 프로세스다). 거르기는 분류기 꼴의 상위 집합이어야 한다 —
# docs/harness/prefilter_rate.py 가 같은 조건으로 기록 전체에서 빠짐 0 을 잰다(조건을 바꾸면 둘 다 고친다).
#   heredoc `<<` · 낱말 `cat` · 낱말 python(py) 과 따로 선 `-`
#   입력이 JSON 이라 줄바꿈 · 탭 · CR 은 `\n` `\t` `\r` 두 글자다 — 그 뒤도 낱말 경계로 본다.
IFS= read -r -d '' input
case "$1" in
  guard)
    re_cat='(^|[^[:alnum:]_./-]|\\[ntr])cat($|[^[:alnum:]_.-])'
    re_py='python|(^|[^[:alnum:]_]|\\[ntr])py($|[^[:alnum:]_-])'
    re_dash='(^|[^[:alnum:]_.-]|\\[ntr])-($|[^[:alnum:]_.=-])'
    if [[ $input != *'<<'* ]] && ! [[ $input =~ $re_cat ]] && ! { [[ $input =~ $re_py ]] && [[ $input =~ $re_dash ]]; }; then
      exit 0
    fi
    ;;
  report)  # 프롬프트마다 불린다 — 트리거 글자가 없으면 여기서 끝낸다
    [[ $input == *placeholder-report* ]] || exit 0
    ;;
esac
src="${BASH_SOURCE[0]}"
dir="${src%[/\\]*}"
[ "$dir" = "$src" ] && dir=.
for c in python3 python; do
  p="$(command -v "$c" 2>/dev/null)" || continue
  case "$p" in *WindowsApps*) continue ;; esac
  "$p" -X utf8 "$dir/$1.py" <<<"$input"
  rc=$?
  [ "$1" = guard ] && [ "$rc" -eq 3 ] && exit 2
  [ "$rc" -eq 0 ] && exit 0
  exit 1
done
exit 0
