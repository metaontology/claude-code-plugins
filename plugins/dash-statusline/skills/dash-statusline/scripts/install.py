#!/usr/bin/env python3
"""dash-statusline 설치·갱신 스크립트 (Windows / macOS / Linux·Ubuntu 지원).

Claude Code(`~/.claude/settings.json`)와 Antigravity(`~/.gemini/antigravity-cli/settings.json`)의
statusLine 설정을 일관되게 점검·등록·갱신한다.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

if sys.platform == 'win32':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass


def _semver_key(name: str) -> tuple[int, ...]:
    """버전 디렉토리 이름을 정렬 가능한 숫자 튜플로 변환한다."""
    nums = re.findall(r'\d+', name)
    return tuple(int(n) for n in nums) if nums else (0,)


def default_claude_dir() -> Path:
    """Claude Code 설정 홈 디렉토리를 반환한다."""
    env = os.environ.get('CLAUDE_CONFIG_DIR')
    return Path(env) if env else Path.home() / '.claude'


def default_cache_root() -> Path:
    """dash-statusline 플러그인 cache 루트 경로를 반환한다."""
    return (
        default_claude_dir()
        / 'plugins'
        / 'cache'
        / 'metaontology-claude-code-plugins'
        / 'dash-statusline'
    )


def default_agy_settings_path() -> Path:
    """Antigravity(agy) 사용자 설정 파일 경로를 반환한다."""
    return Path.home() / '.gemini' / 'antigravity-cli' / 'settings.json'


def find_latest_version(cache_root: Path) -> Path | None:
    """cache_root 아래에서 main.py를 포함한 최신 버전의 skills/dash-statusline 경로를 찾는다."""
    if not cache_root.is_dir():
        return None
    candidates: list[tuple[tuple[int, ...], Path]] = []
    for child in cache_root.iterdir():
        if not child.is_dir():
            continue
        skill_dir = child / 'skills' / 'dash-statusline'
        if (skill_dir / 'scripts' / 'main.py').is_file():
            candidates.append((_semver_key(child.name), skill_dir))
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0])
    return candidates[-1][1]


def build_command(
    main_py: Path,
    platform: str | None = None,
    which_fn=shutil.which,
) -> str:
    """OS별(Windows / macOS / Linux·Ubuntu) statusLine 실행 명령 문자열을 생성한다."""
    plat = platform or sys.platform
    path_str = str(main_py) if plat == 'win32' else main_py.as_posix()
    quoted_path = f'"{path_str}"' if ' ' in path_str else path_str

    if plat == 'win32':
        # Windows: ~ 확장이 안 되므로 절대 경로를 쓰고, cp949 방지를 위해 -X utf8을 붙인다
        return f'python -X utf8 {quoted_path}'

    # macOS / Linux(Ubuntu): python이 있으면 python, 없으면 python3로 폴백한다
    py_cmd = 'python' if which_fn('python') else 'python3'
    return f'{py_cmd} {quoted_path}'


def _remove_existing_link(link: Path) -> None:
    """기존 심볼릭 링크·정션·디렉토리·파일을 안전하게 제거한다."""
    if not link.exists() and not link.is_symlink():
        return
    if link.is_symlink():
        link.unlink()
    elif link.is_dir():
        # Windows 디렉토리 정션(junction)은 rmdir로 안전하게 해제된다
        try:
            link.rmdir()
        except OSError:
            shutil.rmtree(link)
    else:
        link.unlink()


def create_stable_link(
    target: Path,
    link: Path,
    platform: str | None = None,
) -> str:
    """안정 경로(`~/.claude/dash-statusline`) 링크를 OS별로 생성한다.

    Returns:
        'symlink' 또는 'junction'
    """
    plat = platform or sys.platform
    link.parent.mkdir(parents=True, exist_ok=True)
    _remove_existing_link(link)

    if plat == 'win32':
        try:
            os.symlink(str(target), str(link), target_is_directory=True)
            return 'symlink'
        except OSError:
            # Windows 개발자 모드 미활성/일반 권한 환경에서는 관리자 권한이 불필요한 정션으로 폴백
            res = subprocess.run(
                ['cmd', '/c', 'mklink', '/J', str(link), str(target)],
                capture_output=True,
                text=True,
                encoding='utf-8',
                errors='replace',
            )
            if res.returncode != 0:
                raise OSError(f'정션 생성 실패: {res.stderr.strip() or res.stdout.strip()}')
            return 'junction'

    # macOS / Linux(Ubuntu)
    os.symlink(str(target), str(link))
    return 'symlink'


def ensure_executable(main_py: Path, platform: str | None = None) -> bool:
    """Unix 계열(macOS / Linux·Ubuntu)에서 main.py에 실행 권한을 부여한다."""
    plat = platform or sys.platform
    if plat == 'win32':
        return False
    if not main_py.exists():
        return False
    current_mode = main_py.stat().st_mode
    os.chmod(main_py, current_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return True


def _is_dash_statusline_cmd(command: str) -> bool:
    norm = command.replace('\\', '/').lower()
    return 'dash-statusline/scripts/main.py' in norm


def _read_json(path: Path) -> dict:
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding='utf-8'))


def _inspect_settings(
    settings_path: Path,
    *,
    require_exists: bool,
    is_agy: bool,
) -> dict:
    if require_exists and not settings_path.is_file():
        return {
            'path': str(settings_path),
            'exists': False,
            'status': 'skipped',
            'current_command': None,
            'applied': False,
        }

    data = _read_json(settings_path) if settings_path.is_file() else {}
    sl = data.get('statusLine')
    cur_cmd = sl.get('command') if isinstance(sl, dict) else None

    if not cur_cmd:
        status = 'missing'
    elif _is_dash_statusline_cmd(str(cur_cmd)):
        if is_agy and isinstance(sl, dict) and sl.get('enabled') is False:
            status = 'conflict'
        else:
            status = 'ok'
    else:
        status = 'conflict'

    return {
        'path': str(settings_path),
        'exists': settings_path.is_file(),
        'status': status,
        'current_command': cur_cmd,
        'applied': False,
    }


def _apply_settings(
    settings_path: Path,
    command: str,
    *,
    is_agy: bool,
    force: bool,
    info: dict,
) -> dict:
    status = info['status']
    if status in ('skipped', 'ok'):
        return info
    if status == 'conflict' and not force:
        return info

    settings_path.parent.mkdir(parents=True, exist_ok=True)
    if settings_path.is_file():
        backup_path = settings_path.with_suffix('.json.bak')
        shutil.copy2(settings_path, backup_path)
        data = _read_json(settings_path)
    else:
        data = {}

    entry: dict = {
        'type': 'command',
        'command': command,
    }
    if is_agy:
        entry['enabled'] = True

    data['statusLine'] = entry
    settings_path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + '\n',
        encoding='utf-8',
    )
    info = dict(info)
    info['applied'] = True
    info['new_command'] = command
    return info


def verify_main(main_py: Path, python_exe: str | None = None) -> dict:
    """main.py에 빈 JSON을 넣어 6~7줄이 정상 출력되는지 확인한다."""
    exe = python_exe or sys.executable
    try:
        res = subprocess.run(
            [exe, '-X', 'utf8', str(main_py)],
            input='{}',
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            timeout=15,
        )
        lines = [ln for ln in res.stdout.splitlines() if ln.strip()]
        ok = res.returncode == 0 and 6 <= len(lines) <= 7
        return {
            'ok': ok,
            'returncode': res.returncode,
            'lines': len(lines),
            'stderr': res.stderr.strip(),
        }
    except Exception as exc:
        return {
            'ok': False,
            'returncode': -1,
            'lines': 0,
            'stderr': str(exc),
        }


def run_install(
    mode: str = 'check',
    *,
    apply: bool = False,
    force: bool = False,
    cache_root: Path | None = None,
    stable_link: Path | None = None,
    claude_settings_path: Path | None = None,
    agy_settings_path: Path | None = None,
    platform: str | None = None,
) -> dict:
    """설치·갱신 상태를 점검하거나 실제로 적용한다."""
    plat = platform or sys.platform
    c_root = cache_root or default_cache_root()
    s_link = stable_link or (default_claude_dir() / 'dash-statusline')
    c_cfg = claude_settings_path or (default_claude_dir() / 'settings.json')
    a_cfg = agy_settings_path or default_agy_settings_path()

    latest = find_latest_version(c_root)
    if latest is None:
        # cache에서 못 찾으면 현재 스크립트 상위 디렉토리(skills/dash-statusline)를 폴백으로 사용
        here = Path(__file__).resolve().parent.parent
        if (here / 'scripts' / 'main.py').is_file():
            latest = here

    main_py = s_link / 'scripts' / 'main.py'
    desired_cmd = build_command(main_py, platform=plat)

    link_kind = None
    chmod_done = False
    if apply and latest is not None:
        link_kind = create_stable_link(latest, s_link, platform=plat)
        chmod_done = ensure_executable(main_py, platform=plat)

    claude_info = _inspect_settings(c_cfg, require_exists=False, is_agy=False)
    agy_info = _inspect_settings(a_cfg, require_exists=True, is_agy=True)

    if apply:
        claude_info = _apply_settings(c_cfg, desired_cmd, is_agy=False, force=force, info=claude_info)
        agy_info = _apply_settings(a_cfg, desired_cmd, is_agy=True, force=force, info=agy_info)

    verify_target = main_py if main_py.is_file() else (latest / 'scripts' / 'main.py' if latest else None)
    verify_info = verify_main(verify_target) if (apply and verify_target) else {'ok': None, 'lines': 0}

    return {
        'mode': mode,
        'platform': plat,
        'latest_target': str(latest) if latest else None,
        'stable_link': str(s_link),
        'link_kind': link_kind,
        'chmod_done': chmod_done,
        'desired_command': desired_cmd,
        'claude': claude_info,
        'agy': agy_info,
        'verify': verify_info,
    }


def _print_human(report: dict) -> None:
    print(f'플랫폼: {report["platform"]}')
    print(f'최신 대상: {report["latest_target"] or "(찾지 못했습니다)"}')
    print(f'안정 링크: {report["stable_link"]}')
    for label, key in (('Claude Code', 'claude'), ('Antigravity (agy)', 'agy')):
        info = report[key]
        status = info['status']
        if info.get('applied'):
            print(f'- {label}: 등록 완료입니다 ({info["path"]})')
        elif status == 'ok':
            print(f'- {label}: 이미 등록되어 있습니다 ({info["path"]})')
        elif status == 'skipped':
            print(f'- {label}: 설정 파일이 없어 건너뛰었습니다 ({info["path"]})')
        elif status == 'conflict':
            print(
                f'- {label}: 기존 statusLine과 충돌합니다 ({info["current_command"]}). '
                f'교체하려면 --apply --force 옵션을 사용하십시오.'
            )
        else:
            print(f'- {label}: 미등록 상태입니다 ({info["path"]})')
    v = report.get('verify') or {}
    if v.get('ok') is True:
        print(f'동작 확인: 성공입니다 ({v["lines"]}줄 출력).')
    elif v.get('ok') is False:
        print(f'동작 확인: 실패했습니다 (exit={v.get("returncode")}, {v.get("stderr")}).')


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='dash-statusline 설치·갱신 도구입니다.')
    parser.add_argument('mode', choices=['check', 'setup', 'update'], default='check', nargs='?')
    parser.add_argument('--apply', action='store_true', help='링크 생성 및 settings.json 반영을 수행합니다.')
    parser.add_argument('--force', action='store_true', help='기존 statusLine이 달라도 백업 후 교체합니다.')
    parser.add_argument('--json', action='store_true', dest='as_json', help='결과를 JSON으로 출력합니다.')
    args = parser.parse_args(argv)

    apply_flag = args.apply if args.mode != 'check' else False
    report = run_install(mode=args.mode, apply=apply_flag, force=args.force)

    if args.as_json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        _print_human(report)

    if apply_flag and report['verify'].get('ok') is False:
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
