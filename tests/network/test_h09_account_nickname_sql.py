"""Account nickname transactions through the disposable current SQLite writer."""
from unittest import TestCase

from tests.network.test_h09_rogueteam_run_sql import _borrow_policy10_fixture
from v5_server.business.h09_receipts import _NO_RECEIPT_POLICY


class AccountNicknameSqlTests(TestCase):
    def setUp(self):
        self.fx = _borrow_policy10_fixture(self)

    def _account_provider(self):
        plan = self.fx.plan
        settings = plan._settings_store.snapshot()
        now = plan._now()
        _day, _days, balances, sources = plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False,
        )
        overlays = {}
        plan._role_projection(
            now, settings, balances, sources,
            provider_overlays=overlays,
            provider_commands={23009},
        )
        if 23009 in overlays:
            return overlays[23009]
        record = next(row for row in plan._seed["records"] if row["command"] == 23009)
        return record["values"]

    def _owner_snapshot(self):
        store = self.fx.plan._settings_store.backend
        return {
            "revision": store.revision,
            "commit_id": store.commit_id,
            "role_head": store.heads["role"].count,
            "name": self._account_provider(),
        }

    def test_23012_name_state_survives_sqlite_cold_reopen_and_same_name_retry(self):
        self.assertEqual(_NO_RECEIPT_POLICY["profile_nickname"],
                         "owned_state_or_configuration_update")
        before = self._owner_snapshot()

        first, frames, _request = self.fx.call(23012, {"nick": "First name"})
        self.assertEqual(first["result"], 0)
        self.assertEqual(first["is_changed_nick"], 1)
        self.assertEqual(first["system_change_nick_times"], 0)
        self.assertEqual([row.command for row in frames], [23013])
        after_first = self._owner_snapshot()
        self.assertEqual(after_first["revision"], before["revision"] + 1)
        self.assertEqual(after_first["role_head"], before["role_head"] + 1)
        self.assertEqual(after_first["name"]["nick"], "First name")

        self.fx.cold()
        reopened = self._owner_snapshot()
        self.assertEqual(reopened["name"]["nick"], "First name")
        self.assertEqual(reopened["name"]["is_changed_nick"], 1)

        second, frames, _request = self.fx.call(23012, {"nick": "Second name"})
        self.assertEqual(second["result"], 0)
        self.assertEqual(second["is_changed_nick"], 2)
        self.assertEqual(second.get("cost_item_list", []), [])
        self.assertEqual([row.command for row in frames], [23013])
        committed = self._owner_snapshot()
        self.assertEqual(committed["name"]["nick"], "Second name")
        self.assertEqual(committed["name"]["is_changed_nick"], 2)

        self.fx.cold()
        before_retry = self._owner_snapshot()
        repeated, frames, _request = self.fx.call(23012, {"nick": "Second name"})
        self.assertEqual(repeated["result"], 0)
        self.assertEqual(repeated["is_changed_nick"], 2)
        self.assertEqual(repeated.get("cost_item_list", []), [])
        self.assertEqual([row.command for row in frames], [23013])
        self.assertEqual(self._owner_snapshot(), before_retry)


if __name__ == "__main__":
    import unittest
    unittest.main()
