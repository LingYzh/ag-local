"""Fixed provenance and deliberately narrow battle policy for RogueTeam.

The stage shard is extracted from the frozen public room configuration.  It is
not a catalogue of event battles and does not grant access to any stage.
"""
import hashlib
import json
from .h09_rogueteam_data import DATA, DATA_SHA256

SOURCE_SHA256 = '2d2a8c417356bef029e54c9b441360c6d7acd0f7847c3d8614cbe399ef004f5a'
SERVICE_SOURCE_SHA256 = '02aeee2a721b731d422c1e12b1429c70d51f4bda55d1365c4f94b4bd37511be1'
POLICY_VERSION = 'apc503-rogueteam-battle-v1'
TEMPLATE_ID = 100001
ACTIVITY_ID = 1100

_data_raw = json.dumps(DATA, ensure_ascii=True, sort_keys=True, separators=(',', ':')).encode('ascii')
if DATA_SHA256 != 'd5f1dffa3391cca653e26b46b135aa45d72c67d610d2b4ea9eb3d58aeacebcc9' or hashlib.sha256(_data_raw).hexdigest() != DATA_SHA256:
    raise RuntimeError('rogue data hash mismatch')
_shard = DATA['battle_stages']
if set(_shard) != {'source_sha256', 'stage_types'} or _shard['source_sha256'] != SOURCE_SHA256:
    raise RuntimeError('rogue battle stage provenance invalid')
if (not isinstance(_shard['stage_types'], list) or
        any(not isinstance(x, list) or len(x) != 2 or type(x[0]) is not int or
            x[0] not in (1, 2, 3, 4, 11) or type(x[1]) is not int or
            not 4100000 <= x[1] <= 4199999 for x in _shard['stage_types']) or
        _shard['stage_types'] != [list(x) for x in sorted(set(map(tuple, _shard['stage_types']))) ]):
    raise RuntimeError('rogue battle stage shard invalid')
BATTLE_STAGE_TYPES = frozenset(map(tuple, _shard['stage_types']))

FLOOR_ROOMS = DATA['floor_rooms']
FLOOR_LAYOUT = ((2, 4), (1, 3, 5), (2, 4), (1, 3, 5), (2, 4), (3,), (3,))

EVENT_10010 = DATA['event_10010']
EVENT_10040 = DATA['event_10040']

ITEMS = DATA['items']

CLIENT_AFFIX_ITEMS = DATA['client_affixes']
if any(not isinstance(v, dict) or set(v) != {'effect_id', 'params', 'sub_type'} or
       type(v['effect_id']) is not int or v['sub_type'] not in (1, 2, 3) or
       not isinstance(v['params'], list) or len(v['params']) != 3 or
       any(type(x) is not int or not 0 < x <= 0xffffffff for x in v['params'])
       for v in CLIENT_AFFIX_ITEMS.values()):
    raise RuntimeError('rogue client affix shard invalid')

SHOP = DATA['shop']
POOL301 = DATA['pool301']

# Frozen APC 5.0.3 compatibility allowlist for option-bound relic previews whose
# native option points at an EFFECT row that is absent from the extracted data.
# This records the exact missing-effect -> concrete relic binding per option;
# OPTION_ITEM_PREVIEWS is evidence for these entries, never a grant policy by itself.
OPTION_MISSING_EFFECT_RELIC_BINDINGS = {
    100901: (307101, 1310023),
    100902: (308101, 1310028),
    100911: (308101, 1310028),
    100921: (307101, 1310023),
    100932: (305201, 1310021),
    101001: (310101, 1310027),
    101101: (311101, 1310005),
    101401: (315101, 1310056),
    101501: (316101, 1310025),
    311001: (317101, 1310021),
    311011: (317101, 1310021),
    600211: (312101, 1330001),
}

# The verified APC-local pool303 acquisition chain: native child effect
# 13300012 is action 1006 -> 1330002, executed when 1330001 is acquired.
POOL303_ACQUISITION_CHAIN = {1330001: (13300012, 1330002)}

# Explicitly suppress options whose frozen jump targets have no event row.
# validate_option_semantics still rejects direct or stale selections for these.
UNSUPPORTED_MISSING_JUMP_OPTION_IDS = frozenset((
    200613, 200713, 200803, 201103, 300111, 300151, 300222, 400402,
))

RULES_DOCUMENT = {
    'policy': POLICY_VERSION,
    'selected_battle_team': 'new explicit team binds1..3 living exact roster hero/temp refs to attempt; exact participant ModeReport only updates selected HP, never overwrites bench HP; legacy no-team pure API retains its old whole-roster semantics; real bridge separately validates current actual owned or four trials',
    'config_source_sha256': SOURCE_SHA256,
    'service_source_sha256': SERVICE_SOURCE_SHA256,
    'embedded_data_sha256': DATA_SHA256,
    'battle_stages_source_extract_sha256': 'd40e301e386d4fcf5a37dd4f8fc1424e8e0850f4ebfbdfd89d90e852a5ce7c39',
    'floor_rooms_source_extract_sha256': '738ee556fecfe61f0c0a8f509631065fa6ad4df7853cd13c8280da1115ddf081',
    'event_10010_source_extract_sha256': '4858ca2ff21fcd28799bf344805a76451918cf96491c244b75effa802bcb1d4d',
    'items_source_extract_sha256': '7b2eb1954776b7eefb2605aec7b88fbd59e38e32233529a455b94a89ace7d7a2',
    'client_affix_source_extract_sha256': 'edfff7ab2803f7b5b5ff559190e32c4755d867ec23ab31fd53ae7786967d6a5a',
    'shop_source_extract_sha256': '0333f3c683e72feb6364701f0e6c51e97a555b49cc71ef4299502b9a7162f263',
    'pool301_contract_sha256': '3a949a639778a498e03660828986b6bd98452f2ad467148ea8b2ca195e013d50',
    'client_item_cfg_sha256': '7d44db364a5239f6e78a20c530ca3f5e6c52bb2aa7e469ad6fc39788f3a87965',
    'client_effect_cfg_sha256': '75418a8ee90fc17a6dd00e15f4535bdf8f3ff5ee61dda47c3f7b74ee05209c1a',
    'client_rogue_setting_sha256': '019efe5d092524108bee437bcdc711d49bbc2e11db12c96dd04e18cd7206dfe2',
    'client_script_bundle_sha256': 'd39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019',
    'client_base_template_sha256': '3caa64ce83892c9ed3f0779c4a042f2432bc75f04d3e97fa9831160dd5da38f1',
    'client_battle_controller_sha256': 'a0fb52699852c2966f1f276cf852544d03139773c44d5199c87b25f5886d6f6c',
    'client_battle_controller_trace_sha256': '1ef99e2bfdd4cc5ccbdce7613d3eca5a4ece04410c87febb9bed94f7c8a76d1a',
    'client_rogue_template_sha256': '270902c48191e640877b71f03d19af10848570408900b1e1f8bf0abdfa2b153a',
    'client_rogue_template_trace_sha256': 'ece549ed508296cc559eadadc6c3e775b5bca9a5db46502a5285151487845d91',
    'client_tools_sha256': '1c4e7af2b4bae6094ad5553549b8795223cab2a7361067215f93910793b831e2',
    'client_tools_trace_sha256': 'b281f1e4a1a5dbc43757ab3465408cc0a6f81e026850b0f658ac51f50003ece9',
    'client_affix_policy': 'confirmed 88001 treasure id/rare is consumed by client stage template action1004; no server player-info affix',
    'treasure_rarity': {'sub_type': [1, 2, 4], 'explicit_overrides': {'1420401': 4}},
    'basic_relic_1310001': 'effect 13100011 action1001 adds 300 to gold gain rate 19',
    'pool301_effects_policy': (
        'all 55 positive relics (1310001..1310056 excl 1310047) and all 65 effects follow fixed native '
        'effect params/moments without narrowing; 13100121 uses [1,500] (+50% alive heal, item desc says 10%); '
        '13200011 uses [1,2,0,-3] (item desc says -5); type4/sub_type1 upgrade caps at rare 3 per GetItemRare; '
        '1052/1004 preserve faithful item/effect metadata with no fabricated server bonuses and without masking 13200062; '
        '1054 grants +300/1000 of provable team avg hp_ratio recovery into attr23 only when ModeReport characters present '
        '(absent HP report preserves HP and grants 0); 1055 grants +120 attr23 per real in-run recruited hero; '
        '1056 swaps next 2 battles to 4101101, decrements only on win (never loss/retry), and grants +300g if attr26==0; '
        'technology11103 checks every fifth completed room before the independent 1310022 gap-3 upgrade, promotes the first held type4/sub1 rare1 program to rare2, and emits HIDE source type0/item0'
    ),
    'mechanism_admission': 'APC local pool ignores item condition8551; tutorial state is never modified',
    'mechanism_1200003': 'local policy: acquisition-owned +20 each to weights15/16/17 until two real victories have selected drops; then remove only that contribution',
    'mechanism_1200001': 'local inference: next shop has independently selected integer discounts 50..90 from Setting16001; selected discounts persist in the intent and the acquisition expires',
    'mechanism_1200002': 'local policy: next choice room (node_type=7) admits one preselected extra source event from full 37-candidate CHOICE_EVENT_POOL and counts step_gain only after final pending head clears',
    'mechanism_1200004': 'local policy: next surprise room (node_type=9) emits native action1008 [301,1] uniform unowned draw across all 55 pool301 relics persisted in intent; empty pool consumes 1200004 with no fake reward or fails closed per policy',
    'shop_policy': 'fixed selected offers; base 2 program+2 relic slots; technology10503/10803 independently adds 2 program/relic slots; open, validation, buy, refresh and 1310004 restock share the frozen split; refresh 1310054 costs 20*2**times; restock discounts 60/70/80/90; zero index leaves; final price=ceil(ceil(base*attr11/1000)*discount/100) with min 1 only on 1200001 discount branch; both 10503 (via 10399) and 10803 (via 10699) are legally reachable through full prerequisite closure',
    'events_policy': '37 reachable choice events (7001/7002/7003 union), floor-scoped surprise 40010/40020/40040/40050/40060 (9001/9002/9003), rest 50010..50013 (500101 recruit+follow-up queue), event battle conversions (stage 4101101), signed attrs on sc_88013 via uint32 mask; preserve known effect order, bind only the 12 explicit option/item pairs, hide and reject the 8 options with missing jump targets, reject story-only actions by default, and allow actions 6/19/20/21/22 only in exact server-owned story contexts',
    'story_mode_policy': 'server-only explicit APIs enable only the frozen floor2 60020/60030 relay story and floor3 60010 endings 1/2/3/6; default event APIs remain closed to story-only actions; map switches require owner-bound sign 2/3 after the source event head, queue, room, and threshold are complete',
    'local_missing_effect_bindings': {
        str(opt_id): {'missing_effect_id': pair[0], 'relic_id': pair[1]}
        for opt_id, pair in sorted(OPTION_MISSING_EFFECT_RELIC_BINDINGS.items())
    },
    'local_pool303_acquisition_chain': {
        str(relic_id): {'effect_id': pair[0], 'action': 1006, 'relic_id': pair[1]}
        for relic_id, pair in sorted(POOL303_ACQUISITION_CHAIN.items())
    },
    'hidden_missing_jump_options': sorted(UNSUPPORTED_MISSING_JUMP_OPTION_IDS),
    'local_compatibility_basis': 'APC 5.0.3 option entry grants these exact item previews before missing EFFECT rows are skipped; this policy records observed local behavior and does not reconstruct unknown official effects',
    'pool302_policy': 'all 6 pool302 relics (1320001..1320006) supported with reversible passive attr deltas, signed attr 2 (-3 on 1320001), is_rate attr 18 (-300/1000 on 1320004), unmasked action 1052 (13200062), and removal reversal via [302,-1]/action 10',
    'cross_run_context_contract': 'tri-state conditions 201/202/203/204 evaluate against caller-supplied trusted {save_id, difficulty_clears, ending_clears, unlocked_tech, tutorial_completed}; absent/mismatched context evaluates unknown and fails closed with zero mutation',
    'default_ending': 'default API remains ending1-only (event60010 option600101, final stage4103301); explicit story APIs bind endings1/2/3/6 to rooms4001/4002/4003/4004 and stages4103301/4103302/4103303/4103304; every ending requires the current final-boss victory identity and confirmed ending plot before ready_settle',
    'default_settlement': 'difficulty1 ending1 score with source coefficients 6/1000 and 1/1000; externally verified run collection and atomic permanent report receipt required',
    'configured_run_policy': 'explicit pure start consumes heroes.initial_roster and progression.run_configuration with strict bool force_configured=False (force_configured=True freezes run_config even for no-tech difficulty1/max1 while force_configured=False keeps legacy shape); every persisted run_config initializes active.single_cast_max=0 while keeping global metadata.single_cast_max intact; frozen unlocked-tech snapshot is re-derived exactly; attrs3 freezes the initial team count and effect_runtime.recruited_count binds only appended ordinary temp_id0 recruits; event relic synchronization retains frozen technology effect rows; configured victories at difficulty1..4 scale APC final-map score by frozen score_rate/100 (report key100=unscaled base_score, key101=final_score) before 6/1000 and 1/1000 rewards; only actual victory advances max difficulty, capped at4; full 28-node tech tree (cost204) including 10399, 10699, 10503, 10803, and 11103 is supported with strict prerequisite closure',
    'partial_settlement_policy': 'prepare_partial_settlement explicitly abandons/fails active configured runs (without final_battle or final-boss victory or ending_plot/ready_settle) returning ending_id=4, max_difficulty unchanged, no ending collection or clear increment, dropping any pending/battle_attempt without granting candidates;current attempt or non-final victory identity must have exact closed fields and match save/run/floor/hidden/map/node/stage/tactic/pending_revision and latest next_attempt-1 with bounded bid and exact roster team;post-report dead participants remain legal for completed victory identity;merging single_cast_max into candidate metadata, computing current-map clean/normal/elite/boss + held items + floor*1000 with explicit local zero-room guard returning score=0 when room_passed_count==0 and current map has no state==3 room (preserving committed collection/unlock_collection), report key1=max(0,floor-1), key100=base_score, key101=final_score, wallet 70=final*6//1000 and 71=final//1000, and outer caller owning permanent report index/wallet commit',
    'configured_rewards_policy': 'configured runs increment battle_passed_count once on accepted apply_battle_result(result=1) including event battles (0 on loss/retry/duplicate and no second increment on _finish_room_basic); normal primary program, elite 50/50 relic-or-program (min_tier2) + 1310017 relic, boss >=tier3 program + relic, event battle program, and 10399 (attrs[29]==1 and battle_passed_count<=2) drop_type=2 extra program windows use caller-sampled branch/tier intents and bounded sequential deferred_reward descriptors so subsequent candidate domains are computed only after prior claim & effects complete; 10399 draws from all unowned 105 type4 programs clamped to attrs[10] without excluding prior unpicked options; general relic draws use all 61 unowned APC relics (pool301+pool302, excluding story 133xxxx) without sub_type filtering; final battles 4103301..4 yield zero rewards and zero gold',
    'configured_exempt_policy': 'technology 10699 grants attrs[28]=2 and initializes bounded exempted_nodes receipts (max2, bound to save_id/run_id/floor/hidden/map_id/node_id/original_stage/before_quota with len+attrs[28]==frozen_28); private nodes always keep exact original stages while wire _render_wire_maps masks param=0 on uncompleted normal/elite nodes while attrs[28]>0 and keeps active uncompleted exempted nodes masked until pending clears and the room finishes; configured_exemption_drop_domain and enter_configured_exempt_room validate explicit branch/quality (normal 30/70 relic-or-program, elite 45/55 relic-or-program min_tier2), consume 1 quota, increment battle_passed_count+1, fire room-enter effects once without battle lease or ModeReport fabrication, block select_battle_node/prepare_battle for normal/elite while auto-exempt applies (Boss/final/disaster never exempt), grant normal40/elite80 gold and positive living heal from attrs[18] (incl. 1310011/1320004 already folded on acquisition) without 1310010 maxHP guessing, use e:save:run:map:node receipt namespace for 1310015 (real_battle=False skips 1310010/1310046), skip 1310017 extra relic and 1310056 piggy swap/consume, consume 1200003 once per win, queue tech_10399 at drop_type=2 when battle_passed_count<=2, and run _finish_room_basic/11103 only after reward windows finish',
    'deferred_technology_routes': '10503 (via 10403->10399), 10803 (via 10703->10699), and 11103 (5th room rare1->rare2 upgrade) are all legally reachable end-to-end across the complete 28-node progression tree (cost 204)',
    'stage_overrides_policy': (
        'bounded current-map temporary stage overrides reuse effect_runtime.silenced_nodes (at most 1 active selected '
        'state=0 non-exempt battle node matching state.node_id, floor, hidden=False, pending=None) for both 1310046 silence '
        '(4101101 on original_node_type in (1,2,3) with active 1310046 and silence_remaining in (1,2)) and 1310056 piggy '
        '(4105101 only on original_node_type==1 with spent 1310056 counter=1 and attrs[32]==0), plus active '
        'pending.kind==battle event battles carrying original_node_param; floor-2 topology checks restore originals '
        'onto a detached copy without mutating live effective stages, loss/retry retains the override without extra '
        'consumption, victory consumption restores node.param before popping silenced_nodes, final_battle type=4 stays '
        'unoverridable, and unregistered 37-pool runtime events remain governed by existing initial per-floor FLOOR_ROOMS rules'
    ),
    'deferred_choices_policy': (
        'RunDecisions(Tape) in h09_rogueteam_preparation is the sole strict-type deferred decision adapter accepted '
        'across finish_gain, mechanism_choices, and finish_intent boundaries; arbitrary callables and Tape subclasses stay '
        'rejected; single-use action step_gain draws at most once (10..15) before threshold evaluation; mechanism_choices '
        'draws sorted 4-mechanism Tape.sample(min3) only on threshold crossing and returns [] with zero draws when '
        'exhausted; finish_intent runs prepare_finish_intent only inside _finish_room_basic at the exact post-mark '
        'pre-effect snapshot (including 11103->1310016->1310022 order); event-battle program reward resolution draws '
        'step_gain only when no trailing event follows; and non-finishing queue/jump/popup branches ignore '
        'RunDecisions with zero draws while never leaking source or Tape into persisted state or effects'
    ),
    'event_assignment_policy': (
        'frozen APC _assign_run_event bounded to main-map node_type=7 (excluding fixed story 60020/60010 and relay) '
        'via optional bounded event_runtime.assigned_nodes (max 42 canonical floor:hidden:node_id keys with hidden=0 '
        'and 37-pool root values); initial FLOOR_ROOMS param stays fixed with zero draws until in entered_events, then '
        'draws unseen 37-pool roots (falling back to all 37 only when exhausted); idempotent same-root reuse keeps all '
        'facts unchanged and rejects rebinding or completed nodes; active event/battle/reward pending blocks re-assign '
        'while prepare returns existing root with zero draws; detached map validation restores exact bound node_type=7 '
        'bindings plus floor3 ending703 normalized to 4103303 only after verifying exact ending stage'
    ),
    'exhaustion_policy': (
        'shop open/refresh keep fixed 4/8 private slot indexes and zero-pad (id=0, sold=True, rare=0, discount=100, '
        'is_new=0) only when that category unowned domain is strictly smaller than its slot count (no fake empties), '
        'validated with or without 1310004 while omitting id=0 from wire 88027/88001 shop_info without renumbering; '
        '1310004 buy_basic_shop_item accepts strict RunDecisions.shop_restock after real acquisition and nested gifts, '
        'returning id=0 with zero draws when empty and ignored with zero draws without 1310004; exhausted configured '
        'primary drops accept strict RunDecisions.reward_choices at the first deferred head boundary (ignored when '
        'primary is non-empty or no deferred head remains); and recruit candidates allow up to 1024 entries while '
        'recruit_rest_heroes(allow_empty=True)/authorize_pending_action(allow_empty_recruit=True) accept strict-bool '
        'empty opt-in advancing queue/finish with zero bonus without relaxing reward/mechanism empty guards'
    ),
    'battle_type': 78,
    'bounded_pending_bytes': 65536,
    'start_policy': 'default difficulty-1 owned-heroes/no-tech remains unchanged; explicit configured start accepts verified owned/trial roster, difficulty1..4, fixed tech snapshot, and selected difficulty-4 optional affix pool IDs',
    'unsupported': ['deferred-final-boss-settlement', 'SQL-settlement-and-permanent-receipts',
                    'unlisted-missing-config-effects',
                    'missing-config-jumps-20064-20074-20083-20113-30012-30016-30025-40042'],
}
RULES_SHA256 = hashlib.sha256(json.dumps(RULES_DOCUMENT, sort_keys=True, separators=(',', ':')).encode('utf-8')).hexdigest()
