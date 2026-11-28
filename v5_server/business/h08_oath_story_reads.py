"""Atomic, read-list-only projection for the bounded 14510 oath-story RPC."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json

from v5_server.business import h08_oath_story_read_rules as rules


PROVIDER_COMMAND = 14501
DEPENDENCY_PROVIDER_COMMANDS = ()
EXTRA_PROVIDER_COMMANDS = (14503, 32009)
REPLAY_KEY = "h08_oath_story_reads"
TRANSACTION_KINDS = frozenset({"oath_story_read", "oath_create", "oath_photo", "oath_rename", "oath_task_claim"})
RPC_SPECS = {
    14510: ("oath_story_read", "p14_pb.cs_14510", "p14_pb.sc_14511",
            {"oath_plot"}, set()),
}
NO_TASK_EFFECT = True
NOTIFY_PROVIDER = False
NOTIFY_HERO = False
RESULT_ONLY_RESPONSE = True

_UINT32_MAX = 0xFFFFFFFF
_MAX_HERO_ROWS = 4096
_MAX_REPEATED_IDS = 4096
_COMMAND_BY_KIND = {spec[0]: command for command, spec in RPC_SPECS.items()}

RULES_DOCUMENT = {
    "rules_sha256": rules.RULES_SHA256,
    "provider_command": PROVIDER_COMMAND,
    "dependency_provider_commands": list(DEPENDENCY_PROVIDER_COMMANDS),
    "extra_provider_commands": list(EXTRA_PROVIDER_COMMANDS),
    "transaction_kind": "oath_story_read",
    "replay_key": REPLAY_KEY,
    "rpc": RPC_SPECS[14510][:3],
    "ownership_cap": "all statically supported hero IDs when 14501 is structurally valid; no row/level/oath/read-state filtering",
    "qualification": "WeddingCfg per-hero story plus ConditionCfg type 330002 and matching oath_level threshold; no oath bool or 14009 ownership gate",
    "provider_effect": "append only requested IDs not already present to the matching row's oath_plot.text_list; preserve all other fields and rows",
    "response": "14511 result-only ACK; callbacks retain request fields locally",
    "failure": "result=2 and no provider or ledger write for the complete batch",
    "notifications": "14511 only; no 14501 push, 14007 hero push, wallet, or task effect",
    "idempotence": "already-read IDs qualify normally, then yield an equal projection and zero durable writes",
    "business_policy": {
        "kinds": ["oath_create", "oath_photo", "oath_rename", "oath_task_claim"],
        "initialization": "restore current-phase tasks for sworn owned heroes; reconcile proficiency, archive story, dorm and cleared stage from saved facts",
        "create": "owned form plus pinned trust/favor gate and one configured owned ring",
        "task": "whole batch prechecked, only current phase, phase advances after all four claims",
        "rights": "eligible missing configured cosmetics on accepted claim, one receipt per right",
        "rename": "nonempty printable at most 16 codepoints/64 utf8 bytes, 30 day cooldown",
        "photo": "authenticated client supplies bounded http(s) reference; server never fetches or fabricates it",
        "observations": "accepted hall touch, validated mainline/resource/equipment/joint and core normal/challenge victories, and current owned facts; recheck saved task facts on creation, cold initialization, claim, and login; no sweep events",
        "weekly_victories": {"kinds": sorted(rules.WEEKLY_WIN_KINDS), "team_at_settlement": "oath_hero_ids"},
        "proficiency": "hero_service.py sha256 db7e760d5a6d2bba6bd47801388d2fed17572a7aa38735fa4a5e98e790a1aed8; explicit paired confirmed mainline, resource, equipment, joint or core win increments owned hero clear_times by battle_times up to 100; no historical backfill or sweeps",
    },
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _fail(code: str) -> None:
    raise ValueError("oath-story-read-" + code)


def _uint(value: object) -> bool:
    return type(value) is int and 0 <= value <= _UINT32_MAX


def _positive_uint(value: object) -> bool:
    return type(value) is int and 1 <= value <= _UINT32_MAX


def _normalized_request(command: object, request: object) -> dict | None:
    if (type(command) is not int or command not in RPC_SPECS
            or type(request) is not dict or set(request) != {"oath_plot"}):
        return None
    oath_plot = request.get("oath_plot")
    if (type(oath_plot) is not dict
            or set(oath_plot) not in ({"hero_id"}, {"hero_id", "text_list"})):
        return None
    hero_id = oath_plot.get("hero_id")
    if not _positive_uint(hero_id) or hero_id not in rules.SUPPORTED_HERO_IDS:
        return None
    story_ids = oath_plot.get("text_list", [])
    if (type(story_ids) is not list or not 1 <= len(story_ids) <= 2
            or any(not _positive_uint(story_id) for story_id in story_ids)
            or len(story_ids) != len(set(story_ids))):
        return None
    return {"oath_plot": {"hero_id": hero_id, "text_list": list(story_ids)}}


def make_transaction(command: object, request: object, now: object) -> dict | None:
    normalized = _normalized_request(command, request)
    if normalized is None or not _positive_uint(now):
        return None
    hero_id = normalized["oath_plot"]["hero_id"]
    transaction = {
        "kind": RPC_SPECS[command][0],
        "target_id": hero_id,
        "items": [],
        "timestamp": now,
        "request": normalized,
    }
    try:
        validate_intent(transaction)
    except ValueError:
        return None
    return transaction


def make_transaction_from_seed(command: object, request: object, now: object,
                               values: object) -> dict | None:
    """Require initialized provider structure while keeping row qualification in replay."""
    if type(values) is not dict:
        return None
    try:
        _read_provider(values.get(PROVIDER_COMMAND))
    except ValueError:
        return None
    return make_transaction(command, request, now)


def validate_intent(transaction: object) -> None:
    if (type(transaction) is not dict or set(transaction) !=
            {"kind", "target_id", "items", "timestamp", "request"}
            or type(transaction.get("kind")) is not str
            or transaction.get("kind") not in TRANSACTION_KINDS
            or not _positive_uint(transaction.get("target_id"))
            or type(transaction.get("items")) is not list
            or transaction["items"] != []
            or not _positive_uint(transaction.get("timestamp"))):
        _fail("intent-invalid")
    kind = transaction['kind']
    if kind != 'oath_story_read':
        request = transaction['request']
        if type(request) is not dict:
            _fail('intent-invalid')
        if kind in ('oath_create', 'oath_photo', 'oath_rename'):
            expected = ({'hero_id'} if kind == 'oath_create' else
                        {'hero_id', 'picture_url'} if kind == 'oath_photo' else {'hero_id', 'nick'})
            hero = request.get('hero_id')
            if set(request) != expected or hero not in rules.OATH_HEROES or hero != transaction['target_id']:
                _fail('intent-invalid')
            if kind == 'oath_photo':
                value = request['picture_url']
                if type(value) is not str or not value.strip() or len(value.encode('utf-8')) > 2048 or any(not c.isprintable() for c in value):
                    _fail('photo-invalid')
                from urllib.parse import urlsplit
                parsed = urlsplit(value)
                if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password:
                    _fail('photo-invalid')
            if kind == 'oath_rename':
                value = request['nick']
                if type(value) is not str or not value.strip() or len(value) > 16 or len(value.encode('utf-8')) > 64 or any(not c.isprintable() for c in value):
                    _fail('nickname-invalid')
        else:
            ids = request.get('id')
            if (set(request) != {'id'} or type(ids) is not list or not 1 <= len(ids) <= 24
                    or any(type(i) is not int or i not in rules.OATH_TASKS for i in ids) or len(set(ids)) != len(ids)
                    or transaction['target_id'] != min(ids)):
                _fail('intent-invalid')
        return
    command = _COMMAND_BY_KIND[kind]
    normalized = _normalized_request(command, transaction.get("request"))
    if (normalized is None or normalized != transaction["request"]
            or normalized["oath_plot"]["hero_id"] != transaction["target_id"]):
        _fail("intent-invalid")


validate_transaction = validate_intent


def _read_provider(value: object) -> tuple[dict[int, dict], dict[int, list[int]]]:
    if type(value) is not dict:
        _fail("provider-missing-or-invalid")
    rows = value.get("hero_oath", [])
    if type(rows) is not list or len(rows) > _MAX_HERO_ROWS:
        _fail("hero-list-invalid")
    heroes: dict[int, dict] = {}
    read_lists: dict[int, list[int]] = {}
    for row in rows:
        if type(row) is not dict:
            _fail("hero-row-invalid")
        hero_id = row.get("hero_id")
        if (not _uint(hero_id) or hero_id in heroes
                or type(row.get("oath")) is not bool
                or not _uint(row.get("oath_level"))
                or type(row.get("nick")) is not str
                or type(row.get("picture_link")) is not str
                or not _uint(row.get("oath_time"))):
            _fail("hero-row-invalid")
        time_list = row.get("time_list", [])
        if (type(time_list) is not list or len(time_list) > _MAX_REPEATED_IDS
                or any(not _uint(stamp) for stamp in time_list)):
            _fail("hero-time-list-invalid")
        oath_plot = row.get("oath_plot")
        if (type(oath_plot) is not dict or not _uint(oath_plot.get("hero_id"))
                or oath_plot["hero_id"] != hero_id):
            _fail("hero-oath-plot-invalid")
        text_list = oath_plot.get("text_list", [])
        if (type(text_list) is not list or len(text_list) > _MAX_REPEATED_IDS
                or any(not _uint(story_id) for story_id in text_list)):
            _fail("hero-oath-read-list-invalid")
        heroes[hero_id] = row
        read_lists[hero_id] = text_list
    return heroes, read_lists


def _owned(own):
    if type(own) is not dict or type(own.get('hero_info_list')) is not list:
        _fail('owned-provider-invalid')
    rows = {}
    for row in own['hero_info_list']:
        base = row.get('hero_base_info') if type(row) is dict else None
        hero = base.get('id') if type(base) is dict else None
        if (type(hero) is int and hero in rules.OATH_HEROES and type(row.get('unlock')) is int
                and row['unlock'] == 1):
            if hero in rows:
                _fail('owned-duplicate')
            rows[hero] = row
    return rows


def _blank_hero(hero):
    return {'hero_id': hero, 'oath': False, 'oath_level': 0, 'nick': '', 'picture_link': '',
            'oath_plot': {'hero_id': hero, 'text_list': []}, 'time_list': [], 'oath_time': 0}


def oath_initialization(values):
    """Reconcile oath assignments with saved owned facts for initialization."""
    if type(values) is not dict:
        _fail('initialization-values')
    owned = _owned(values.get(14009))
    existing = values.get(14501)
    if existing is None:
        provider = {'hero_oath': [_blank_hero(hero) for hero in sorted(owned)]}
    else:
        _read_provider(existing)
        provider = deepcopy(existing)
    assignments = values.get(14503)
    if assignments is None:
        assignments = {'assignment_list': [], 'send_type': 0}
        new_assignment_list = True
    elif type(assignments) is not dict or type(assignments.get('assignment_list', [])) is not list:
        _fail('assignment-provider-invalid')
    else:
        assignments = deepcopy(assignments)
        new_assignment_list = False
    assignments.setdefault('send_type', 0)
    heroes, _reads = _read_provider(provider)
    tasks, task_order = _read_assignment_tasks(assignments)
    send_type = assignments['send_type']
    if not _uint(send_type):
        _fail('assignment-send-type-invalid')
    state = {'heroes': deepcopy(heroes), 'tasks': tasks, 'rights': {}, 'assistant_days': {},
             'send_type': send_type, 'hero_order': list(heroes), 'task_order': task_order}
    _sync_saved_tasks(state, values[14009], values)
    task_order = sorted(state['tasks']) if new_assignment_list else state['task_order']
    assignments['assignment_list'] = [deepcopy(state['tasks'][ident]) for ident in task_order]
    return provider, assignments


def initialization_notifications(plan, settings, now):
    """Current SQL candidate frames for providers omitted by a legacy seed."""
    from v5_server.business.h07_gear_rpc import _seed_values
    values = _seed_values(plan)
    _day, _days, balances, sources = plan._daily_sign_snapshot(now, settings, include_role_transactions=False)
    overlays = {}
    own, _balances, _sources, _rewards = plan._role_projection(
        now, settings, balances, sources, provider_overlays=overlays, provider_commands={14501, 14503, 24009, 32009, 32011, 58001})
    values.update(overlays)
    values[14009] = own
    oath, assignments = oath_initialization(values)
    present = {item[0] for item in plan._items}
    notifications = []
    if 14501 not in present:
        notifications.append((14501, 'p14_pb.sc_14501', oath))
    if 14503 not in present or values.get(14503) != assignments:
        notifications.append((14503, 'p14_pb.sc_14503', assignments))
    from .h08_profile import special_views
    views = special_views(values.get(32009, {}), oath, values.get(32011, {}), now)
    if views["sub_poster_background_list"] or 32011 in present:
        notifications.append((32011, "p32_pb.sc_32011", views))
    return notifications


def _initial_state(values):
    provider, assignments = oath_initialization(values)
    heroes, _reads = _read_provider(provider)
    tasks, task_order = _read_assignment_tasks(assignments)
    # Treat only actually owned profile items as existing rights. An accepted
    # task transition can reconcile any missing but eligible fixed right.
    profile = values.get(32009)
    profile = profile if type(profile) is dict else {}
    owned_rights = {row.get('id') for field in ('icon_frame_list', 'tag_info_list', 'chat_bubble_list')
                    for row in (profile.get(field, []) if type(profile.get(field, [])) is list else [])
                    if type(row) is dict and row.get('lasted_time') == 0}
    rights = {rid: True for hero, row in heroes.items() if row['oath']
              for rid, level, item in rules.OATH_RIGHTS.get(hero, ())
              if level <= row['oath_level'] and item in owned_rights}
    send_type = assignments.get('send_type', 0)
    if not _uint(send_type):
        _fail('assignment-send-type-invalid')
    return {'heroes': deepcopy(heroes), 'tasks': tasks, 'rights': rights, 'assistant_days': {},
            'send_type': send_type, 'hero_order': list(heroes), 'task_order': task_order}


def _read_assignment_tasks(assignments):
    tasks = {}
    for row in assignments.get('assignment_list', []):
        if (type(row) is not dict or set(row) != {'id', 'progress', 'complete_flag', 'expired_timestamp'}
                or not _positive_uint(row.get('id')) or row['id'] in tasks
                or any(not _uint(row.get(k)) for k in ('progress', 'complete_flag', 'expired_timestamp'))
                or row['complete_flag'] not in (0, 1)):
            _fail('assignment-row-invalid')
        tasks[row['id']] = deepcopy(row)
    return tasks, list(tasks)


def _archive_for_hero(hero):
    from v5_server.business.h07_archive_texts import ARCHIVE_HERO_IDS
    return next((archive for archive, forms in ARCHIVE_HERO_IDS.items() if hero in forms), None)


def _sync_tasks(state, hero, own, values):
    """Use current owned state; event-only conditions never derive from views."""
    oath = state['heroes'].get(hero)
    if oath is None or not oath['oath'] or oath['oath_level'] not in (1, 2):
        return
    row = _owned(own).get(hero)
    if row is None:
        return
    level = oath['oath_level']
    archive = _archive_for_hero(hero)
    chapter = values.get(24009)
    chapter_rows = chapter.get('user_chapter_list', []) if type(chapter) is dict else []
    home_provider = values.get(58001)
    homes = home_provider.get('dorm', []) if type(home_provider) is dict else []
    from .h08_dorm_preferences import PRIVATE_ROOM_IDS
    archives = own.get('archives', [])
    for ident, rule in rules.OATH_TASKS.items():
        if rule['hero_id'] != hero or rule['level'] != level:
            continue
        if ident not in state['tasks']:
            state['tasks'][ident] = {'id': ident, 'progress': 0, 'complete_flag': 0, 'expired_timestamp': 0}
            state['task_order'].append(ident)
        task = state['tasks'][ident]
        if task['complete_flag'] or task['progress'] >= rule['need']:
            continue
        condition = rule['condition']
        if condition == 110:
            achieved = type(row.get('clear_times')) is int and row['clear_times'] >= 30
        elif condition == 800:
            achieved = type(archives) is list and any(
                type(entry) is dict and entry.get('archive_id') == archive
                and type(entry.get('video_list')) is list
                and any(type(story) is int and story == rule['parameter'] for story in entry['video_list'])
                for entry in archives)
        elif condition == 401:
            achieved = any(type(entry) is dict and type(entry.get('id')) is int and entry['id'] == rule['parameter']
                           and type(entry.get('clear_times')) is int and entry['clear_times'] > 0
                           for entry in chapter_rows)
        elif condition == 2022:
            achieved = archive is not None and type(homes) is list and any(
                type(home) is dict and type(home.get('id')) is int and home['id'] in PRIVATE_ROOM_IDS
                and type(home.get('archives_id')) is list and archive in home['archives_id']
                for home in homes)
        else:
            continue
        if achieved:
            task['progress'] = rule['need']


def _sync_saved_tasks(state, own, values):
    """Restore the active phase and credit facts already present in the save."""
    for hero in rules.OATH_HEROES:
        _sync_tasks(state, hero, own, values)


def _qualify_oath(hero, own):
    row = _owned(own).get(hero)
    if row is None:
        _fail('hero-not-owned')
    if rules.OATH_HEROES[hero]['gate'] == 'hero_trust':
        trust = row.get('trust')
        if type(trust) is not dict or type(trust.get('level')) is not int or trust['level'] < 5:
            _fail('trust-insufficient')
    else:
        from v5_server.business.h07_favor_gifts import MAX_FAVOR_EXP
        archive = _archive_for_hero(hero)
        rows = [entry for entry in own.get('archives', []) if type(entry) is dict and entry.get('archive_id') == archive]
        if len(rows) != 1 or type(rows[0].get('exp')) is not int or rows[0]['exp'] < MAX_FAVOR_EXP:
            _fail('favor-insufficient')


def _render_oath_state(state):
    return ({'hero_oath': [deepcopy(state['heroes'][ident]) for ident in state['hero_order']]},
            {'assignment_list': [deepcopy(state['tasks'][ident]) for ident in state['task_order']],
             'send_type': state['send_type']})


def _advance_condition(state, hero, condition, delta=1, *, parameter=None):
    oath = state['heroes'].get(hero)
    if oath is None or not oath['oath']:
        return False
    changed = False
    for ident, rule in rules.OATH_TASKS.items():
        if (rule['hero_id'] != hero or rule['level'] != oath['oath_level']
                or rule['condition'] != condition or (parameter is not None and rule['parameter'] != parameter)):
            continue
        task = state['tasks'].get(ident)
        if task is not None and not task['complete_flag'] and task['progress'] < rule['need']:
            task['progress'] = min(rule['need'], task['progress'] + delta)
            changed = True
    return changed


def _accept_observed_state(projector, state, before):
    if state == before:
        return []
    projector._oath_state = state
    projector._provider, assignment = _render_oath_state(state)
    projector._provider_updates = {14503: assignment}
    return [(14503, 'p14_pb.sc_14503', deepcopy(assignment))]


def observe_accepted_event(projector, transaction, own, values):
    """Consume only an already validated and applied local business event."""
    if not isinstance(projector, Projector) or type(transaction) is not dict:
        _fail('observation-invalid')
    state = deepcopy(getattr(projector, '_oath_state', {}) or _initial_state(values))
    before = deepcopy(state)
    kind = transaction.get('kind')
    if kind == 'hall_interaction':
        request = transaction.get('request')
        hero = request.get('hero_id') if type(request) is dict else None
        if hero is None:
            profile = values.get(32009)
            hero = profile.get('poster_girl') if type(profile) is dict else None
        if type(hero) is int and hero in _owned(own):
            _advance_condition(state, hero, 410000)
    elif kind == 'chapter_mainline_clear':
        request = transaction.get('request', {})
        stage = transaction.get('target_id')
        for hero in rules.OATH_HEROES:
            if hero in _owned(own):
                _advance_condition(state, hero, 401, parameter=stage)
                if hero in request.get('hero_ids', []):
                    _advance_condition(state, hero, 410003)
    elif kind in ('resource_battle', 'equip_battle', 'joint_battle'):
        request = transaction.get('request', {})
        times = request.get('battle_times')
        if type(times) is not int or times < 1:
            _fail('battle-observation-invalid')
        for hero in request.get('hero_ids', []):
            if type(hero) is int and hero in _owned(own):
                _advance_condition(state, hero, 410003, times)
    elif kind in rules.WEEKLY_WIN_KINDS:
        request = transaction['request']
        if request.get('outcome') == 1:
            owned = _owned(own)
            for hero in request.get('oath_hero_ids', []):
                if hero in owned:
                    _advance_condition(state, hero, 410003)
    elif kind == 'hero_proficiency':
        request = transaction.get('request', {})
        if request.get('battle_kind') in ('core_normal_v1', 'core_challenge_v1'):
            heroes = request.get('hero_ids')
            if (request.get('battle_times') != 1 or type(heroes) is not list or not heroes
                    or any(type(hero) is not int or hero <= 0 for hero in heroes)
                    or len(set(heroes)) != len(heroes)):
                _fail('battle-observation-invalid')
            owned = _owned(own)
            for hero in heroes:
                if hero in owned:
                    _advance_condition(state, hero, 410003)
    elif kind == 'dorm_gift':
        request = transaction.get('request', {})
        archive = _archive_for_hero(request.get('hero_id'))
        total = sum(item['num'] for item in request.get('furniture', []))
        for hero in rules.OATH_HEROES:
            if hero in _owned(own) and _archive_for_hero(hero) == archive:
                _advance_condition(state, hero, 410001, total)
    _sync_saved_tasks(state, own, values)
    return _accept_observed_state(projector, state, before)


def observe_story_completion(projector, story_id, own, values):
    if not isinstance(projector, Projector) or type(story_id) is not int:
        _fail('story-observation-invalid')
    state = deepcopy(getattr(projector, '_oath_state', {}) or _initial_state(values))
    before = deepcopy(state)
    _sync_saved_tasks(state, own, values)
    for hero in rules.OATH_HEROES:
        if hero in _owned(own):
            _advance_condition(state, hero, 800, parameter=story_id)
    return _accept_observed_state(projector, state, before)


def observe_assistant_day(projector, hero, day, own, values):
    if not isinstance(projector, Projector) or type(hero) is not int or type(day) is not str:
        _fail('assistant-observation-invalid')
    state = deepcopy(getattr(projector, '_oath_state', {}) or _initial_state(values))
    before = deepcopy(state)
    _sync_saved_tasks(state, own, values)
    if hero in _owned(own) and state['assistant_days'].get(hero) != day:
        if _advance_condition(state, hero, 410002):
            state['assistant_days'][hero] = day
    return _accept_observed_state(projector, state, before)


def make_business_transaction(command, request, now):
    if type(request) is not dict or not _positive_uint(now):
        return None
    if command == 14512:
        ids = request.get('id')
        if type(ids) is not list or not ids or any(type(ident) is not int for ident in ids):
            return None
        kind, target = 'oath_task_claim', min(ids)
    elif command == 14514:
        kind = 'oath_photo' if 'picture_url' in request else 'oath_create'
        target = request.get('hero_id')
    elif command == 14516:
        kind, target = 'oath_rename', request.get('hero_id')
    else:
        return None
    tx = {'kind': kind, 'target_id': target, 'items': [], 'timestamp': now, 'request': deepcopy(request)}
    try:
        validate_intent(tx)
    except (ValueError, TypeError):
        return None
    return tx


def handle_oath_rpc(connection, frame):
    """Preflight complete response and commit one validated oath candidate."""
    if frame.command not in (14512, 14514, 14516):
        return None
    plan = connection._plan
    if not getattr(plan, '_role_transactions_enabled', False) or getattr(plan, '_settings_store', None) is None:
        return None
    from v5_server.business.h07_account_snapshot import InitializationError
    from v5_server.business.h07_gear_rpc import _seed_values
    from v5_server.business.h07_role_transactions import inventory_notification
    command = frame.command
    fields = {14512: ({'id'}, {'id'}, set()), 14514: ({'hero_id', 'picture_url'}, set(), {'picture_url'}),
              14516: ({'hero_id', 'nick'}, set(), set())}
    allowed, repeated, optional = fields[command]
    request = connection._decode_owned_rpc(frame, f'p14_pb.cs_{command}', 'oath-request-invalid', allowed,
                                           repeated_fields=repeated, optional_fields=optional)
    response_message = f'p14_pb.sc_{command + 1}'
    def reject():
        response = {'result': 2}
        if command == 14512:
            response['reward_list'] = []
        return connection._encode_owned_rpc_reply(frame, command + 1, response_message,
                                                  'local_oath_rejected', response_values=response)
    settings, now = plan._settings_store.snapshot(), plan._now()
    tx = make_business_transaction(command, request, now)
    if tx is None:
        return reject()
    if command == 14514 and 'picture_url' in request:
        from urllib.parse import urlsplit
        photo_url = request['picture_url']
        photo_path = urlsplit(photo_url).path
        if photo_path.startswith('/aglocal-media/v1/'):
            image_store = getattr(plan, '_sdk_images', None)
            hero_suffix = f"_{request['hero_id']}.jpg"
            if (not photo_path.endswith(hero_suffix) or image_store is None
                    or not image_store.validate_picture_link(photo_url, category='oath')):
                return reject()
    try:
        _day, _days, initial, sources = plan._daily_sign_snapshot(now, settings, include_role_transactions=False)
        before_overlays, after_overlays = {}, {}
        before_private = {REPLAY_KEY: None}
        commands = {14501, 14503, 17009, 24009, 32009, 32011, 58001}
        before_own, before_balances, before_sources, _ = plan._role_projection(
            now, settings, initial, sources, provider_overlays=before_overlays, provider_commands=commands,
            private_projectors=before_private)
        candidate = deepcopy(settings)
        candidate['role_transactions'].append(tx)
        private = {REPLAY_KEY: None}
        after_own, after_balances, after_sources, _ = plan._role_projection(
            now, candidate, initial, sources, provider_overlays=after_overlays,
            provider_commands=commands, private_projectors=private)
        dto = private[REPLAY_KEY]
        if type(dto) is not dict or dto.get('active') is not True:
            _fail('candidate-invalid')
        response = dto['response']
        before_values = _seed_values(plan)
        before_values.update(before_overlays)
        before_values[14009] = before_own
        before_oath, before_tasks = oath_initialization(before_values)
        old_dto = before_private[REPLAY_KEY]
        old_state = old_dto.get('state') if old_dto.get('active') else _initial_state(before_values)
        new_state = dto['state']
        after_oath, after_tasks = dto['oath'], dto['assignments']
        notifications = []
        if before_tasks != after_tasks:
            notifications.append((14503, 'p14_pb.sc_14503', after_tasks))
        before_profile = before_overlays.get(32009, before_values.get(32009, {}))
        before_profile = before_profile if type(before_profile) is dict else {}
        after_profile = after_overlays.get(32009, before_profile)
        after_profile = after_profile if type(after_profile) is dict else {}
        if before_profile != after_profile:
            notifications.append((32009, 'p32_pb.sc_32009', after_profile))
        if before_oath != after_oath:
            notifications.append((14501, 'p14_pb.sc_14501', after_oath))
        from .h08_profile import special_views
        saved = before_overlays.get(32011, before_values.get(32011, {}))
        saved = saved if type(saved) is dict else {}
        old_views = special_views(before_profile, before_oath, saved, now)
        new_views = special_views(after_profile, after_oath, saved, now)
        if old_views != new_views:
            notifications.append((32011, "p32_pb.sc_32011", new_views))
        changed = {item for item in set(before_balances) | set(after_balances)
                   if before_balances.get(item, 0) != after_balances.get(item, 0)}
        inventory = inventory_notification(changed, after_balances, after_sources, before_values) if changed else None
        rewards = response.get('reward_list', [])
        if rewards:
            if inventory is None:
                inventory = (17023, 'p17_pb.sc_17023', {})
            inventory[2].setdefault('normal_items', []).extend(deepcopy(rewards))
        if inventory is not None:
            notifications.append(inventory)
        changed_any = (before_oath != after_oath or before_tasks != after_tasks
                       or before_profile != after_profile or before_balances != after_balances
                       or before_own != after_own or old_state != new_state)
    except (ValueError, InitializationError):
        return reject()
    try:
        return connection._encode_owned_rpc_reply(
            frame, command + 1, response_message, 'local_oath_updated', response_values=response,
            notifications=notifications,
            setting=('role_transaction', (tx, settings['revision'])) if changed_any else None)
    except InitializationError as error:
        if error.code in ('settings-store-role-revision-conflict', 'settings-store-role-ledger-limit'):
            return reject()
        raise


def allowed_targets(values: object) -> dict[str, set[int]]:
    targets = {kind: set() for kind in TRANSACTION_KINDS}
    if type(values) is not dict:
        return targets
    try:
        provider = values.get(PROVIDER_COMMAND)
        if provider is None and values.get(0) == {'fresh_policy_version': 10}:
            provider, _assignments = oath_initialization(values)
        _read_provider(provider)
    except ValueError:
        return targets
    # This is a static capability. A valid empty repeated list is initialized,
    # though projector qualification still requires a matching oath row.
    return {"oath_story_read": set(rules.SUPPORTED_HERO_IDS),
            "oath_create": set(rules.SUPPORTED_HERO_IDS),
            "oath_photo": set(rules.SUPPORTED_HERO_IDS),
            "oath_rename": set(rules.SUPPORTED_HERO_IDS),
            "oath_task_claim": set(rules.OATH_TASKS)}


def allowed_role_targets(values: object) -> dict[str, set[int]]:
    """Compatibility alias for initialization capability builders."""
    return allowed_targets(values)


def _qualify(hero_id: int, story_id: int, heroes: dict[int, dict]) -> None:
    rule = rules.STORY_RULES.get(story_id)
    if rule is None:
        _fail("story-unknown")
    if rule.hero_id != hero_id:
        _fail("story-hero-mismatch")
    row = heroes.get(hero_id)
    if row is None:
        _fail("hero-row-missing")
    # Match the bounded P08Support GetOathLevel threshold check. The oath bool
    # and 14009 ownership/unlock are intentionally not consulted here.
    if row["oath_level"] < rule.minimum_oath_level:
        _fail("oath-level-insufficient")


def validate_response(command: object, request: object, response: object) -> bool:
    normalized = _normalized_request(command, request)
    if (normalized is None or type(response) is not dict
            or set(response) != {"result"}
            or type(response.get("result")) is not int
            or response["result"] != 0):
        return False
    hero_id = normalized["oath_plot"]["hero_id"]
    return all(rules.STORY_RULES.get(story_id) is not None
               and rules.STORY_RULES[story_id].hero_id == hero_id
               for story_id in normalized["oath_plot"]["text_list"])


def failure_response(command: object, request: object, result: object) -> dict:
    code = result if type(result) is int and 1 <= result <= _UINT32_MAX else 2
    return {"result": code}


class Projector:
    """Replay story reads without owning any other oath-row field."""

    PROVIDER_COMMAND = PROVIDER_COMMAND

    def __init__(self, values: object):
        provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
        self._provider = deepcopy(provider) if type(provider) is dict else None
        # Only fresh IDs written by this projector are retained. Rendering
        # merges them onto the latest provider so sibling oath domains survive.
        self._read_ids: dict[int, list[int]] = {}
        self._oath_state: dict = {}
        self._provider_updates: dict = {}

    def private_response_dto(self):
        state = getattr(self, '_oath_state', {})
        if not state:
            return {'active': False}
        oath, assignments = _render_oath_state(state)
        return {'active': True, 'response': deepcopy(state.get('last_response', {'result': 0})),
                'oath': oath, 'assignments': assignments,
                'state': deepcopy({key: state[key] for key in ('heroes', 'tasks', 'rights', 'assistant_days',
                                                               'send_type', 'hero_order', 'task_order')})}

    def _preview_business(self, transaction, own, values, *, shared):
        trial = deepcopy(self)
        state = deepcopy(getattr(trial, '_oath_state', {}) or _initial_state(values))
        _sync_saved_tasks(state, own, values)
        trial._provider_updates = {}
        state['last_rewards'] = []
        state['last_response'] = {'result': 0}
        kind, request, now = transaction['kind'], transaction['request'], transaction['timestamp']
        costs = {}
        if kind in ('oath_create', 'oath_photo', 'oath_rename'):
            hero = request['hero_id']
            if hero not in _owned(own):
                _fail('hero-not-owned')
            if hero not in state['heroes']:
                state['heroes'][hero] = _blank_hero(hero)
                state['hero_order'].append(hero)
            row = state['heroes'][hero]
            if kind == 'oath_create':
                if not row['oath']:
                    _qualify_oath(hero, own)
                    costs[rules.OATH_HEROES[hero]['ring_id']] = 1
                    row.update(oath=True, oath_level=1, oath_time=now)
                    _sync_tasks(state, hero, own, values)
                state['last_response']['time'] = row['oath_time']
            elif not row['oath']:
                _fail('oath-required')
            elif kind == 'oath_photo':
                row['picture_link'] = request['picture_url']
                state['last_response']['time'] = now
            else:
                if row['nick'] == request['nick']:
                    _fail('nickname-unchanged')
                stamps = row.get('time_list', [])
                if stamps and now < max(stamps) + rules.RENAME_COOLDOWN_SECONDS:
                    _fail('nickname-cooldown')
                if len(stamps) >= _MAX_REPEATED_IDS:
                    _fail('nickname-history-limit')
                row['nick'] = request['nick']
                row['time_list'] = [*stamps, now]
        else:
            pending = []
            levels = {}
            submitted_heroes = set()
            for ident in request['id']:
                rule = rules.OATH_TASKS[ident]
                hero, phase = rule['hero_id'], rule['level']
                row, task = state['heroes'].get(hero), state['tasks'].get(ident)
                if hero not in _owned(own) or row is None or not row['oath'] or task is None:
                    _fail('task-unavailable')
                submitted_heroes.add(hero)
                if task['complete_flag']:
                    continue
                if row['oath_level'] != phase or task['progress'] < rule['need']:
                    _fail('task-incomplete')
                if task['expired_timestamp'] and now > task['expired_timestamp']:
                    _fail('task-expired')
                pending.append(ident)
                levels[hero] = phase
            for ident in pending:
                state['tasks'][ident]['complete_flag'] = 1
            rewards = []
            for hero, phase in levels.items():
                phase_ids = [ident for ident, rule in rules.OATH_TASKS.items()
                             if rule['hero_id'] == hero and rule['level'] == phase]
                if phase in (1, 2) and all(state['tasks'].get(ident, {}).get('complete_flag') == 1
                                           for ident in phase_ids):
                    state['heroes'][hero]['oath_level'] = phase + 1
                    _sync_tasks(state, hero, own, values)
            for hero in submitted_heroes:
                for right_id, threshold, item_id in rules.OATH_RIGHTS[hero]:
                    if threshold <= state['heroes'][hero]['oath_level'] and right_id not in state['rights']:
                        state['rights'][right_id] = True
                        rewards.append({'id': item_id, 'num': 1})
            if rewards:
                from v5_server.business.h08_item_grants import grant_rewards
                granted = grant_rewards(own, values, rewards, now)
                if granted.wallet_rewards or granted.wallet_sources or granted.own != own:
                    _fail('right-route-invalid')
                trial._provider_updates.update(deepcopy(granted.provider_updates))
                notified = [item for _command, _message, payload in granted.notifications
                            for item in payload.get('normal_items', [])]
                state['last_rewards'] = [{'id': item['id'], 'num': item['num']} for item in notified]
            state['last_response']['reward_list'] = deepcopy(state['last_rewards'])
        trial._oath_state = state
        trial._provider, assignment = _render_oath_state(state)
        trial._provider_updates[14503] = assignment
        return trial, own if shared else deepcopy(own), costs, {}

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False):
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            _fail("projection-invalid")
        if transaction['kind'] != 'oath_story_read':
            return self._preview_business(transaction, own, values, shared=shared)
        provider_value = values.get(PROVIDER_COMMAND)
        if type(provider_value) is not dict:
            provider_value = self._provider
        heroes, read_lists = _read_provider(provider_value)
        request = transaction["request"]["oath_plot"]
        hero_id, story_ids = request["hero_id"], request["text_list"]
        for story_id in story_ids:
            _qualify(hero_id, story_id, heroes)

        trial = deepcopy(self)
        trial._provider_updates = {}
        existing = set(read_lists[hero_id])
        additions = [story_id for story_id in story_ids
                     if story_id not in existing
                     and story_id not in trial._read_ids.get(hero_id, [])]
        if additions:
            trial._read_ids.setdefault(hero_id, []).extend(additions)
        own_candidate = own if shared else deepcopy(own)
        return trial, own_candidate, {}, {}

    def apply(self, transaction: object, own: object, values: object,
              balances: object, sources: object) -> list[dict[str, int]]:
        if (type(own) is not dict or type(values) is not dict
                or type(balances) is not dict or type(sources) is not dict
                or balances is sources or set(balances) != set(sources)):
            _fail("projection-state-invalid")
        trial, _own, costs, refunds = self.preview(
            transaction, own, values, shared=True,
        )
        if refunds:
            _fail('unexpected-refund')
        candidate_balances, candidate_sources = dict(balances), dict(sources)
        for item_id, amount in costs.items():
            if candidate_sources.get(item_id) != 17009 or candidate_balances.get(item_id, 0) < amount:
                _fail('ring-insufficient')
            candidate_balances[item_id] -= amount
        self._read_ids = trial._read_ids
        self._oath_state = getattr(trial, '_oath_state', {})
        self._provider_updates = getattr(trial, '_provider_updates', {})
        self._provider = trial._provider
        balances.clear(); balances.update(candidate_balances)
        sources.clear(); sources.update(candidate_sources)
        return (deepcopy(trial._oath_state.get('last_rewards', []))
                if transaction['kind'] == 'oath_task_claim' else [])

    def _merge(self, values: object, *, detached: bool) -> dict:
        if type(values) is not dict:
            _fail("render-state-invalid")
        result = deepcopy(values) if detached else values
        state = getattr(self, '_oath_state', {})
        if state:
            result[PROVIDER_COMMAND] = deepcopy(self._provider) if detached else self._provider
        if not self._read_ids:
            return result
        base = result.get(PROVIDER_COMMAND)
        if type(base) is not dict:
            base = self._provider
        heroes, _read_lists = _read_provider(base)
        provider = deepcopy(base) if detached else dict(base)
        rows = list(provider.get("hero_oath", []))
        for hero_id, additions in self._read_ids.items():
            row_index = next((index for index, row in enumerate(rows)
                              if row.get("hero_id") == hero_id), None)
            if row_index is None:
                _fail("hero-row-missing")
            row = deepcopy(rows[row_index]) if detached else dict(rows[row_index])
            plot = deepcopy(row["oath_plot"]) if detached else dict(row["oath_plot"])
            current = list(plot.get("text_list", []))
            seen = set(current)
            for story_id in additions:
                if story_id not in seen:
                    current.append(story_id)
                    seen.add(story_id)
            plot["text_list"] = current
            row["oath_plot"] = plot
            rows[row_index] = row
        provider["hero_oath"] = rows
        result[PROVIDER_COMMAND] = provider
        return result

    def render_into(self, values: object) -> dict:
        """Merge the read-list patch into a detached provider/output."""
        if type(values) is not dict:
            _fail("render-state-invalid")
        rendered = self._merge(values, detached=True)
        values.clear()
        values.update(rendered)
        return values

    def replay_into(self, values: object) -> dict:
        """Merge only read IDs into the private replay view."""
        return self._merge(values, detached=False)

    render_into_shared = render_into
