from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from test_h07_local_resources import _values as resource_values
from test_h07_passport import _values as passport_values, _NOW
from test_h07_station_shop import _shop_values
from test_h08_story_replay import _values as story_values, _transaction as story_transaction, _FIRST_STAGE
from v5_server.business import h07_local_resources as resources, h07_station_shop as shops, h07_passport as passport
from v5_server.business.h09_history import HistoryHead, HistoryView
from v5_server.business.h09_sqlite_store import SQLiteStateStore, canonical, import_validated_legacy


def _history(pending):
    def forbidden(*_args):
        raise AssertionError("committed history read")
    return HistoryView(HistoryHead("save", "commit", "role", 10000, "0" * 64), forbidden, tail=pending)


def _check_resource_overlay_matches_legacy_committed_and_candidate():
    values = resource_values()
    now = values[10503]["timestamp"] + 2
    first = {"kind": "station_weekly_open", "target_id": 1, "items": [], "timestamp": now - 1}
    second = {"kind": "stamina_item", "target_id": 20001,
              "items": [{"id": 20001, "num": 1}], "timestamp": now}
    committed = resources.ResourceProjector(values)
    committed.apply(first)
    runtime = SimpleNamespace(role_state={"prior_time": now - 1, "resource_projector": committed})
    current = deepcopy(values)
    current[67001]["explore_queue"] = [{"preserved": True}]
    expected = resources.render_resource_overlay(deepcopy(current), {"role_transactions": [first, second]}, now)
    with patch("v5_server.business.h09_runtime_state.lookup_runtime", return_value=runtime):
        actual = resources.render_resource_overlay(deepcopy(current), {"role_transactions": _history([second])}, now)
    assert actual == expected
    assert actual[67001]["explore_queue"] == [{"preserved": True}]


def _check_shop_overlay_matches_legacy_committed_and_candidate():
    values = _shop_values()
    now = values[10503]["timestamp"] + 2
    goods_id = min(shops.SHOP_RULES)
    transaction = {"kind": "station_shop_purchase", "target_id": goods_id,
                   "items": [{"id": shops.SHOP_RULES[goods_id]["reward_id"], "num": 1}],
                   "timestamp": now - 1}
    second = {**transaction, "timestamp": now}
    committed = shops.ShopProjector(values)
    committed.apply(transaction)
    runtime = SimpleNamespace(role_state={"prior_time": now - 1, "shop_projector": committed})
    current = deepcopy(values)
    current[20009]["shop_item_list"][1]["is_need_tag"] = False
    expected = shops.render_shop_overlay(deepcopy(current), {"role_transactions": [transaction, second]}, now)
    with patch("v5_server.business.h09_runtime_state.lookup_runtime", return_value=runtime):
        actual = shops.render_shop_overlay(deepcopy(current), {"role_transactions": _history([second])}, now)
    assert actual == expected


def _check_passport_overlay_matches_legacy_committed_and_candidate():
    values = passport_values(xp=None)
    first = {"kind": "passport_level_buy", "target_id": 1,
             "items": [{"id": 14, "num": 1}], "timestamp": _NOW}
    second = {**first, "timestamp": _NOW + 1}
    committed = passport.PassportProjector(values)
    committed._apply_shadow_transaction(first)
    runtime = SimpleNamespace(role_state={"prior_time": _NOW, "passport_projector": committed})
    expected, actual = deepcopy(values), deepcopy(values)
    passport.render_passport_overlay(expected, {"role_transactions": [first, second]}, _NOW + 1)
    with patch("v5_server.business.h09_runtime_state.lookup_runtime", return_value=runtime):
        passport.render_passport_overlay(actual, {"role_transactions": _history([second])}, _NOW + 1)
    assert actual == expected


def _check_story_preview_detaches_index_without_enumerating(tmp_path):
    from v5_server.business import h08_story_replay as story
    binding = {"session_config_sha256": "1" * 64, "seed_sha256": "2" * 64,
               "content_config_sha256": "3" * 64}
    state = {"format_version": 7, "binding": binding, "revision": 1, "role_transactions": [],
             "daily_sign_claims": [], "seven_day_sign_claims": [], "monthly_card_claims": []}
    path = (tmp_path / "story.sqlite3").resolve()
    import_validated_legacy(path, state=state, original_json=canonical(state), save_id="fixture",
                            binding=binding, domains={})
    with SQLiteStateStore(path, binding=binding, save_id="fixture", readonly=True) as backend:
        values = story_values()
        projector = story.Projector(values)
        projector._settled_battles = backend.index_map("story-test")
        transaction = story_transaction(_FIRST_STAGE, battle_id=57, timestamp=102)
        trial, *_ = projector.preview(transaction, {"preserve": [3]}, values, shared=True)
        assert 57 in trial._settled_battles
        assert 57 not in projector._settled_battles


class SQLiteBusinessOverlayTests(unittest.TestCase):
    def test_resource_overlay_matches_legacy_committed_and_candidate(self):
        _check_resource_overlay_matches_legacy_committed_and_candidate()

    def test_shop_overlay_matches_legacy_committed_and_candidate(self):
        _check_shop_overlay_matches_legacy_committed_and_candidate()

    def test_passport_overlay_matches_legacy_committed_and_candidate(self):
        _check_passport_overlay_matches_legacy_committed_and_candidate()

    def test_story_preview_detaches_index_without_enumerating(self):
        with tempfile.TemporaryDirectory() as temporary:
            _check_story_preview_detaches_index_without_enumerating(Path(temporary))
