"""Pinned APC v5.0.5 data contract for Quanzhou/Citong."""

from hashlib import sha256
import json

from .h09_quanzhou_contract_data import CONTRACT, CONTRACT_SHA256

ACTIVITY_ID = int(CONTRACT['activity']['id'])
CHILD_ACTIVITY_ID = int(CONTRACT['child_activity']['id'])
MAP_ID = int(CONTRACT['map']['id'])
FUNCTIONS = {int(key): row for key, row in CONTRACT['function_open'].items()}
MAINS = {int(key): row for key, row in CONTRACT['main_tasks'].items()}
TASKS = {int(key): row for key, row in CONTRACT['tasks'].items()}
CONDITIONS = {int(key): row for key, row in CONTRACT['conditions'].items()}
SEA_STAGES = {int(key): row for key, row in CONTRACT['sea_stages'].items()}
SEA_SKILLS = {int(key): row for key, row in CONTRACT['sea_skills'].items()}
SAND_BATTLES = {int(key): row for key, row in CONTRACT['sand_battles'].items()}
SEA_BATTLES = {int(key): row for key, row in CONTRACT['sea_battles'].items()}
PHOTOS = {int(key): row for key, row in CONTRACT['photo'].items()}
LEVEL_TASKS = {int(key): row for key, row in CONTRACT['level_tasks'].items()}
POINT_REWARDS = {int(key): row for key, row in CONTRACT['point_rewards'].items()}
DROPS = {int(key): row for key, row in CONTRACT['drops'].items()}
SYSTEMS = {int(key): row for key, row in CONTRACT['systems'].items()}

SEA_BY_RESOURCE_STAGE = {row['stage_id']: ident for ident, row in SEA_STAGES.items()}
SEA_TASKS = {
    tid: row for tid, row in TASKS.items()
    if row['condition'] == 330001
}
SAND_TASKS = {
    tid: row for tid, row in TASKS.items()
    if row['condition'] == 330002
}
PHOTO_TASK_IDS = {int(row['task_id']) for row in PHOTOS.values()}
SKILL_TASK_IDS = {int(row['task_id']) for row in SEA_SKILLS.values()}

RULES_DOCUMENT = {
    'format': 1,
    'contract_sha256': CONTRACT_SHA256,
    'protocol': {
        'position': [79602, 79603, 79601],
        'quest': [28820, 28821, 28822, 28823, 28830, 28831, 28832, 28833, 28834, 28801, 28803, 28837],
        'sea_state': [86035],
        'silent_function_unlock': 28834,
    },
    'idempotency': {
        'no_action_id': 'monotonic-request-index-and-native-state-transition',
        'battle': 'owner-save-stage-activity-and-bid-bound-session',
        'main_claim': 'permanent-main-quest-state-receipt',
        'voyage_first_clear': 'permanent-sea-stage-state-receipt',
    },
    'conditions': {'client_progress': 60, 'sea_battle': 330001, 'sand_battle': 330002},
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(',', ':'), ensure_ascii=True,
).encode('ascii')).hexdigest()

__all__ = [
    'CONTRACT', 'CONTRACT_SHA256', 'RULES_DOCUMENT', 'RULES_SHA256',
    'ACTIVITY_ID', 'CHILD_ACTIVITY_ID', 'MAP_ID', 'FUNCTIONS', 'MAINS', 'TASKS',
    'CONDITIONS', 'SEA_STAGES', 'SEA_SKILLS', 'SAND_BATTLES', 'SEA_BATTLES',
    'PHOTOS', 'LEVEL_TASKS', 'POINT_REWARDS', 'DROPS', 'SYSTEMS',
    'SEA_BY_RESOURCE_STAGE', 'SEA_TASKS', 'SAND_TASKS', 'PHOTO_TASK_IDS',
    'SKILL_TASK_IDS',
]
