"""The five first-purchase red dots clear independently from reward and payment state."""
from copy import deepcopy
from hashlib import sha256
from unittest import TestCase
from unittest.mock import patch

from tests.network.test_h09_rogueteam_run_sql import _borrow_policy10_fixture
from v5_server.business import h07_account_snapshot as account
from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h09_newbie_sign import NOTICE_FIELDS
from v5_server.business.h09_sqlite_store import StoreError


class NewbieNoticeSqlTests(TestCase):
    def fixture(self, paid, modern=False):
        if not paid:
            return _borrow_policy10_fixture(self)
        original = account._build_fresh_save

        def with_captured_tags(*args, **kwargs):
            built = original(*args, **kwargs)
            records = built["seed"]["records"]
            row = next(r for r in records if r["command"] in (59001, 59011))
            from v5_server.network.codec import Codec
            codec = Codec(args[4], sha256(args[4]).hexdigest())
            reward = account._fresh_minimum(codec, "p59_pb.newbie_recharge_reward_net_rec")
            for group, field in NOTICE_FIELDS.values():
                reward[group][field] = True
            reward["first_monthly_card_reward"]["sign_times"] = 3
            row["values"]["newbie_recharge_reward"] = deepcopy(reward)
            records.insert(-1, {"command": 59009, "message": "p59_pb.sc_59009",
                                "values": {"newbie_recharge_reward": reward}})
            built["plan"]["items"].insert(-1, {
                "command": 59009, "provider": "snapshot", "message": "p59_pb.sc_59009"})
            digest = sha256(account.fresh_encode(built["seed"])).hexdigest()
            built["navigation"]["seed_sha256"] = built["navigation"]["backhome_details"]["seed_sha256"] = digest
            built["progression"]["seed_sha256"] = digest
            return built

        builder = patch.object(account, "_build_fresh_save", with_captured_tags)
        builder.start()
        self.addCleanup(builder.stop)
        if modern:
            def build_modern(_preset, *args, **kwargs):
                return account.build_sqlite_fresh_save(*args, **kwargs)
            with patch.multiple(account, build_fresh_save=build_modern,
                                FRESH_POLICY=account.FRESH_POLICY_V13,
                                FRESH_PRESET=account.FRESH_PRESET_V10):
                return _borrow_policy10_fixture(self)
        return _borrow_policy10_fixture(self)

    @staticmethod
    def offers(fx):
        result = {}
        for row in fx.init_frames:
            if row.command in (59001, 59009, 59011):
                data = fx.plan._codec.decode(f"p59_pb.sc_{row.command}", row.body)
                if "newbie_recharge_reward" in data:
                    result[row.command] = data["newbie_recharge_reward"]
        return result

    def test_clear_changes_only_the_separate_requested_flag_and_survives_reopen(self):
        fx = self.fixture(True)
        original = self.offers(fx)
        self.assertEqual(set(original), {59001, 59009})
        expected = deepcopy(original)
        get_store = lambda: fx.plan._sqlite_runtime.store
        def receipts():
            return get_store()._conn.execute("select count(*) from claim_receipts").fetchone()[0]
        original_receipts = receipts()
        before = get_store().revision
        wallet = fx._wallet_balances()
        for i, (cmd, (branch, flag)) in enumerate(NOTICE_FIELDS.items(), 1):
            if i == 2:
                with patch.object(get_store(), "commit", side_effect=StoreError("test-only")):
                    with self.assertRaises(InitializationError):
                        fx.call(cmd, {})
                fx.cold()
                self.assertEqual(self.offers(fx), expected)
            for _ in range(2):
                result, frames, _ = fx.call(cmd, {})
                self.assertEqual(result, {"result": 0})
                self.assertEqual([frame.command for frame in frames], [cmd + 1])
            for offer in expected.values():
                offer[branch][flag] = False
            fx.cold()
            self.assertEqual(self.offers(fx), expected)
            self.assertEqual(get_store().revision, before + i)
        self.assertEqual(receipts(), original_receipts)
        self.assertEqual(fx._wallet_balances(), wallet)

    def test_v13_reads_notice_after_v3_sign_initialization_and_reopen(self):
        fx = self.fixture(True, modern=True)
        original = self.offers(fx)
        self.assertEqual(set(original), {59009, 59011})
        expected = deepcopy(original)
        group, field = NOTICE_FIELDS[59016]
        for offer in expected.values():
            offer[group][field] = False
        revision = fx.plan._sqlite_runtime.store.revision
        for _ in range(2):
            self.assertEqual(fx.call(59016, {})[0], {"result": 0})
            fx.cold()
            self.assertEqual(self.offers(fx), expected)
            self.assertEqual(fx.plan._sqlite_runtime.store.revision, revision + 1)

    def test_absent_offer_creates_no_entitlement_and_writes_nothing(self):
        fx = self.fixture(False)
        original = self.offers(fx)
        before = fx.plan._sqlite_runtime.store.revision
        for cmd in NOTICE_FIELDS:
            self.assertEqual(fx.call(cmd, {})[0], {"result": 0})
        fx.cold()
        self.assertEqual(fx.plan._sqlite_runtime.store.revision, before)
        self.assertEqual(self.offers(fx), original)

