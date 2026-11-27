from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h08_item_grants
from v5_server.business import h08_profile
from v5_server.business import h09_core_verification_data
from v5_server.business import h09_core_verification_grants as core_grants
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec

_NOW = 1_793_000_000
_UINT32_MAX = 0xFFFFFFFF
_SCHEMA_PATH = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
_AVATAR_IDS = frozenset({2200008, 2200009, 2200010, 2200116, 2200117, 2200118})


def _profile_field(item_id: int) -> str:
    return "icon_list" if item_id in _AVATAR_IDS else "icon_frame_list"


def _own() -> dict:
    return {"hero_info_list": [], "piece_list": [], "proposal_list": [],
            "archives": [], "favorites": []}


def _profile(**overrides) -> dict:
    result = {
        "icon_list": [],
        "icon_frame_list": [],
        "all_sticker_list": [],
        "all_background_list": [],
        "poster_background_list": [],
        "tag_info_list": [],
        "information_background_list": [],
        "all_foreground_list": [],
        "chat_bubble_list": [],
    }
    result.update(deepcopy(overrides))
    return result


def _values(*, profile: dict | None = None) -> dict:
    return {
        15009: {"currency_list": [
            {"id": item_id, "num": 0} for item_id in (1, 2, 60)
        ]},
        17009: {"material_list": [
            {"id": item_id, "num": 0} for item_id in (30091, 40414, 40415, 40603)
        ]},
        32009: deepcopy(_profile() if profile is None else profile),
    }


def _reward(item_id: int, num: int = 1) -> dict:
    return {"id": item_id, "num": num}


def _configured_item_ids() -> set[int]:
    result: set[int] = set()
    for cycle in range(17):
        for row in h09_core_verification_data.get_normal_rewards_for_cycle(cycle) or []:
            result.update(item_id for item_id, _num in row["reward"])
    for reward_id in h09_core_verification_data.CHALLENGE_REWARD_IDS:
        row = h09_core_verification_data.get_challenge_reward(reward_id)
        if row is not None:
            result.update(item_id for item_id, _num in row["reward"])
    for profile_id in h09_core_verification_data.MODE4_PROFILE_IDS:
        profile = h09_core_verification_data.get_mode4_profile(profile_id)
        for task in profile["tasks"].values():
            result.update(row["id"] for row in task["items"])
    return result


def _normal_items(result) -> list[dict]:
    return [row for command, message, payload in result.notifications
            if command == 17023 and message == "p17_pb.sc_17023"
            for row in payload.get("normal_items", [])]


def _minimum_message(codec: Codec, name: str, depth: int = 0) -> dict:
    if depth > 32:
        raise AssertionError("test schema message unexpectedly recurses")
    result = {}
    for field in codec.messages[name]:
        if field.label != "required":
            continue
        if field.ref is not None:
            result[field.name] = _minimum_message(codec, field.ref, depth + 1)
        elif field.type == "string":
            result[field.name] = ""
        elif field.type == "bytes":
            result[field.name] = b""
        elif field.type == "bool":
            result[field.name] = False
        elif field.type in {"float", "double"}:
            result[field.name] = 0.0
        else:
            result[field.name] = 0
    return result


class CoreVerificationGrantTests(unittest.TestCase):
    def test_config_getter_closure_and_timed_policy_are_pinned(self):
        expected_ids = {
            1, 2, 60, 2946, 2947, 2948, 2951, 2952, 2953,
            30091, 40414, 40415, 40603,
            2200008, 2200009, 2200010, 2200116, 2200117, 2200118,
        }
        self.assertEqual(_configured_item_ids(), expected_ids)
        self.assertEqual(core_grants.CORE_REWARD_ITEM_IDS, expected_ids)
        self.assertEqual(len(expected_ids), 19)

        avatar_ids = _AVATAR_IDS
        frame_ids = {2946, 2947, 2948, 2951, 2952, 2953}
        expected_days = {
            2200008: 56, 2200009: 56, 2200010: 56,
            2200116: 28, 2200117: 28, 2200118: 28,
            2946: 56, 2947: 56, 2948: 56,
            2951: 28, 2952: 28, 2953: 28,
        }
        self.assertEqual(dict(core_grants.TIMED_DURATION_DAYS), expected_days)
        for item_id in expected_days:
            expected_type = 11 if item_id in avatar_ids else 12
            self.assertIn(item_id, avatar_ids | frame_ids)
            self.assertEqual(h08_item_grants.ITEM_RULES[item_id]["type"], expected_type)
            self.assertFalse(h08_item_grants.ITEM_RULES[item_id]["time_configured"])
        self.assertEqual(
            core_grants.POLICY_SHA256,
            "833b1baf548dba28515bdc85aa898a8f8cf419a2cc212ef8cab5cbe1c25c70b5",
        )

    def test_all_core_items_route_and_nontimed_rewards_keep_generic_result(self):
        item_ids = _configured_item_ids()
        rewards = [_reward(item_id) for item_id in sorted(item_ids)]
        values, own = _values(), _own()
        original_own, original_values, original_rewards = (
            deepcopy(own), deepcopy(values), deepcopy(rewards),
        )
        generic_rewards = [row for row in rewards
                           if row["id"] not in core_grants.TIMED_DURATION_DAYS]
        generic = h08_item_grants.grant_rewards(
            own, values, generic_rewards, _NOW,
        )

        result = core_grants.grant_rewards(own, values, rewards, _NOW)

        self.assertIsInstance(result, h08_item_grants.GrantResult)
        self.assertEqual(result.own, generic.own)
        self.assertEqual(result.wallet_rewards, generic.wallet_rewards)
        self.assertEqual(result.wallet_sources, generic.wallet_sources)
        self.assertEqual(set(result.provider_updates), {32009})
        self.assertEqual(own, original_own)
        self.assertEqual(values, original_values)
        self.assertEqual(rewards, original_rewards)

        profile = result.provider_updates[32009]
        expected_notifications = [
            {"id": item_id, "num": 1,
             "time_valid": _NOW + core_grants.TIMED_DURATION_DAYS[item_id] * 86400}
            for item_id in sorted(core_grants.TIMED_DURATION_DAYS)
        ]
        self.assertEqual(_normal_items(result), expected_notifications)
        for item_id, days in core_grants.TIMED_DURATION_DAYS.items():
            field = _profile_field(item_id)
            row = next(row for row in profile[field] if row["id"] == item_id)
            self.assertEqual(row["lasted_time"], _NOW + days * 86400)
            self.assertEqual(row["obtain_time"], _NOW)

    def test_each_timed_item_expires_at_its_configured_absolute_deadline(self):
        for item_id, days in core_grants.TIMED_DURATION_DAYS.items():
            with self.subTest(item_id=item_id):
                field = _profile_field(item_id)
                result = core_grants.grant_rewards(
                    _own(), _values(), [_reward(item_id)], _NOW,
                )
                deadline = _NOW + days * 86400
                profile = result.provider_updates[32009]
                self.assertEqual(profile[field], [
                    {"id": item_id, "lasted_time": deadline, "obtain_time": _NOW},
                ])
                self.assertTrue(h08_profile._owned_asset(profile, field, item_id, deadline - 1))
                self.assertFalse(h08_profile._owned_asset(profile, field, item_id, deadline))
                self.assertEqual(_normal_items(result), [
                    {"id": item_id, "num": 1, "time_valid": deadline},
                ])

    def test_each_timed_item_renews_active_and_expired_rows_and_skips_permanent(self):
        for item_id, days in core_grants.TIMED_DURATION_DAYS.items():
            with self.subTest(item_id=item_id, case="active"):
                field = _profile_field(item_id)
                old_expiry = _NOW + 600
                old = {"id": item_id, "lasted_time": old_expiry,
                       "obtain_time": _NOW - 50, "custom_tag": "preserved"}
                values = _values(profile=_profile(**{field: [old]}))
                result = core_grants.grant_rewards(
                    _own(), values, [_reward(item_id, 2)], _NOW,
                )
                deadline = old_expiry + days * 86400 * 2
                updated = result.provider_updates[32009][field][0]
                self.assertEqual(updated, {
                    "id": item_id, "lasted_time": deadline,
                    "obtain_time": _NOW, "custom_tag": "preserved",
                })
                self.assertEqual(_normal_items(result), [
                    {"id": item_id, "num": 1, "time_valid": deadline},
                ])
                self.assertEqual(values[32009][field], [old])

            with self.subTest(item_id=item_id, case="expired"):
                field = _profile_field(item_id)
                old = {"id": item_id, "lasted_time": _NOW - 1,
                       "obtain_time": _NOW - 100}
                values = _values(profile=_profile(**{field: [old]}))
                result = core_grants.grant_rewards(
                    _own(), values, [_reward(item_id, 3)], _NOW,
                )
                deadline = _NOW + days * 86400 * 3
                self.assertEqual(result.provider_updates[32009][field][0], {
                    "id": item_id, "lasted_time": deadline, "obtain_time": _NOW,
                })

            with self.subTest(item_id=item_id, case="permanent"):
                field = _profile_field(item_id)
                permanent = {"id": item_id, "lasted_time": 0,
                             "obtain_time": _NOW - 100}
                values = _values(profile=_profile(**{field: [permanent]}))
                before = deepcopy(values)
                result = core_grants.grant_rewards(
                    _own(), values, [_reward(item_id, 5)], _NOW,
                )
                self.assertEqual(result.provider_updates, {})
                self.assertEqual(result.notifications, [])
                self.assertEqual(result.wallet_rewards, {})
                self.assertEqual(values, before)

    def test_duplicate_reward_rows_accumulate_without_quantity_clamping(self):
        item_id = 2946
        rewards = [_reward(item_id, 2), _reward(item_id, 3)]
        result = core_grants.grant_rewards(_own(), _values(), rewards, _NOW)
        deadline = _NOW + 56 * 86400 * 5
        self.assertEqual(result.provider_updates[32009]["icon_frame_list"], [
            {"id": item_id, "lasted_time": deadline, "obtain_time": _NOW},
        ])
        self.assertEqual(_normal_items(result), [
            {"id": item_id, "num": 1, "time_valid": deadline},
        ])

    def test_unknown_existing_profile_rows_are_preserved(self):
        unknown_icon = {"id": 3_999_999, "lasted_time": 0, "obtain_time": _NOW - 1}
        unknown_frame = {"id": 3_999_998, "lasted_time": _NOW + 500,
                         "obtain_time": _NOW - 2}
        profile = _profile(
            icon_list=[unknown_icon], icon_frame_list=[unknown_frame],
            all_sticker_list=[3_999_997],
        )
        values = _values(profile=profile)
        result = core_grants.grant_rewards(
            _own(), values, [_reward(2200116), _reward(2951)], _NOW,
        )
        updated = result.provider_updates[32009]
        self.assertEqual(updated["icon_list"][0], unknown_icon)
        self.assertEqual(updated["icon_frame_list"][0], unknown_frame)
        self.assertEqual(updated["all_sticker_list"], [3_999_997])

    def _assert_rejected_without_mutation(self, own, values, rewards, timestamp):
        before = deepcopy((own, values, rewards))
        with self.assertRaises(ValueError):
            core_grants.grant_rewards(own, values, rewards, timestamp)
        self.assertEqual((own, values, rewards), before)

    def test_overflow_and_invalid_inputs_reject_atomically(self):
        self._assert_rejected_without_mutation(
            _own(), _values(), [_reward(2200116)], _UINT32_MAX - 10,
        )
        self._assert_rejected_without_mutation(
            _own(), _values(), [_reward(2200008, _UINT32_MAX)], _NOW,
        )
        self._assert_rejected_without_mutation(
            _own(), _values(), [_reward(11066)], _NOW,
        )
        self._assert_rejected_without_mutation(
            _own(), _values(), [{"id": 2200008, "num": 1, "extra": True}], _NOW,
        )
        self._assert_rejected_without_mutation(
            _own(), _values(), [_reward(2200008, 0)], _NOW,
        )
        self._assert_rejected_without_mutation(
            _own(), _values(), (_reward(2200008),), _NOW,
        )
        self._assert_rejected_without_mutation(
            _own(), _values(), [_reward(2200008)], True,
        )
        self._assert_rejected_without_mutation(
            _own(), _values(), [_reward(2200008)], 0,
        )
        self._assert_rejected_without_mutation(
            [], _values(), [_reward(2200008)], _NOW,
        )
        self._assert_rejected_without_mutation(
            _own(), [], [_reward(2200008)], _NOW,
        )

    def test_duplicate_bad_and_future_ownership_rows_reject_without_mutation(self):
        item_id = 2200008
        valid_row = {"id": item_id, "lasted_time": _NOW + 10,
                     "obtain_time": _NOW - 1}
        duplicate_profile = _profile(icon_list=[valid_row, deepcopy(valid_row)])
        self._assert_rejected_without_mutation(
            _own(), _values(profile=duplicate_profile), [_reward(item_id)], _NOW,
        )

        duplicate_frame = {"id": 999_998, "lasted_time": _NOW + 10,
                           "obtain_time": _NOW - 1}
        duplicate_other_list = _profile(
            icon_frame_list=[duplicate_frame, deepcopy(duplicate_frame)],
        )
        self._assert_rejected_without_mutation(
            _own(), _values(profile=duplicate_other_list), [_reward(item_id)], _NOW,
        )

        future_profile = _profile(icon_list=[{
            "id": 999_999, "lasted_time": _NOW + 10, "obtain_time": _NOW + 1,
        }])
        self._assert_rejected_without_mutation(
            _own(), _values(profile=future_profile), [_reward(item_id)], _NOW,
        )

        bad_type_profile = _profile(icon_list=[{
            "id": 999_999, "lasted_time": True, "obtain_time": _NOW - 1,
        }])
        self._assert_rejected_without_mutation(
            _own(), _values(profile=bad_type_profile), [_reward(item_id)], _NOW,
        )

        bad_list_profile = _profile(icon_list={})
        self._assert_rejected_without_mutation(
            _own(), _values(profile=bad_list_profile), [_reward(item_id)], _NOW,
        )

        missing_provider = {15009: {"currency_list": []}, 17009: {"material_list": []}}
        self._assert_rejected_without_mutation(
            _own(), missing_provider, [_reward(item_id)], _NOW,
        )

    def test_wire_codec_accepts_absolute_expiry_and_omits_empty_repeated_fields(self):
        codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)
        unknown_icon = {"id": 3_999_999, "lasted_time": 0, "obtain_time": _NOW - 1}
        profile = _profile(icon_list=[unknown_icon], all_sticker_list=[3_999_997])
        result = core_grants.grant_rewards(
            _own(), _values(profile=profile), [_reward(2200008)], _NOW,
        )
        deadline = _NOW + 56 * 86400

        profile_message = _minimum_message(codec, "p32_pb.sc_32009")
        profile_message.update(result.provider_updates[32009])
        encoded_profile = codec.encode("p32_pb.sc_32009", profile_message)
        decoded_profile = codec.decode("p32_pb.sc_32009", encoded_profile)
        self.assertEqual(decoded_profile["icon_list"], [
            unknown_icon,
            {"id": 2200008, "lasted_time": deadline, "obtain_time": _NOW},
        ])
        self.assertEqual(decoded_profile["all_sticker_list"], [3_999_997])
        self.assertNotIn("icon_frame_list", decoded_profile)

        notification = _minimum_message(codec, "p17_pb.sc_17023")
        notification.update(result.notifications[0][2])
        encoded_notification = codec.encode("p17_pb.sc_17023", notification)
        decoded_notification = codec.decode("p17_pb.sc_17023", encoded_notification)
        self.assertEqual(decoded_notification["normal_items"], [
            {"id": 2200008, "num": 1, "time_valid": deadline},
        ])
        self.assertNotIn("equip_list", decoded_notification)


if __name__ == "__main__":
    unittest.main()
