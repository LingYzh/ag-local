"""Native room commands as a facade over the existing pure Rogue reducers."""
from copy import deepcopy
from hashlib import sha256
import json

from . import h09_rogueteam as engine
from . import h09_rogueteam_preparation as preparation

MANUAL_DISCARD_ACTIONS = frozenset(('event_discard', 'discard'))
ACTIONS = frozenset(('node', 'event', 'recruit', 'shop_buy', 'shop_refresh')) | MANUAL_DISCARD_ACTIONS


def _fail(code):
    raise ValueError('rogue-room-action-' + code)


def validate_body(action, body):
    fields = {'node': {'node_id'}, 'event': {'opt_id'}, 'event_discard': {'opt_id'},
              'discard': {'item_id_list'}, 'recruit': {'hero_list'},
              'shop_buy': {'index'}, 'shop_refresh': set()}
    if type(action) is not str or action not in ACTIONS or type(body) is not dict or set(body) != fields[action]:
        _fail('body-invalid')
    if action == 'recruit':
        rows = body['hero_list']
        if type(rows) is not list or not 0 <= len(rows) <= 3:
            _fail('recruit-invalid')
        seen = set()
        for row in rows:
            if (type(row) is not dict or not {'hero_id', 'hp_ratio'} <= set(row)
                    or set(row) - {'hero_id', 'temp_id', 'hp_ratio'}
                    or type(row['hero_id']) is not int or not 0 < row['hero_id'] <= 0xffffffff
                    or type(row.get('temp_id', 0)) is not int or row.get('temp_id', 0) != 0
                    or type(row['hp_ratio']) is not int or not 0 <= row['hp_ratio'] <= 10000
                    or row['hero_id'] in seen):
                _fail('recruit-invalid')
            seen.add(row['hero_id'])
    elif action == 'discard':
        ids = body['item_id_list']
        if (type(ids) is not list or len(ids) != 1
                or type(ids[0]) is not int or not 0 < ids[0] <= 0xffffffff):
            _fail('discard-invalid')
    elif body and any(type(value) is not int or not 0 <= value <= 0xffffffff for value in body.values()):
        _fail('body-invalid')


def recruit_candidates(active, cross):
    if (type(cross) is not dict or cross.get('save_id') != active['save_id']
            or type(cross.get('owned_hero_ids')) is not list
            or any(type(ident) is not int or ident <= 0 for ident in cross['owned_hero_ids'])):
        _fail('owned-context-invalid')
    held = {row['hero_id'] for row in active['heroes']}
    return sorted(set(cross['owned_hero_ids']) - held)


def filter_recruit_options(active, cross, frames):
    """Do not offer a reinforcement branch with no legal permanent recruit."""
    pending = active.get('pending')
    if (pending is None or pending['kind'] != 'event'
            or pending['payload']['event_id'] != 50010
            or 500101 not in pending['payload']['options'] or recruit_candidates(active, cross)):
        return active, frames
    candidate = deepcopy(active)
    candidate['pending']['payload']['options'].remove(500101)
    rendered = dict(engine.initialization_notifications({'active': candidate}))
    return candidate, [(cmd, deepcopy(rendered[cmd]) if cmd in (88001, 88023) else payload)
                       for cmd, payload in frames]


def _shop_choices(active, tape):
    counts = engine._shop_slot_counts(active)
    held = {row['id'] for row in active['treasures']} | set(active['other_items'])
    choices = []
    for pool, slots in zip((engine.SHOP['treasures'], engine.SHOP['relics']), counts):
        domain = sorted(ident for ident in pool if ident not in held)
        selected = tape.sample(domain, min(slots, len(domain)))
        choices.extend(selected + [0] * (slots - len(selected)))
    return choices


def _node(active, body, collection, cross, tape, decisions):
    target = body['node_id']
    node = engine.check_node_selection(active, target)
    kind = node['node_type']
    if kind in (1, 2) and active['attrs'].get(28, 0) > 0:
        drop = preparation.prepare_configured_drop(active, tape, exempt_node=target)
        return engine.enter_configured_exempt_room(active, target, drop['drop_intent'],
            drop['choices'], decisions.step_gain(), collection,
            mechanism_choices=decisions, finish_intent=decisions,
            deferred_head_choices=decisions)
    if kind in (1, 2, 3, 4, 11):
        silence = (active.get('effect_runtime') or {}).get('silence_remaining', 0)
        piggy = (tape.weighted_choice([0, 1], [20, 80]) == 1 if kind == 1
            and silence == 0 and engine.has_active_relic(active, 1310056) else None)
        candidate = engine.select_battle_node(active, target, piggy_trigger=piggy)
        snapshot = engine.initialization_notifications({'active': candidate})
        delta = engine.effect_list_delta(active['effects'], candidate['effects'])
        frames = [(88005, {'result': 0}), (88003, engine._wire_map_update(candidate)), *snapshot]
        if delta:
            frames.append((88017, {'effect_list': delta}))
        return candidate, None, frames
    if kind == 5:
        choices = _shop_choices(active, tape)
        discounts = ([tape.randint(50, 90) if ident else 100 for ident in choices]
                     if '1200001' in active['mechanisms'] else None)
        candidate = engine.open_basic_shop(active, target, choices, decisions.step_gain(),
            collection, discounts=discounts)
        return candidate, None, engine.shop_open_notifications(candidate, before=active)
    if kind == 6:
        return engine.open_rest_event(active, target, cross_run_context=cross)
    if kind == 7:
        chosen = preparation.prepare_choice_event_assignment(active, target, tape)
        assigned = engine.assign_choice_event(active, target, chosen)
        extra = None
        if '1200002' in active['mechanisms']:
            used = set((active.get('event_runtime') or {}).get('entered_events', ())) | {chosen}
            domain = sorted(set(engine.ed.CHOICE_EVENT_POOL) - used) or sorted(engine.ed.CHOICE_EVENT_POOL)
            extra = tape.choice(domain)
        return engine.open_choice_event(assigned, target, extra_event=extra, cross_run_context=cross)
    if kind == 8:
        return engine.open_story_event(active, target, cross_run_context=cross)
    if kind == 9:
        chosen = intent = None
        if '1200004' in active['mechanisms']:
            pool = engine.pool301_candidates(active['other_items'])
            if pool:
                chosen = tape.choice(pool)
                intent = preparation.prepare_relic_intent(active, chosen, tape)
        return engine.open_surprise_event(active, target, chosen_relic=chosen,
            relic_intent=intent, collection=collection, cross_run_context=cross)
    _fail('node-unsupported')


def _event(active, body, collection, cross, tape, decisions, *, selected_discard=None):
    pending = engine.validate_pending(active)
    option = body['opt_id']
    engine.authorize_pending_action(active, 'event_option', pending['revision'], option)
    node = engine._current_state_node(active)
    story = node['node_type'] == 8
    if option and engine.ev.evaluate_option(active, option, cross_run_context=cross) is not True:
        _fail('option-locked')
    intent = (engine.ev.build_event_intent(active, option, rng=tape, story_mode=story,
                                          selected_discard=selected_discard)
              if option else None)
    kwargs = dict(event_intent=intent, cross_run_context=cross, collection=collection,
                  finish_gain=decisions, mechanism_choices=decisions, finish_intent=decisions)
    if node['node_type'] == 6:
        if option == 500101:
            available = recruit_candidates(active, cross)
            if not available:
                _fail('recruit-unavailable')
            kwargs.update(recruit_candidates=available, recruit_step_gain=decisions.step_gain(),
                          follow_event_id=50011)
        return engine.choose_rest_event(active, pending['revision'], option, **kwargs)
    reducer = {7: engine.choose_choice_event, 8: engine.choose_story_event,
               9: engine.choose_surprise_event}.get(node['node_type'])
    if reducer is None:
        _fail('event-node-invalid')
    return reducer(active, pending['revision'], option, **kwargs)


def _open_discard(active, option, cross):
    pending = engine.validate_pending(active)
    engine.authorize_pending_action(active, 'event_option', pending['revision'], option)
    if engine.ev.evaluate_option(active, option, cross_run_context=cross) is not True:
        _fail('option-locked')
    revision = active['next_pending_revision']
    if not engine._uint(revision, 2**64 - 2):
        _fail('discard-revision-exhausted')
    candidate = deepcopy(active)
    pending.update(kind='discard', revision=revision,
                   payload={'event': pending['payload'], 'option_id': option})
    candidate['pending'] = pending
    candidate['next_pending_revision'] += 1
    provider = engine.discard_window_provider(candidate, pending)
    return candidate, None, [(88025, {'result': 0}), (88015, {'other_info': provider})]


def _discard(active, ids, collection, cross, tape, decisions):
    pending = engine.validate_pending(active)
    _, candidates, count = engine.discard_window(active, pending)
    if len(ids) != count or any(ident not in candidates for ident in ids):
        _fail('discard-not-offered')
    candidate = deepcopy(active)
    option = pending['payload']['option_id']
    pending.update(kind='event', payload=pending['payload']['event'])
    candidate['pending'] = pending
    candidate, effect, frames = _event(candidate, {'opt_id': option}, collection, cross, tape,
                                       decisions, selected_discard=ids)
    return candidate, effect, [(88213 if cmd == 88025 else cmd, payload) for cmd, payload in frames]


def apply(active, action, body, collection, cross_run_context, tape):
    validate_body(action, body)
    decisions = preparation.RunDecisions(tape)
    if action == 'node':
        result = _node(active, body, collection, cross_run_context, tape, decisions)
    elif action == 'event':
        result = _event(active, body, collection, cross_run_context, tape, decisions)
    elif action == 'event_discard':
        result = _open_discard(active, body['opt_id'], cross_run_context)
    elif action == 'discard':
        result = _discard(active, body['item_id_list'], collection, cross_run_context, tape, decisions)
    elif action == 'recruit':
        pending = engine.validate_pending(active)
        ids = [row['hero_id'] for row in body['hero_list']]
        if not set(ids) <= set(recruit_candidates(active, cross_run_context)):
            _fail('recruit-not-owned')
        candidate, effect, frames = engine.recruit_rest_heroes(active, pending['revision'], ids,
            mechanism_choices=decisions, collection=collection, finish_intent=decisions,
            cross_run_context=cross_run_context, allow_empty=True)
        # The pure shared recruit consumer uses88201; this native command has
        # its own88103 ACK and otherwise retains the consumer's exact frames.
        result = candidate, effect, [(88103, {'result': 0}) if cmd == 88201 else (cmd, payload)
                                      for cmd, payload in frames]
    elif action == 'shop_buy':
        pending = engine.validate_pending(active)
        index = body['index']
        if index == 0:
            candidate = engine.leave_basic_shop(active, pending['revision'], 0,
                mechanism_choices=decisions, collection=collection, finish_intent=decisions)
            result = candidate, None, engine.shop_leave_notifications(candidate, before=active)
        else:
            engine.authorize_pending_action(active, 'shop_buy', pending['revision'], index)
            item = pending['payload']['offers'][index - 1]['id']
            intent = (preparation.prepare_relic_intent(active, item, tape)
                      if engine.ITEMS[str(item)]['type'] == 3 else None)
            restock = decisions if active['attrs'].get(24, 0) > 0 else None
            result = engine.buy_basic_shop_item(active, pending['revision'], index, collection,
                restock=restock, relic_intent=intent)
    else:
        pending = engine.validate_pending(active)
        engine.authorize_pending_action(active, 'shop_refresh', pending['revision'], None)
        result = engine.refresh_basic_shop(active, pending['revision'], _shop_choices(active, tape), collection)
    candidate, effect, frames = result
    candidate, frames = filter_recruit_options(candidate, cross_run_context, frames)
    return candidate, effect, frames


RULES_DOCUMENT = {
    'version': 2, 'kind': 'rogueteam-room-actions', 'actions': sorted(ACTIONS),
    'preparation': preparation.RULES_SHA256,
    'choice': 'frozen APC retains unused initial root; repeated root rerolls unseen37; exact node binding before event open',
    'recruit': 'all actual current permanent heroes outside run roster; no trial or ownership grant; native empty88102 explicitly declines with no bonus; omit500101 only when no recruit exists',
    'shop': 'unowned ordered categories; finite original slot identities and exhausted padding; actual post-acquisition deferred restock',
    'discard': 'discard-first options bind an event-9 head without effects; exact selected owned item applies the option and resumes its existing queue; legacy event intents retain their recorded random picks',
    'random': 'caller Tape and RunDecisions only; one event intent, no speculative whole-operation retries',
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True,
    separators=(',', ':'), ensure_ascii=True).encode('ascii')).hexdigest()
