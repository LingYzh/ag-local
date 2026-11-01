from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
for directory in (ROOT, ROOT / "tests/network"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import test_h07_continuous_rewards_rpc as fixtures
from v5_server.business.h07_account_snapshot import InitializationError
from v5_server.business.h07_role_transactions import (
    RULES_SHA256,
    allowed_role_targets,
    project_role_transactions,
)
from v5_server.network.framing import ClientFrame


class H07FavorGiftRpcTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.H07ContinuousRewardsRpcTests("runTest")
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.base = self.fixture.base
        self.base.plan.close()
        values = {
            row["command"]: row["values"]
            for row in self.base.fixture.seed["records"]
        }
        own = values[14009]
        hero = own["hero_info_list"][0]
        self.assertEqual(hero["hero_base_info"]["id"], 1084)
        archive = next(
            (row for row in own["archives"] if row["archive_id"] == 1084), None,
        )
        if archive is None:
            archive = {
                "archive_id": 1084,
                "exp": 0,
                "selected_picture": {"type": 0, "id": 0},
                "text_list": [],
                "gift_list": [],
            }
            own["archives"].append(archive)
        archive["exp"] = 0
        archive["gift_list"] = []
        materials = values[17009]["material_list"]
        liked_gift = next((row for row in materials if row["id"] == 50002), None)
        if liked_gift is None:
            materials.append({"id": 50002, "num": 100})
        else:
            liked_gift["num"] = 100

        self.fixture._build_plan()
        self.config = json.loads(self.fixture.config_raw)
        self.config.update(format_version=7, role_gift_rules_sha256=RULES_SHA256)
        self.base.plan.close()
        self.plan = self._open(self.config)
        self.addCleanup(lambda: self.plan.close())
        self.game, self.frames = self.base._initialized_game()

    def _open(self, config):
        fixture = self.base.fixture
        plan = fixture.make_plan(seed=fixture.seed, plan=fixture.plan_value)
        for raw, method in (
            (self.base.nav_raw, plan.configure_navigation),
            (self.base.progression_raw, plan.configure_progression),
        ):
            method(raw, hashlib.sha256(raw).hexdigest())
        try:
            plan.configure_settings(json.dumps(config).encode())
        except BaseException:
            plan.close()
            raise
        fixture.plan = plan
        return plan

    def _request(self, game, command, index, ack, message, values):
        return game.handle(ClientFrame(
            command, index, ack, self.base.codec.encode(message, values), 8,
        ))

    def _decode(self, command, frame):
        return self.base.codec.decode(f"p{command // 1000}_pb.sc_{command}", frame.body)

    def _decoded_values(self):
        return {
            row[0]: value for row, value in zip(
                self.plan._items,
                self.plan._provider_values(self.plan._now()),
                strict=True,
            )
        }

    def _cursors(self, game):
        return (
            game._last_request_index,
            game._last_ack,
            game._highest_server_index,
            game._next_server_index,
        )

    def test_favor_gift_projects_shared_archive_inventory_and_dynamic_text_gates(self):
        targets = allowed_role_targets({
            "hero_info_list": [{"hero_base_info": {"id": 1184}, "unlock": 1}],
            "archives": [{"archive_id": 1084, "exp": 0}],
        })
        self.assertEqual(targets["favor_gift"], {1084})
        own, balances, _sources, rewards = project_role_transactions(
            {14009: {
                "hero_info_list": [{"hero_base_info": {"id": 1184}, "unlock": 1}],
                "archives": [{"archive_id": 1084, "exp": 0, "gift_list": []}],
            }},
            {"role_transactions": [{
                "kind": "favor_gift", "target_id": 1084,
                "items": [{"id": 50002, "num": 1}], "timestamp": 1,
            }]},
            1, {50002: 1}, {50002: 17009},
        )
        self.assertEqual(own["archives"][0]["exp"], 10)
        self.assertEqual(balances, {50002: 0})
        self.assertEqual(rewards, [[]])
        self.assertEqual(self.plan._effective_archive(1084, self.plan._settings_store.snapshot())["exp"], 0)

        before = self.plan._settings_store.snapshot()
        cursor_before = self._cursors(self.game)
        rejected = self._request(
            self.game, 14102, 1, self.frames[-1].server_index,
            "p14_pb.cs_14102", {"archive_id": 1084, "text_list": [2]},
        )
        self.assertEqual([frame.command for frame in rejected], [14103])
        self.assertEqual(self._decode(14103, rejected[0]), {"result": 2})
        self.assertEqual(self.game.state, "initialized")
        self.assertEqual(self.plan._settings_store.snapshot(), before)
        self.assertEqual(self._cursors(self.game),
                         (1, self.frames[-1].server_index, cursor_before[3], cursor_before[3] + 1))
        self.game, self.frames = self.base._initialized_game()

        first_server_index = self.game._next_server_index
        first = self._request(
            self.game, 14100, 1, self.frames[-1].server_index,
            "p14_pb.cs_14100", {
                "archive_id": 1084,
                "gift_list": [{"id": 50002, "num": 10}],
            },
        )
        self.assertEqual(
            [(frame.command, frame.index, frame.server_index) for frame in first],
            [(17023, 0, first_server_index), (14101, 1, first_server_index + 1)],
        )
        self.assertEqual(self._decode(17023, first[0]), {
            "normal_items": [{"id": 50002, "num": 90}],
        })
        self.assertEqual(self._decode(14101, first[-1]), {"result": 0})
        current = self._decoded_values()
        projected = next(row for row in current[14009]["archives"] if row["archive_id"] == 1084)
        self.assertEqual(projected["exp"], 100)
        self.assertEqual(projected["gift_list"], [{"id": 50002, "num": 10}])
        transaction = self.plan._settings_store.snapshot()["role_transactions"][-1]
        self.assertEqual(transaction, {
            "kind": "favor_gift", "target_id": 1084,
            "items": [{"id": 50002, "num": 10}],
            "timestamp": self.plan._now(),
        })

        read_second = self._request(
            self.game, 14102, 2, first[-1].server_index,
            "p14_pb.cs_14102", {"archive_id": 1084, "text_list": [2]},
        )
        self.assertEqual([frame.command for frame in read_second], [14103])
        self.assertEqual(self._decode(14103, read_second[-1]), {"result": 0})

        second = self._request(
            self.game, 14100, 3, read_second[-1].server_index,
            "p14_pb.cs_14100", {
                "archive_id": 1084,
                "gift_list": [{"id": 50002, "num": 20}],
            },
        )
        self.assertEqual([frame.command for frame in second], [17023, 14101])
        self.assertEqual(self._decode(17023, second[0])["normal_items"], [
            {"id": 50002, "num": 70},
        ])
        after_second = self._decoded_values()
        projected = next(row for row in after_second[14009]["archives"] if row["archive_id"] == 1084)
        self.assertEqual(projected["exp"], 300)
        self.assertEqual(projected["gift_list"], [{"id": 50002, "num": 30}])

        read_third = self._request(
            self.game, 14102, 4, second[-1].server_index,
            "p14_pb.cs_14102", {"archive_id": 1084, "text_list": [3]},
        )
        self.assertEqual([frame.command for frame in read_third], [14103])
        settings = self.plan._settings_store.snapshot()
        self.assertEqual(settings["archive_text_reads"]["1084"], [2, 3])
        old_bytes = self.base.settings_path.read_bytes()

        self.plan.close()
        self.plan = self._open(self.config)
        reopened = self._decoded_values()
        archive = next(row for row in reopened[14009]["archives"] if row["archive_id"] == 1084)
        materials = {row["id"]: row["num"] for row in reopened[17009]["material_list"]}
        self.assertEqual((archive["exp"], archive["gift_list"]), (300, [{"id": 50002, "num": 30}]))
        self.assertEqual(materials[50002], 70)
        self.assertEqual(self.plan._settings_store.snapshot()["archive_text_reads"]["1084"], [2, 3])
        self.assertEqual(self.base.settings_path.read_bytes(), old_bytes)
        reopened_game, reopened_frames = self.base._initialized_game()
        reopened_read = self._request(
            reopened_game, 14102, 1, reopened_frames[-1].server_index,
            "p14_pb.cs_14102", {"archive_id": 1084, "text_list": [3]},
        )
        self.assertEqual([frame.command for frame in reopened_read], [14103])

    def test_allowed_targets_fill_missing_owned_archives_without_mutating_input(self):
        own = {
            "hero_info_list": [
                {"hero_base_info": {"id": 1053}, "unlock": 1},
                {"hero_base_info": {"id": 1080}, "unlock": 1},
                {"hero_base_info": {"id": 1068}, "unlock": 0},
            ],
            "archives": [],
        }
        before = deepcopy(own)

        targets = allowed_role_targets(own)

        self.assertEqual(targets["favor_gift"], {1053, 1080})
        self.assertEqual(own, before)

    def test_missing_owned_archives_replay_legacy_eighteen_gift_ledger(self):
        own = {
            "hero_info_list": [
                {"hero_base_info": {"id": 1053}, "unlock": 1},
                {"hero_base_info": {"id": 1080}, "unlock": 1},
            ],
            "archives": [],
        }
        transactions = [
            {
                "kind": "favor_gift",
                "target_id": 1053 if index % 2 else 1080,
                "items": [{"id": 50002, "num": 1}],
                "timestamp": index,
            }
            for index in range(1, 19)
        ]
        settings = {"role_transactions": transactions}
        own_before = deepcopy(own)

        projected, balances, _sources, rewards = project_role_transactions(
            {14009: own}, settings, 18, {50002: 18}, {50002: 17009},
        )

        archives = {row["archive_id"]: row for row in projected["archives"]}
        self.assertEqual(set(archives), {1053, 1080})
        self.assertEqual(
            [(archives[archive_id]["exp"], archives[archive_id]["gift_list"])
             for archive_id in (1053, 1080)],
            [(45, [{"id": 50002, "num": 9}])] * 2,
        )
        self.assertEqual(balances, {50002: 0})
        self.assertEqual(rewards, [[] for _ in range(18)])
        self.assertEqual(own, own_before)
        self.assertEqual(len(settings["role_transactions"]), 18)
        self.assertEqual(settings["role_transactions"], transactions)

    def test_missing_archive_does_not_make_unowned_or_form_alias_targets_valid(self):
        own = {
            "hero_info_list": [
                {"hero_base_info": {"id": 1184}, "unlock": 1},
            ],
            "archives": [],
        }
        self.assertEqual(allowed_role_targets(own)["favor_gift"], {1084})
        for target_id in (1184, 1053):
            settings = {"role_transactions": [{
                "kind": "favor_gift", "target_id": target_id,
                "items": [{"id": 50002, "num": 1}], "timestamp": 1,
            }]}
            with self.subTest(target_id=target_id):
                with self.assertRaisesRegex(ValueError, "role-transaction-archive-not-owned"):
                    project_role_transactions(
                        {14009: own}, settings, 1, {50002: 1}, {50002: 17009},
                    )
        self.assertEqual(own["archives"], [])

    def test_cap_duplicate_header_and_failed_write_preserve_inventory_and_cursors(self):
        archive = next(
            row for row in self.plan._seed["records"]
            if row["command"] == 14009
        )["values"]["archives"]
        next(row for row in archive if row["archive_id"] == 1084)["exp"] = 1000
        request = ClientFrame(
            14100, 1, self.frames[-1].server_index,
            self.base.codec.encode("p14_pb.cs_14100", {
                "archive_id": 1084,
                "gift_list": [{"id": 50002, "num": 1}],
            }),
            8,
        )
        before_settings = self.plan._settings_store.snapshot()
        before_bytes = self.base.settings_path.read_bytes()
        before_cursors = self._cursors(self.game)
        with self.assertRaises(InitializationError) as caught:
            self.game._handle_extension_rpc(request)
        self.assertEqual(caught.exception.code, "favor-gift-exp-at-cap")
        self.assertEqual(self.plan._settings_store.snapshot(), before_settings)
        self.assertEqual(self.base.settings_path.read_bytes(), before_bytes)
        self.assertEqual(self._cursors(self.game), before_cursors)

        # Restore a valid seed and retry through a fresh initialized connection.
        next(row for row in archive if row["archive_id"] == 1084)["exp"] = 0
        game, frames = self.base._initialized_game()
        request = ClientFrame(14100, 1, frames[-1].server_index, request.body, 8)
        before_cursors = self._cursors(game)
        with patch(
            "v5_server.business.h07_settings_store.os.replace",
            side_effect=OSError("synthetic write failure"),
        ):
            with self.assertRaises(InitializationError) as caught:
                game._handle_extension_rpc(request)
        self.assertEqual(caught.exception.code, "settings-store-io-error")
        self.assertEqual(self.plan._settings_store.snapshot(), before_settings)
        self.assertEqual(self.base.settings_path.read_bytes(), before_bytes)
        self.assertEqual(self._cursors(game), before_cursors)

        retry = game._handle_extension_rpc(request)
        self.assertEqual([frame.command for frame in retry], [17023, 14101])
        self.assertEqual(self._decode(17023, retry[0])["normal_items"], [
            {"id": 50002, "num": 99},
        ])
        retry_cursors = self._cursors(game)
        committed = self.plan._settings_store.snapshot()
        duplicate = ClientFrame(14100, 1, retry[-1].server_index, request.body, 8)
        with self.assertRaises(InitializationError) as caught:
            game._handle_extension_rpc(duplicate)
        self.assertEqual(caught.exception.code, "invalid-owned-rpc-request-index")
        self.assertEqual(self.plan._settings_store.snapshot(), committed)
        self.assertEqual(self._cursors(game), retry_cursors)

    def test_duplicate_unknown_and_overflow_gifts_fail_without_consuming_items(self):
        cases = (
            ([{"id": 50002, "num": 1}, {"id": 50002, "num": 1}], "favor-gift-items-invalid"),
            ([{"id": 59999, "num": 1}], "favor-gift-unsupported-item"),
            ([{"id": 50002, "num": 101}], "role-gift-inventory-insufficient"),
        )
        for items, code in cases:
            with self.subTest(code=code):
                game, frames = self.base._initialized_game()
                before = self.plan._settings_store.snapshot()
                cursors = self._cursors(game)
                with self.assertRaises(InitializationError) as caught:
                    self._request(
                        game, 14100, 1, frames[-1].server_index,
                        "p14_pb.cs_14100", {"archive_id": 1084, "gift_list": items},
                    )
                self.assertEqual(caught.exception.code, code)
                self.assertEqual(self.plan._settings_store.snapshot(), before)
                self.assertEqual(self._cursors(game), cursors)

        archive = next(
            row for row in self.plan._seed["records"]
            if row["command"] == 14009
        )["values"]["archives"]
        record = next(row for row in archive if row["archive_id"] == 1084)
        record["gift_list"] = [{"id": 50002, "num": 0xFFFFFFFF}]
        game, frames = self.base._initialized_game()
        before = self.plan._settings_store.snapshot()
        cursors = self._cursors(game)
        with self.assertRaises(InitializationError) as caught:
            self._request(
                game, 14100, 1, frames[-1].server_index,
                "p14_pb.cs_14100", {
                    "archive_id": 1084,
                    "gift_list": [{"id": 50002, "num": 1}],
                },
            )
        self.assertEqual(caught.exception.code, "favor-gift-count-overflow")
        self.assertEqual(self.plan._settings_store.snapshot(), before)
        self.assertEqual(self._cursors(game), cursors)

    def test_reopen_rejects_persisted_text_read_behind_projected_exp_gate(self):
        before_revision = self.plan._settings_store.snapshot()["revision"]
        self.plan._settings_store.commit_archive_texts(1084, [2])
        persisted = self.base.settings_path.read_bytes()
        self.assertEqual(self.plan._settings_store.snapshot()["revision"], before_revision + 1)

        self.plan.close()
        with self.assertRaises(InitializationError) as caught:
            self._open(self.config)
        self.assertEqual(caught.exception.code, "settings-store-state-invalid")
        self.assertEqual(self.base.settings_path.read_bytes(), persisted)


if __name__ == "__main__":
    unittest.main()
