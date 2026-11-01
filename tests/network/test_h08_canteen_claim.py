from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from v5_server.business import h08_canteen_claim as canteen
# Bounded, de-identified captured-shape fixture; not a live account.
FIXTURE = json.loads('{"fixture_status":"offline golden from existing Run1 decoded report; synthetic test seeds only; not a native test or official RNG seed","run_id":"7ae7d22c-2405-4e24-9153-be9d95cbf22b","architecture_id":4,"positions":[1,2,3,4],"claim_timestamp":1740730378,"start_time":1740658378,"duration":1200,"synthetic_seeds":{"1":0,"2":1,"3":2,"4":7},"heroes":[{"hero_id":1148,"archives_id":1048,"fatigue":100},{"hero_id":1038,"archives_id":1038,"fatigue":100},{"hero_id":1139,"archives_id":1039,"fatigue":93},{"hero_id":1094,"archives_id":1094,"fatigue":80},{"hero_id":1037,"archives_id":1037,"fatigue":80},{"hero_id":1099,"archives_id":1099,"fatigue":100},{"hero_id":1070,"archives_id":1070,"fatigue":100},{"hero_id":1026,"archives_id":1026,"fatigue":80},{"hero_id":1041,"archives_id":1041,"fatigue":100},{"hero_id":1284,"archives_id":1084,"fatigue":100},{"hero_id":1080,"archives_id":1080,"fatigue":100},{"hero_id":1016,"archives_id":1016,"fatigue":100}],"tasks":[{"pos":1,"id":30014,"hero_list":[1148,1038,1139],"tags":[{"type":4,"tag":3},{"type":3,"tag":6},{"type":2,"tag":3},{"type":1,"tag":1}],"num_max":3,"refresh_times":0},{"pos":2,"id":30005,"hero_list":[1094,1037,1099],"tags":[{"type":4,"tag":4},{"type":3,"tag":10},{"type":2,"tag":4},{"type":1,"tag":1}],"num_max":3,"refresh_times":0},{"pos":3,"id":7,"hero_list":[1070,1026,1041],"tags":[{"type":4,"tag":4},{"type":3,"tag":4}],"num_max":3,"refresh_times":0},{"pos":4,"id":20009,"hero_list":[1284,1080,1016],"tags":[{"type":4,"tag":4},{"type":2,"tag":4},{"type":3,"tag":6}],"num_max":3,"refresh_times":0}],"initial_ingredients":[{"id":51009,"num":30591},{"id":51016,"num":9499},{"id":51023,"num":149753},{"id":51030,"num":5763},{"id":51013,"num":32763},{"id":51019,"num":41253},{"id":51011,"num":12409},{"id":51024,"num":230164},{"id":51028,"num":12572},{"id":51032,"num":27103}],"initial_41701":4189,"expected_success_percent":{"1":65,"2":75,"3":45,"4":50},"expected_extra_flag":{"1":1,"2":0,"3":0,"4":1},"expected_rewards":{"1":[{"id":51009,"num":756},{"id":51016,"num":378},{"id":51023,"num":756},{"id":41701,"num":9}],"2":[{"id":51030,"num":252},{"id":51013,"num":504},{"id":51019,"num":252},{"id":41701,"num":6}],"3":[{"id":51011,"num":252},{"id":51023,"num":252},{"id":51024,"num":756},{"id":41701,"num":6}],"4":[{"id":51028,"num":378},{"id":51023,"num":378},{"id":51032,"num":378},{"id":41701,"num":9}]},"expected_notification_wallets":{"1":{"ingredients":{"51009":31347,"51016":9877,"51023":150509},"41701":4198},"2":{"ingredients":{"51030":6015,"51013":33267,"51019":41505},"41701":4204},"3":{"ingredients":{"51011":12661,"51023":150761,"51024":230920},"41701":4210},"4":{"ingredients":{"51028":12950,"51023":151139,"51032":27481},"41701":4219}}}')


def provider_from_fixture():
    tasks = []
    for task in FIXTURE["tasks"]:
        tasks.append({
            **copy.deepcopy(task),
            "duration": FIXTURE["duration"],
            "start_time": FIXTURE["start_time"],
        })
    return {
        "canteens": [{
            "id": FIXTURE["architecture_id"],
            "accruing_earnings": 3744633,
            "entrust": tasks,
            "signature_dish": [
                {"food_id": 117, "sell_earnings": 162052, "sell_num": 4803, "sold_num": 3283},
                {"food_id": 114, "sell_earnings": 28669, "sell_num": 2161, "sold_num": 644},
            ],
            "unrelated_marker": {"preserve": True},
        }],
        "backhome_hero": copy.deepcopy(FIXTURE["heroes"]),
        "ingredients": copy.deepcopy(FIXTURE["initial_ingredients"]),
        "furnitures": [{"furniture_id": 941017, "num": 2, "give_num": 0}],
        "dorm": [{"id": 4, "room_marker": "keep"}],
        "provider_marker": ["keep", 17],
    }


def values_from_fixture():
    return {
        58001: provider_from_fixture(),
        17009: {"material_list": [{"id": 41701, "num": FIXTURE["initial_41701"]},
                                   {"id": 99999, "num": 12}]},
        58003: {"dorms": [{"id": 4, "layout": {"marker": "untouched"}}]},
        14009: {"archives": [], "marker": "untouched"},
    }


def transaction_for(positions=None, *, now=None, seeds=None):
    positions = list(FIXTURE["positions"] if positions is None else positions)
    seeds = seeds or {int(key): value for key, value in FIXTURE["synthetic_seeds"].items()}
    return {
        "kind": "canteen_task_claim",
        "target_id": FIXTURE["architecture_id"],
        "items": [],
        "timestamp": FIXTURE["claim_timestamp"] if now is None else now,
        "request": {
            "architecture_id": FIXTURE["architecture_id"],
            "claims": [{"pos": pos, "seed": seeds[pos]} for pos in positions],
        },
    }


def balances_and_sources(values=None):
    values = values or values_from_fixture()
    balances = {row["id"]: row["num"] for row in values[58001]["ingredients"]}
    sources = {item_id: 58001 for item_id in balances}
    for row in values[17009]["material_list"]:
        balances[row["id"]] = row["num"]
        sources[row["id"]] = 17009
    return balances, sources


class CanteenClaimDraftTests(unittest.TestCase):
    def test_rule_table_is_pinned_and_complete(self):
        rules = canteen.RULES_DOCUMENT
        self.assertEqual(canteen.RULES_SHA256, canteen._EXPECTED_RULES_SHA256)
        self.assertEqual(canteen.CLAIM_RULES_SHA256,
                         "def77ea61d91680c806536f1a9ceb9ff30eb682c1dd905ce4e368866a42e280a")
        changed = copy.deepcopy(rules)
        changed["dispatch_policy"]["cost"] = "different"
        changed_hash = hashlib.sha256(json.dumps(changed, sort_keys=True, separators=(",", ":"),
                                                 ensure_ascii=True).encode("ascii")).hexdigest()
        self.assertNotEqual(changed_hash, canteen.RULES_SHA256)
        changed = copy.deepcopy(rules)
        changed["dispatch_policy"]["batch"] = "different"
        changed_hash = hashlib.sha256(json.dumps(changed, sort_keys=True, separators=(",", ":"),
                                                 ensure_ascii=True).encode("ascii")).hexdigest()
        self.assertNotEqual(changed_hash, canteen.RULES_SHA256)
        self.assertEqual(len(rules["tasks"]), 48)
        self.assertEqual(len(rules["heroes"]), 84)
        self.assertEqual(rules["game_setting"]["canteen_task_success_percent"], 50)
        self.assertEqual(set(rules["task_fields"]), {
            "id", "name", "desc", "task_level", "need", "tag_list", "tag_max",
            "time", "base_success", "tag_success", "reward_list", "cost",
        })
        for row in rules["tasks"].values():
            self.assertEqual(row["time"], [[480, 100], [720, 140], [1200, 210]])

    def test_run1_success_and_all_16_rewards_reconcile(self):
        values = values_from_fixture()
        assignments = {row["pos"]: row for row in values[58001]["canteens"][0]["entrust"]}
        for pos, expected in FIXTURE["expected_success_percent"].items():
            assignment = assignments[int(pos)]
            actual = canteen.success_percent(
                assignment["id"], assignment["tags"], assignment["hero_list"],
            )
            self.assertEqual(actual, expected, f"pos={pos}")

        txn = transaction_for()
        projector, _own, costs, refunds = canteen.Projector(values).preview(
            txn, values[14009], values, shared=True,
        )
        self.assertEqual(costs, {})
        self.assertEqual(refunds, {})
        response = projector._response
        actual_by_pos = {row["pos"]: row for row in response["extra_reward"]}
        for pos_text, expected in FIXTURE["expected_rewards"].items():
            pos = int(pos_text)
            row = actual_by_pos[pos]
            self.assertEqual(row["extra_reward"], FIXTURE["expected_extra_flag"][pos_text])
            self.assertEqual(row["reward_list"], expected)
        self.assertEqual(sum(len(row["reward_list"]) for row in response["extra_reward"]), 16)
        self.assertEqual([row["pos"] for row in response["extra_reward"]], [4, 3, 2, 1])
        self.assertEqual([row["pos"] for row in response["entrust"]], [4, 3, 2, 1])
        self.assertTrue(canteen.validate_response(58018, {
            "architecture_id": 4, "pos": [1, 2, 3, 4],
        }, response))

    def test_seeded_outcome_is_reproducible_and_not_a_stored_flag(self):
        values = values_from_fixture()
        txn = transaction_for()
        first, *_ = canteen.Projector(values).preview(txn, {}, values, shared=True)
        second, *_ = canteen.Projector(values).preview(txn, {}, values, shared=True)
        self.assertEqual(first._response, second._response)
        for pos_text, flag in FIXTURE["expected_extra_flag"].items():
            pos = int(pos_text)
            task_id = next(row["id"] for row in values[58001]["canteens"][0]["entrust"]
                           if row["pos"] == pos)
            seed = FIXTURE["synthetic_seeds"][pos_text]
            chance = FIXTURE["expected_success_percent"][pos_text]
            computed = int(canteen.extra_draw(seed, 4, pos, task_id) < chance)
            self.assertEqual(computed, flag)

    def test_due_boundary_and_duration_is_minutes(self):
        values = values_from_fixture()
        row = values[58001]["canteens"][0]["entrust"][0]
        exact = row["start_time"] + row["duration"] * 60
        self.assertEqual(exact, FIXTURE["claim_timestamp"])
        txn = transaction_for([row["pos"]], now=exact - 1)
        with self.assertRaisesRegex(ValueError, "not-due"):
            canteen.Projector(values).preview(txn, {}, values, shared=True)
        txn["timestamp"] = exact
        preview, *_ = canteen.Projector(values).preview(txn, {}, values, shared=True)
        self.assertEqual(preview._response["result"], 0)

    def test_no_assignment_duplicate_position_invalid_position_and_duration_reject(self):
        values = values_from_fixture()
        txn = transaction_for([1])
        canteen.validate_intent(txn)

        duplicate = copy.deepcopy(txn)
        duplicate["request"]["claims"].append(copy.deepcopy(duplicate["request"]["claims"][0]))
        with self.assertRaisesRegex(ValueError, "intent-invalid"):
            canteen.validate_intent(duplicate)

        invalid_pos = transaction_for([4], seeds={4: 7})
        invalid_pos["request"]["claims"][0]["pos"] = 5
        with self.assertRaisesRegex(ValueError, "intent-invalid"):
            canteen.validate_intent(invalid_pos)

        values_unassigned = values_from_fixture()
        idle = values_unassigned[58001]["canteens"][0]["entrust"][0]
        idle["hero_list"] = []
        idle["start_time"] = 0
        idle["duration"] = 1200
        with self.assertRaisesRegex(ValueError, "not-assigned"):
            canteen.Projector(values_unassigned).preview(txn, {}, values_unassigned, shared=True)

        values_bad_duration = values_from_fixture()
        values_bad_duration[58001]["canteens"][0]["entrust"][0]["duration"] = 999
        with self.assertRaisesRegex(ValueError, "duration-unsupported"):
            canteen.Projector(values_bad_duration).preview(txn, {}, values_bad_duration, shared=True)

        missing_position = values_from_fixture()
        missing_position[58001]["canteens"][0]["entrust"] = [
            row for row in missing_position[58001]["canteens"][0]["entrust"]
            if row["pos"] != 4
        ]
        with self.assertRaisesRegex(ValueError, "position-invalid"):
            canteen.Projector(missing_position).preview(
                transaction_for([4], seeds={4: 7}), {}, missing_position, shared=True,
            )

    def test_supported_type8_bonus_and_unknown_skill_contracts(self):
        values = values_from_fixture()
        canteen_row = values[58001]["canteens"][0]["entrust"][0]
        canteen_row["hero_list"][0] = 1166
        values[58001]["backhome_hero"].append({
            "hero_id": 1166, "archives_id": 1166, "fatigue": 77,
        })
        tags = canteen_row["tags"]
        task_id = canteen_row["id"]
        matching = sum(
            canteen._hero_tag(hero_id, tag["type"]) == tag["tag"]
            for tag in tags for hero_id in canteen_row["hero_list"]
        )
        config = canteen.RULES_DOCUMENT["tasks"][str(task_id)]
        expected = min(100, config["base_success"] + config["tag_success"] * matching + 20)
        self.assertEqual(canteen.success_percent(task_id, tags, canteen_row["hero_list"]), expected)

        original = copy.deepcopy(canteen.RULES_DOCUMENT["special_skills"]["134"])
        try:
            canteen.RULES_DOCUMENT["special_skills"]["134"]["condition"] = [99]
            with self.assertRaisesRegex(ValueError, "success-skill-unsupported"):
                canteen.success_percent(task_id, tags, canteen_row["hero_list"])
        finally:
            canteen.RULES_DOCUMENT["special_skills"]["134"] = original

        old_skill_ids = list(canteen.RULES_DOCUMENT["heroes"]["1166"]["dorm_skill_ids"])
        try:
            canteen.RULES_DOCUMENT["heroes"]["1166"]["dorm_skill_ids"] = [*old_skill_ids, 135]
            with self.assertRaisesRegex(ValueError, "reward-skill-unsupported"):
                canteen.success_percent(task_id, tags, canteen_row["hero_list"])
        finally:
            canteen.RULES_DOCUMENT["heroes"]["1166"]["dorm_skill_ids"] = old_skill_ids

    def test_apply_is_atomic_updates_wallet_and_only_resets_entrust(self):
        values = values_from_fixture()
        original_values = copy.deepcopy(values)
        balances, sources = balances_and_sources(values)
        original_balances, original_sources = copy.deepcopy(balances), copy.deepcopy(sources)
        projector = canteen.Projector(values)
        rewards = projector.apply(transaction_for(), {}, values, balances, sources)
        self.assertEqual(sum(row["num"] > 0 for row in rewards), 16)
        self.assertNotEqual(balances, original_balances)
        expected_final = dict(original_balances)
        for rows in FIXTURE["expected_rewards"].values():
            for reward in rows:
                expected_final[reward["id"]] = expected_final.get(reward["id"], 0) + reward["num"]
        self.assertEqual(balances, expected_final)
        self.assertEqual(sources[41701], 17009)
        self.assertTrue(all(sources[item_id] == 58001 for pos_rows in FIXTURE["expected_rewards"].values()
                            for item_id in (row["id"] for row in pos_rows if row["id"] != 41701)))
        self.assertEqual(original_sources[41701], 17009)
        self.assertEqual(len(projector._notifications), 4)
        for note, pos in zip(projector._notifications, FIXTURE["positions"], strict=True):
            command, message, payload = note
            self.assertEqual((command, message), (17023, "p17_pb.sc_17023"))
            expected = FIXTURE["expected_notification_wallets"][str(pos)]
            self.assertEqual({str(row["id"]): row["num"] for row in payload["back_home_list"]},
                             expected["ingredients"])
            self.assertEqual(payload["normal_items"], [{"id": 41701, "num": expected["41701"]}])

        rendered = projector.render_into(copy.deepcopy(values))
        self.assertEqual(values, original_values)
        canteen_row = rendered[58001]["canteens"][0]
        original_row = original_values[58001]["canteens"][0]
        self.assertEqual(canteen_row["accruing_earnings"], original_row["accruing_earnings"])
        self.assertEqual(canteen_row["signature_dish"], original_row["signature_dish"])
        self.assertEqual(canteen_row["unrelated_marker"], original_row["unrelated_marker"])
        self.assertEqual(rendered[58001]["ingredients"], original_values[58001]["ingredients"])
        self.assertEqual(rendered[58001]["furnitures"], original_values[58001]["furnitures"])
        self.assertEqual(rendered[58001]["dorm"], original_values[58001]["dorm"])
        self.assertEqual(rendered[58001]["provider_marker"], original_values[58001]["provider_marker"])
        self.assertEqual(rendered[58003], original_values[58003])
        self.assertEqual(rendered[14009], original_values[14009])
        for prior, reset in zip(original_row["entrust"], canteen_row["entrust"], strict=True):
            self.assertEqual(reset["id"], prior["id"])
            self.assertEqual(reset["duration"], 1200)
            self.assertEqual(reset["tags"], prior["tags"])
            self.assertEqual(reset["start_time"], 0)
            self.assertEqual(reset["hero_list"], [])

        second_tx = transaction_for([1], seeds={1: 0})
        with self.assertRaisesRegex(ValueError, "not-assigned"):
            canteen.Projector(rendered).preview(second_tx, {}, rendered, shared=True)

    def test_inventory_cap_rejects_without_wallet_or_reset_mutation(self):
        values = values_from_fixture()
        values[58001]["ingredients"] = [
            dict(row, num=0xFFFFFFFF - 10) if row["id"] == 51009 else row
            for row in values[58001]["ingredients"]
        ]
        balances, sources = balances_and_sources(values)
        balances[51009] = 0xFFFFFFFF - 10
        before_balances, before_sources = copy.deepcopy(balances), copy.deepcopy(sources)
        projector = canteen.Projector(values)
        with self.assertRaisesRegex(ValueError, "inventory-cap"):
            projector.apply(transaction_for([1]), {}, values, balances, sources)
        self.assertEqual(balances, before_balances)
        self.assertEqual(sources, before_sources)
        self.assertEqual(projector._reset_by_room_pos, {})

    def test_cold_replay_with_persisted_seed_reproduces_wallet_and_reset(self):
        values = values_from_fixture()
        balances_a, sources_a = balances_and_sources(values)
        projector_a = canteen.Projector(values)
        projector_a.apply(transaction_for(), {}, values, balances_a, sources_a)
        rendered_a = projector_a.render_into(copy.deepcopy(values))

        balances_b, sources_b = balances_and_sources(values)
        projector_b = canteen.Projector(values)
        projector_b.apply(transaction_for(), {}, values, balances_b, sources_b)
        rendered_b = projector_b.render_into(copy.deepcopy(values))
        self.assertEqual(balances_a, balances_b)
        self.assertEqual(sources_a, sources_b)
        self.assertEqual(rendered_a[58001], rendered_b[58001])
        self.assertEqual(projector_a._response, projector_b._response)

    def test_rpc_cas_conflict_publishes_only_failure_and_no_push(self):
        sys.path.insert(0, str(ROOT))
        from v5_server.business import h07_gear_rpc
        from v5_server.business.h07_account_snapshot import InitializationError
        from datetime import date
        from types import SimpleNamespace

        values = values_from_fixture()
        balances, sources = balances_and_sources(values)
        now = FIXTURE["claim_timestamp"]
        settings = {"revision": 12, "role_transactions": []}

        class Store:
            def snapshot(self):
                return copy.deepcopy(settings)

        class Codec:
            def decode(self, _message, _body):
                return {"architecture_id": 4, "pos": [1, 2, 3, 4]}

        class Plan:
            _role_transactions_enabled = True
            _navigation_catalog = None
            _codec = Codec()
            _seed = {"records": [{"command": command, "values": value}
                                  for command, value in values.items()]}
            _settings_store = Store()

            def _now(self):
                return now

            def _daily_sign_snapshot(self, _now, _settings, *, include_role_transactions=True):
                return date(2026, 10, 31), [], copy.deepcopy(balances), copy.deepcopy(sources)

            def _role_projection(self, _now, candidate, initial, initial_sources,
                                 *, provider_overlays=None, provider_commands=None, private_projectors=None):
                local_values = copy.deepcopy(values)
                local_balances = copy.deepcopy(initial)
                local_sources = copy.deepcopy(initial_sources)
                projector = canteen.Projector(local_values)
                for txn in candidate["role_transactions"]:
                    projector.apply(txn, {}, local_values, local_balances, local_sources)
                if private_projectors is not None:
                    private_projectors[canteen.REPLAY_KEY] = projector.private_response_dto()
                projector.render_into(local_values)
                if provider_overlays is not None and 58001 in (provider_commands or {58001}):
                    provider_overlays[58001] = local_values[58001]
                return {}, local_balances, local_sources, []

        class Connection:
            _last_request_index = 0
            _plan = Plan()

            def __init__(self):
                self.calls = []

            def _validate_postauth_header(self, _frame, *, heartbeat):
                self.asserted_heartbeat = heartbeat

            def _encode_owned_rpc_reply(self, _frame, _command, _message, _event,
                                        *, setting=None, response_values=None, notifications=None):
                self.calls.append((setting, copy.deepcopy(response_values), copy.deepcopy(notifications)))
                if setting is not None:
                    raise InitializationError("settings-store-role-revision-conflict")
                return (response_values, notifications)

        frame = SimpleNamespace(command=58018, index=1, body=b"", server_index=0)
        connection = Connection()
        with mock.patch.object(h07_gear_rpc, "modules", return_value=(canteen,)):
            result = h07_gear_rpc.handle_gear_rpc(connection, frame)
        self.assertEqual(result[0], {"result": 2})
        self.assertEqual(result[1], [])
        self.assertEqual(len(connection.calls), 2)
        self.assertIsNotNone(connection.calls[0][0])
        self.assertIsNone(connection.calls[1][0])
        self.assertEqual(connection.calls[1][1], {"result": 2})
        self.assertEqual(connection.calls[1][2], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)

