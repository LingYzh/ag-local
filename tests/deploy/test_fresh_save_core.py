from __future__ import annotations

import copy
from datetime import datetime, timezone
from pathlib import Path
import unittest
from unittest.mock import patch

from tools.deploy.fresh_save import (
    CORE_POLICY,
    CORE_PRESET,
    build_core_fresh_save as build_core_export,
    build_modern_fresh_save as build_modern_export,
)
from v5_server.business.h07_account_snapshot import (
    FRESH_POLICY,
    FRESH_POLICY_V10,
    FRESH_POLICY_V11,
    FRESH_POLICY_V12,
    FRESH_PRESET,
    FRESH_PRESET_V8,
    FRESH_PRESET_V9,
    FRESH_PRESET_V10,
    FRESH_CORE_SOURCE_SHA256,
    InitializationError,
    OwnAccountPlan,
    build_core_fresh_save,
    build_modern_fresh_save,
    configured_fresh_policy,
    fresh_digest,
    fresh_encode,
)
from v5_server.business import h07_station_shop, h08_resource_battles
from v5_server.business.h07_station import Projector as StationProjector
from v5_server.business.h07_station_shop import ShopProjector
from v5_server.business.h07_station_rules import INVENTORY_ITEM_SOURCES


SCHEMA = (
    Path(__file__).resolve().parents[2]
    / "v5_server/artifacts/app307-resource321-static/schema.json"
).read_bytes()
CREATED = datetime(2026, 11, 16, 0, 0, 0, tzinfo=timezone.utc)
CREATED_TS = int(CREATED.timestamp())
RUNTIME_TS = CREATED_TS + 2 * 86400


def _plan(artifacts: dict, session: str) -> OwnAccountPlan:
    return OwnAccountPlan(
        SCHEMA,
        fresh_encode(artifacts["content"]),
        fresh_encode(artifacts["seed"]),
        fresh_encode(artifacts["plan"]),
        session_config_sha256=session,
        clock=lambda: RUNTIME_TS,
    )


def _record_values(artifacts: dict, command: int) -> dict:
    return next(row["values"] for row in artifacts["seed"]["records"]
                if row["command"] == command)


class CoreFreshSaveTests(unittest.TestCase):
    def test_old_defaults_and_v11_output_hashes_are_unchanged(self) -> None:
        self.assertIs(FRESH_PRESET, FRESH_PRESET_V8)
        self.assertIs(FRESH_POLICY, FRESH_POLICY_V10)
        self.assertEqual(
            fresh_digest(FRESH_PRESET_V8),
            "525a870ee932684cdb657a29d6bf4c1eb7737e05e56d4446cbef8734e7fad3a9",
        )
        self.assertEqual(
            fresh_digest(FRESH_POLICY_V10),
            "f0dd1de035c56c41511ebb367a636081de44e6458547c6c5c949fe98b005e18e",
        )
        self.assertEqual(fresh_digest(FRESH_PRESET_V9),
                         "f4d544caf6e126aae0913043214939825eb24899c086b9c58344dd28c40f50ab")
        self.assertEqual(fresh_digest(FRESH_POLICY_V11),
                         "69bd520882187d3949487af1d0583d3db8e39aefec2299426470bf23eb5e65b0")
        self.assertEqual(
            fresh_digest(build_modern_fresh_save("a" * 64, "Player", False, SCHEMA, now=CREATED)),
            "f09143ba26b545b8eb9550a39043012caf4dfb116215860c97243ee74e0b93d1",
        )
        self.assertEqual(
            fresh_digest(build_modern_fresh_save("c" * 64, "Player", True, SCHEMA, now=CREATED)),
            "f5645ed45b190aeed8e6ff4895239ef7a93b6227e8f36f4af2fa615d55eb95eb",
        )
        self.assertIs(build_modern_export, build_modern_fresh_save)

    def test_exact_v12_pair_and_factory_round_trip_both_branches(self) -> None:
        self.assertIs(CORE_PRESET, FRESH_PRESET_V10)
        self.assertIs(CORE_POLICY, FRESH_POLICY_V12)
        self.assertIs(build_core_export, build_core_fresh_save)
        self.assertEqual(FRESH_PRESET_V10["format_version"], 10)
        self.assertEqual(FRESH_POLICY_V12["format_version"], 12)
        self.assertEqual(fresh_digest(FRESH_PRESET_V10),
                         "4be54b04cb98f77460913d0937ab5c148da7ed8c8a4d2a387f38bc845122c8d7")
        self.assertEqual(fresh_digest(FRESH_POLICY_V12),
                         "ea9f3739a0c9784e0855a1051f17dd6d2933ae631e1d675bb76f5e94e4791cd6")
        self.assertEqual(FRESH_CORE_SOURCE_SHA256, {
            "apc_admin_cat_explore_service.py":
                "d58bd00ab81b91598ca68ac9a339a2213250a10a5a4fd818a978886a2f069ee2",
            "apc_stage_service.py":
                "9c680dba9a03cefe55a3b4fc01f9e725601775436ca28d37bcfa558787a2c9c0",
            "p15_pb.lua": "a63577c203940649febb784b2d2ac330ecd01faaa46e0e09e254951f93b4632b",
            "p25_pb.lua": "4517b600d7fb8af12c23bc538a12f6c60341b3bf3f3c893449e246072f9aa550",
            "p67_pb.lua": "3595559922affd8e50975feb64a6f214d622ccae0a63e353af14dfa8f5cfde80",
            "local_station_rules": "a62fb8145159e03261c1385dd923f871e96a34da3a76b93ba11c78b9f5216c24",
            "local_resource_battle_rules": "dda032992ab2959341e0bebb34fd03f338971ef500cd328e5cd6732907975e78",
            "local_station_shop_rules": "3c1ffc92a22e0e331d65903a56ca9c854ed03b4b1a54f8ffd7d622008a97fa93",
        })
        self.assertEqual(FRESH_PRESET_V10["core_fresh_source_sha256"], FRESH_CORE_SOURCE_SHA256)
        self.assertEqual(FRESH_POLICY_V12["core_fresh_source_sha256"], FRESH_CORE_SOURCE_SHA256)

        expected_hashes = {
            False: "e64e5f5396c477835918dc3ab01dc1c2ae9491837fd80fc7abac2afd4f122a32",
            True: "5e7857eac9622980be20747fe1f8ecb3ecd6dc91df0f5c5e537252e6f6537bdc",
        }
        for skip in (False, True):
            session = "c" * 64 if skip else "a" * 64
            artifacts = build_core_fresh_save(session, "Player", skip, SCHEMA, now=CREATED)
            self.assertEqual(fresh_digest(artifacts), expected_hashes[skip])
            plan = _plan(artifacts, session)
            plan.configure_navigation(fresh_encode(artifacts["navigation"]),
                                       fresh_digest(artifacts["navigation"]))
            plan.configure_progression(fresh_encode(artifacts["progression"]),
                                       fresh_digest(artifacts["progression"]))

            commands = [row["command"] for row in artifacts["seed"]["records"]]
            self.assertEqual(commands[0], 10503)
            self.assertEqual(commands[-1], 10201)
            self.assertEqual([command for command in commands if command in (25009, 67001)],
                             [25009, 67001])
            self.assertEqual(plan._items[0], (10503, "clock", "p10_pb.sc_10503"))
            self.assertEqual(plan._items[-1][1], "clock")

            clock = _record_values(artifacts, 10503)
            self.assertEqual(clock["timestamp"], CREATED_TS)
            self.assertEqual(_record_values(artifacts, 15009)["last_fatigue_recover_time"], CREATED_TS)
            seed_clock = next(row["values"] for row in plan._seed["records"]
                              if row["command"] == 10503)
            self.assertEqual(seed_clock["timestamp"], CREATED_TS)
            runtime_values = plan._provider_values(RUNTIME_TS)
            self.assertEqual(runtime_values[0]["timestamp"], RUNTIME_TS)
            self.assertEqual(runtime_values[-1]["timestamp"], RUNTIME_TS)
            wire_bodies = plan._encode_provider_bodies(RUNTIME_TS)
            wire_clock = plan._codec.decode("p10_pb.sc_10503", wire_bodies[0])
            self.assertEqual(wire_clock["timestamp"], RUNTIME_TS)
            self.assertEqual(seed_clock["timestamp"], CREATED_TS)
            station_clock = StationProjector({
                10503: seed_clock,
                15009: _record_values(artifacts, 15009),
                67001: _record_values(artifacts, 67001),
            })
            self.assertEqual(station_clock._last_timestamp, CREATED_TS)

            resource = _record_values(artifacts, 25009)
            self.assertEqual(resource, {"daily_battle_list": []})
            station = _record_values(artifacts, 67001)
            self.assertEqual(station, {
                "mimir": [{"mimir_id": 10001, "skill": [
                    {"skill_id": 10001, "skill_level": 1},
                ]}],
                "explore_queue": [],
                "weekly_time": 0,
                "daily_time": 0,
                "weekly_reward_state": 0,
                "weekly_scene_open": 0,
                "total_explore_c": 0,
            })
            currency_rows = _record_values(artifacts, 15009)["currency_list"]
            for item_id in (53, 54, 55, 56):
                rows = [row for row in currency_rows if row["id"] == item_id]
                self.assertEqual(rows, [{"id": item_id, "num": 0}])
                self.assertEqual(INVENTORY_ITEM_SOURCES[item_id], 15009)

            baseline = build_modern_fresh_save(session, "Player", skip, SCHEMA, now=CREATED)
            old_records = {row["command"]: row["values"] for row in baseline["seed"]["records"]}
            core_records = {row["command"]: row["values"] for row in artifacts["seed"]["records"]}
            monthly_boundary = h07_station_shop._next_monthly_boundary(CREATED_TS)
            self.assertEqual(core_records[20009], _expected_core_shop_baseline(
                old_records[20009], monthly_boundary,
            ))
            shop_clock = ShopProjector({
                10503: seed_clock,
                20009: copy.deepcopy(core_records[20009]),
            })
            shop_clock.advance(CREATED_TS)
            self.assertEqual(shop_clock.values()[20009], core_records[20009])
            shop_clock.advance(monthly_boundary)
            later_boundary = h07_station_shop._next_monthly_boundary(monthly_boundary)
            self.assertEqual(shop_clock.values()[20009], _expected_core_shop_baseline(
                core_records[20009], later_boundary,
            ))
            _assert_shop_cycle_state(
                self, shop_clock.values()[20009], later_boundary,
            )
            self.assertEqual([command for command in commands if command not in (25009, 67001)],
                             [row["command"] for row in baseline["seed"]["records"]])
            for command, value in old_records.items():
                if command == 10503:
                    continue
                if command == 15009:
                    without_core_currencies = [row for row in core_records[command]["currency_list"]
                                               if row["id"] not in (53, 54, 55, 56)]
                    self.assertEqual(fresh_encode(without_core_currencies),
                                     fresh_encode(value["currency_list"]))
                    self.assertEqual(core_records[command]["last_fatigue_recover_time"],
                                     value["last_fatigue_recover_time"])
                    continue
                if command == 20009:
                    self.assertEqual(core_records[command], _expected_core_shop_baseline(
                        value, monthly_boundary,
                    ))
                    continue
                self.assertEqual(fresh_encode(core_records[command]), fresh_encode(value))

            # The empty new-account resource provider leaves original level and
            # prerequisite checks in control of eligibility.
            resource_values = {row["command"]: row["values"]
                               for row in artifacts["seed"]["records"]}
            self.assertEqual(h08_resource_battles.entry_allowed(resource_values, 2010101), skip)
            self.assertFalse(h08_resource_battles.entry_allowed(resource_values, 2010102))
            self.assertEqual(_record_values(artifacts, 23009)["total_exp"], 0 if not skip else
                             _record_values(baseline, 23009)["total_exp"])
            self.assertEqual(commands.count(25009), 1)
            self.assertEqual(core_records[59011], old_records[59011])

    def test_v12_artifacts_reject_policy_preset_and_provider_changes(self) -> None:
        session = "e" * 64
        artifacts = build_core_fresh_save(session, "Player", False, SCHEMA, now=CREATED)
        for mutate in (
            lambda seed: seed.__setitem__("initialization_policy_sha256", fresh_digest(FRESH_POLICY_V11)),
            lambda seed: seed.__setitem__("initialization_policy_sha256", "0" * 64),
            lambda seed: seed.__setitem__("preset_sha256", fresh_digest(FRESH_PRESET_V9)),
            lambda seed: next(row for row in seed["records"] if row["command"] == 67001)
                ["values"]["mimir"].clear(),
            lambda seed: next(row for row in seed["records"] if row["command"] == 25009)
                ["values"].clear(),
            lambda seed: next(row for row in seed["records"] if row["command"] == 15009)
                ["values"]["currency_list"].pop(1),
        ):
            changed = copy.deepcopy(artifacts)
            mutate(changed["seed"])
            with self.subTest(change=mutate), self.assertRaises(InitializationError):
                _plan(changed, session)

        self.assertIs(configured_fresh_policy({
            "initialization_policy_sha256": fresh_digest(FRESH_POLICY_V12),
        }), FRESH_POLICY_V12)
        self.assertIsNone(configured_fresh_policy({
            "initialization_policy_sha256": "0" * 64,
        }))

    def test_core_factory_fails_closed_when_local_pins_disagree(self) -> None:
        from v5_server.business import h07_station_rules
        with patch.object(h07_station_rules, "RULES_SHA256", "0" * 64):
            with self.assertRaisesRegex(ValueError, "fresh core local rules mismatch"):
                build_core_fresh_save("f" * 64, "Player", False, SCHEMA, now=CREATED)
        with patch.object(h07_station_shop, "RULES_SHA256", "0" * 64):
            with self.assertRaisesRegex(ValueError, "fresh core local rules mismatch"):
                build_core_fresh_save("f" * 64, "Player", False, SCHEMA, now=CREATED)


def _shop_rule_table(shop_id: int):
    if shop_id == h07_station_shop._SHOP_ID:
        return h07_station_shop.SHOP_RULES
    if shop_id == h07_station_shop._GENERAL_SHOP_ID:
        return h07_station_shop.GENERAL_SHOP_RULES
    if shop_id == h07_station_shop._FIXED_SHOP_ID:
        return h07_station_shop.FIXED_SHOP_RULES
    return None


def _expected_core_shop_baseline(provider: dict, boundary: int) -> dict:
    expected = copy.deepcopy(provider)
    for shop in expected["shop_item_list"]:
        rules = _shop_rule_table(shop["shop_id"])
        if rules is None:
            continue
        for row in shop["goods_list"]:
            rule = rules.get(row["goods_id"])
            if rule is not None and rule["refresh_cycle"] == 2:
                row["next_refresh_timestamp"] = boundary
    return expected


def _assert_shop_cycle_state(test: unittest.TestCase, provider: dict,
                             expected_boundary: int) -> None:
    for shop in provider["shop_item_list"]:
        rules = _shop_rule_table(shop["shop_id"])
        if rules is None:
            continue
        for row in shop["goods_list"]:
            rule = rules.get(row["goods_id"])
            if rule is not None and rule["refresh_cycle"] == 2:
                test.assertEqual(row["next_refresh_timestamp"], expected_boundary)
                test.assertEqual(row["buy_times"], 0)


if __name__ == "__main__":
    unittest.main()
