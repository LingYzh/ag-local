from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h07_character_growth as growth
from v5_server.business import h07_character_growth_rules as rules
from v5_server.business import h07_hero_star_rules as star_rules
from v5_server.business import h07_role_transactions as role_transactions
from v5_server.business import h08_achievement_rules as achievement_rules
from v5_server.business.h07_account_snapshot import MAX_SERVER_INDEX
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec, CodecError
from v5_server.network.framing import ClientFrame


_SCHEMA_PATH = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"


def _hero(hero_id=1012, *, level=20, break_level=0, skill_id=1012101,
          skill_level=1, exp=None, weapon_exp=0, weapon_breakthrough=0, attributes=None):
    base = {
        "id": hero_id,
        "level": level,
        "break_level": break_level,
        "skill": [{"skill_id": skill_id, "skill_level": skill_level}],
        "skill_intensify_attribute_list": deepcopy(attributes),
        "weapon": {"exp": weapon_exp, "breakthrough": weapon_breakthrough, "servant_uid": 0},
    }
    if exp is not None:
        base["exp"] = exp
    return {"unlock": 1, "hero_base_info": base}


def _own(*heroes):
    return {"hero_info_list": list(heroes)}


def _values(*, user_level=20, currencies=None, materials=None):
    currencies = {2: 100000} if currencies is None else dict(currencies)
    materials = {item_id: 100000 for item_id, provider in rules.ITEM_SOURCES.items()
                 if provider == 17009} if materials is None else dict(materials)
    return {
        12009: {"user_level": user_level},
        15009: {"currency_list": [
            {"id": item_id, "num": amount, "time_valid": 0}
            for item_id, amount in sorted(currencies.items())
        ]},
        17009: {"material_list": [
            {"id": item_id, "num": amount}
            for item_id, amount in sorted(materials.items())
        ]},
    }


def _wallet(values):
    balances, sources = {}, {}
    for row in values.get(15009, {}).get("currency_list", []):
        balances[row["id"]] = row["num"]
        sources[row["id"]] = 15009
    for row in values.get(17009, {}).get("material_list", []):
        balances[row["id"]] = row["num"]
        sources[row["id"]] = 17009
    return balances, sources


def _achievement_own(skill_levels):
    hero_id = 1012
    skill_ids = rules.HERO_RULES[hero_id]["skills"][:5]
    hero = _hero(hero_id, level=20, break_level=2,
                 skill_id=skill_ids[0], skill_level=skill_levels[0])
    hero["hero_base_info"]["skill"] = [
        {"skill_id": skill_id, "skill_level": level}
        for skill_id, level in zip(skill_ids, skill_levels, strict=True)
    ]
    return _own(hero)


def _achievement_values(own, seed_timestamp, *, materials=None):
    values = _values(user_level=80, materials=materials)
    values.update({
        14009: deepcopy(own),
        28001: {"assignment_list": []},
        53001: {
            "achievement_list": [
                {"id": achievement_id, "progress": 0,
                 "achieve_time": 0, "complete_flag": 0}
                for achievement_id in sorted(achievement_rules.ACHIEVEMENT_RULES)
            ],
            "story_line": [1, 2, 3, 4, 5, 6],
        },
        32009: {
            "icon_frame_list": [], "icon_frame": 0, "icon": 1,
            "information_background_id": 0, "chat_bubble": 0,
            "used_tag_list": [], "heroes": [], "sign": "",
            "sticker_show_info": [], "sticker_background": 0,
        },
        10503: {"timestamp": seed_timestamp},
    })
    return values


class _MemorySettingsStore:
    def __init__(self, codec):
        self.state = {"revision": 0, "role_transactions": []}
        self.codec = codec
        self.encode_counts_at_commit = []

    def snapshot(self):
        return deepcopy(self.state)

    def commit_role_transaction(self, transaction, *, expected_revision):
        if expected_revision != self.state["revision"]:
            from v5_server.business.h07_settings_store import SettingsStoreError
            raise SettingsStoreError("revision-conflict")
        self.encode_counts_at_commit.append(self.codec.encode_count)
        self.state["role_transactions"].append(deepcopy(transaction))
        self.state["revision"] += 1


class _GrowthPlan:
    def __init__(self, codec, values, own, *, now=1_797_000_000):
        self._codec = codec
        self._values = deepcopy(values)
        self._values[14009] = deepcopy(own)
        self._now_value = now
        self._seed = {"records": [
            {"command": command, "values": deepcopy(value)}
            for command, value in self._values.items()
        ]}
        self._role_transactions_enabled = True
        self._settings_store = _MemorySettingsStore(codec)
        self._base_balances, self._base_sources = _wallet(values)

    def _now(self):
        return self._now_value

    def _daily_sign_snapshot(self, now, settings, *, include_role_transactions=True):
        return None, [], dict(self._base_balances), dict(self._base_sources)

    def _role_projection(self, now, settings, balances, sources):
        own = deepcopy(self._values[14009])
        next_balances, next_sources = dict(balances), dict(sources)
        row_rewards = []
        for transaction in settings.get("role_transactions", []):
            if transaction.get("kind") in growth.TRANSACTION_KINDS:
                row_rewards.append(growth.apply_growth_transaction(
                    transaction, own, self._values, next_balances, next_sources,
                ))
            else:
                row_rewards.append([])
        return own, next_balances, next_sources, row_rewards

    def _save_setting(self, kind, *values):
        if kind != "role_transaction":
            raise AssertionError(kind)
        transaction, revision = values
        self._settings_store.commit_role_transaction(
            transaction, expected_revision=revision,
        )


class _AchievementGrowthPlan(_GrowthPlan):
    def __init__(self, codec, values, own, *, now):
        super().__init__(codec, values, own, now=now)
        from v5_server.business.h07_gear_rpc import ReplayCheckpoint
        self._role_replay_checkpoint = ReplayCheckpoint()

    def _role_projection(self, now, settings, balances, sources, *,
                         provider_overlays=None, provider_commands=None):
        seed_values = {
            row["command"]: row["values"] for row in self._seed["records"]
        }
        return role_transactions.project_role_transactions(
            seed_values, settings, now, balances, sources,
            provider_overlays=provider_overlays,
            provider_commands=provider_commands,
            checkpoint=self._role_replay_checkpoint,
        )


class _CountingCodec(Codec):
    def __init__(self, schema, schema_sha256):
        super().__init__(schema, schema_sha256)
        self.encode_count = 0
        self.fail_message = None

    def encode(self, message, *args, **kwargs):
        self.encode_count += 1
        if self.fail_message == message:
            raise CodecError("injected encode failure")
        return super().encode(message, *args, **kwargs)


class _GrowthConnection:
    def __init__(self, plan, codec):
        self._plan = plan
        self._codec = codec
        self._next_server_index = 1
        self._last_request_index = 0
        self._last_ack = 0
        self._highest_server_index = 0
        self._events = []

    def _decode_owned_rpc(self, frame, message, code, fields, *, repeated_fields=None):
        self._validate_postauth_header(frame, heartbeat=False)
        if not 1 <= frame.index <= MAX_SERVER_INDEX or frame.index <= self._last_request_index:
            self._reject(frame.command, "invalid-owned-rpc-request-index")
        try:
            request = self._codec.decode(message, frame.body)
        except CodecError:
            self._reject(frame.command, code)
        optional = set() if repeated_fields is None else repeated_fields
        if (not optional.issubset(fields) or not fields.issubset(set(request) | optional)
                or not set(request).issubset(fields)):
            raise ValueError(code)
        for field in optional:
            request.setdefault(field, [])
        return request

    def _validate_postauth_header(self, frame, *, heartbeat):
        if heartbeat:
            raise AssertionError("growth RPC is not a heartbeat")

    def _reject(self, command, code):
        raise ValueError(code)

    def _encode_owned_rpc_reply(self, frame, response_command, response_message, event_code,
                                *, setting=None, response_values=None, notifications=None):
        prepared = []
        server_index = self._next_server_index
        for offset, (command, message, values) in enumerate(notifications or []):
            body = self._codec.encode(message, values)
            prepared.append(SimpleNamespace(command=command, body=body,
                                            server_index=server_index + offset, index=0))
        ack_body = self._codec.encode(response_message, response_values)
        ack = SimpleNamespace(command=response_command, body=ack_body,
                              server_index=server_index + len(prepared), index=frame.index)
        if setting is not None:
            kind, args = setting
            self._plan._save_setting(kind, *args)
        self._next_server_index = ack.server_index + 1
        self._last_request_index = frame.index
        self._last_ack = frame.server_index
        self._highest_server_index = ack.server_index
        self._events.append(event_code)
        return (*prepared, ack)


class H07CharacterGrowthTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = _CountingCodec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def setUp(self):
        self.codec.encode_count = 0

    def test_star_rules_match_all_frozen_rows_and_template_coverage(self):
        folder = ROOT / "qa/h08-loadout-implementation-20261022/astrolabe"
        star_bytes = (folder / "HeroStarCfg.json").read_bytes()
        template_bytes = (folder / "HeroStarUpTemplateCfg.json").read_bytes()
        self.assertEqual(sha256(star_bytes).hexdigest(), star_rules.STAR_CFG_SHA256)
        self.assertEqual(sha256(template_bytes).hexdigest(), star_rules.TEMPLATE_CFG_SHA256)
        rows = json.loads(star_bytes)
        template = json.loads(template_bytes)
        ids = sorted(int(key) for key in rows if key.isdigit())
        self.assertEqual(len(ids), 26)
        self.assertEqual(ids[-1], 600)
        self.assertEqual((rows["600"]["star_up"], rows["600"]["gold_cost"]), (0, 0))
        for current, next_stage in zip(ids, ids[1:]):
            row = rows[str(current)]
            self.assertEqual(star_rules.STAR_RULES[current],
                             (next_stage, row["star_up"], row["gold_cost"]))
        templates = [row for key, row in template.items() if key.isdigit()]
        self.assertEqual(len(templates), 150)
        for number in range(1, 7):
            self.assertEqual({row["stage"] for row in templates if row["template"] == number},
                             set(ids[1:]))

    def test_star_rpc_replays_each_new_frame_and_pushes_piece_without_hero(self):
        hero = _hero()
        hero["hero_base_info"]["star"] = 104
        own = _own(hero)
        own["piece_list"] = [{"id": 1012, "num": 20}]
        plan, connection, request, frames = self._rpc(
            14012, "p14_pb.cs_14012", {"id": 1012}, own=own,
        )
        self.assertEqual([f.command for f in frames], [14019, 17023, 14013])
        self.assertEqual(self.codec.decode("p14_pb.sc_14019", frames[0].body),
                         {"piece_list": [{"id": 1012, "num": 16}]})
        self.assertEqual(self.codec.decode("p14_pb.sc_14013", frames[-1].body), {"result": 0})
        frames = growth.handle_growth_rpc(connection, ClientFrame(14012, 2, 0, request.body, 8))
        self.assertEqual(self.codec.decode("p14_pb.sc_14019", frames[0].body),
                         {"piece_list": [{"id": 1012, "num": 13}]})
        saved = plan._settings_store.snapshot()["role_transactions"]
        replay, wallet, _, _ = plan._role_projection(plan._now(), {"role_transactions": saved},
                                                      *_wallet(_values(user_level=80)))
        self.assertEqual(replay["hero_info_list"][0]["hero_base_info"]["star"], 201)
        self.assertEqual(wallet[2], 98800)

    def test_star_rejections_are_atomic(self):
        for stage, pieces, gold, unlocked in ((600, 100, 10000, 1), (105, 100, 10000, 1),
                                               (100, 1, 10000, 1), (100, 10, 99, 1),
                                               (100, 10, 10000, 0)):
            hero = _hero()
            hero["unlock"] = unlocked
            hero["hero_base_info"]["star"] = stage
            own = _own(hero)
            own["piece_list"] = [{"id": 1012, "num": pieces}]
            values = _values(currencies={2: gold})
            balances, sources = _wallet(values)
            before = deepcopy((own, balances, sources))
            with self.assertRaises(ValueError):
                growth.apply_growth_transaction(self._transaction("hero_star", 1012),
                                                own, values, balances, sources)
            self.assertEqual((own, balances, sources), before)

    def _transaction(self, kind, hero_id, items=None, timestamp=1_797_000_000):
        return {"kind": kind, "target_id": hero_id,
                "items": [] if items is None else items, "timestamp": timestamp}

    def _one_key_transaction(self, hero_id=1012, *, level=20, break_list=None,
                             items=None, timestamp=1_797_000_000):
        return {
            "kind": "hero_one_key",
            "target_id": hero_id,
            "items": [] if items is None else items,
            "timestamp": timestamp,
            "level": level,
            "break_list": [] if break_list is None else break_list,
        }

    def _rpc(self, command, message, request, *, own=None, values=None):
        values = _values(user_level=80) if values is None else values
        own = _own(_hero(level=20)) if own is None else own
        plan = _GrowthPlan(self.codec, values, own)
        body = self.codec.encode(message, request)
        frame = ClientFrame(command, 1, 0, body, 8)
        connection = _GrowthConnection(plan, self.codec)
        return plan, connection, frame, growth.handle_growth_rpc(connection, frame)

    def _achievement_skill_rpc(self, plan, skill_id, *, num=1):
        body = self.codec.encode("p14_pb.cs_14030", {
            "hero_id": 1012, "skill_id": skill_id, "num": num,
        })
        frame = ClientFrame(14030, 1, 0, body, 8)
        connection = _GrowthConnection(plan, self.codec)
        return connection, growth.handle_growth_rpc(connection, frame)

    def _decode_response(self, command, frame):
        message = {
            17023: "p17_pb.sc_17023",
            53003: "p53_pb.sc_53003",
            14015: "p14_pb.sc_14015",
            14031: "p14_pb.sc_14031", 14037: "p14_pb.sc_14037",
            14121: "p14_pb.sc_14121",
            14045: "p14_pb.sc_14045", 46019: "p46_pb.sc_46019",
            46017: "p46_pb.sc_46017",
            17023: "p17_pb.sc_17023",
        }[frame.command]
        return self.codec.decode(message, frame.body)

    def test_rules_and_intent_shapes_are_pinned_and_strict(self):
        self.assertEqual(len(growth.RULES_SHA256), 64)
        self.assertEqual(len(growth.HERO_ONE_KEY_RULES_SHA256), 64)
        self.assertEqual(growth.BASE_RULES_SHA256, rules.RULES_SHA256)
        self.assertEqual(growth.HERO_ONE_KEY_RULE_METADATA["rules_sha256"],
                         growth.BASE_RULES_SHA256)
        self.assertEqual(growth.HERO_ONE_KEY_RULE_METADATA["evidence_trace_sha256"][
            "qa/h07/current-one-key-growth-20261021-a/HeroOneKeyUpgrandView.lua.traces.json"
        ],
                         "52100a90547a2cec55fb39e7e913561e040aa1b3ab2340b9d5f972a4399c0c56")
        self.assertEqual(growth.HERO_ONE_KEY_RULE_METADATA["bundle_sha256"], rules.BUNDLE_SHA256)
        self.assertEqual(growth.HERO_ONE_KEY_RULE_METADATA["source_sha256"], rules.SOURCE_SHA256)
        self.assertEqual(growth.HERO_ONE_KEY_RULE_METADATA["trace_sha256"], rules.TRACE_SHA256)
        self.assertEqual(growth.HERO_ONE_KEY_MAX_LEVEL, rules.HERO_LEVEL_MAX)
        self.assertEqual(growth.HERO_ONE_KEY_BREAK_STAGES, frozenset(range(8)))
        self.assertEqual(growth.HERO_ONE_KEY_MAX_BREAKS, 8)
        self.assertEqual(set(growth.TRANSACTION_KINDS), {
            "hero_break", "weapon_break", "hero_skill", "hero_attribute",
            "hero_exp", "hero_one_key", "weapon_exp", "weapon_one_key", "hero_star",
        })
        self.assertEqual(rules.HERO_EXP_ITEMS, {
            40101: 500, 40102: 1000, 40103: 5000, 40104: 10000,
        })
        self.assertEqual(rules.WEAPON_EXP_ITEMS, {40201: 100, 40202: 200, 40203: 1000})
        self.assertEqual(rules.HERO_LEVEL_EXP_SUM[19], 9610)
        self.assertEqual(rules.HERO_LEVEL_EXP_SUM[29], 28110)
        self.assertEqual(tuple(rules.WEAPON_LEVEL_EXP_SUM[level - 1]
                               for level in rules.WEAPON_EXP_LIMITS),
                         (4800, 9800, 19800, 49800, 99800))
        self.assertTrue({40101, 40102, 40103, 40104, 40201, 40202, 40203}
                        .issubset(growth.allowed_growth_item_ids()))
        own = _own(_hero(), _hero(1156, skill_id=1156101))
        targets = growth.allowed_growth_targets(own)
        self.assertIn(1012, targets["hero_break"])
        self.assertIn(1012, targets["weapon_break"])
        self.assertIn(1012, targets["hero_exp"])
        self.assertIn(1012, targets["hero_one_key"])
        self.assertIn(1156, targets["hero_one_key"])
        self.assertIn(1012, targets["weapon_exp"])
        self.assertIn(1156, targets["hero_attribute"])
        self.assertFalse(growth.validate_intent_shape(self._transaction(
            "hero_skill", 1012, [{"id": 1012101, "num": True}],
        )))
        self.assertFalse(growth.validate_intent_shape(self._transaction(
            "hero_break", 1012, [{"id": 40411, "num": 1}],
        )))
        self.assertFalse(growth.validate_intent_shape(self._transaction(
            "hero_skill", 1012, [{"id": 1012305, "num": 1}],
        )))
        self.assertTrue(growth.validate_intent_shape(self._transaction(
            "hero_exp", 1012, [{"id": 40102, "num": 1}, {"id": 40104, "num": 2}],
        )))
        self.assertFalse(growth.validate_intent_shape(self._transaction(
            "hero_exp", 1012, [{"id": 40102, "num": 1}, {"id": 40102, "num": 1}],
        )))
        self.assertFalse(growth.validate_intent_shape(self._transaction(
            "weapon_exp", 1012, [{"id": 40102, "num": 1}],
        )))
        one_key = self._one_key_transaction(
            level=21, break_list=[0], items=[{"id": 40104, "num": 2}],
        )
        self.assertTrue(growth.validate_intent_shape(one_key))
        self.assertFalse(growth.validate_intent_shape(dict(one_key, level=True)))
        self.assertFalse(growth.validate_intent_shape(dict(one_key, level=101)))
        self.assertFalse(growth.validate_intent_shape(dict(one_key, break_list=[0, 0])))
        self.assertFalse(growth.validate_intent_shape(dict(one_key, break_list=[8])))
        self.assertFalse(growth.validate_intent_shape(dict(
            one_key, break_list=list(range(9)),
        )))
        self.assertFalse(growth.validate_intent_shape(dict(one_key, items=[])))
        self.assertFalse(growth.validate_intent_shape(dict(one_key, extra=1)))

    def test_preview_derives_cost_and_next_state_without_mutating_inputs(self):
        own = _own(_hero(level=20, break_level=0))
        values = _values(user_level=20)
        before = deepcopy((own, values))
        tx = self._transaction("hero_break", 1012)
        next_own, costs = growth.preview_growth_transaction(tx, own, values)
        self.assertEqual(costs, {2: 500, 40411: 16})
        self.assertEqual(next_own["hero_info_list"][0]["hero_base_info"]["break_level"], 1)
        self.assertEqual((own, values), before)

    def test_hero_break_equal_cap_and_account_level_spends_exact_cost(self):
        own = _own(_hero(level=20, break_level=0))
        values = _values(user_level=20)
        balances, sources = _wallet(values)
        self.assertEqual(growth.apply_growth_transaction(
            self._transaction("hero_break", 1012), own, values, balances, sources,
        ), [])
        base = own["hero_info_list"][0]["hero_base_info"]
        self.assertEqual(base["break_level"], 1)
        self.assertEqual((balances[2], balances[40411]), (99500, 99984))

    def test_hero_break_wrong_level_user_level_and_global_cap_reject_atomically(self):
        cases = (
            (_hero(level=19, break_level=0), _values(user_level=20), "hero-break-level-required"),
            (_hero(level=20, break_level=0), _values(user_level=19), "hero-break-user-level-required"),
            (_hero(level=100, break_level=0), _values(user_level=100), "hero-break-level-required"),
        )
        for hero, values, reason in cases:
            with self.subTest(reason=reason, level=hero["hero_base_info"]["level"]):
                own, balances, sources = _own(hero), *_wallet(values)
                before = deepcopy((own, balances, sources))
                with self.assertRaisesRegex(ValueError, reason):
                    growth.apply_growth_transaction(
                        self._transaction("hero_break", 1012), own, values, balances, sources,
                    )
                self.assertEqual((own, balances, sources), before)

    def test_weapon_break_requires_weapon_level_and_account_level(self):
        exp_at_level_20 = rules.WEAPON_LEVEL_EXP_SUM[19]
        own = _own(_hero(level=20, weapon_exp=exp_at_level_20))
        values = _values(user_level=29)
        balances, sources = _wallet(values)
        before = deepcopy((own, balances, sources))
        with self.assertRaisesRegex(ValueError, "weapon-break-user-level-required"):
            growth.apply_growth_transaction(
                self._transaction("weapon_break", 1012), own, values, balances, sources,
            )
        self.assertEqual((own, balances, sources), before)
        values[12009]["user_level"] = 30
        self.assertEqual(growth.preview_growth_transaction(
            self._transaction("weapon_break", 1012), own, values,
        )[1], dict(rules.WEAPON_BREAK_RULES[0]["cost"]))
        balances, sources = _wallet(values)
        growth.apply_growth_transaction(
            self._transaction("weapon_break", 1012), own, values, balances, sources,
        )
        self.assertEqual(own["hero_info_list"][0]["hero_base_info"]["weapon"]["breakthrough"], 1)

    def test_skill_and_attribute_exact_costs_and_state_updates(self):
        own = _own(_hero(level=20, skill_level=1),
                   _hero(1156, skill_id=1156101, attributes=[]))
        values = _values(user_level=80)
        balances, sources = _wallet(values)
        skill_tx = self._transaction("hero_skill", 1012, [{"id": 1012101, "num": 1}])
        self.assertEqual(growth.preview_growth_transaction(skill_tx, own, values)[1], {40301: 1})
        growth.apply_growth_transaction(skill_tx, own, values, balances, sources)
        self.assertEqual(own["hero_info_list"][0]["hero_base_info"]["skill"][0]["skill_level"], 2)
        attr_tx = self._transaction("hero_attribute", 1156, [{"id": 4, "num": 1}])
        self.assertEqual(growth.preview_growth_transaction(attr_tx, own, values)[1],
                         {40301: 50, 40309: 10})
        growth.apply_growth_transaction(attr_tx, own, values, balances, sources)
        attr = own["hero_info_list"][1]["hero_base_info"]["skill_intensify_attribute_list"]
        self.assertEqual(attr, [{"index": 4, "level": 1}])
        self.assertEqual((balances[40301], balances[40309]), (99949, 99990))

    def test_insufficient_wallet_and_inventory_namespace_conflict_leave_everything_unchanged(self):
        values = _values(user_level=20, currencies={2: 499})
        own = _own(_hero(level=20, break_level=0))
        balances, sources = _wallet(values)
        before = deepcopy((own, balances, sources))
        with self.assertRaisesRegex(ValueError, "inventory-insufficient"):
            growth.apply_growth_transaction(
                self._transaction("hero_break", 1012), own, values, balances, sources,
            )
        self.assertEqual((own, balances, sources), before)

        values = _values(user_level=20)
        balances, sources = _wallet(values)
        sources[40411] = 15009
        before = deepcopy((own, balances, sources))
        with self.assertRaisesRegex(ValueError, "inventory-source-conflict"):
            growth.apply_growth_transaction(
                self._transaction("hero_break", 1012), own, values, balances, sources,
            )
        self.assertEqual((own, balances, sources), before)

    def test_rpc_uses_real_schema_absolute_inventory_precedes_ack_and_commit(self):
        values = _values(user_level=20)
        own = _own(_hero(level=20, break_level=0))
        plan, connection, _request, frames = self._rpc(
            14036, "p14_pb.cs_14036", {"hero_id": 1012}, own=own, values=values,
        )
        self.assertEqual([frame.command for frame in frames], [17023, 14037])
        self.assertEqual(self._decode_response(17023, frames[0]), {
            "normal_items": [{"id": 2, "num": 99500}, {"id": 40411, "num": 99984}],
        })
        self.assertEqual(self._decode_response(14037, frames[1]), {"result": 0})
        self.assertEqual(plan._settings_store.encode_counts_at_commit, [3])
        saved = plan._settings_store.snapshot()["role_transactions"]
        self.assertEqual(saved[0]["kind"], "hero_break")
        self.assertEqual(saved[0]["items"], [])
        self.assertNotIn(14007, [frame.command for frame in frames])
        reopened = _GrowthPlan(self.codec, values, own)
        replay_own, replay_balances, _sources, _rewards = reopened._role_projection(
            reopened._now(), {"role_transactions": saved}, *_wallet(values),
        )
        self.assertEqual(replay_own["hero_info_list"][0]["hero_base_info"]["break_level"], 1)
        self.assertEqual(replay_balances[2], 99500)

    def test_one_key_rpc_uses_real_schema_refunds_and_replays_selected_hero(self):
        values = _values(user_level=1, materials={40102: 1})
        own = _own(_hero(level=19, exp=9110, break_level=0))
        plan, _connection, _request, frames = self._rpc(
            14120, "p14_pb.cs_14120", {
                "hero_id": 1012,
                "level": 20,
                "item_list": [{"id": 40102, "num": 1}],
            }, own=own, values=values,
        )
        commands = [frame.command for frame in frames]
        self.assertEqual(commands[-1], 14121)
        self.assertIn(17023, commands)
        self.assertLess(commands.index(17023), commands.index(14121))
        self.assertNotIn(14007, commands)
        self.assertEqual(self._decode_response(14121, frames[-1]), {
            "result": 0, "item_list": [{"id": 40101, "num": 1}],
        })
        inventory = self._decode_response(17023, frames[commands.index(17023)])
        self.assertEqual(inventory["normal_items"], [
            {"id": 40101, "num": 1}, {"id": 40102, "num": 0},
        ])
        self.assertEqual(plan._settings_store.encode_counts_at_commit, [1 + len(frames)])
        saved = plan._settings_store.snapshot()["role_transactions"]
        self.assertEqual(saved, [self._one_key_transaction(
            level=20, items=[{"id": 40102, "num": 1}],
        )])

        reopened = _GrowthPlan(self.codec, values, own)
        replay_own, replay_balances, _sources, rewards = reopened._role_projection(
            reopened._now(), {"role_transactions": saved}, *_wallet(values),
        )
        base = replay_own["hero_info_list"][0]["hero_base_info"]
        self.assertEqual((base["level"], base["exp"], base["break_level"]), (20, 9610, 0))
        self.assertEqual(replay_balances[40101], 1)
        self.assertEqual(replay_balances[40102], 0)
        self.assertEqual(rewards[-1], [{"id": 40101, "num": 1}])

    def test_one_key_rpc_normalizes_omitted_repeated_fields_and_rejects_empty_items(self):
        values = _values(user_level=1, materials={40102: 1})
        own = _own(_hero(level=19, exp=9110, break_level=0))
        plan, _connection, _request, frames = self._rpc(
            14120, "p14_pb.cs_14120", {"hero_id": 1012, "level": 20},
            own=own, values=values,
        )
        self.assertEqual([frame.command for frame in frames], [14121])
        self.assertEqual(self._decode_response(14121, frames[0]), {"result": 2})
        self.assertEqual(plan._settings_store.snapshot(), {"revision": 0, "role_transactions": []})
        self.assertEqual(plan._settings_store.encode_counts_at_commit, [])

    def test_one_key_rpc_strict_header_required_fields_cas_and_encode_atomicity(self):
        values = _values(user_level=1, materials={40102: 1})
        own = _own(_hero(level=19, exp=9110, break_level=0))
        request = {"hero_id": 1012, "level": 20,
                   "item_list": [{"id": 40102, "num": 1}]}

        plan = _GrowthPlan(self.codec, values, own)
        connection = _GrowthConnection(plan, self.codec)
        valid_body = self.codec.encode("p14_pb.cs_14120", request)
        invalid_index = ClientFrame(14120, 0, 0, valid_body, 8)
        with self.assertRaisesRegex(ValueError, "invalid-owned-rpc-request-index"):
            growth.handle_growth_rpc(connection, invalid_index)
        malformed_required = ClientFrame(14120, 1, 0, b"", 8)
        with self.assertRaisesRegex(ValueError, "growth-rpc-payload-invalid"):
            growth.handle_growth_rpc(connection, malformed_required)
        self.assertEqual(plan._settings_store.snapshot(), {"revision": 0, "role_transactions": []})

        plan = _GrowthPlan(self.codec, values, own)
        commit_attempts = []

        def conflict(_transaction, *, expected_revision):
            commit_attempts.append(expected_revision)
            from v5_server.business.h07_settings_store import SettingsStoreError
            raise SettingsStoreError("revision-conflict")

        plan._settings_store.commit_role_transaction = conflict
        connection = _GrowthConnection(plan, self.codec)
        frame = ClientFrame(14120, 1, 0, valid_body, 8)
        rejected = growth.handle_growth_rpc(connection, frame)
        self.assertEqual([item.command for item in rejected], [14121])
        self.assertEqual(self._decode_response(14121, rejected[0]), {"result": 2})
        self.assertEqual(commit_attempts, [0])
        self.assertEqual(plan._settings_store.snapshot(), {"revision": 0, "role_transactions": []})

        plan = _GrowthPlan(self.codec, values, own)
        connection = _GrowthConnection(plan, self.codec)
        self.codec.fail_message = "p14_pb.sc_14121"
        try:
            with self.assertRaisesRegex(CodecError, "injected encode failure"):
                growth.handle_growth_rpc(connection, ClientFrame(14120, 1, 0, valid_body, 8))
        finally:
            self.codec.fail_message = None
        self.assertEqual(plan._settings_store.snapshot(), {"revision": 0, "role_transactions": []})
        self.assertEqual(plan._settings_store.encode_counts_at_commit, [])
        self.assertEqual((connection._next_server_index, connection._last_request_index,
                          connection._highest_server_index), (1, 0, 0))

    def test_rpc_skill_and_attribute_decode_real_wire_messages(self):
        values = _values(user_level=80)
        own = _own(_hero(level=20), _hero(1156, skill_id=1156101, attributes=[]))
        plan, _connection, _request, frames = self._rpc(
            14030, "p14_pb.cs_14030", {"hero_id": 1012, "skill_id": 1012101, "num": 1},
            own=own, values=values,
        )
        self.assertEqual([frame.command for frame in frames], [17023, 14031])
        self.assertEqual(self._decode_response(14031, frames[-1]), {"result": 0})
        request = ClientFrame(14044, 1, 0, self.codec.encode(
            "p14_pb.cs_14044", {"hero_id": 1156, "index": 4, "num": 1},
        ), 8)
        plan._settings_store.state = {"revision": 0, "role_transactions": []}
        connection = _GrowthConnection(plan, self.codec)
        frames = growth.handle_growth_rpc(connection, request)
        self.assertEqual([frame.command for frame in frames], [17023, 14045])
        self.assertEqual(self._decode_response(14045, frames[-1]), {"result": 0})

    def test_growth_rpc_emits_53003_and_preserves_seed_time_across_cold_checkpoint_replay(self):
        seed_timestamp = 1_796_999_900
        prefix_timestamp = seed_timestamp + 50
        now = 1_797_000_000
        skill_ids = rules.HERO_RULES[1012]["skills"][:5]
        own = _achievement_own([14, 14, 15, 15, 15])
        values = _achievement_values(own, seed_timestamp)
        plan = _AchievementGrowthPlan(self.codec, values, own, now=now)
        prefix = self._transaction(
            "hero_skill", 1012, [{"id": skill_ids[0], "num": 1}], prefix_timestamp,
        )
        original_prefix = deepcopy(prefix)
        plan._settings_store.state = {"revision": 1, "role_transactions": [deepcopy(prefix)]}

        connection, frames = self._achievement_skill_rpc(plan, skill_ids[1])
        commands = [frame.command for frame in frames]
        self.assertEqual(commands[-1], 14031)
        self.assertEqual(commands.count(53003), 1)
        self.assertLess(commands.index(53003), commands.index(14031))
        update = self.codec.decode("p53_pb.sc_53003",
                                   frames[commands.index(53003)].body)
        actual_rows = [
            {field: row.get(field, 0)
             for field in ("id", "progress", "achieve_time", "complete_flag")}
            for row in update["achievement_progress"]
        ]
        self.assertEqual(actual_rows, [
            {"id": achievement_id, "progress": 1,
             "achieve_time": now if achievement_id == 11001 else 0,
             "complete_flag": 0}
            for achievement_id in (11001, 11002, 11003, 11004)
        ])
        self.assertEqual(connection._events, ["growth_updated"])

        saved = plan._settings_store.snapshot()
        self.assertEqual(saved["role_transactions"][0], original_prefix)
        self.assertEqual(len(saved["role_transactions"]), 2)
        self.assertEqual(saved["role_transactions"][1], self._transaction(
            "hero_skill", 1012, [{"id": skill_ids[1], "num": 1}], now,
        ))

        balances, sources = _wallet(values)
        checkpoint_overlay = {}
        checkpoint_state = plan._role_projection(
            now, saved, balances, sources,
            provider_overlays=checkpoint_overlay, provider_commands={53001},
        )
        cold_plan = _AchievementGrowthPlan(self.codec, values, own, now=now)
        cold_overlay = {}
        cold_state = cold_plan._role_projection(
            now, saved, balances, sources,
            provider_overlays=cold_overlay, provider_commands={53001},
        )
        self.assertEqual(checkpoint_state, cold_state)
        self.assertEqual(checkpoint_overlay, cold_overlay)
        rows = {row["id"]: row for row in cold_overlay[53001]["achievement_list"]}
        self.assertEqual((rows[11001]["progress"], rows[11001]["achieve_time"],
                          rows[11001]["complete_flag"]), (1, now, 0))
        self.assertEqual(values[53001]["achievement_list"], [
            {"id": achievement_id, "progress": 0, "achieve_time": 0, "complete_flag": 0}
            for achievement_id in sorted(achievement_rules.ACHIEVEMENT_RULES)
        ])

    def test_growth_rpc_omits_53003_when_owned_progress_does_not_change(self):
        seed_timestamp = 1_796_999_900
        skill_ids = rules.HERO_RULES[1012]["skills"][:5]
        own = _achievement_own([14, 14, 15, 16, 16])
        values = _achievement_values(own, seed_timestamp)
        plan = _AchievementGrowthPlan(self.codec, values, own, now=1_797_000_000)

        connection, frames = self._achievement_skill_rpc(plan, skill_ids[0])
        commands = [frame.command for frame in frames]
        self.assertNotIn(53003, commands)
        self.assertEqual(commands[-1], 14031)
        self.assertEqual(connection._events, ["growth_updated"])
        self.assertEqual(len(plan._settings_store.snapshot()["role_transactions"]), 1)

    def test_growth_rpc_achievement_update_has_no_write_or_push_on_failure_cas_or_encode_error(self):
        seed_timestamp = 1_796_999_900
        skill_ids = rules.HERO_RULES[1012]["skills"][:5]
        own = _achievement_own([14, 15, 15, 15, 15])

        values = _achievement_values(own, seed_timestamp, materials={40301: 0})
        plan = _AchievementGrowthPlan(self.codec, values, own, now=1_797_000_000)
        connection, frames = self._achievement_skill_rpc(plan, skill_ids[0])
        self.assertEqual([frame.command for frame in frames], [14031])
        self.assertEqual(self._decode_response(14031, frames[0]), {"result": 2})
        self.assertEqual(connection._events, ["growth_rejected"])
        self.assertEqual(plan._settings_store.snapshot(), {"revision": 0, "role_transactions": []})
        self.assertEqual(plan._settings_store.encode_counts_at_commit, [])

        values = _achievement_values(own, seed_timestamp)
        plan = _AchievementGrowthPlan(self.codec, values, own, now=1_797_000_000)
        commit_attempts = []

        def conflict(_transaction, *, expected_revision):
            commit_attempts.append(expected_revision)
            from v5_server.business.h07_settings_store import SettingsStoreError
            raise SettingsStoreError("revision-conflict")

        plan._settings_store.commit_role_transaction = conflict
        connection, frames = self._achievement_skill_rpc(plan, skill_ids[0])
        self.assertEqual([frame.command for frame in frames], [14031])
        self.assertEqual(self._decode_response(14031, frames[0]), {"result": 2})
        self.assertEqual(connection._events, ["growth_rejected"])
        self.assertEqual(commit_attempts, [0])
        self.assertEqual(plan._settings_store.snapshot(), {"revision": 0, "role_transactions": []})

        values = _achievement_values(own, seed_timestamp)
        plan = _AchievementGrowthPlan(self.codec, values, own, now=1_797_000_000)
        connection = _GrowthConnection(plan, self.codec)
        body = self.codec.encode("p14_pb.cs_14030", {
            "hero_id": 1012, "skill_id": skill_ids[0], "num": 1,
        })
        self.codec.fail_message = "p53_pb.sc_53003"
        try:
            with self.assertRaisesRegex(CodecError, "injected encode failure"):
                growth.handle_growth_rpc(
                    connection, ClientFrame(14030, 1, 0, body, 8),
                )
        finally:
            self.codec.fail_message = None
        self.assertEqual(plan._settings_store.snapshot(), {"revision": 0, "role_transactions": []})
        self.assertEqual(plan._settings_store.encode_counts_at_commit, [])
        self.assertEqual(connection._events, [])
        self.assertEqual((connection._next_server_index, connection._last_request_index,
                          connection._highest_server_index), (1, 0, 0))

    def test_rpc_rejects_unaffordable_request_without_persisting(self):
        values = _values(user_level=20, currencies={2: 499})
        own = _own(_hero(level=20, break_level=0))
        plan, _connection, _request, frames = self._rpc(
            14036, "p14_pb.cs_14036", {"hero_id": 1012}, own=own, values=values,
        )
        self.assertEqual([frame.command for frame in frames], [14037])
        self.assertEqual(self._decode_response(14037, frames[0]), {"result": 2})
        self.assertEqual(plan._settings_store.snapshot(), {"revision": 0, "role_transactions": []})
        self.assertEqual(plan._settings_store.encode_counts_at_commit, [])

    def test_rpc_weapon_break_uses_p46_schema(self):
        values = _values(user_level=30)
        own = _own(_hero(level=20, weapon_exp=rules.WEAPON_LEVEL_EXP_SUM[19]))
        plan, _connection, _request, frames = self._rpc(
            46018, "p46_pb.cs_46018", {"hero_id": 1012}, own=own, values=values,
        )
        self.assertEqual([frame.command for frame in frames], [17023, 46019])
        self.assertEqual(self._decode_response(46019, frames[-1]), {"result": 0})
        self.assertEqual(plan._settings_store.encode_counts_at_commit, [3])

    def test_hero_exp_cumulative_cap_and_sample_refund_are_atomic(self):
        own = _own(_hero(level=1, exp=0, break_level=0))
        values = _values(user_level=20)
        balances, sources = _wallet(values)
        tx = self._transaction("hero_exp", 1012, [
            {"id": 40102, "num": 1},
            {"id": 40103, "num": 1},
            {"id": 40104, "num": 1},
        ])
        before = deepcopy((own, values))
        next_own, gross_costs = growth.preview_growth_transaction(tx, own, values)
        self.assertEqual(gross_costs, {40102: 1, 40103: 1, 40104: 1})
        self.assertEqual((next_own["hero_info_list"][0]["hero_base_info"]["level"],
                          next_own["hero_info_list"][0]["hero_base_info"]["exp"]), (20, 9610))
        self.assertEqual((own, values), before)
        self.assertEqual(growth.apply_growth_transaction(tx, own, values, balances, sources), [])
        base = own["hero_info_list"][0]["hero_base_info"]
        self.assertEqual((base["level"], base["exp"], base["break_level"]), (20, 9610, 0))
        self.assertEqual((balances[40102], balances[40103], balances[40104]),
                         (100000, 100000, 99999))

    def test_hero_exp_sample_refunds_40101_and_rejects_inconsistent_exp(self):
        values = _values(user_level=20)
        own = _own(_hero(level=20, exp=9610, break_level=1))
        balances, sources = _wallet(values)
        boundary = self._transaction("hero_exp", 1012, [
            {"id": 40102, "num": 4},
            {"id": 40103, "num": 1},
            {"id": 40104, "num": 1},
        ])
        before = deepcopy((own, balances, sources))
        self.assertEqual(growth.apply_growth_transaction(boundary, own, values, balances, sources), [])
        base = own["hero_info_list"][0]["hero_base_info"]
        self.assertEqual((base["level"], base["exp"]), (30, 28110))
        self.assertEqual((balances[40102], balances[40103], balances[40104], balances[40101]),
                         (99996, 99999, 99999, 100001))

        inconsistent = _own(_hero(level=20, exp=9000, break_level=1))
        before = deepcopy((inconsistent, balances, sources))
        with self.assertRaisesRegex(ValueError, "hero-exp-state-inconsistent"):
            growth.apply_growth_transaction(
                self._transaction("hero_exp", 1012, [{"id": 40102, "num": 1}]),
                inconsistent, values, balances, sources,
            )
        self.assertEqual((inconsistent, balances, sources), before)

    def test_hero_exp_discards_subdenomination_remainder(self):
        own = _own(_hero(level=29, exp=28109, break_level=1))
        values = _values(user_level=20)
        balances, sources = _wallet(values)
        growth.apply_growth_transaction(
            self._transaction("hero_exp", 1012, [{"id": 40102, "num": 1}]),
            own, values, balances, sources,
        )
        base = own["hero_info_list"][0]["hero_base_info"]
        self.assertEqual((base["level"], base["exp"]), (30, 28110))
        self.assertEqual(balances[40101], 100001)

    def test_hero_exp_lowest_refund_overflow_is_atomic(self):
        own = _own(_hero(level=29, exp=27610, break_level=1))
        values = _values(user_level=20)
        balances, sources = _wallet(values)
        balances[40101] = 0xFFFFFFFF
        before = deepcopy((own, balances, sources))
        with self.assertRaisesRegex(ValueError, "refund-overflow"):
            growth.apply_growth_transaction(
                self._transaction("hero_exp", 1012, [{"id": 40102, "num": 1}]),
                own, values, balances, sources,
            )
        self.assertEqual((own, balances, sources), before)

    def test_hero_exp_gross_spend_must_be_available_before_refund(self):
        own = _own(_hero(level=20, exp=9610, break_level=1))
        values = _values(user_level=20, materials={40102: 3, 40103: 1, 40104: 1})
        balances, sources = _wallet(values)
        before = deepcopy((own, balances, sources))
        tx = self._transaction("hero_exp", 1012, [
            {"id": 40102, "num": 4}, {"id": 40103, "num": 1}, {"id": 40104, "num": 1},
        ])
        with self.assertRaisesRegex(ValueError, "inventory-insufficient"):
            growth.apply_growth_transaction(tx, own, values, balances, sources)
        self.assertEqual((own, balances, sources), before)

    def test_hero_exp_refund_works_for_another_owned_hero(self):
        own = _own(_hero(level=20, exp=9610, break_level=1),
                   _hero(1156, level=20, exp=9610, break_level=1, skill_id=1156101))
        values = _values(user_level=20)
        balances, sources = _wallet(values)
        tx = self._transaction("hero_exp", 1156, [
            {"id": 40102, "num": 4}, {"id": 40103, "num": 1}, {"id": 40104, "num": 1},
        ])
        growth.apply_growth_transaction(tx, own, values, balances, sources)
        self.assertEqual(own["hero_info_list"][0]["hero_base_info"]["exp"], 9610)
        self.assertEqual(own["hero_info_list"][1]["hero_base_info"]["exp"], 28110)
        self.assertEqual(balances[40101], 100001)

    def test_hero_one_key_exactly_crosses_break_caps_and_accepts_unordered_stages(self):
        own = _own(_hero(level=15, exp=5000, break_level=0))
        values = _values(user_level=30)
        balances, sources = _wallet(values)
        equal_cap = self._one_key_transaction(
            level=30, break_list=[0], items=[{"id": 40104, "num": 3}],
        )
        equal_cap_own, equal_cap_costs = growth.preview_growth_transaction(equal_cap, own, values)
        equal_cap_base = equal_cap_own["hero_info_list"][0]["hero_base_info"]
        self.assertEqual(equal_cap_base["break_level"], 1)
        self.assertEqual(equal_cap_costs[2], rules.HERO_BREAK_RULES[
            rules.HERO_RULES[1012]["race"]
        ][0]["cost_gold"])

        transaction = self._one_key_transaction(
            level=31, break_list=[1, 0], items=[{"id": 40104, "num": 3}],
        )
        before = deepcopy((own, values, balances, sources))
        candidate, costs = growth.preview_growth_transaction(transaction, own, values)
        race = rules.HERO_RULES[1012]["race"]
        expected_costs = {40104: 3}
        for stage in (0, 1):
            row = rules.HERO_BREAK_RULES[race][stage]
            expected_costs[2] = expected_costs.get(2, 0) + row["cost_gold"]
            for item_id, amount in row["materials"]:
                expected_costs[item_id] = expected_costs.get(item_id, 0) + amount
        self.assertEqual(costs, expected_costs)
        next_base = candidate["hero_info_list"][0]["hero_base_info"]
        self.assertEqual((next_base["level"], next_base["exp"], next_base["break_level"]),
                         (31, rules.HERO_LEVEL_EXP_SUM[30], 2))
        self.assertEqual((own, values, balances, sources), before)

        refunds = growth.apply_growth_transaction(transaction, own, values, balances, sources)
        self.assertEqual(refunds, [{"id": 40102, "num": 4}])
        next_base = own["hero_info_list"][0]["hero_base_info"]
        self.assertEqual((next_base["level"], next_base["exp"], next_base["break_level"]),
                         (31, rules.HERO_LEVEL_EXP_SUM[30], 2))
        self.assertEqual((balances[2], balances[40411], balances[40412]),
                         (98500, 99976, 99994))
        self.assertEqual((balances[40104], balances[40102]), (99997, 100004))

    def test_hero_one_key_rejects_bad_break_plan_user_level_and_experience_atomically(self):
        own = _own(_hero(level=15, exp=5000, break_level=0))
        values = _values(user_level=30)
        balances, sources = _wallet(values)
        cases = [
            (self._one_key_transaction(level=31, break_list=[0],
                                       items=[{"id": 40104, "num": 3}]),
             values, "hero-one-key-break-list-mismatch"),
            (self._one_key_transaction(level=31, break_list=[0, 1, 2],
                                       items=[{"id": 40104, "num": 3}]),
             values, "hero-one-key-break-list-mismatch"),
            (self._one_key_transaction(level=31, break_list=[0, 1],
                                       items=[{"id": 40103, "num": 1}]),
             values, "hero-one-key-exp-insufficient"),
            (self._one_key_transaction(level=31, break_list=[0, 1],
                                       items=[{"id": 40104, "num": 3}]),
             _values(user_level=29), "hero-one-key-user-level-required"),
            (self._one_key_transaction(level=31, break_list=[0, 1],
                                       items=[{"id": 40104, "num": 3}]),
             _values(user_level=30, materials={40411: 23, 40412: 6}),
             "inventory-insufficient"),
            (self._one_key_transaction(level=31, break_list=[0, 1],
                                       items=[{"id": 40104, "num": 3}]),
             _values(user_level=30, currencies={2: 1499}), "inventory-insufficient"),
            (self._one_key_transaction(level=15, items=[{"id": 40104, "num": 1}]),
             values, "hero-one-key-target-not-higher"),
        ]
        for transaction, request_values, reason in cases:
            with self.subTest(reason=reason):
                local_own = deepcopy(own)
                local_balances, local_sources = _wallet(request_values)
                before = deepcopy((local_own, local_balances, local_sources))
                with self.assertRaisesRegex(ValueError, reason):
                    growth.apply_growth_transaction(
                        transaction, local_own, request_values, local_balances, local_sources,
                    )
                self.assertEqual((local_own, local_balances, local_sources), before)

        self.assertFalse(growth.validate_intent_shape(self._one_key_transaction(
            level=31, break_list=[0, 0, 1], items=[{"id": 40104, "num": 3}],
        )))
        self.assertFalse(growth.validate_intent_shape(self._one_key_transaction(
            level=31, break_list=[0, 1],
            items=[{"id": 40104, "num": 3}, {"id": 40104, "num": 1}],
        )))
        inconsistent = _own(_hero(level=15, exp=4000, break_level=0))
        inconsistent_balances, inconsistent_sources = _wallet(values)
        before = deepcopy((inconsistent, inconsistent_balances, inconsistent_sources))
        with self.assertRaisesRegex(ValueError, "hero-one-key-state-inconsistent"):
            growth.apply_growth_transaction(
                self._one_key_transaction(
                    level=31, break_list=[0, 1], items=[{"id": 40104, "num": 3}],
                ),
                inconsistent, values, inconsistent_balances, inconsistent_sources,
            )
        self.assertEqual((inconsistent, inconsistent_balances, inconsistent_sources), before)
        self.assertEqual((own, balances, sources),
                         (_own(_hero(level=15, exp=5000, break_level=0)), *_wallet(values)))

    def test_hero_one_key_uses_500_exp_refund_boundary_and_requires_gross_funding(self):
        own = _own(_hero(level=19, exp=9110, break_level=0))
        transaction = self._one_key_transaction(
            level=20, items=[{"id": 40102, "num": 1}],
        )
        values = _values(user_level=1, materials={40102: 1})
        balances, sources = _wallet(values)
        refunds = growth.apply_growth_transaction(transaction, own, values, balances, sources)
        self.assertEqual(refunds, [{"id": 40101, "num": 1}])
        base = own["hero_info_list"][0]["hero_base_info"]
        self.assertEqual((base["level"], base["exp"], base["break_level"]), (20, 9610, 0))
        self.assertEqual((balances[40102], balances[40101]), (0, 1))

        own = _own(_hero(level=19, exp=9600, break_level=0))
        values = _values(user_level=1)
        balances, sources = _wallet(values)
        refunds = growth.apply_growth_transaction(
            self._one_key_transaction(
                level=20, items=[{"id": 40104, "num": 2}],
            ),
            own, values, balances, sources,
        )
        self.assertEqual(refunds, [
            {"id": 40101, "num": 1}, {"id": 40102, "num": 4},
            {"id": 40103, "num": 1}, {"id": 40104, "num": 1},
        ])

        own = _own(_hero(level=19, exp=9110, break_level=0))
        values = _values(user_level=1, materials={40102: 0})
        balances, sources = _wallet(values)
        before = deepcopy((own, balances, sources))
        with self.assertRaisesRegex(ValueError, "inventory-insufficient"):
            growth.apply_growth_transaction(transaction, own, values, balances, sources)
        self.assertEqual((own, balances, sources), before)

        own = _own(_hero(level=15, exp=5000, break_level=0))
        values = _values(user_level=1)
        balances, sources = _wallet(values)
        refunds = growth.apply_growth_transaction(
            self._one_key_transaction(
                level=16, items=[{"id": 40101, "num": 1}],
            ),
            own, values, balances, sources,
        )
        base = own["hero_info_list"][0]["hero_base_info"]
        self.assertEqual((base["level"], base["exp"], base["break_level"]), (16, 5010, 0))
        self.assertEqual(refunds, [])

    def test_hero_one_key_updates_only_the_selected_hero(self):
        own = _own(
            _hero(level=19, exp=9110, break_level=0),
            _hero(1156, level=19, exp=9110, break_level=0, skill_id=1156101),
        )
        values = _values(user_level=1, materials={40102: 1})
        balances, sources = _wallet(values)
        transaction = self._one_key_transaction(
            hero_id=1156, level=20, items=[{"id": 40102, "num": 1}],
        )
        growth.apply_growth_transaction(transaction, own, values, balances, sources)
        first, second = [row["hero_base_info"] for row in own["hero_info_list"]]
        self.assertEqual((first["level"], first["exp"]), (19, 9110))
        self.assertEqual((second["level"], second["exp"]), (20, 9610))

    def test_hero_one_key_namespace_and_refund_overflow_reject_atomically(self):
        transaction = self._one_key_transaction(
            level=20, items=[{"id": 40102, "num": 1}],
        )
        for failure, error_code in (("namespace", "inventory-source-conflict"),
                                     ("refund-overflow", "refund-overflow")):
            with self.subTest(failure=failure):
                own = _own(_hero(level=19, exp=9600, break_level=0))
                values = _values(user_level=1)
                balances, sources = _wallet(values)
                if failure == "namespace":
                    sources[40102] = 15009
                else:
                    balances[40101] = 0xFFFFFFFF
                    sources[40101] = 17009
                before = deepcopy((own, balances, sources))
                with self.assertRaisesRegex(ValueError, error_code):
                    growth.apply_growth_transaction(
                        transaction, own, values, balances, sources,
                    )
                self.assertEqual((own, balances, sources), before)

    def test_hero_one_key_reaches_global_cap_with_configured_breaks_and_refunds(self):
        own = _own(_hero(level=20, exp=9610, break_level=0))
        values = _values(user_level=80, currencies={2: 200000})
        balances, sources = _wallet(values)
        transaction = self._one_key_transaction(
            level=rules.HERO_LEVEL_MAX,
            break_list=list(range(8)),
            items=[{"id": 40103, "num": 1}, {"id": 40104, "num": 294}],
        )
        refunds = growth.apply_growth_transaction(transaction, own, values, balances, sources)
        base = own["hero_info_list"][0]["hero_base_info"]
        self.assertEqual((base["level"], base["exp"], base["break_level"]),
                         (100, rules.HERO_LEVEL_EXP_SUM[-1], 8))
        self.assertEqual(refunds, [{"id": 40102, "num": 1}])
        self.assertEqual(balances[40102], 100001)

    def test_weapon_exp_uses_accepted_xp_for_gold_and_refunds(self):
        own = _own(_hero(level=1, exp=0, weapon_exp=0, weapon_breakthrough=0))
        values = _values(user_level=20)
        balances, sources = _wallet(values)
        tx = self._transaction("weapon_exp", 1012, [
            {"id": 40201, "num": 1},
            {"id": 40202, "num": 1},
            {"id": 40203, "num": 5},
        ])
        own_preview, gross_costs = growth.preview_growth_transaction(tx, own, values)
        self.assertEqual(gross_costs, {2: 4800, 40201: 1, 40202: 1, 40203: 5})
        self.assertEqual(own_preview["hero_info_list"][0]["hero_base_info"]["weapon"]["exp"], 4800)
        self.assertEqual(growth.apply_growth_transaction(tx, own, values, balances, sources), [])
        self.assertEqual(own["hero_info_list"][0]["hero_base_info"]["weapon"]["exp"], 4800)
        self.assertEqual((balances[2], balances[40201], balances[40202], balances[40203]),
                         (95200, 100000, 100001, 99995))

    def test_experience_insufficient_material_gold_and_refund_overflow_reject_atomically(self):
        own = _own(_hero(level=1, exp=0, break_level=0))
        values = _values(user_level=20, materials={40102: 0})
        balances, sources = _wallet(values)
        before = deepcopy((own, balances, sources))
        with self.assertRaisesRegex(ValueError, "inventory-insufficient"):
            growth.apply_growth_transaction(
                self._transaction("hero_exp", 1012, [{"id": 40102, "num": 1}]),
                own, values, balances, sources,
            )
        self.assertEqual((own, balances, sources), before)

        own = _own(_hero(level=1, exp=0, weapon_exp=0, weapon_breakthrough=0))
        values = _values(user_level=20, currencies={2: 999})
        balances, sources = _wallet(values)
        before = deepcopy((own, balances, sources))
        with self.assertRaisesRegex(ValueError, "inventory-insufficient"):
            growth.apply_growth_transaction(
                self._transaction("weapon_exp", 1012, [{"id": 40203, "num": 1}]),
                own, values, balances, sources,
            )
        self.assertEqual((own, balances, sources), before)

        own = _own(_hero(level=15, exp=5000, break_level=0))
        values = _values(user_level=20)
        balances, sources = _wallet(values)
        balances[40103] = 0xFFFFFFFF
        sources[40103] = 17009
        before = deepcopy((own, balances, sources))
        with self.assertRaisesRegex(ValueError, "refund-overflow"):
            growth.apply_growth_transaction(
                self._transaction("hero_exp", 1012, [{"id": 40104, "num": 1}]),
                own, values, balances, sources,
            )
        self.assertEqual((own, balances, sources), before)

    def test_growth_rpc_exp_commands_decode_schema_notify_inventory_then_ack_and_replay(self):
        values = _values(user_level=20)
        own = _own(_hero(level=1, exp=0, break_level=0))
        plan, _connection, _request, frames = self._rpc(
            14014, "p14_pb.cs_14014", {
                "id": 1012,
                "item_list": [{"id": 40102, "num": 1}, {"id": 40103, "num": 1}],
            }, own=own, values=values,
        )
        commands = [frame.command for frame in frames]
        self.assertEqual(commands[-1], 14015)
        self.assertIn(17023, commands)
        self.assertLess(commands.index(17023), commands.index(14015))
        self.assertNotIn(14007, commands)
        self.assertEqual(self._decode_response(14015, frames[-1]), {"result": 0})
        saved = plan._settings_store.snapshot()["role_transactions"]
        self.assertEqual(saved[0], self._transaction("hero_exp", 1012, [
            {"id": 40102, "num": 1}, {"id": 40103, "num": 1},
        ]))
        reopened = _GrowthPlan(self.codec, values, own)
        replay_own, replay_balances, _sources, _rewards = reopened._role_projection(
            reopened._now(), {"role_transactions": saved}, *_wallet(values),
        )
        self.assertEqual(replay_own["hero_info_list"][0]["hero_base_info"]["exp"], 6000)
        self.assertEqual(replay_balances[40102], 99999)
        self.assertEqual(replay_balances[40103], 99999)
        self.assertEqual(plan._settings_store.encode_counts_at_commit,
                         [1 + len(frames)])

    def test_weapon_exp_rpc_accepts_empty_servant_list_and_rejects_nonempty(self):
        values = _values(user_level=20)
        own = _own(_hero(level=1, exp=0, weapon_exp=0))
        plan, _connection, _request, frames = self._rpc(
            46016, "p46_pb.cs_46016", {
                "hero_id": 1012,
                "material_list": [{"id": 40203, "num": 1}],
                "servant_list": [],
            }, own=own, values=values,
        )
        self.assertEqual([frame.command for frame in frames][-1], 46017)
        self.assertEqual(self._decode_response(46017, frames[-1]), {"result": 0})
        self.assertIn(17023, [frame.command for frame in frames])
        self.assertNotIn(14007, [frame.command for frame in frames])

        plan, _connection, _request, rejected = self._rpc(
            46016, "p46_pb.cs_46016", {
                "hero_id": 1012,
                "material_list": [{"id": 40203, "num": 1}],
                "servant_list": [99],
            }, own=own, values=values,
        )
        self.assertEqual([frame.command for frame in rejected], [46017])
        self.assertEqual(self._decode_response(46017, rejected[0]), {"result": 2})
        self.assertEqual(plan._settings_store.snapshot(), {"revision": 0, "role_transactions": []})
        self.assertEqual(plan._settings_store.encode_counts_at_commit, [])


if __name__ == "__main__":
    unittest.main()
