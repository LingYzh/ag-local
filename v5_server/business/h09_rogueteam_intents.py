"""Pure unified RogueTeam intent layer for outside and configured-run actions.

No SQL, wallet, profile, replay-history, or clock reader/writer. Callers supply
the current state and validated 15009/permanent-index context; prepare_intent and
apply_intent deterministically return an isolated candidate state and typed
effects for an outer CAS/projector layer to commit.
"""
from copy import deepcopy
from hashlib import sha256
import json
from uuid import UUID

from . import h09_rogueteam_outside as outside
from . import h09_rogueteam_point_rules as point_rules
from . import h09_rogueteam_progression as progression
from . import h09_rogueteam_random as rogue_random
from . import h09_rogueteam_run_actions as run_actions

TEMPLATE_ID = outside.TEMPLATE_ID
ACTIVITY_ID = point_rules.ACTIVITY_ID
INT32_MAX = 0x7fffffff
UINT32_MAX = 0xffffffff
UINT64_MAX = (1 << 64) - 1
RUN_ACTIONS = run_actions.ACTIONS
ACTIONS = frozenset(('technology', 'point_claim', 'last_score')) | RUN_ACTIONS

_STATE_FIELDS = frozenset((
    'version', 'save_id', 'revision', 'last_time',
    'outside', 'metadata', 'new_items', 'recent_report',
))
_METADATA_FIELDS = frozenset(('_next_run', 'single_cast_max', 'active'))
_CONTEXT_FIELDS = frozenset(('item70', 'item71', 'indexed_points'))
_EVENT_FIELDS = frozenset((
    'policy', 'save_id', 'revision', 'state_sha256', 'context_sha256',
    'timestamp', 'action', 'body', 'random_tape',
))
_RUN_EVENT_FIELDS = _EVENT_FIELDS | {'after_sha256', 'effects_sha256'}
_EFFECT_FIELDS = frozenset((
    'action', 'changed', 'costs', 'rewards',
    'point_receipts', 'provider_commands', 'response',
))
_TECH_BODY_FIELDS = frozenset(('template_id', 'tree_id'))
_POINT_CLAIM_BODY_FIELDS = frozenset(('point_reward_id_list',))
_LAST_SCORE_BODY_FIELDS = frozenset(('main_id', 'id'))


def _canonical_sha256(document):
    payload = json.dumps(
        document,
        sort_keys=True,
        separators=(',', ':'),
        ensure_ascii=True,
        allow_nan=False,
    )
    return sha256(payload.encode('ascii')).hexdigest()


RULES_DOCUMENT = {
    'version': 1,
    'kind': 'rogueteam-intents',
    'template_id': TEMPLATE_ID,
    'activity_id': ACTIVITY_ID,
    'outside_rules_sha256': outside.RULES_SHA256,
    'progression_rules_sha256': progression.RULES_SHA256,
    'point_rules_sha256': point_rules.RULES_SHA256,
    'state_contract': {
        'exact_keys': sorted(_STATE_FIELDS),
        'version': 1,
        'save_id': 'canonical lowercase UUID4 string matching outside.save_id',
        'revision': 'uint64 starting at 0; +1 on changed action (overflow rejects)',
        'last_time': 'positive uint32; monotonic non-decreasing on accepted intents',
        'outside': 'validated h09_rogueteam_outside DTO; legacy_active preserved',
        'metadata': {'_next_run': 1, 'single_cast_max': 0, 'active': None},
        'new_items': [],
        'recent_report': None,
        'adoption': 'strict outside.adopt_outside(save_id, outside88305, points88309) without clearing legacy_active',
    },
    'context_contract': {
        'exact_keys': sorted(_CONTEXT_FIELDS),
        'item70': [0, INT32_MAX],
        'item71': [0, INT32_MAX],
        'indexed_points': 'list of up to 60 unique full IDs in 110101..110160; bool and short ordinals rejected',
        'digest': 'canonical json sha256 with sorted indexed_points bound in event.context_sha256',
    },
    'event_contract': {
        'exact_keys': sorted(_EVENT_FIELDS),
        'policy': 'RULES_SHA256 content hash',
        'random_tape': 'must be []; neither prepare nor apply samples RNG; Tape(tokens=...).finish() rejects extra tokens',
        'replay_binding': 'save_id, revision, state_sha256, context_sha256, timestamp >= last_time, policy',
    },
    'actions': {
        'technology': {
            'body_keys': sorted(_TECH_BODY_FIELDS),
            'template_id': TEMPLATE_ID,
            'helper': 'progression.unlock_node(outside.unlocked_tech, tree_id, context.item71)',
            'on_changed': 'updates outside.unlocked_tech only, revision+1, last_time=now, costs=[{id:71,num:positive cost}]',
            'on_duplicate': 'succeeds with changed=False, costs=[], entire state including revision and last_time unchanged',
            'rewards': [],
            'point_receipts': [],
            'provider_commands': [88305],
            'response': {'result': 0},
            'legacy_run_isolation': 'does not clear legacy_active or inject unlocked tech into an active legacy run',
        },
        'point_claim': {
            'body_keys': sorted(_POINT_CLAIM_BODY_FIELDS),
            'helper': 'point_rules.preview_claim(outside.point_claims, request, context.item70, indexed_ids=context.indexed_points)',
            'threshold': 'uses context.item70 without decrementing it; ignores outside.points / 88309.point',
            'whole_batch_atomic_reject': 'any legacy/indexed overlap, Ash ID, unknown ID, short ordinal, duplicate, bool, or insufficient item70',
            'on_changed': 'updates outside.point_claims to returned sorted union, revision+1, last_time=now',
            'costs': [],
            'rewards': 'exact aggregate reward_list from point_rules.preview_claim',
            'point_receipts': 'permanent_ids from point_rules.preview_claim',
            'provider_commands': [88309],
            'response': {'result': 0, 'reward_list': 'same exact aggregate reward_list'},
        },
        'last_score': {
            'body_keys': sorted(_LAST_SCORE_BODY_FIELDS),
            'main_id': TEMPLATE_ID,
            'id': 'uint32 display selection, including0, as frozen APC set_last_score_id',
            'effect': 'outside.last_id only; same selection is a read-only success; no score, asset, claim or unlock',
            'provider_commands': [],
        },
    },
    'effects_contract': {
        'exact_keys': sorted(_EFFECT_FIELDS),
        'isolation': 'deepcopied outputs with zero aliasing to inputs or across response/rewards',
        'purity': 'typed plan only; SQL CAS, wallet/profile grants via h08_item_grants, and permanent receipts (save_uuid, 1101, reward_id) belong to the outer projector',
        'non_goals': 'this legacy outside-only contract never opens a run; configured actions use the extension below; no action mutates storage/wallet/clock',
    },
    'configured_run_extension': {
        'state_version': 2,
        'actions': sorted(RUN_ACTIONS),
        'rules_sha256': run_actions.RULES_SHA256,
        'contract': 'h09_rogueteam_run_actions; one current run/one recent report/finite cumulative stats',
        'context': 'actual finite ownership/task/achievement snapshots plus at most3 exact indexed run IDs',
        'random_actions': sorted(run_actions.RANDOM_ACTIONS),
        'random': 'only configured random actions draw into a bounded Tape; replay consumes exact ordered-domain tokens only',
        'outcome_binding': 'run event additionally binds canonical after_sha256 and pure effects_sha256; replay checks both',
        'v1_compatibility': 'outside-only shape stays closed; explicit mutation upgrades without read writes or opaque legacy reset',
    },
}
RULES_SHA256 = _canonical_sha256(RULES_DOCUMENT)
PRE_MANUAL_DISCARD_RULES_SHA256 = '9e14921b53a0324ec647fb4e4b2bcb30f23d7c3b339c794c206fccc7dc61f00a'


def accepts_event_policy(policy, action):
    return type(policy) is str and type(action) is str and (
        policy == RULES_SHA256 or (policy == PRE_MANUAL_DISCARD_RULES_SHA256
                                  and action not in run_actions.room_actions.MANUAL_DISCARD_ACTIONS))


def _fail(code):
    raise ValueError('rogue-intents-' + code)


def _int31(value):
    return type(value) is int and 0 <= value <= INT32_MAX


def _uint32(value, *, positive=False):
    return type(value) is int and int(positive) <= value <= UINT32_MAX


def _uint64(value):
    return type(value) is int and 0 <= value <= UINT64_MAX


def _validate_save_id(save_id):
    if type(save_id) is not str:
        _fail('save-id-invalid')
    try:
        parsed = UUID(save_id)
    except (TypeError, ValueError, AttributeError):
        _fail('save-id-invalid')
    if parsed.version != 4 or str(parsed) != save_id:
        _fail('save-id-invalid')


def _normalize_context(context):
    if type(context) is dict and 'owned_hero_ids' in context:
        from .h09_rogueteam_run_actions import normalize_context
        return normalize_context(context)
    if type(context) is not dict or set(context) != _CONTEXT_FIELDS:
        _fail('context-invalid')
    item70 = context['item70']
    item71 = context['item71']
    indexed = context['indexed_points']
    if not _int31(item70) or not _int31(item71):
        _fail('context-balance-invalid')
    if type(indexed) is not list or len(indexed) > len(point_rules.POINT_REWARDS):
        _fail('context-indexed-invalid')
    if (any(type(ident) is not int or ident not in point_rules.POINT_REWARDS for ident in indexed)
            or len(set(indexed)) != len(indexed)):
        _fail('context-indexed-invalid')
    return {
        'item70': item70,
        'item71': item71,
        'indexed_points': sorted(indexed),
    }


def _validate_body(action, body):
    if type(action) is not str or action not in ACTIONS:
        _fail('action-unknown')
    if type(body) is not dict:
        _fail('body-invalid')
    if action in RUN_ACTIONS:
        from .h09_rogueteam_run_actions import validate_body
        validate_body(action, body)
        return
    if action == 'technology':
        if set(body) != _TECH_BODY_FIELDS:
            _fail('body-invalid')
        if type(body['template_id']) is not int or body['template_id'] != TEMPLATE_ID:
            _fail('body-template-invalid')
        if type(body['tree_id']) is not int or body['tree_id'] not in progression.NODE_IDS:
            _fail('body-tree-invalid')
    elif action == 'point_claim':
        if set(body) != _POINT_CLAIM_BODY_FIELDS:
            _fail('body-invalid')
        reward_ids = body['point_reward_id_list']
        if (type(reward_ids) is not list
                or any(type(ident) is not int for ident in reward_ids)):
            _fail('body-reward-list-invalid')
    elif action == 'last_score':
        if (set(body) != _LAST_SCORE_BODY_FIELDS or type(body['main_id']) is not int
                or body['main_id'] != TEMPLATE_ID or not _uint32(body['id'])):
            _fail('body-score-selection-invalid')


def validate_state(state):
    """Strictly validate the unified RogueTeam state without mutating it."""
    if type(state) is dict and type(state.get('version')) is int and state['version'] == 2:
        from .h09_rogueteam_run_state import validate_state as validate_run_state
        validate_run_state(state)
        return
    validate_legacy_state(state)


def validate_legacy_state(state):
    """The closed outside-only v1 reader, preserved independently of v2."""
    if type(state) is not dict or set(state) != _STATE_FIELDS:
        _fail('state-invalid')
    if type(state['version']) is not int or state['version'] != 1:
        _fail('state-version-invalid')
    _validate_save_id(state['save_id'])
    if not _uint64(state['revision']):
        _fail('state-revision-invalid')
    if not _uint32(state['last_time'], positive=True):
        _fail('state-last-time-invalid')
    outside.validate_outside(state['outside'])
    if state['outside']['save_id'] != state['save_id']:
        _fail('state-save-mismatch')
    metadata = state['metadata']
    if (type(metadata) is not dict or set(metadata) != _METADATA_FIELDS
            or type(metadata['_next_run']) is not int or metadata['_next_run'] != 1
            or type(metadata['single_cast_max']) is not int or metadata['single_cast_max'] != 0
            or metadata['active'] is not None):
        _fail('state-metadata-invalid')
    if type(state['new_items']) is not list or state['new_items']:
        _fail('state-new-items-invalid')
    if state['recent_report'] is not None:
        _fail('state-recent-report-invalid')


def fresh_state(save_id, now):
    """Create a fresh unified RogueTeam state at revision 0."""
    _validate_save_id(save_id)
    if not _uint32(now, positive=True):
        _fail('timestamp-invalid')
    state = {
        'version': 1,
        'save_id': save_id,
        'revision': 0,
        'last_time': now,
        'outside': outside.fresh_outside(save_id),
        'metadata': {'_next_run': 1, 'single_cast_max': 0, 'active': None},
        'new_items': [],
        'recent_report': None,
    }
    validate_state(state)
    return state


def adopt_state(save_id, outside88305, points88309, now):
    """Adopt verified 88305/88309 providers via outside.adopt_outside."""
    _validate_save_id(save_id)
    if not _uint32(now, positive=True):
        _fail('timestamp-invalid')
    adopted_outside = outside.adopt_outside(save_id, outside88305, points88309)
    state = {
        'version': 1,
        'save_id': save_id,
        'revision': 0,
        'last_time': now,
        'outside': adopted_outside,
        'metadata': {'_next_run': 1, 'single_cast_max': 0, 'active': None},
        'new_items': [],
        'recent_report': None,
    }
    validate_state(state)
    return state


def _apply_action(trial, action, body, now, normalized_context, tape):
    if action in RUN_ACTIONS:
        from .h09_rogueteam_run_actions import apply
        after, effects = apply(trial, action, body, now, normalized_context, tape)
        if effects['changed']:
            if trial['revision'] >= UINT64_MAX:
                _fail('revision-overflow')
            after['revision'] = trial['revision'] + 1
            after['last_time'] = now
        trial.clear()
        trial.update(after)
    elif action == 'technology':
        preview = progression.unlock_node(
            trial['outside']['unlocked_tech'],
            body['tree_id'],
            normalized_context['item71'],
        )
        if preview['changed']:
            cost = preview['cost']
            if type(cost) is not int or cost <= 0:
                _fail('tech-cost-invalid')
            if trial['revision'] >= UINT64_MAX:
                _fail('revision-overflow')
            trial['outside']['unlocked_tech'] = list(preview['nodes'])
            outside.validate_outside(trial['outside'])
            trial['revision'] += 1
            trial['last_time'] = now
            costs = [{'id': progression.RESEARCH_ITEM_ID, 'num': cost}]
        else:
            costs = []
        effects = {
            'action': 'technology',
            'changed': preview['changed'],
            'costs': costs,
            'rewards': [],
            'point_receipts': [],
            'provider_commands': [88305],
            'response': {'result': 0},
        }
    elif action == 'last_score':
        changed = trial['outside']['last_id'] != body['id']
        if changed:
            if trial['revision'] >= UINT64_MAX:
                _fail('revision-overflow')
            trial['outside']['last_id'] = body['id']
            trial['revision'] += 1
            trial['last_time'] = now
        effects = {'action': action, 'changed': changed, 'costs': [], 'rewards': [],
                   'point_receipts': [], 'provider_commands': [], 'response': {'result': 0}}
    elif action == 'point_claim':
        preview = point_rules.preview_claim(
            trial['outside']['point_claims'],
            body['point_reward_id_list'],
            normalized_context['item70'],
            indexed_ids=normalized_context['indexed_points'],
        )
        if trial['revision'] >= UINT64_MAX:
            _fail('revision-overflow')
        trial['outside']['point_claims'] = list(preview['claimed_ids'])
        outside.validate_outside(trial['outside'])
        trial['revision'] += 1
        trial['last_time'] = now
        rewards = deepcopy(preview['reward_list'])
        effects = {
            'action': 'point_claim',
            'changed': True,
            'costs': [],
            'rewards': rewards,
            'point_receipts': list(preview['permanent_ids']),
            'provider_commands': [88309],
            'response': {
                'result': 0,
                'reward_list': deepcopy(rewards),
            },
        }
    else:
        _fail('action-unknown')
    tape.finish()
    return effects


def prepare_intent(state, action, body, now, context, *, rng=None):
    """Prepare a deterministic durable event, candidate state, and typed effects."""
    validate_state(state)
    if not _uint32(now, positive=True):
        _fail('timestamp-invalid')
    if now < state['last_time']:
        _fail('timestamp-backward')
    normalized_context = _normalize_context(context)
    _validate_body(action, body)

    tape = (rogue_random.Tape(rng=rng) if action in run_actions.RANDOM_ACTIONS
            else rogue_random.Tape(tokens=[]))
    trial = deepcopy(state)
    effects = _apply_action(trial, action, deepcopy(body), now, normalized_context, tape)
    validate_state(trial)

    event = {
        'policy': RULES_SHA256,
        'save_id': state['save_id'],
        'revision': state['revision'],
        'state_sha256': _canonical_sha256(state),
        'context_sha256': _canonical_sha256(normalized_context),
        'timestamp': now,
        'action': action,
        'body': deepcopy(body),
        'random_tape': tape.tokens,
    }
    if action in RUN_ACTIONS:
        event['after_sha256'] = _canonical_sha256(trial)
        event['effects_sha256'] = _canonical_sha256(effects)
    return event, trial, effects


def apply_intent(state, event, context):
    """Deterministically verify and replay an event against state and context."""
    validate_state(state)
    normalized_context = _normalize_context(context)
    expected_fields = (_RUN_EVENT_FIELDS if type(event) is dict and
                       type(event.get('action')) is str and event['action'] in RUN_ACTIONS
                       else _EVENT_FIELDS)
    if type(event) is not dict or set(event) != expected_fields:
        _fail('event-shape-invalid')
    if not accepts_event_policy(event['policy'], event['action']):
        _fail('event-policy-mismatch')
    if type(event['save_id']) is not str or event['save_id'] != state['save_id']:
        _fail('event-save-mismatch')
    if type(event['revision']) is not int or event['revision'] != state['revision']:
        _fail('event-revision-mismatch')
    if (type(event['state_sha256']) is not str
            or event['state_sha256'] != _canonical_sha256(state)):
        _fail('event-state-mismatch')
    if (type(event['context_sha256']) is not str
            or event['context_sha256'] != _canonical_sha256(normalized_context)):
        _fail('event-context-mismatch')
    if not _uint32(event['timestamp'], positive=True):
        _fail('event-timestamp-invalid')
    if event['timestamp'] < state['last_time']:
        _fail('timestamp-backward')
    _validate_body(event['action'], event['body'])
    if type(event['random_tape']) is not list:
        _fail('event-tape-invalid')

    tape = rogue_random.Tape(tokens=event['random_tape'])
    trial = deepcopy(state)
    effects = _apply_action(
        trial,
        event['action'],
        deepcopy(event['body']),
        event['timestamp'],
        normalized_context,
        tape,
    )
    validate_state(trial)
    if event['action'] in RUN_ACTIONS:
        if (type(event['after_sha256']) is not str or event['after_sha256'] != _canonical_sha256(trial)
                or type(event['effects_sha256']) is not str
                or event['effects_sha256'] != _canonical_sha256(effects)):
            _fail('event-outcome-mismatch')
    return trial, effects


__all__ = [
    'ACTIONS',
    'ACTIVITY_ID',
    'INT32_MAX',
    'RULES_DOCUMENT',
    'RULES_SHA256',
    'TEMPLATE_ID',
    'UINT32_MAX',
    'UINT64_MAX',
    'adopt_state',
    'apply_intent',
    'fresh_state',
    'prepare_intent',
    'validate_state',
    'validate_legacy_state',
]
