from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h07_chips_rules as chip_rules
from v5_server.business import h07_formations as formations
from v5_server.business import h07_formations_rules as rules


def _fixture():
    combo_id, combo_roles = next(iter(rules.COMBO_SKILL_ROLES.items()))
    hero_ids = {hero for roles in rules.COMBO_SKILL_ROLES.values() for hero in roles}
    hero_ids.update(chip[1] for chip in chip_rules.CHIPS.values() if chip[0] == 3)
    hero_ids.add(next(hero for hero in sorted(hero_ids) if hero not in combo_roles))
    extra_hero = next(hero for hero in sorted(hero_ids) if hero not in combo_roles)
    values = {
        63005: {
            "teams_info_list": [
                {"team_type": rules.SEIZURE_TEAM_TYPE, "cont_teams": [{
                    "cont_id": rules.SEIZURE_CONT_ID, "teams": [{
                        "team_index": rules.SEIZURE_TEAM_INDEX,
                        "hero_list": [{
                            "hero_id": extra_hero,
                            "hero_type": rules.OWNED_HERO_TYPE,
                            "owner_id": 0,
                        }],
                        "cooperate_unique_skill_id": 0,
                        "mimir_info": {"mimir_id": 0, "chip_list": [], "hero_id": 0},
                    }, {
                        "team_index": 1,
                        "hero_list": [],
                        "cooperate_unique_skill_id": 0,
                        "mimir_info": {"mimir_id": 0, "chip_list": [], "hero_id": 0},
                    }],
                }]},
                {"team_type": 0, "cont_teams": [
                    {"cont_id": 1, "teams": []},
                ]},
            ],
            "chess_teams_info_list": [{"team_type": 101, "cont_teams": [], "data": {}}],
            "solo_challenge_teams_info_list": [
                {"team_type": 210, "cont_teams": [], "data": []},
            ],
            "formation_teams_info_list": [{
                "team_type": rules.PROPOSAL_TEAM_TYPE - 1,
                "cont_teams": [{"cont_id": 77, "teams": []}],
                "data": [{"cont_id": 77, "name": "Sibling", "tags": [2]}],
                "provider_extension": {"preserve": True},
            }],
            "provider_extension": {"opaque": [3, "keep"]},
        },
        50001: {
            "unlock_kernel_chip": sorted(chip_id for chip_id, row in chip_rules.CHIPS.items()
                                          if row[0] == 1),
            "unlock_secondary_chip": sorted(chip_id for chip_id, row in chip_rules.CHIPS.items()
                                             if row[0] == 2),
            "unlock_hero_chip": [],
            "unlock_reviser_chip": [],
        },
        14009: {"hero_info_list": [
            {"unlock": 1, "hero_base_info": {"id": hero_id}}
            for hero_id in sorted(hero_ids)
        ]},
    }
    return values, combo_id, combo_roles, extra_hero


def _request(cont_id, hero_ids, *, combo_id=0, mimir_id=0, chips=(), name="Plan",
             tags=(), team_index=0, extra_team_indexes=()):
    teams = [{
        "team_index": team_index,
        "hero_list": [{"hero_id": hero_id, "hero_type": rules.OWNED_HERO_TYPE}
                      for hero_id in hero_ids],
        "cooperate_unique_skill_id": combo_id,
        "mimir_info": {
            "mimir_id": mimir_id,
            "chip_list": list(chips),
            "hero_id": 0,
            "hero_chip_list": [],
        },
    }]
    teams.extend({
        "team_index": index,
        "hero_list": [],
        "cooperate_unique_skill_id": 0,
        "mimir_info": {"mimir_id": 0, "chip_list": [], "hero_id": 0,
                       "hero_chip_list": []},
    } for index in extra_team_indexes)
    return {
        "team_type": rules.PROPOSAL_TEAM_TYPE,
        "cont_team": {"cont_id": cont_id, "teams": teams},
        "data": {"cont_id": cont_id, "name": name, "tags": list(tags)},
    }


def _delete_request(cont_id):
    return {"team_type": rules.PROPOSAL_TEAM_TYPE, "cont_id": cont_id}


def _provider(projector):
    return projector.render_into({})[formations.PROVIDER_COMMAND]


def _current_fixture():
    values, combo_id, roles, extra = _fixture()
    teams = [_request(1, (hero,), team_index=index)["cont_team"]["teams"][0]
             for index, hero in ((1, roles[0]), (2, roles[1]))]
    for team in teams:
        team["hero_list"][0]["owner_id"] = 0
        team["extension"] = {"keep": team["team_index"]}
        team["mimir_info"]["extension"] = "keep"
    teams.append(deepcopy(teams[0]))
    teams[-1]["team_index"] = 3
    values[63005]["teams_info_list"].append({
        "team_type": 103, "extension": True,
        "cont_teams": [{"cont_id": 2, "teams": teams, "extension": True},
                       {"cont_id": 3, "teams": []}],
    })
    request = {"team_type": 103, "cont_team": {"cont_id": 2, "teams": []}}
    for team in teams[:2]:
        row = deepcopy(team)
        row.pop("extension")
        row["mimir_info"].pop("extension")
        row["hero_list"][0].pop("owner_id")
        request["cont_team"]["teams"].append(row)
    return values, request, combo_id, roles, extra


class FormationTests(unittest.TestCase):
    def test_current_save_noop_and_extension_preserving_change(self):
        values, request, _combo, roles, extra = _current_fixture()
        original = deepcopy(values)
        transaction = formations.make_transaction(63000, request, 100)
        self.assertEqual(transaction["kind"], "formation_current_save")
        self.assertEqual(transaction["target_id"], 2)
        projector = formations.Projector(values)
        projector.apply(transaction, values[14009], values, {}, {})
        self.assertEqual(_provider(projector), original[63005])
        request["cont_team"]["teams"][0]["hero_list"] = [{"hero_id": extra, "hero_type": 1}]
        transaction = formations.make_transaction(63000, request, 101)
        projector.apply(transaction, values[14009], values, {}, {})
        result = _provider(projector)
        group = result["teams_info_list"][-1]
        self.assertEqual(group["cont_teams"][0]["teams"][0]["hero_list"],
                         request["cont_team"]["teams"][0]["hero_list"])
        self.assertEqual(group["cont_teams"][0]["teams"][0]["extension"], {"keep": 1})
        self.assertEqual(group["cont_teams"][0]["teams"][0]["mimir_info"]["extension"], "keep")
        self.assertEqual(group["cont_teams"][0]["teams"][1:],
                         original[63005]["teams_info_list"][-1]["cont_teams"][0]["teams"][1:])
        self.assertEqual(group["cont_teams"][1], original[63005]["teams_info_list"][-1]["cont_teams"][1])
        self.assertEqual(values, original)

    def test_current_save_rejects_invalid_requests_and_missing_slots(self):
        values, request, _combo, _roles, _extra = _current_fixture()
        bad = []
        for change in (lambda r: r.update(team_type=11),
                       lambda r: r["cont_team"].update(cont_id=3),
                       lambda r: r["cont_team"]["teams"].pop(),
                       lambda r: r["cont_team"]["teams"][1].update(team_index=1),
                       lambda r: r["cont_team"]["teams"][0].update(hero_list=[]),
                       lambda r: r["cont_team"]["teams"][0].update(unknown=1),
                       lambda r: r["cont_team"]["teams"][0]["hero_list"][0].update(owner_id=1)):
            row = deepcopy(request)
            change(row)
            bad.append(row)
        for row in bad:
            self.assertIsNone(formations.make_transaction(63000, row, 100))
        transaction = formations.make_transaction(63000, request, 100)
        for mutate in (lambda v: v[63005]["teams_info_list"].pop(),
                       lambda v: v[63005]["teams_info_list"][-1]["cont_teams"].pop(0),
                       lambda v: v[63005]["teams_info_list"][-1]["cont_teams"][0]["teams"].pop(0)):
            altered = deepcopy(values)
            mutate(altered)
            before = deepcopy(altered)
            with self.assertRaises(ValueError):
                formations.Projector(altered).preview(transaction, altered[14009], altered)
            self.assertEqual(altered, before)
        locked = deepcopy(values)
        hero_id = request["cont_team"]["teams"][0]["hero_list"][0]["hero_id"]
        next(row for row in locked[14009]["hero_info_list"]
             if row["hero_base_info"]["id"] == hero_id)["unlock"] = 0
        with self.assertRaisesRegex(ValueError, "hero-unowned"):
            formations.Projector(locked).preview(transaction, locked[14009], locked)

    def test_current_mixed_ledger_reopens_and_rejects_stale_cas(self):
        from v5_server.business import h07_gear_rpc, h07_settings_store

        values, request, _combo, roles, extra = _current_fixture()
        request["cont_team"]["teams"][0]["hero_list"] = [{"hero_id": extra, "hero_type": 1}]
        current = formations.make_transaction(63000, request, 101)
        proposal = formations.make_transaction(63010, _request(1, (extra,)), 100)
        deletion = formations.make_transaction(63002, _delete_request(1), 102)
        battle = formations.make_battle_transaction(3_070_120, {
            "hero_list": [{"hero_id": roles[0], "hero_type": 1}],
            "cooperate_unique_skill_id": 0,
            "mimir_info": [{"mimir_id": 0, "chip_list": [], "hero_id": 0}],
        }, 103, values[14009], values, 1)
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "settings.json"
            def open_store():
                return h07_settings_store.SettingsStore(
                    path, binding={"session_config_sha256": "1" * 64,
                                   "seed_sha256": "2" * 64,
                                   "content_config_sha256": "3" * 64},
                    allowed_skins={}, allowed_scenes=set(), allowed_bgm=set(),
                    enable_daily_sign=True, allowed_daily_sign_reward_ids=set(),
                    enable_continuous_rewards=True, allowed_seven_day_reward_ids=set(),
                    allowed_month_card_reward_ids=set(), enable_role_transactions=True,
                    allowed_role_targets=formations.allowed_targets(values), allowed_role_item_ids=set())
            store = open_store()
            transactions = [proposal, current, deletion, battle]
            try:
                for revision, transaction in enumerate(transactions):
                    store.commit_role_transaction(transaction, expected_revision=revision)
                before = store.snapshot()
                raw = path.read_bytes()
                with self.assertRaises(Exception):
                    store.commit_role_transaction(current, expected_revision=0)
                self.assertEqual(store.snapshot(), before)
                self.assertEqual(path.read_bytes(), raw)
            finally:
                store.close()
            store = open_store()
            try:
                replay = store.snapshot()["role_transactions"]
            finally:
                store.close()
        self.assertEqual(replay, transactions)
        projector = formations.Projector(values)
        for transaction in replay:
            h07_gear_rpc.validate_transaction(transaction)
            projector.apply(transaction, values[14009], values, {}, {})
        result = _provider(projector)
        self.assertEqual(result["teams_info_list"][-1]["cont_teams"][0]["teams"][0]["hero_list"],
                         request["cont_team"]["teams"][0]["hero_list"])
        self.assertEqual(result["teams_info_list"][-1]["cont_teams"][0]["teams"][1:],
                         values[63005]["teams_info_list"][-1]["cont_teams"][0]["teams"][1:])
        self.assertEqual(result["provider_extension"], values[63005]["provider_extension"])
        forged = deepcopy(current)
        forged["target_id"] = 1
        with self.assertRaises(ValueError):
            h07_gear_rpc.validate_transaction(forged)

    def test_current_rpc_noop_commit_and_revision_conflict(self):
        from unittest.mock import patch
        sys.path.insert(0, str(ROOT / "tests" / "network"))
        from test_h07_gear_rpc import GearAtomicRpcTests
        from v5_server.business.h07_settings_store import SettingsStoreError

        GearAtomicRpcTests.setUpClass()
        helper = GearAtomicRpcTests("runTest")
        self.addCleanup(helper.doCleanups)
        values, request, _combo, _roles, _extra = _current_fixture()
        for team in values[63005]["teams_info_list"][-1]["cont_teams"][0]["teams"]:
            team["hero_list"] = [{"hero_id": 1095, "hero_type": 1, "owner_id": 0}]
        for team in request["cont_team"]["teams"]:
            team["hero_list"] = [{"hero_id": 1095, "hero_type": 1}]
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "settings.json"
            plan = helper._plan(path, {63005: values[63005], 50001: values[50001]})
            connection = helper._connection(plan)
            original = path.read_bytes()
            result, replies = helper._send(connection, 63000, request)
            self.assertEqual(result, {"result": 0})
            self.assertEqual([reply.command for reply in replies], [63001])
            self.assertEqual(replies[0].body, helper.codec.encode("p63_pb.sc_63001", {"result": 0}))
            self.assertEqual(path.read_bytes(), original)
            request["cont_team"]["teams"][0]["mimir_info"]["mimir_id"] = min(formations._MIMIR_IDS)
            with patch.object(plan._settings_store, "commit_role_transaction",
                              side_effect=SettingsStoreError("settings-store-role-revision-conflict")):
                result, replies = helper._send(connection, 63000, request)
            self.assertEqual(result, {"result": 2})
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(connection._state, "initialized")
            result, replies = helper._send(connection, 63000, request)
            self.assertEqual(result, {"result": 0})
            self.assertEqual([reply.command for reply in replies], [63001])
            self.assertEqual(plan._settings_store.snapshot()["revision"], 1)
            helper.doCleanups()

    def test_rpc_contract_and_static_relationship_tables_are_pinned(self):
        self.assertEqual(formations.PROVIDER_COMMAND, 63005)
        self.assertEqual(set(formations.RPC_SPECS), {63000, 63002, 63006, 63010})
        self.assertEqual(formations.RPC_SPECS[63000], (
            "formation_current_save", "p63_pb.cs_63000", "p63_pb.sc_63001",
            {"team_type", "cont_team"}, set(),
        ))
        self.assertEqual(formations.RPC_SPECS[63010], (
            "formation_save", "p63_pb.cs_63010", "p63_pb.sc_63011",
            {"team_type", "cont_team", "data"}, set(),
        ))
        self.assertEqual(formations.RPC_SPECS[63002], (
            "formation_delete", "p63_pb.cs_63002", "p63_pb.sc_63003",
            {"team_type", "cont_id"}, set(),
        ))
        self.assertEqual(formations.RPC_SPECS[63006], (
            "formation_multi_chess", "p63_pb.cs_63006", "p63_pb.sc_63007",
            {"team_type", "cont_team", "data"}, set(),
        ))
        self.assertTrue(formations.NO_TASK_EFFECT)
        self.assertTrue(formations.RESULT_ONLY_RESPONSE)
        self.assertEqual(
            formations.RULES_SHA256,
            "d6933c157bc12dd22c18f29fc555454fa5ee836fb6b990f93c61ac76aaa6f511",
        )
        self.assertEqual(len(rules.COMBO_SKILL_ROLES), 85)
        self.assertEqual(len(rules.FORMATION_TAG_IDS), 9)
        self.assertEqual(rules.OWNED_HERO_TYPE, 1)
        self.assertEqual(rules.PROPOSAL_SLOT_LIMIT, 20)
        self.assertEqual(len(rules.SEIZURE_STAGE_IDS), 26)
        self.assertEqual(rules.SEIZURE_TEAM_TYPE, 11)
        self.assertEqual(rules.SEIZURE_CONT_ID, 0)
        self.assertEqual(rules.SEIZURE_TEAM_INDEX, 0)
        self.assertEqual(rules.MULTI_CHESS_TEAM_TYPE, 105)
        self.assertEqual(formations.TRANSACTION_KINDS, frozenset({
            "formation_save", "formation_delete", "formation_battle", "formation_current_save",
            "formation_multi_chess",
        }))
        self.assertNotIn(54030, formations.RPC_SPECS)

    def test_battle_entry_snapshot_is_internal_and_only_changes_current_type11_team(self):
        from v5_server.business import h07_gear_rpc as gear_rpc

        values, _combo_id, _combo_roles, extra_hero = _fixture()
        before = deepcopy(values)
        common = {
            "hero_list": [{"hero_id": extra_hero, "hero_type": rules.OWNED_HERO_TYPE}],
            "cooperate_unique_skill_id": 0,
            "mimir_info": [{
                "mimir_id": 0, "chip_list": [], "hero_id": 0,
                "hero_chip_list": [],
            }],
        }
        unchanged = formations.make_battle_transaction(
            3_070_120, common, 100, values[14009], values, 1,
        )
        self.assertIsNone(unchanged)

        mimir_id = min(formations._MIMIR_IDS)
        chip_id = min(formations._MIMIR_CHIP_IDS)
        changed = deepcopy(common)
        changed["mimir_info"] = [{
            "mimir_id": mimir_id, "chip_list": [chip_id], "hero_id": 0,
            "hero_chip_list": [],
        }]
        transaction = formations.make_battle_transaction(
            3_070_120, changed, 101, values[14009], values, 1,
        )
        self.assertEqual(transaction["kind"], "formation_battle")
        self.assertEqual(transaction["target_id"], 3_070_120)
        self.assertEqual(transaction["request"]["team_type"], rules.SEIZURE_TEAM_TYPE)
        self.assertEqual(transaction["request"]["cont_team"]["cont_id"], 0)
        self.assertEqual(transaction["request"]["cont_team"]["teams"][0]["team_index"], 0)
        self.assertNotIn(54030, formations.RPC_SPECS)
        gear_rpc.validate_transaction(transaction)

        projector = formations.Projector(values)
        projector.apply(transaction, values[14009], values, {}, {})
        projected = _provider(projector)
        self.assertEqual(values, before)
        self.assertEqual(projected["formation_teams_info_list"],
                         before[63005]["formation_teams_info_list"])
        self.assertEqual(projected["chess_teams_info_list"],
                         before[63005]["chess_teams_info_list"])
        self.assertEqual(projected["solo_challenge_teams_info_list"],
                         before[63005]["solo_challenge_teams_info_list"])
        self.assertEqual(projected["provider_extension"],
                         before[63005]["provider_extension"])
        self.assertEqual(projected["teams_info_list"][1],
                         before[63005]["teams_info_list"][1])
        self.assertEqual(projected["teams_info_list"][0]["cont_teams"][0]["teams"][1],
                         before[63005]["teams_info_list"][0]["cont_teams"][0]["teams"][1])
        selected = projected["teams_info_list"][0]["cont_teams"][0]["teams"][0]
        self.assertEqual(selected["mimir_info"]["chip_list"], [chip_id])
        self.assertEqual(values[50001], before[50001])

    def test_battle_entry_snapshot_preserves_selected_hero_order_and_combo(self):
        values, _combo_id, combo_roles, _extra_hero = _fixture()
        common = {
            "hero_list": [
                {"hero_id": combo_roles[1], "hero_type": rules.OWNED_HERO_TYPE},
                {"hero_id": combo_roles[0], "hero_type": rules.OWNED_HERO_TYPE},
            ],
            "cooperate_unique_skill_id": 1,
            "mimir_info": [{"mimir_id": 0, "chip_list": [], "hero_id": 0}],
        }
        transaction = formations.make_battle_transaction(
            3_070_115, common, 100, values[14009], values, 1,
        )
        self.assertIsNotNone(transaction)
        team = transaction["request"]["cont_team"]["teams"][0]
        self.assertEqual([row["hero_id"] for row in team["hero_list"]],
                         [combo_roles[1], combo_roles[0]])
        self.assertEqual(team["cooperate_unique_skill_id"], 1)

    def test_battle_entry_snapshot_creates_missing_mode_group(self):
        values, _combo_id, _combo_roles, extra_hero = _fixture()
        values[63005]["teams_info_list"] = [
            row for row in values[63005]["teams_info_list"]
            if row["team_type"] != rules.SEIZURE_TEAM_TYPE
        ]
        common = {
            "hero_list": [{"hero_id": extra_hero, "hero_type": rules.OWNED_HERO_TYPE}],
            "cooperate_unique_skill_id": 0,
            "mimir_info": [{"mimir_id": 0, "chip_list": [], "hero_id": 0}],
        }
        transaction = formations.make_battle_transaction(
            3_070_120, common, 100, values[14009], values, 1,
        )
        self.assertIsNotNone(transaction)
        projector = formations.Projector(values)
        projector.apply(transaction, values[14009], values, {}, {})
        groups = _provider(projector)["teams_info_list"]
        group = next(row for row in groups if row["team_type"] == rules.SEIZURE_TEAM_TYPE)
        self.assertEqual(group["cont_teams"], [{
            "cont_id": rules.SEIZURE_CONT_ID,
            "teams": [transaction["request"]["cont_team"]["teams"][0]],
        }])

    def test_battle_entry_snapshot_fails_closed_on_duplicate_mode_container_or_team_index(self):
        values, _combo_id, _combo_roles, extra_hero = _fixture()
        common = {
            "hero_list": [{"hero_id": extra_hero, "hero_type": rules.OWNED_HERO_TYPE}],
            "cooperate_unique_skill_id": 0,
            "mimir_info": [{"mimir_id": 0, "chip_list": [], "hero_id": 0}],
        }
        cases = (
            lambda provider: provider["teams_info_list"].append(deepcopy(
                provider["teams_info_list"][0])),
            lambda provider: provider["teams_info_list"][0]["cont_teams"].append(
                deepcopy(provider["teams_info_list"][0]["cont_teams"][0])),
            lambda provider: provider["teams_info_list"][0]["cont_teams"][0]["teams"].append(
                deepcopy(provider["teams_info_list"][0]["cont_teams"][0]["teams"][0])),
        )
        for corrupt in cases:
            with self.subTest(corrupt=corrupt):
                altered = deepcopy(values)
                corrupt(altered[63005])
                before = deepcopy(altered)
                with self.assertRaisesRegex(ValueError, "battle-provider-"):
                    formations.make_battle_transaction(
                        3_070_120, common, 100, altered[14009], altered, 1,
                    )
                self.assertEqual(altered, before)

    def test_intent_rejects_boolean_target_id(self):
        values, _combo_id, _combo_roles, extra_hero = _fixture()
        transaction = formations.make_transaction(
            63010, _request(1, (extra_hero,)), 100,
        )
        self.assertIsNotNone(transaction)
        transaction["target_id"] = True
        with self.assertRaisesRegex(ValueError, "intent-invalid"):
            formations.validate_intent(transaction)

    def test_save_upserts_only_the_9999_slot_and_keeps_provider_fields(self):
        values, combo_id, combo_roles, extra_hero = _fixture()
        baseline = deepcopy(values[63005])
        mimir_id = min(formations._MIMIR_IDS)
        chips = sorted(formations._MIMIR_CHIP_IDS)[:2]
        first = _request(11, (*combo_roles, extra_hero), combo_id=combo_id,
                         mimir_id=mimir_id, chips=chips, name="First", tags=(1, 4),
                         extra_team_indexes=(1,))
        second = _request(12, (extra_hero,), name="Second")
        projector = formations.Projector(values)
        for timestamp, request in ((100, first), (101, first), (102, second)):
            transaction = formations.make_transaction(63010, request, timestamp)
            self.assertIsNotNone(transaction)
            projector.apply(transaction, values[14009], values, {}, {})

        result = _provider(projector)
        by_type = {row["team_type"]: row for row in result["formation_teams_info_list"]}
        self.assertEqual(by_type[rules.PROPOSAL_TEAM_TYPE]["cont_teams"], [
            first["cont_team"], second["cont_team"],
        ])
        self.assertEqual(by_type[rules.PROPOSAL_TEAM_TYPE]["data"], [
            first["data"], second["data"],
        ])
        self.assertEqual(by_type[rules.PROPOSAL_TEAM_TYPE - 1],
                         baseline["formation_teams_info_list"][0])
        for field in ("teams_info_list", "chess_teams_info_list",
                      "solo_challenge_teams_info_list", "provider_extension"):
            self.assertEqual(result[field], baseline[field])
        self.assertEqual(values[63005], baseline)

    def test_save_rename_delete_sequence_is_paired_and_idempotent(self):
        values, _combo_id, _combo_roles, extra_hero = _fixture()
        original = _request(3, (extra_hero,), name="Before")
        renamed = _request(3, (extra_hero,), name="Renamed", tags=(2, 5))
        projector = formations.Projector(values)
        for timestamp, command, request in (
            (100, 63010, original),
            (101, 63010, renamed),
            (102, 63002, _delete_request(3)),
        ):
            transaction = formations.make_transaction(command, request, timestamp)
            self.assertIsNotNone(transaction)
            projector.apply(transaction, values[14009], values, {}, {})

        result = _provider(projector)
        proposal = next(row for row in result["formation_teams_info_list"]
                        if row["team_type"] == rules.PROPOSAL_TEAM_TYPE)
        self.assertEqual(proposal["cont_teams"], [])
        self.assertEqual(proposal["data"], [])

        before = deepcopy(result)
        missing_delete = formations.make_transaction(63002, _delete_request(3), 103)
        projector.apply(missing_delete, values[14009], values, {}, {})
        self.assertEqual(_provider(projector), before)

    def test_empty_collection_slot_can_be_added_and_missing_delete_is_noop(self):
        values, _combo_id, _combo_roles, extra_hero = _fixture()
        values[63005]["formation_teams_info_list"] = [{
            "team_type": rules.PROPOSAL_TEAM_TYPE,
        }]
        projector = formations.Projector(values)
        missing = formations.make_transaction(63002, _delete_request(20), 100)
        projector.apply(missing, values[14009], values, {}, {})
        self.assertEqual(_provider(projector), values[63005])

        save = formations.make_transaction(63010, _request(20, (extra_hero,)), 101)
        projector.apply(save, values[14009], values, {}, {})
        proposal = _provider(projector)["formation_teams_info_list"][0]
        self.assertEqual(len(proposal["cont_teams"]), 1)
        self.assertEqual(len(proposal["data"]), 1)
        self.assertEqual(proposal["cont_teams"][0]["cont_id"], 20)
        self.assertEqual(proposal["data"][0]["cont_id"], 20)

    def test_unicode_name_uses_character_limit_and_rejects_invalid_text(self):
        values, _combo_id, _combo_roles, extra_hero = _fixture()
        accepted = formations.make_transaction(
            63010, _request(11, (extra_hero,), name="编" * rules.NAME_LIMIT), 100,
        )
        rejected = formations.make_transaction(
            63010, _request(11, (extra_hero,), name="编" * (rules.NAME_LIMIT + 1)), 100,
        )
        self.assertIsNotNone(accepted)
        self.assertIsNone(rejected)
        self.assertEqual(len(accepted["request"]["data"]["name"].encode("utf-8")),
                         rules.NAME_LIMIT * 3)
        for invalid in ("   ", "bad\nname", "bad\ud800"):
            with self.subTest(name=repr(invalid)):
                self.assertIsNone(formations.make_transaction(
                    63010, _request(11, (extra_hero,), name=invalid), 100,
                ))

    def test_proposal_slot_limit_matches_game_setting_and_bounds_both_commands(self):
        values, _combo_id, _combo_roles, extra_hero = _fixture()
        self.assertIsNotNone(formations.make_transaction(
            63010, _request(rules.PROPOSAL_SLOT_LIMIT, (extra_hero,)), 100,
        ))
        self.assertIsNotNone(formations.make_transaction(
            63002, _delete_request(rules.PROPOSAL_SLOT_LIMIT), 100,
        ))
        for slot_id in (0, rules.PROPOSAL_SLOT_LIMIT + 1):
            with self.subTest(slot_id=slot_id):
                self.assertIsNone(formations.make_transaction(
                    63010, _request(slot_id, (extra_hero,)), 100,
                ))
                self.assertIsNone(formations.make_transaction(
                    63002, _delete_request(slot_id), 100,
                ))

    def test_structural_duplicates_combo_mimir_extensions_and_ownership_reject(self):
        values, combo_id, combo_roles, extra_hero = _fixture()
        valid = _request(1, (*combo_roles, extra_hero), combo_id=combo_id)
        invalid_requests = []
        wrong_data_id = deepcopy(valid)
        wrong_data_id["data"]["cont_id"] += 1
        invalid_requests.append(wrong_data_id)
        duplicate_hero = deepcopy(valid)
        duplicate_hero["cont_team"]["teams"][0]["hero_list"].append(
            duplicate_hero["cont_team"]["teams"][0]["hero_list"][0]
        )
        invalid_requests.append(duplicate_hero)
        duplicate_team_index = deepcopy(valid)
        duplicate_team_index["cont_team"]["teams"].append(
            deepcopy(duplicate_team_index["cont_team"]["teams"][0])
        )
        invalid_requests.append(duplicate_team_index)
        wrong_combo = deepcopy(valid)
        wrong_combo["cont_team"]["teams"][0]["cooperate_unique_skill_id"] = 85
        invalid_requests.append(wrong_combo)
        empty_proposal = deepcopy(valid)
        empty_proposal["cont_team"]["teams"] = []
        invalid_requests.append(empty_proposal)
        duplicate_tags = deepcopy(valid)
        duplicate_tags["data"]["tags"] = [2, 2]
        invalid_requests.append(duplicate_tags)
        opaque_nested_message = deepcopy(valid)
        opaque_nested_message["cont_team"] = b"\x08\x01"
        invalid_requests.append(opaque_nested_message)
        opaque_team_list = deepcopy(valid)
        opaque_team_list["cont_team"]["teams"] = b"\x08\x01"
        invalid_requests.append(opaque_team_list)
        opaque_data = deepcopy(valid)
        opaque_data["data"] = b"\x08\x01"
        invalid_requests.append(opaque_data)
        non_owned_hero_type = deepcopy(valid)
        non_owned_hero_type["cont_team"]["teams"][0]["hero_list"][0]["hero_type"] = 2
        invalid_requests.append(non_owned_hero_type)
        boolean_team_type = deepcopy(valid)
        boolean_team_type["team_type"] = True
        invalid_requests.append(boolean_team_type)
        unsupported_hero_chip = deepcopy(valid)
        unsupported_hero_chip["cont_team"]["teams"][0]["mimir_info"]["hero_chip_list"] = [1]
        invalid_requests.append(unsupported_hero_chip)
        for request in invalid_requests:
            with self.subTest(request=request):
                self.assertIsNone(formations.make_transaction(63010, request, 100))

        transaction = formations.make_transaction(63010, valid, 100)
        locked = deepcopy(values[14009])
        locked_hero = next(row for row in locked["hero_info_list"]
                           if row["hero_base_info"]["id"] == combo_roles[0])
        locked_hero["unlock"] = 0
        with self.assertRaisesRegex(ValueError, "hero-unowned"):
            formations.Projector(values).preview(transaction, locked, values)

        mimir_id = min(formations._MIMIR_IDS)
        request = _request(14, (extra_hero,), mimir_id=mimir_id)
        tx = formations.make_transaction(63010, request, 100)
        no_mimir = deepcopy(values)
        no_mimir[50001]["unlock_kernel_chip"] = []
        with self.assertRaisesRegex(ValueError, "mimir-unowned"):
            formations.Projector(no_mimir).preview(tx, no_mimir[14009], no_mimir)

        chip_id = min(formations._MIMIR_CHIP_IDS)
        request = _request(15, (extra_hero,), chips=(chip_id,))
        tx = formations.make_transaction(63010, request, 100)
        no_chip = deepcopy(values)
        no_chip[50001]["unlock_secondary_chip"] = []
        with self.assertRaisesRegex(ValueError, "mimir-chip-unowned"):
            formations.Projector(no_chip).preview(tx, no_chip[14009], no_chip)

    def test_provider_index_mismatch_rejects_without_repairing_either_list(self):
        values, _combo_id, _combo_roles, extra_hero = _fixture()
        values[63005]["formation_teams_info_list"].append({
            "team_type": rules.PROPOSAL_TEAM_TYPE,
            "cont_teams": [{"cont_id": 1, "teams": []}],
            "data": [],
        })
        transaction = formations.make_transaction(
            63010, _request(1, (extra_hero,)), 100,
        )
        before = deepcopy(values[63005])
        with self.assertRaisesRegex(ValueError, "provider-slot-index-invalid"):
            formations.Projector(values).preview(transaction, values[14009], values)
        self.assertEqual(values[63005], before)

    def test_persisted_transactions_reopen_and_replay_same_slot_history(self):
        from v5_server.business import h07_gear_rpc as gear_rpc
        from v5_server.business import h07_settings_store

        values, _combo_id, _combo_roles, extra_hero = _fixture()
        allowed_targets = formations.allowed_targets(values)

        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "settings.json"

            def open_store():
                return h07_settings_store.SettingsStore(
                    path,
                    binding={"session_config_sha256": "1" * 64,
                             "seed_sha256": "2" * 64,
                             "content_config_sha256": "3" * 64},
                    allowed_skins={}, allowed_scenes=set(), allowed_bgm=set(),
                    enable_daily_sign=True, allowed_daily_sign_reward_ids=set(),
                    enable_continuous_rewards=True,
                    allowed_seven_day_reward_ids=set(), allowed_month_card_reward_ids=set(),
                    enable_role_transactions=True,
                    allowed_role_targets=allowed_targets,
                    allowed_role_item_ids=set(),
                )

            store = open_store()
            try:
                original = _request(1, (extra_hero,), name="Old")
                renamed = _request(1, (extra_hero,), name="新名")
                removed = _request(2, (extra_hero,), name="Remove")
                transactions = [
                    formations.make_transaction(63010, original, 100),
                    formations.make_transaction(63010, renamed, 101),
                    formations.make_transaction(63010, removed, 102),
                    formations.make_transaction(63002, _delete_request(2), 103),
                ]
                for revision, transaction in enumerate(transactions):
                    store.commit_role_transaction(transaction, expected_revision=revision)
            finally:
                store.close()

            reopened = open_store()
            try:
                state = reopened.snapshot()
            finally:
                reopened.close()

            self.assertEqual(state["revision"], len(transactions))
            self.assertEqual(state["role_transactions"], transactions)

            projector = formations.Projector(values)
            for transaction in state["role_transactions"]:
                gear_rpc.validate_transaction(transaction)
                projector.apply(transaction, values[14009], values, {}, {})
            proposal = next(row for row in _provider(projector)["formation_teams_info_list"]
                            if row["team_type"] == rules.PROPOSAL_TEAM_TYPE)
            self.assertEqual(proposal["cont_teams"], [renamed["cont_team"]])
            self.assertEqual(proposal["data"], [renamed["data"]])


if __name__ == "__main__":
    unittest.main()
