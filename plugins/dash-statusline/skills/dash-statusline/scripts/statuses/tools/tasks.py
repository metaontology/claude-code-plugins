import glob
import json
import os
import re

from domain.monitor.status.tools.tasks import TasksItemData
from statuses.tools._reader import _config_home


_AGY_STATUS_MAP = {
    'done': 'completed',
    'in_progress': 'in_progress',
    'pending': 'pending',
}


def _is_agy_transcript(path: str) -> bool:
    """첫 이벤트만 보고 Antigravity(agy) transcript인지 판별한다.

    agy 이벤트에는 `step_index`가 있고 Claude Code 이벤트에는 없다(2026-12-28 실측:
    agy 390개 전부 있음, Claude Code 1,732개 전부 없음). 경로로 판별하지 않는 이유는
    이름에 antigravity가 든 Claude 프로젝트를 agy로 오판하기 때문이다. Claude 세션의
    transcript는 수십 MB까지 커지므로 첫 줄만 읽고 끝낸다.
    """
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            ev = json.loads(f.readline())
    except Exception:
        return False
    return isinstance(ev, dict) and 'step_index' in ev


_MAX_AGY_FULL_SCAN = 1_048_576  # 1 MB
_AGY_TAIL_BYTES = 262_144       # 256 KB


def _read_agy_tasks(path: str) -> list:
    """agy transcript에서 마지막 update_steps 목록을 읽어 Task 모양으로 맞춘다."""
    try:
        size = os.path.getsize(path)
        with open(path, 'rb') as f:
            if size > _MAX_AGY_FULL_SCAN:
                f.seek(size - _AGY_TAIL_BYTES)
            content = f.read().decode('utf-8', errors='replace')
        lines = content.splitlines()
    except Exception:
        return []

    for line in reversed(lines):
        line = line.strip()
        if not line:
            continue
        try:
            ev = json.loads(line)
        except Exception:
            continue
        if not isinstance(ev, dict):
            continue
        if ev.get('type') != 'PLANNER_RESPONSE':
            continue
        for tc in reversed(ev.get('tool_calls') or []):
            if not isinstance(tc, dict) or tc.get('name') != 'update_steps':
                continue
            raw_steps = (tc.get('args') or {}).get('steps')
            if isinstance(raw_steps, str):
                try:
                    raw_steps = json.loads(raw_steps)
                except Exception:
                    continue
            if not isinstance(raw_steps, list):
                continue
            tasks = []
            for idx, step in enumerate(raw_steps, 1):
                if not isinstance(step, dict):
                    continue
                raw_status = str(step.get('status', 'pending'))
                tasks.append({
                    'id': str(idx),
                    'subject': str(step.get('title', '')),
                    'status': _AGY_STATUS_MAP.get(raw_status, raw_status),
                })
            return tasks
    return []


class TasksParser:
    """Claude Code의 Task 목록(TaskCreate·TaskUpdate)과 agy의 update_steps를 읽어 진행 상황을 표시한다.

    Claude Code 출처는 transcript가 아니라 `<config home>/tasks/<목록 ID>/<id>.json`이다.
    본체 UI(useTasksV2.ts)도 같은 파일을 읽는다. 공개 문서에 없는 내부 파일이라 판이 바뀌면
    모양이 달라질 수 있다.

    agy(Antigravity) 출처는 transcript.jsonl의 `PLANNER_RESPONSE` 내 `update_steps` 호출이다.
    호출마다 전체 단계 목록을 실어 보내므로 마지막 `update_steps`만 읽으면 된다.

    [edge case]
    - 모든 Task가 완료되면 본체가 약 5초 뒤 파일을 지운다. 그래서 `✓ n/n`은 잠깐만
      보이고 다음 갱신에서 `📋`로 돌아간다. 본체 UI가 목록을 숨기는 시점과 같다.
    - Claude가 필요하다고 판단할 때만 Task를 만든다. 단순한 작업에서는 `📋`만 보인다.
    - agent team을 쓰면 목록 ID가 팀 이름으로 바뀌는데 stdin으로 알 수 없어 `📋`로 남는다.
    """

    def __init__(self, session_id='', transcript_path=''):
        self._list_id = os.environ.get('CLAUDE_CODE_TASK_LIST_ID') or session_id
        self._transcript_path = transcript_path

    def result(self) -> TasksItemData:
        if _is_agy_transcript(self._transcript_path):
            return TasksItemData(tasks=_read_agy_tasks(self._transcript_path))
        if not self._list_id:
            return TasksItemData()
        # tasks.ts의 sanitizePathComponent()와 같은 규칙이다
        name = re.sub(r'[^a-zA-Z0-9_-]', '-', self._list_id)
        tasks = []
        for p in glob.glob(os.path.join(glob.escape(_config_home()), 'tasks', name, '*.json')):
            try:
                with open(p, encoding='utf-8') as f:
                    task = json.load(f)
            except Exception:
                continue  # 본체가 쓰는 중이거나 방금 지운 파일이다
            if not isinstance(task, dict) or (task.get('metadata') or {}).get('_internal'):
                continue
            tasks.append(task)
        # id는 숫자 문자열이다. 문자열로 정렬하면 10이 2보다 앞선다
        tasks.sort(key=lambda t: int(t['id']) if str(t.get('id', '')).isdecimal() else 0)
        return TasksItemData(tasks=tasks)

    def render(self, data: TasksItemData, palette, style) -> str:
        if not data.tasks:
            return '📋'
        # 분자는 완료 + 진행 중이다. 🔔에 나오는 진행 중인 작업과 같은 순번을 가리킨다.
        # ▶가 없으면 마지막 작업을 하는 동안의 n/n이 전부 끝난 것으로 읽힌다
        done = sum(1 for t in data.tasks if t.get('status') == 'completed')
        running = sum(1 for t in data.tasks if t.get('status') == 'in_progress')
        total = len(data.tasks)
        if done == total:
            return f'📋 {palette.ok}✓ {done}/{total}{palette.reset}'
        mark = '▶' if running else ''
        return f'📋 {mark}{done + running}/{total}'
