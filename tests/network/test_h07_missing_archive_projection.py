from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
for directory in (ROOT, ROOT / "tests/network"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import test_h07_continuous_rewards_rpc as fixtures
from v5_server.business.h07_account_snapshot import InitializationError
from v5_server.business.h07_role_transactions import RULES_SHA256
from v5_server.network.framing import ClientFrame


def _json_bytes(value):
    return json.dumps(value, separators=(",", ":"), allow_nan=False).encode("utf-8")


class H07MissingArchiveProjectionTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.H07ContinuousRewardsRpcTests("runTest")
        try:
            self.fixture.setUp()
        except BaseException:
            base = getattr(self.fixture, "base", None)
            if base is not None:
                base.doCleanups()
            raise
        self.addCleanup(self.fixture.doCleanups)
        self.base = self.fixture.base
        self.base.plan.close()

        values = {
            row["command"]: row["values"]
            for row in self.base.fixture.seed["records"]
        }
        own = values[14009]
        hero = next(
            row for row in own["hero_info_list"]
            if row["hero_base_info"]["id"] == 1084
        )
        self.assertEqual(hero["unlock"], 1)
        own["archives"] = [
            row for row in own["archives"] if row["archive_id"] != 1084
        ]
        self.assertFalse(any(row["archive_id"] == 1084 for row in own["archives"]))
        materials = values[17009]["material_list"]
        gift = next((row for row in materials if row["id"] == 50002), None)
        if gift is None:
            materials.append({"id": 50002, "num": 10})
        else:
            gift["num"] = 10

        self.seed_before = deepcopy(self.base.fixture.seed)
        self.seed_raw_before = _json_bytes(self.base.fixture.seed)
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
            plan.configure_settings(_json_bytes(config))
        except BaseException:
            plan.close()
            raise
        fixture.plan = plan
        return plan

    def _request(self, command, index, ack, message, values):
        return self.game.handle(ClientFrame(
            command, index, ack, self.base.codec.encode(message, values), 8,
        ))

    def _decode(self, command, frame):
        return self.base.codec.decode(f"p{command // 1000}_pb.sc_{command}", frame.body)

    def _provider_values(self):
        return {
            row[0]: value for row, value in zip(
                self.plan._items,
                self.plan._provider_values(self.plan._now()),
                strict=True,
            )
        }

    def _archive_from_provider(self, values):
        return next(row for row in values[14009]["archives"] if row["archive_id"] == 1084)

    def _assert_seed_unchanged(self):
        self.assertEqual(self.base.fixture.seed, self.seed_before)
        self.assertEqual(_json_bytes(self.base.fixture.seed), self.seed_raw_before)
        self.assertEqual(self.plan._seed["records"], self.seed_before["records"])
        self.assertEqual(
            self.plan._settings_binding["seed_sha256"],
            hashlib.sha256(self.seed_raw_before).hexdigest(),
        )

    def test_missing_owned_archive_flows_through_gift_text_story_and_reopen(self):
        initial_own = self._decode(14009, next(
            frame for frame in self.frames if frame.command == 14009
        ))
        initial_archive = next(
            row for row in initial_own["archives"] if row["archive_id"] == 1084
        )
        self.assertEqual(initial_archive["exp"], 0)
        self.assertEqual(initial_archive["selected_picture"], {"type": 0, "id": 0})
        self.assertEqual(initial_archive.get("gift_list", []), [])
        self.assertEqual(self.plan._progression_catalog.story(210840101)["archive_id"], 1084)
        self.assertIn(1084, self.plan._archive_ids)

        initial_ack = self.frames[-1].server_index
        settings_before_rejection = self.plan._settings_store.snapshot()
        rejected_story = self._request(
            12002, 1, initial_ack, "p12_pb.cs_12002", {"story_id": 210840101},
        )
        self.assertEqual(
            [(frame.command, frame.index, frame.server_index) for frame in rejected_story],
            [(12003, 1, initial_ack + 1)],
        )
        self.assertEqual(self._decode(12003, rejected_story[0]), {"result": 2})
        self.assertEqual(self.game.events[-1].code, "business_operation_rejected")
        self.assertEqual(self.game.state, "initialized")
        self.assertEqual((self.game._last_request_index, self.game._last_ack), (1, initial_ack))
        self.assertEqual(self.plan._settings_store.snapshot(), settings_before_rejection)

        self.game, self.frames = self.base._initialized_game()
        initial_ack = self.frames[-1].server_index
        gift = self._request(
            14100, 1, initial_ack, "p14_pb.cs_14100", {
                "archive_id": 1084,
                "gift_list": [{"id": 50002, "num": 10}],
            },
        )
        self.assertEqual([frame.command for frame in gift], [17023, 14101])
        self.assertEqual(self._decode(17023, gift[0]), {
            "normal_items": [{"id": 50002, "num": 0}],
        })
        self.assertEqual(self._decode(14101, gift[-1]), {"result": 0})

        after_gift = self._provider_values()
        archive = self._archive_from_provider(after_gift)
        self.assertEqual((archive["exp"], archive["gift_list"]), (100, [{"id": 50002, "num": 10}]))
        self.assertEqual(archive["selected_picture"], {"type": 0, "id": 0})
        materials = {row["id"]: row["num"] for row in after_gift[17009]["material_list"]}
        self.assertEqual(materials[50002], 0)

        text = self._request(
            14102, 2, gift[-1].server_index, "p14_pb.cs_14102",
            {"archive_id": 1084, "text_list": [1]},
        )
        self.assertEqual([frame.command for frame in text], [14103])
        self.assertEqual(self._decode(14103, text[-1]), {"result": 0})
        self.assertEqual(
            self.plan._settings_store.snapshot()["archive_text_reads"]["1084"], [1],
        )

        story = self._request(
            12002, 3, text[-1].server_index, "p12_pb.cs_12002", {"story_id": 210840101},
        )
        self.assertEqual(story[-1].command, 12003)
        self.assertEqual(self._decode(12003, story[-1]), {"result": 0})
        self.assertIn(210840101, self.plan._settings_store.snapshot()["story_completions"])

        projected = self._provider_values()
        projected_archive = self._archive_from_provider(projected)
        self.assertEqual(projected_archive["exp"], 100)
        self.assertEqual(projected_archive["selected_picture"], {"type": 0, "id": 0})
        self.assertIn(210840101, projected_archive["video_list"])
        saved_bytes = self.base.settings_path.read_bytes()
        self._assert_seed_unchanged()

        self.plan.close()
        self.plan = self._open(self.config)
        self.game, reopened_frames = self.base._initialized_game()
        self.assertEqual(self._provider_values(), projected)
        reopened_own = self._decode(14009, next(
            frame for frame in reopened_frames if frame.command == 14009
        ))
        reopened_archive = next(
            row for row in reopened_own["archives"] if row["archive_id"] == 1084
        )
        self.assertEqual(reopened_archive["archive_id"], 1084)
        self.assertEqual(reopened_archive["exp"], 100)
        self.assertEqual(reopened_archive["selected_picture"], {"type": 0, "id": 0})
        self.assertEqual(reopened_archive.get("hero_story_list", []), [])
        self.assertEqual(reopened_archive.get("super_heart_link_list", []), [])
        self.assertEqual(reopened_archive["video_list"], [210840101])
        self.assertEqual(self.base.settings_path.read_bytes(), saved_bytes)
        self._assert_seed_unchanged()

    def test_unowned_canonical_and_owned_form_alias_remain_rejected(self):
        before_settings = self.plan._settings_store.snapshot()
        for target_id in (1053, 1184):
            with self.subTest(target_id=target_id):
                game, frames = self.base._initialized_game()
                initial_ack = frames[-1].server_index
                before_cursors = (
                    game._last_request_index,
                    game._last_ack,
                    game._highest_server_index,
                    game._next_server_index,
                )
                with self.assertRaises(InitializationError) as caught:
                    game.handle(ClientFrame(
                        14100, 1, initial_ack, self.base.codec.encode("p14_pb.cs_14100", {
                            "archive_id": target_id,
                            "gift_list": [{"id": 50002, "num": 1}],
                        }), 8,
                    ))
                self.assertEqual(caught.exception.code, "role-transaction-archive-not-owned")
                self.assertEqual(self.plan._settings_store.snapshot(), before_settings)
                self.assertEqual((
                    game._last_request_index,
                    game._last_ack,
                    game._highest_server_index,
                    game._next_server_index,
                ), before_cursors)
        self.assertFalse(any(
            row["archive_id"] == 1053
            for row in self._provider_values()[14009]["archives"]
        ))
        self._assert_seed_unchanged()


if __name__ == "__main__":
    unittest.main()
