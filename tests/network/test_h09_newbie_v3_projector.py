from __future__ import annotations

from copy import deepcopy
import json
import unittest

from v5_server.business import h07_hero_fragment_exchange as hero_fragments
from v5_server.business import h08_hero_choice_rules
from v5_server.business import h08_item_grants
from v5_server.business import h09_newbie_v3_data as data
from v5_server.business import h09_newbie_v3_projector as projector_module


_NOW = 1_793_000_000
_SAVE_ID = "3b241101-e2bb-4255-8caf-4136c566a962"
_UID_EXISTING = 7001
_UID_NEW = 9001


def _own() -> dict:
    return {
        "hero_info_list": [],
        "piece_list": [],
        "proposal_list": [],
        "archives": [],
        "favorites": [],
    }


def _context(**overrides) -> dict:
    result = {
        "version": 1,
        "save_id": _SAVE_ID,
        "receipt_signs": [],
        "receipt_levels": [],
        "receipt_points": [],
        "main_claimed_ids": [],
        "curriculum_claimed_ids": [],
        "offer_claimed_ids": [],
        "user_level": 1,
        "activation_stage": data.UNLOCK_STAGE_ID,
    }
    result.update(overrides)
    return result


def _values(**context_overrides) -> dict:
    return {
        -72: {"version": 1, "fresh": True},
        -73: _context(**context_overrides),
        10503: {"timestamp": _NOW},
        12009: {"hero_num": 57},
        13009: {"equip_list": []},
        15009: {"currency_list": [{"id": 5, "num": 3}]},
        17009: {"material_list": []},
        32009: {
            "icon_list": [],
            "icon_frame_list": [],
            "all_sticker_list": [],
            "all_background_list": [],
            "poster_background_list": [],
            "tag_info_list": [],
            "information_background_list": [],
            "all_foreground_list": [],
            "chat_bubble_list": [],
        },
        46011: {"servant_list": [{
            "uid": _UID_EXISTING,
            "id": 2540999,
            "stage": 1,
            "is_locked": 0,
        }]},
        58001: {"furnitures": []},
    }


def _wallet() -> tuple[dict[int, int], dict[int, int]]:
    return {5: 3}, {5: 15009}


def _activate(projector, own, values, balances, sources, now=_NOW) -> None:
    intent = projector_module.make_intent(
        projector, projector_module.ACTION_ACTIVATE,
        {"stage_id": data.UNLOCK_STAGE_ID}, now,
        own, values, balances, sources,
    )
    projector.apply(intent, own, values, balances, sources)


def _apply_sign(projector, own, values, balances, sources, now: int) -> list[dict[str, int]]:
    intent = projector_module.make_intent(
        projector, projector_module.ACTION_CLAIM_SIGN, {}, now,
        own, values, balances, sources,
    )
    items = projector.apply(intent, own, values, balances, sources)
    # The role owner commits only updates emitted by the current transaction.
    values.update(deepcopy(projector._provider_updates))
    signs = intent["request"]["context"]["receipt_signs"]
    ordinal = projector._effects["sign_receipts"][0]
    values[-73]["receipt_signs"] = sorted(set([*signs, ordinal]))
    return items


class H09NewbieV3ProjectorTests(unittest.TestCase):
    def test_shared_renderer_mutates_output_map_and_preserves_seed_and_asset_owner(self):
        from v5_server.business.h07_gear_rpc import replay_provider_values
        own, values = _own(), _values()
        balances, sources = _wallet()
        projected = projector_module.Projector(values)
        _activate(projected, own, values, balances, sources)
        original = deepcopy(values)
        rendered = replay_provider_values(values, {projector_module.REPLAY_KEY: projected})
        self.assertEqual(rendered[59011]['trigger_time'], _NOW)
        self.assertEqual(values, original)
        _apply_sign(projected, own, values, balances, sources, _NOW)
        later_profile = dict(values[32009], sign='later original profile owner')
        output = {32009: later_profile}
        self.assertIs(projected.render_into(output), output)
        self.assertEqual(output[59011]['newbie_sign']['now_sign_times'], 1)
        self.assertIs(output[32009], later_profile)
        self.assertNotIn(46011, output)

    def test_first_hero_preview_is_detached_and_apply_commits_own_once(self) -> None:
        own, values = _own(), _values()
        balances, sources = _wallet()
        projector = projector_module.Projector(values)
        _activate(projector, own, values, balances, sources)

        before_own = deepcopy(own)
        before_values = deepcopy(values)
        intent = projector_module.make_intent(
            projector, projector_module.ACTION_CLAIM_SIGN, {}, _NOW + 10,
            own, values, balances, sources,
        )
        next_projector, next_balances, next_sources = projector.preview(
            intent, own, values, balances, sources,
        )

        self.assertEqual(own, before_own)
        self.assertEqual(values, before_values)
        self.assertEqual((balances, sources), _wallet())
        self.assertEqual(projector._effects["action"], "activate")
        self.assertEqual(next_projector.private_response_dto()["effects"]["items"], [
            {"id": 1037, "num": 1},
        ])
        self.assertEqual(next_balances, balances)
        self.assertEqual(next_sources, sources)
        self.assertEqual(projector.apply(intent, own, values, balances, sources), [
            {"id": 1037, "num": 1},
        ])
        hero = next(row for row in own["hero_info_list"]
                    if row["hero_base_info"]["id"] == 1037)
        self.assertEqual(hero["unlock"], 1)
        self.assertIn((14007, "p14_pb.sc_14007", {"hero": hero}),
                      projector._effects["notifications"])
        self.assertIn((17023, "p17_pb.sc_17023", {
            "normal_items": [{"id": 1037, "num": 1}],
        }), projector._effects["notifications"])
        self.assertIn(32009, projector._provider_updates)

    def test_duplicate_hero_returns_fragment_delta_without_fake_hero_update(self) -> None:
        own = _own()
        own["hero_info_list"] = [{"hero_base_info": {"id": 1037}, "unlock": 1}]
        own["piece_list"] = [{"id": 1037, "num": 7}]
        values = _values()
        balances, sources = _wallet()
        projector = projector_module.Projector(values)
        _activate(projector, own, values, balances, sources)
        values[-73]["receipt_signs"] = []

        intent = projector_module.make_intent(
            projector, projector_module.ACTION_CLAIM_SIGN, {}, _NOW + 1,
            own, values, balances, sources,
        )
        items = projector.apply(intent, own, values, balances, sources)

        self.assertEqual(items, [{"id": 11037, "num": 18}])
        self.assertEqual(own["piece_list"], [{"id": 1037, "num": 25}])
        self.assertFalse(any(note[0] == 14007 for note in projector._effects["notifications"]))
        self.assertNotIn(32009, projector._provider_updates)
        self.assertEqual(projector._effects["response"]["reward_list"], items)

    def test_profile_updates_merge_across_distinct_hero_claims(self) -> None:
        own, values = _own(), _values()
        balances, sources = _wallet()
        projector = projector_module.Projector(values)
        _activate(projector, own, values, balances, sources)

        self.assertEqual(_apply_sign(projector, own, values, balances, sources, _NOW + 1),
                         [{"id": 1037, "num": 1}])
        self.assertEqual(_apply_sign(projector, own, values, balances, sources, _NOW + 86401),
                         [{"id": 5, "num": 10}])
        self.assertNotIn(32009, projector._provider_updates)
        self.assertEqual(_apply_sign(projector, own, values, balances, sources, _NOW + 2 * 86401),
                         [{"id": 5, "num": 10}])
        self.assertEqual(_apply_sign(projector, own, values, balances, sources, _NOW + 3 * 86401),
                         [{"id": 11037, "num": 18}])
        self.assertEqual(_apply_sign(projector, own, values, balances, sources, _NOW + 4 * 86401),
                         [{"id": 1011, "num": 1}])

        icon_ids = {row["id"] for row in values[32009]["icon_list"]}
        self.assertEqual(icon_ids, {
            h08_hero_choice_rules.DEFAULT_PORTRAITS[1037],
            h08_hero_choice_rules.DEFAULT_PORTRAITS[1011],
        })
        self.assertEqual(balances[5], 23)
        self.assertEqual(
            {row["id"] for row in projector._provider_updates[32009]["icon_list"]},
            {
                h08_hero_choice_rules.DEFAULT_PORTRAITS[1037],
                h08_hero_choice_rules.DEFAULT_PORTRAITS[1011],
            },
        )
        self.assertEqual(len(own["hero_info_list"]), 2)
        self.assertEqual(projector._effects["items"], [{"id": 1011, "num": 1}])

    def test_level_60_rejects_used_uid_and_grants_with_original_large_owner_bound(self) -> None:
        values = _values(user_level=60)
        values[46011]["servant_list"] = [
            {"uid": uid, "id": 2540999, "stage": 1, "is_locked": 0}
            for uid in range(1, 2201)
        ]
        encoded_owner = json.dumps(values[46011], separators=(",", ":")).encode("ascii")
        self.assertGreater(len(encoded_owner), projector_module.MAX_STATE_BYTES)
        self.assertLessEqual(len(encoded_owner), projector_module.MAX_ASSET_BYTES)
        own = _own()
        balances, sources = _wallet()
        projector = projector_module.Projector(values)
        _activate(projector, own, values, balances, sources)

        before_own, before_values = deepcopy(own), deepcopy(values)
        with self.assertRaises(ValueError):
            projector_module.make_intent(
                projector, projector_module.ACTION_CLAIM_LEVEL,
                {"level": 60, "servant_uids": [1]}, _NOW + 10,
                own, values, balances, sources,
            )
        self.assertEqual(own, before_own)
        self.assertEqual(values, before_values)

        intent = projector_module.make_intent(
            projector, projector_module.ACTION_CLAIM_LEVEL,
            {"level": 60, "servant_uids": [_UID_NEW]}, _NOW + 10,
            own, values, balances, sources,
        )
        self.assertEqual(projector.apply(intent, own, values, balances, sources), [
            {"id": 2540999, "num": 1},
        ])
        updated_servants = projector._provider_updates[46011]["servant_list"]
        self.assertEqual(updated_servants[-1], {
            "uid": _UID_NEW, "id": 2540999, "stage": 1, "is_locked": 0,
        })
        self.assertEqual(len(updated_servants), 2201)

    def test_progress_uses_claimed_task_ids_and_receipts_are_permanent(self) -> None:
        values = _values()
        own = _own()
        balances, sources = _wallet()
        projector = projector_module.Projector(values)
        _activate(projector, own, values, balances, sources)

        with self.assertRaises(ValueError):
            projector_module.make_intent(
                projector, projector_module.ACTION_CLAIM_PROGRESS, {"id": 1}, _NOW + 1,
                own, values, balances, sources,
            )
        main_ids = sorted(data.MAIN_TASK_IDS)
        curriculum_ids = sorted(data.CURRICULUM_TASK_IDS)
        values[-73]["main_claimed_ids"] = main_ids
        values[-73]["curriculum_claimed_ids"] = curriculum_ids
        intent = projector_module.make_intent(
            projector, projector_module.ACTION_CLAIM_PROGRESS, {"id": 1}, _NOW + 1,
            own, values, balances, sources,
        )
        self.assertEqual(projector.apply(intent, own, values, balances, sources),
                         data.get_progress_reward(1))
        self.assertEqual(own["piece_list"], [{"id": 1039, "num": 18}])
        self.assertEqual(balances, {5: 3})
        self.assertEqual(sources, {5: 15009})

        values[-73]["receipt_points"] = [1]
        with self.assertRaises(ValueError):
            projector_module.make_intent(
                projector, projector_module.ACTION_CLAIM_PROGRESS, {"id": 1}, _NOW + 2,
                own, values, balances, sources,
            )

    def test_frozen_context_and_intent_hashes_fail_closed(self) -> None:
        own, values = _own(), _values()
        balances, sources = _wallet()
        projector = projector_module.Projector(values)
        _activate(projector, own, values, balances, sources)
        intent = projector_module.make_intent(
            projector, projector_module.ACTION_CLAIM_SIGN, {}, _NOW + 1,
            own, values, balances, sources,
        )
        changed_intent = deepcopy(intent)
        changed_intent["items"][0]["num"] = True
        changed_hash = deepcopy(intent)
        changed_hash["request"]["after_sha256"] = "0" * 64
        changed_context = deepcopy(intent)
        changed_context["request"]["context"]["user_level"] = True
        before_own, before_balances, before_sources = (
            deepcopy(own), deepcopy(balances), deepcopy(sources),
        )
        for bad_intent in (changed_intent, changed_hash, changed_context):
            with self.subTest(request=bad_intent["request"]):
                with self.assertRaises(ValueError):
                    projector.preview(bad_intent, own, values, balances, sources)
        self.assertEqual((own, balances, sources),
                         (before_own, before_balances, before_sources))

        response = projector.private_response_dto()
        self.assertEqual(set(response), {"effects", "changed", "state"})
        response["effects"]["action"] = "graduate"
        self.assertEqual(projector.private_response_dto()["effects"]["action"], "activate")
        state = projector.private_state_dto()
        state["revision"] = 999
        self.assertNotEqual(projector.private_state_dto()["revision"], 999)
        projector._effects["action"] = "graduate"
        with self.assertRaises(ValueError):
            projector.validate_current()

    def test_live_owned_provider_version_tampering_rejects_replay(self) -> None:
        own, values = _own(), _values()
        balances, sources = _wallet()
        projector = projector_module.Projector(values)
        _activate(projector, own, values, balances, sources)
        intent = projector_module.make_intent(
            projector, projector_module.ACTION_CLAIM_SIGN, {}, _NOW + 1,
            own, values, balances, sources,
        )
        values[59011] = {
            "completed_time": 0,
            "max_phase": 1,
            "version_id": 2,
        }
        before_own, before_balances, before_sources = (
            deepcopy(own), deepcopy(balances), deepcopy(sources),
        )
        with self.assertRaises(ValueError):
            projector.preview(intent, own, values, balances, sources)
        self.assertEqual((own, balances, sources),
                         (before_own, before_balances, before_sources))

    def test_replay_uses_frozen_receipts_and_only_binds_live_save_identity(self) -> None:
        own, values = _own(), _values()
        balances, sources = _wallet()
        projector = projector_module.Projector(values)
        _activate(projector, own, values, balances, sources)
        intent = projector_module.make_intent(
            projector, projector_module.ACTION_CLAIM_SIGN, {}, _NOW + 1,
            own, values, balances, sources,
        )

        # A newer receipt projection does not alter the qualifications frozen
        # in an already-created role intent.
        values[-73]["receipt_signs"] = [1]
        self.assertEqual(projector.apply(intent, own, values, balances, sources), [
            {"id": 1037, "num": 1},
        ])
        self.assertEqual(projector._effects["sign_receipts"], [1])

        values[-73]["save_id"] = "ad018b06-8b6b-41c6-b4ef-7e4d5e41f0c8"
        with self.assertRaises(ValueError):
            projector.current(values, balances, sources, _NOW + 2)

    def test_paid_sibling_is_merged_from_live_provider_and_not_emitted_as_asset_update(self) -> None:
        own, values = _own(), _values()
        balances, sources = _wallet()
        projector = projector_module.Projector(values)
        _activate(projector, own, values, balances, sources)
        values[59011] = deepcopy(projector._provider)
        values[59011]["newbie_recharge_reward"] = {"items": [{"id": 777, "num": 1}]}
        paid_before = deepcopy(values[59011]["newbie_recharge_reward"])

        intent = projector_module.make_intent(
            projector, projector_module.ACTION_CLAIM_SIGN, {}, _NOW + 1,
            own, values, balances, sources,
        )
        projector.apply(intent, own, values, balances, sources)
        rendered = projector.render_into(values)

        self.assertEqual(values[59011]["newbie_recharge_reward"], paid_before)
        self.assertEqual(rendered[59011]["newbie_recharge_reward"], paid_before)
        self.assertEqual(projector._provider["newbie_recharge_reward"], paid_before)
        self.assertEqual(set(projector._provider_updates), {32009})

    def test_missing_legacy_expired_and_rollback_states_reject_activation_or_claim(self) -> None:
        missing_values = _values()
        missing_values[-72] = {"version": 1, "fresh": False}
        missing = projector_module.Projector(missing_values)
        missing_own = _own()
        balances, sources = _wallet()
        before = deepcopy(missing_values)
        with self.assertRaises(ValueError):
            projector_module.make_intent(
                missing, projector_module.ACTION_ACTIVATE,
                {"stage_id": data.UNLOCK_STAGE_ID}, _NOW,
                missing_own, missing_values, balances, sources,
            )
        self.assertEqual(missing_values, before)

        expired_values = _values()
        expired_values[-72] = {"version": 1, "fresh": False}
        expired_values[59011] = {
            "completed_time": 1,
            "max_phase": 1,
            "version_id": 3,
            "trigger_time": 1,
            "newbie_sign": {"now_sign_times": 0, "last_sign_timestamp": 0},
            "newbie_level_reward": {"received_level_list": []},
            "got_pt_id_list": [],
        }
        expired = projector_module.Projector(expired_values)
        with self.assertRaises(ValueError):
            projector_module.make_intent(
                expired, projector_module.ACTION_CLAIM_SIGN, {}, _NOW + 1,
                _own(), expired_values, balances, sources,
            )

        fresh_values = _values()
        fresh_own = _own()
        fresh = projector_module.Projector(fresh_values)
        _activate(fresh, fresh_own, fresh_values, balances, sources)
        with self.assertRaises(ValueError):
            projector_module.make_intent(
                fresh, projector_module.ACTION_CLAIM_SIGN, {}, _NOW - 1,
                fresh_own, fresh_values, balances, sources,
            )

    def test_captured_unknown_provider_fields_are_rejected(self) -> None:
        values = _values()
        values[-72] = {"version": 1, "fresh": False}
        values[59011] = {
            "completed_time": 0,
            "max_phase": 1,
            "version_id": 3,
            "future_block": {"unused": 1},
        }
        with self.assertRaises(ValueError):
            projector_module.Projector(values)


if __name__ == "__main__":
    unittest.main()
