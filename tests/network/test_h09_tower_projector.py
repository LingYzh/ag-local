"""Pure Tower projector tests with synthetic ownership and battle fixtures."""

from copy import deepcopy
import hashlib
import inspect
import json
import unittest

from tests.network.test_h08_item_grants import _own, _values
from v5_server.business import h07_gear_rpc
from v5_server.business import h09_tower as engine
from v5_server.business import h09_tower_data as data
from v5_server.business import h09_tower_grants as grant_bridge
from v5_server.business import h09_tower_projector as mode
from v5_server.business import h09_state_codec


SAVE_ID = "123e4567-e89b-42d3-a456-426614174000"
OTHER_SAVE_ID = "123e4567-e89b-42d3-a456-426614174001"
NOW = 1_793_000_000


def values_for(origin="fresh", *, provider=None, save_id=SAVE_ID, user_level=100,
               initial_time=NOW, fresh_marker=None):
    values = _values()
    values[-76] = {
        "version": 1,
        "save_id": save_id,
        "initial_time": initial_time,
        "origin": origin,
        "user_level": user_level,
    }
    if fresh_marker is None:
        fresh_marker = origin == "fresh"
    if fresh_marker:
        values[0] = {"fresh_policy_version": 10}
    if provider is not None:
        values[41001] = deepcopy(provider)
    return values


def provider_before(stage_id):
    rows = {}
    for area_id in sorted(engine.AREA_IDS):
        for stage_id_in_area in engine.AREA_SECTIONS[area_id]:
            if stage_id_in_area == stage_id:
                return {
                    "info_list": [
                        {"area": int(area), "stage": frontier}
                        for area, frontier in sorted(rows.items(), key=lambda item: int(item[0]))
                    ]
                }
            rows[str(area_id)] = stage_id_in_area
    raise AssertionError(f"not a native Tower stage: {stage_id}")


def empty_allocation():
    return {"equipment_uids": [], "servant_uids": []}


def allocation_for(stage_id, equipment_start=1000, servant_start=2000):
    counts = grant_bridge.instance_counts(stage_id)
    return {
        "equipment_uids": list(range(equipment_start, equipment_start + counts["equipment"])),
        "servant_uids": list(range(servant_start, servant_start + counts["servant"])),
    }


def begin_body(stage_id=4010001, battle_id=1, user_level=100, hero_ids=None):
    return {
        "stage_id": stage_id,
        "battle_id": battle_id,
        "hero_ids": [101] if hero_ids is None else list(hero_ids),
        "user_level": user_level,
    }


def settle_body(projector, values, balances, sources, now, outcome=1, *, elapsed_ms=1000, dead_count=0):
    state = projector.current(values, balances, sources, now)
    return {
        "token": state["pending"]["token"],
        "outcome": outcome,
        "elapsed_ms": elapsed_ms,
        "dead_count": dead_count,
    }


def make(projector, action, body, allocation, now, own, values, balances, sources):
    return mode.make_intent(
        projector, action, body, allocation, now, own, values, balances, sources
    )


def accept_updates(projector, values, owners):
    updates = deepcopy(getattr(projector, "_provider_updates", {}))
    h07_gear_rpc.accept_provider_updates(mode, projector, owners)
    for owner in owners.values():
        owner.render_into(values)
    projector.render_into(values)
    return updates


def digest(value):
    encoded = json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    ).encode("ascii")
    return hashlib.sha256(encoded).hexdigest()


class TowerProjectorTests(unittest.TestCase):
    def assertTowerError(self, callback, fragment=None):
        with self.assertRaises(ValueError) as context:
            callback()
        if fragment is not None:
            self.assertIn(fragment, str(context.exception))

    def test_fixed_metadata_and_public_surface(self):
        self.assertEqual(mode.PROVIDER_COMMAND, 41001)
        self.assertEqual(mode.PROVIDER_COMMAND41001, 41001)
        self.assertEqual(mode.TARGET_ID, 401)
        self.assertEqual(mode.REPLAY_KEY, (41001, "tower-v1"))
        self.assertEqual(mode.TRANSACTION_KINDS, frozenset({"tower_v1"}))
        self.assertEqual(mode.DEPENDENCY_PROVIDER_COMMANDS, (12009, 13009, 32009, 46011))
        self.assertEqual(mode.EXTRA_PROVIDER_COMMANDS, (13009, 32009, 46011))
        self.assertEqual(mode.RPC_SPECS, {})
        self.assertTrue(mode.NO_TASK_EFFECT)
        self.assertTrue(mode.RENDER_LAST)
        self.assertIs(mode.TRANSIENT_PROVIDER_UPDATES, True)
        self.assertEqual(mode.allowed_targets(), {"tower_v1": {401}})
        self.assertEqual(tuple(inspect.signature(mode.make_intent).parameters), (
            "projector", "action", "body", "allocation", "now", "own", "values", "balances", "sources",
        ))
        self.assertEqual(tuple(inspect.signature(mode.evaluate_transition).parameters), (
            "projector", "tx", "own", "values", "balances", "sources",
        ))
        self.assertEqual(tuple(inspect.signature(mode.Projector.preview).parameters), (
            "self", "tx", "own", "values", "balances", "sources",
        ))
        self.assertEqual(tuple(inspect.signature(mode.Projector.apply).parameters), (
            "self", "tx", "own", "values", "balances", "sources",
        ))
        self.assertEqual(tuple(inspect.signature(mode.Projector.current).parameters), (
            "self", "values", "balances", "sources", "now",
        ))

    def test_fresh_captured_stage_zero_and_missing_legacy_keep_distinct_origins(self):
        fresh_values = values_for()
        fresh_projector = mode.Projector(fresh_values)
        state_before = fresh_projector.private_state_dto()
        current = fresh_projector.current(fresh_values, {}, {}, NOW)
        self.assertEqual(current["origin"], "fresh")
        self.assertEqual(fresh_projector.private_state_dto(), state_before)
        rendered = deepcopy(fresh_values)
        self.assertIs(fresh_projector.render_into(rendered), rendered)
        self.assertEqual(rendered[41001], {"info_list": []})
        self.assertIsNone(fresh_projector.private_state_dto()["_state"])
        self.assertEqual(set(vars(fresh_projector)), {"_provider", "_fresh", "_state", "_effects", "_changed"})

        captured_provider = {"info_list": [{"area": 4010101, "stage": 0}]}
        captured_values = values_for("captured", provider=captured_provider, fresh_marker=True)
        captured_projector = mode.Projector(captured_values)
        self.assertFalse(captured_projector._fresh)
        self.assertEqual(captured_projector.render_into(deepcopy(captured_values))[41001], captured_provider)
        first = make(
            captured_projector, "begin", begin_body(), empty_allocation(), NOW + 1,
            _own(), captured_values, {}, {},
        )
        self.assertEqual(first["request"]["context"]["origin"], "captured")

        missing_values = values_for("missing_legacy", fresh_marker=False)
        missing_projector = mode.Projector(missing_values)
        self.assertIsNone(missing_projector.render_into(deepcopy(missing_values)).get(41001))
        state_before = missing_projector.private_state_dto()
        self.assertTowerError(
            lambda: make(
                missing_projector, "begin", begin_body(), empty_allocation(), NOW + 1,
                _own(), missing_values, {}, {},
            )
        )
        self.assertEqual(missing_projector.private_state_dto(), state_before)

    def test_all_200_floors_apply_original_drops_and_wallet_totals_in_order(self):
        values = values_for()
        own = _own()
        balances, sources = {}, {}
        owners = {}
        projector = mode.Projector(values)
        battle_id = 1
        timestamp = NOW
        equipment_uid = 10000
        servant_uid = 20000
        clears = 0

        for area_id in sorted(engine.AREA_IDS):
            for stage_id in data.get_area(area_id)["section_id_list"]:
                stage = data.get_stage(stage_id)
                timestamp += 1
                start_state = projector.current(values, balances, sources, timestamp)
                self.assertEqual(start_state["last_time"], timestamp - 1)
                begin_tx = make(
                    projector,
                    "begin",
                    begin_body(stage_id, battle_id, 100, [101, 202]),
                    empty_allocation(),
                    timestamp,
                    own,
                    values,
                    balances,
                    sources,
                )
                self.assertEqual(begin_tx["items"], [])
                self.assertEqual(begin_tx["target_id"], 401)
                self.assertEqual(set(begin_tx["request"]), {
                    "action", "body", "context", "allocation", "before_sha256",
                    "after_sha256", "effect_sha256",
                })
                before_begin = deepcopy((own, values, balances, sources, projector.private_state_dto()))
                preview_projector, preview_balances, preview_sources = projector.preview(
                    begin_tx, own, values, balances, sources
                )
                self.assertEqual((own, values, balances, sources), before_begin[:4])
                self.assertEqual(projector.private_state_dto(), before_begin[4])
                self.assertEqual(preview_projector.last_effects()["action"], "begin")
                self.assertEqual(preview_balances, balances)
                self.assertEqual(preview_sources, sources)
                actual = projector.apply(begin_tx, own, values, balances, sources)
                self.assertEqual(actual, [])
                accept_updates(projector, values, owners)
                self.assertEqual(set(vars(projector)), {"_provider", "_fresh", "_state", "_effects", "_changed"})
                pending = projector.current(values, balances, sources, timestamp)
                self.assertEqual(pending["pending"]["stage_id"], stage_id)
                self.assertEqual(pending["pending"]["begin_time"], timestamp)

                timestamp += 1
                body = settle_body(projector, values, balances, sources, timestamp)
                counts = grant_bridge.instance_counts(stage_id)
                alloc = {
                    "equipment_uids": list(range(equipment_uid, equipment_uid + counts["equipment"])),
                    "servant_uids": list(range(servant_uid, servant_uid + counts["servant"])),
                }
                equipment_uid += counts["equipment"]
                servant_uid += counts["servant"]
                settle_tx = make(
                    projector, "settle", body, alloc, timestamp, own, values, balances, sources
                )
                self.assertEqual(
                    projector.last_effects().get("configured_rewards", []), []
                )
                self.assertEqual(settle_tx["items"], data.get_stage(stage_id)["rewards"])
                before_evaluate = deepcopy((own, values, balances, sources, projector.private_state_dto()))
                candidate, next_own, next_balances, next_sources = mode.evaluate_transition(
                    projector, settle_tx, own, values, balances, sources
                )
                self.assertEqual((own, values, balances, sources, projector.private_state_dto()), before_evaluate)
                self.assertEqual(candidate.last_effects()["configured_rewards"], stage["rewards"])
                self.assertEqual(candidate.last_effects()["items"], settle_tx["items"])
                self.assertEqual(candidate.last_effects()["engine_effect"]["clear_fact"]["stage_id"], stage_id)
                actual = projector.apply(settle_tx, own, values, balances, sources)
                self.assertEqual(actual, settle_tx["items"])
                self.assertEqual(own, next_own)
                self.assertEqual((balances, sources), (next_balances, next_sources))
                accept_updates(projector, values, owners)
                self.assertEqual(projector.current(values, balances, sources, timestamp)["frontiers"][str(area_id)], stage_id)
                self.assertEqual(len(projector.private_state_dto()), 5)
                self.assertLess(len(json.dumps(projector.private_response_dto(), separators=(",", ":"))), mode.MAX_STATE_BYTES)
                clears += 1
                battle_id += 1

        self.assertEqual(clears, 200)
        self.assertEqual(len(projector.current(values, balances, sources, timestamp)["frontiers"]), 20)
        self.assertTrue(balances)
        self.assertTrue(all(sources[item_id] in (15009, 17009) for item_id in balances))

    def test_stage_60_first_hero_and_duplicate_fragment_use_original_grants(self):
        stage_id = 4010060
        provider = provider_before(stage_id)

        first_values = values_for("captured", provider=provider, save_id=SAVE_ID)
        first_own = _own()
        first_balances, first_sources = {}, {}
        first = mode.Projector(first_values)
        owners = {}
        timestamp = NOW + 1
        begin_tx = make(
            first, "begin", begin_body(stage_id, 60), empty_allocation(), timestamp,
            first_own, first_values, first_balances, first_sources,
        )
        first.apply(begin_tx, first_own, first_values, first_balances, first_sources)
        accept_updates(first, first_values, owners)
        timestamp += 1
        win_tx = make(
            first,
            "settle",
            settle_body(first, first_values, first_balances, first_sources, timestamp),
            allocation_for(stage_id), timestamp, first_own, first_values, first_balances, first_sources,
        )
        self.assertIn({"id": 1139, "num": 1}, win_tx["items"])
        self.assertEqual(win_tx["items"], data.get_stage(stage_id)["rewards"])
        actual = first.apply(win_tx, first_own, first_values, first_balances, first_sources)
        self.assertEqual(actual, win_tx["items"])
        self.assertIn(32009, first._provider_updates)
        self.assertTrue(any(row["hero_base_info"]["id"] == 1139 and row["unlock"] == 1
                            for row in first_own["hero_info_list"]))
        first_notes = first.last_effects()["notifications"]
        self.assertTrue(any(note[0] == 14007 for note in first_notes))
        self.assertTrue(any(note[0] == 17023 and "normal_items" in note[2]
                            and any(row["id"] == 1139 for row in note[2]["normal_items"])
                            for note in first_notes))
        portrait_provider = deepcopy(first._provider_updates[32009])
        self.assertTrue(any(row["id"] == 2111391 for row in portrait_provider["icon_list"]))
        accept_updates(first, first_values, owners)
        self.assertNotIn("_provider_updates", vars(first))

        duplicate_values = values_for(
            "captured", provider=provider, save_id=OTHER_SAVE_ID
        )
        duplicate_values[32009] = deepcopy(first_values[32009])
        duplicate_own = deepcopy(first_own)
        duplicate_balances, duplicate_sources = {}, {}
        duplicate = mode.Projector(duplicate_values)
        timestamp = NOW + 1
        begin_tx = make(
            duplicate, "begin", begin_body(stage_id, 61), empty_allocation(), timestamp,
            duplicate_own, duplicate_values, duplicate_balances, duplicate_sources,
        )
        duplicate.apply(begin_tx, duplicate_own, duplicate_values, duplicate_balances, duplicate_sources)
        accept_updates(duplicate, duplicate_values, {})
        effects_before_intent = duplicate.last_effects()
        timestamp += 1
        duplicate_tx = make(
            duplicate,
            "settle",
            settle_body(duplicate, duplicate_values, duplicate_balances, duplicate_sources, timestamp),
            allocation_for(stage_id, 3000, 4000), timestamp,
            duplicate_own, duplicate_values, duplicate_balances, duplicate_sources,
        )
        self.assertIn({"id": 11139, "num": 30}, duplicate_tx["items"])
        self.assertNotIn({"id": 1139, "num": 1}, duplicate_tx["items"])
        self.assertEqual(duplicate.last_effects(), effects_before_intent)
        actual = duplicate.apply(duplicate_tx, duplicate_own, duplicate_values, duplicate_balances, duplicate_sources)
        self.assertEqual(actual, duplicate_tx["items"])
        self.assertFalse(any(note[0] == 14007 for note in duplicate.last_effects()["notifications"]))
        self.assertNotIn(32009, getattr(duplicate, "_provider_updates", {}))
        self.assertTrue(any(row == {"id": 1139, "num": 30} for row in duplicate_own["piece_list"]))
        self.assertEqual(duplicate.last_effects()["configured_rewards"], data.get_stage(stage_id)["rewards"])
        self.assertNotIn(32009, duplicate.last_effects()["provider_updates_sha256"])

    def test_secondary_provider_updates_publish_once_and_are_not_replayed(self):
        stage_id = 4010010
        provider = provider_before(stage_id)
        values = values_for("captured", provider=provider)
        own = _own()
        balances, sources = {}, {}
        projector = mode.Projector(values)
        owners = {}
        begin_tx = make(
            projector, "begin", begin_body(stage_id), empty_allocation(), NOW + 1,
            own, values, balances, sources,
        )
        projector.apply(begin_tx, own, values, balances, sources)
        accept_updates(projector, values, owners)
        settle_time = NOW + 2
        alloc = allocation_for(stage_id, 500, 600)
        settle_tx = make(
            projector, "settle", settle_body(projector, values, balances, sources, settle_time),
            alloc, settle_time, own, values, balances, sources,
        )
        before = deepcopy((own, values, balances, sources, projector.private_state_dto()))
        trial, _next_balances, _next_sources = projector.preview(
            settle_tx, own, values, balances, sources
        )
        self.assertEqual((own, values, balances, sources), before[:4])
        self.assertEqual(projector.private_state_dto(), before[4])
        self.assertEqual(set(trial._provider_updates), {13009})
        self.assertNotIn("_provider_updates", trial.private_state_dto())
        self.assertEqual(set(trial.private_state_dto()), {"_provider", "_fresh", "_state", "_effects", "_changed"})
        with self.assertRaisesRegex(ValueError, "checkpoint-unpublished-secondary-provider"):
            h09_state_codec._check_fields(trial, None)

        actual = projector.apply(settle_tx, own, values, balances, sources)
        self.assertEqual(actual, settle_tx["items"])
        published = deepcopy(projector._provider_updates[13009])
        with self.assertRaisesRegex(ValueError, "checkpoint-unpublished-secondary-provider"):
            h09_state_codec._check_fields(projector, None)
        accept_updates(projector, values, owners)
        self.assertEqual(owners[13009]._provider, published)
        self.assertNotIn("_provider_updates", vars(projector))
        self.assertEqual(set(vars(projector)), {"_provider", "_fresh", "_state", "_effects", "_changed"})
        values[13009]["test_owner_marker"] = {"revision": 9}
        before_equipment = deepcopy(values[13009])
        values[32009]["test_owner_marker"] = {"revision": 4}
        before_profile = deepcopy(values[32009])
        projector.replay_into(values)
        self.assertEqual(values[13009], before_equipment)
        self.assertEqual(values[32009], before_profile)
        self.assertEqual(values[41001], projector.render_into(deepcopy(values))[41001])

    def test_empty_transient_carrier_is_rejected_by_codec_and_popped_after_discard(self):
        values = values_for()
        projector = mode.Projector(values)
        own = _own()
        balances, sources = {}, {}
        tx = make(projector, "begin", begin_body(), empty_allocation(), NOW + 1,
                  own, values, balances, sources)
        projector.apply(tx, own, values, balances, sources)
        projector._provider_updates = {}
        projector.validate_current()
        with self.assertRaisesRegex(ValueError, "checkpoint-unpublished-secondary-provider"):
            h09_state_codec._check_fields(projector, None)
        before = projector.private_state_dto()
        projector.discard_provider_updates()
        self.assertNotIn("_provider_updates", vars(projector))
        self.assertEqual(set(vars(projector)), {"_provider", "_fresh", "_state", "_effects", "_changed"})
        self.assertEqual(projector.private_state_dto(), before)

    def test_loss_retry_and_stale_settlement_are_atomic(self):
        stage_id = 4010090
        values = values_for("captured", provider=provider_before(stage_id))
        own = _own()
        balances, sources = {}, {}
        projector = mode.Projector(values)
        timestamp = NOW + 1

        begin_tx = make(projector, "begin", begin_body(stage_id, 900), empty_allocation(), timestamp,
                        own, values, balances, sources)
        projector.apply(begin_tx, own, values, balances, sources)
        timestamp += 1
        loss_body = settle_body(projector, values, balances, sources, timestamp, outcome=engine.OUTCOME_LOSS)
        loss_tx = make(projector, "settle", loss_body, empty_allocation(), timestamp,
                       own, values, balances, sources)
        self.assertEqual(loss_tx["items"], [])
        self.assertEqual(projector.apply(loss_tx, own, values, balances, sources), [])
        self.assertEqual(projector.last_effects()["configured_rewards"], [])
        self.assertEqual(projector.last_effects()["notifications"], [])
        self.assertNotIn("_provider_updates", vars(projector))
        loss_state = projector.current(values, balances, sources, timestamp)
        self.assertEqual(loss_state["last_resolution"]["outcome"], engine.OUTCOME_LOSS)
        self.assertEqual(loss_state["frontiers"][str(data.area_for_stage(stage_id))], stage_id - 1)

        after_loss = deepcopy((own, values, balances, sources, projector.private_state_dto()))
        self.assertTowerError(
            lambda: projector.apply(loss_tx, own, values, balances, sources)
        )
        self.assertEqual((own, values, balances, sources, projector.private_state_dto()), after_loss)

        timestamp += 1
        retry_tx = make(projector, "begin", begin_body(stage_id, 901), empty_allocation(), timestamp,
                        own, values, balances, sources)
        projector.apply(retry_tx, own, values, balances, sources)
        timestamp += 1
        win_tx = make(
            projector, "settle", settle_body(projector, values, balances, sources, timestamp),
            allocation_for(stage_id, 9000, 10000), timestamp, own, values, balances, sources,
        )
        actual = projector.apply(win_tx, own, values, balances, sources)
        self.assertEqual(actual, data.get_stage(stage_id)["rewards"])
        self.assertIn(46011, projector._provider_updates)
        self.assertEqual(projector.last_effects()["engine_effect"]["clear_fact"]["stage_id"], stage_id)
        self.assertEqual(projector.current(values, balances, sources, timestamp)["frontiers"][
            str(data.area_for_stage(stage_id))], stage_id)

        after_win = deepcopy((own, values, balances, sources, projector.private_state_dto()))
        self.assertTowerError(
            lambda: projector.apply(loss_tx, own, values, balances, sources)
        )
        self.assertEqual((own, values, balances, sources, projector.private_state_dto()), after_win)

    def test_duplicate_uids_wallet_conflicts_and_overflow_fail_without_mutation(self):
        stage_id = 4010010
        values = values_for("captured", provider=provider_before(stage_id))
        own = _own()
        balances, sources = {}, {}
        projector = mode.Projector(values)
        begin_tx = make(
            projector, "begin", begin_body(stage_id), empty_allocation(), NOW + 1,
            own, values, balances, sources,
        )
        projector.apply(begin_tx, own, values, balances, sources)
        projector.discard_provider_updates()
        settle_time = NOW + 2
        body = settle_body(projector, values, balances, sources, settle_time)
        before = deepcopy((own, values, balances, sources, projector.private_state_dto()))
        bad_allocations = (
            {"equipment_uids": [], "servant_uids": []},
            {"equipment_uids": [True], "servant_uids": []},
            {"equipment_uids": [10, 10], "servant_uids": []},
            {"equipment_uids": [1 << 32], "servant_uids": []},
        )
        for allocation in bad_allocations:
            self.assertTowerError(
                lambda a=allocation: make(
                    projector, "settle", body, a, settle_time, own, values, balances, sources
                )
            )
            self.assertEqual((own, values, balances, sources, projector.private_state_dto()), before)

        existing_values = deepcopy(values)
        existing_grant = grant_bridge.grant_stage(
            _own(), existing_values, stage_id, settle_time, equipment_uids=[777], servant_uids=[]
        )
        valid_tx = make(
            projector, "settle", body, {"equipment_uids": [777], "servant_uids": []},
            settle_time, own, values, balances, sources,
        )
        values[13009] = deepcopy(existing_grant["provider_updates"][13009])
        collision_before = deepcopy((own, values, balances, sources, projector.private_state_dto()))
        self.assertTowerError(
            lambda: make(
                projector, "settle", body, {"equipment_uids": [777], "servant_uids": []},
                settle_time, own, values, balances, sources,
            )
        )
        self.assertEqual((own, values, balances, sources, projector.private_state_dto()), collision_before)
        self.assertTowerError(
            lambda: projector.apply(valid_tx, own, values, balances, sources)
        )
        self.assertEqual((own, values, balances, sources, projector.private_state_dto()), collision_before)

        for item_id, source, limit in ((1, 15009, 0x7FFFFFFF), (40201, 17009, 0xFFFFFFFF)):
            rewards = data.get_stage(4010001)["rewards"]
            self.assertTrue(any(row["id"] == item_id for row in rewards))
            fresh_values = values_for()
            fresh_own = _own()
            fresh_balances, fresh_sources = {}, {}
            fresh_projector = mode.Projector(fresh_values)
            begin_tx = make(
                fresh_projector, "begin", begin_body(4010001), empty_allocation(), NOW + 1,
                fresh_own, fresh_values, fresh_balances, fresh_sources,
            )
            fresh_projector.apply(begin_tx, fresh_own, fresh_values, fresh_balances, fresh_sources)
            fresh_projector.discard_provider_updates()
            settle_time = NOW + 2
            win_body = settle_body(fresh_projector, fresh_values, fresh_balances, fresh_sources, settle_time)
            fresh_balances[item_id] = limit
            fresh_sources[item_id] = source
            snapshot = deepcopy((fresh_own, fresh_values, fresh_balances, fresh_sources,
                                 fresh_projector.private_state_dto()))
            self.assertTowerError(
                lambda: make(
                    fresh_projector, "settle", win_body, empty_allocation(), settle_time,
                    fresh_own, fresh_values, fresh_balances, fresh_sources,
                )
            )
            self.assertEqual((fresh_own, fresh_values, fresh_balances, fresh_sources,
                              fresh_projector.private_state_dto()), snapshot)

        conflict_values = values_for()
        conflict_projector = mode.Projector(conflict_values)
        conflict_balances, conflict_sources = {1: 1}, {1: 17009}
        self.assertTowerError(
            lambda: make(
                conflict_projector, "begin", begin_body(), empty_allocation(), NOW + 1,
                _own(), conflict_values, conflict_balances, conflict_sources,
            )
        )

    def test_intent_hashes_context_identity_time_and_detached_candidates(self):
        values = values_for()
        own = _own()
        balances, sources = {}, {}
        projector = mode.Projector(values)
        body = begin_body()
        tx = make(projector, "begin", body, empty_allocation(), NOW + 1, own, values, balances, sources)
        mode.validate_intent(tx)
        candidate, next_own, next_balances, next_sources = mode.evaluate_transition(
            projector, tx, own, values, balances, sources
        )
        self.assertEqual(tx["request"]["before_sha256"], digest(projector.current(values, balances, sources, NOW + 1)))
        self.assertEqual(tx["request"]["after_sha256"], digest(candidate.private_state_dto()["_state"]))
        self.assertEqual(tx["request"]["effect_sha256"], digest(candidate.last_effects()))
        self.assertEqual(next_own, own)
        self.assertEqual(next_balances, balances)
        self.assertEqual(next_sources, sources)
        before = deepcopy((own, values, balances, sources, projector.private_state_dto()))
        for invalid_now in (0, True, 1 << 32):
            self.assertTowerError(lambda now=invalid_now: make(
                projector, "begin", body, empty_allocation(), now, own, values, balances, sources
            ))
        malformed_hash = deepcopy(tx)
        malformed_hash["request"]["effect_sha256"] = "0" * 64
        self.assertTowerError(lambda: mode.evaluate_transition(
            projector, malformed_hash, own, values, balances, sources
        ), "effect-hash")
        wrong_body = deepcopy(tx)
        wrong_body["request"]["body"]["battle_id"] = 2
        self.assertTowerError(lambda: mode.evaluate_transition(
            projector, wrong_body, own, values, balances, sources
        ), "after-hash")
        wrong_timestamp = deepcopy(tx)
        wrong_timestamp["timestamp"] = NOW
        self.assertTowerError(lambda: mode.evaluate_transition(
            projector, wrong_timestamp, own, values, balances, sources
        ))
        self.assertEqual((own, values, balances, sources, projector.private_state_dto()), before)

        changed_live = deepcopy(values)
        changed_live[-76] = {
            "version": 1, "save_id": SAVE_ID, "initial_time": 0,
            "origin": "missing_legacy", "user_level": 1,
        }
        accepted, *_ = mode.evaluate_transition(projector, tx, own, changed_live, balances, sources)
        self.assertEqual(accepted.private_state_dto()["_state"]["origin"], "fresh")
        changed_live[-76]["save_id"] = OTHER_SAVE_ID
        self.assertTowerError(lambda: mode.evaluate_transition(
            projector, tx, own, changed_live, balances, sources
        ), "save-id")

    def test_large_unrelated_inventory_does_not_enter_mode_state_or_effect(self):
        values = values_for()
        values[987654] = {"unrelated": "z" * 256_000}
        values_before = deepcopy(values)
        own = _own()
        balances, sources = {}, {}
        projector = mode.Projector(values)
        begin_tx = make(
            projector, "begin", begin_body(), empty_allocation(), NOW + 1,
            own, values, balances, sources,
        )
        projector.apply(begin_tx, own, values, balances, sources)
        accept_updates(projector, values, {})
        self.assertEqual(values[987654], values_before[987654])
        self.assertEqual(set(projector.private_state_dto()), {"_provider", "_fresh", "_state", "_effects", "_changed"})
        self.assertNotIn("unrelated", json.dumps(projector.private_response_dto(), ensure_ascii=True))
        self.assertLess(len(json.dumps(projector.private_response_dto(), separators=(",", ":"))), mode.MAX_STATE_BYTES)


if __name__ == "__main__":
    unittest.main()
