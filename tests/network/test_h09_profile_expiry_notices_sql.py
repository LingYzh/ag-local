"""Profile expiry notices through authenticated login, ACK and cold SQLite restart."""
from hashlib import sha256
from unittest import TestCase
from unittest.mock import patch

from tests.network.test_h09_rogueteam_run_sql import _borrow_policy10_fixture
from v5_server.business import h07_account_snapshot as account
from v5_server.business import h09_profile_expiry_notices as notices
from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h09_sqlite_store import StoreError


class ProfileExpiryNoticeSqlTests(TestCase):
    @staticmethod
    def item(ident, expiry):
        return {"id": ident, "obtain_time": 1, "lasted_time": expiry}

    def setUp(self):
        build = account._build_fresh_save

        def expired_seed(*args, **kwargs):
            data = build(*args, **kwargs)
            profile = next(row["values"] for row in data["seed"]["records"] if row["command"] == 32009)
            for cmd, (_, _, source, _) in notices.RPC_SPECS.items():
                profile.setdefault(source, []).extend([
                    self.item(cmd, 10), self.item(100000 + cmd, 0),
                    self.item(200000 + cmd, 0xffffffff)])
            digest = sha256(account.fresh_encode(data["seed"])).hexdigest()
            data["navigation"]["seed_sha256"] = data["navigation"]["backhome_details"]["seed_sha256"] = digest
            data["progression"]["seed_sha256"] = digest
            return data

        builder = patch.object(account, "_build_fresh_save", expired_seed)
        builder.start()
        self.addCleanup(builder.stop)
        self.fx = _borrow_policy10_fixture(self)

    def pending(self):
        commands = [frame.command for frame in self.fx.init_frames]
        profile = commands.index(32009)
        complete = commands.index(10201)
        result = {}
        for cmd, notice in notices.NOTICE_COMMANDS.items():
            if notice in commands:
                index = commands.index(notice)
                self.assertEqual(commands.count(notice), 1)
                self.assertTrue(profile < index < complete)
                key = notices.RPC_SPECS[cmd][3]
                body = self.fx.plan._codec.decode(f"p32_pb.sc_{notice}", self.fx.init_frames[index].body)
                result[cmd] = body[key]
        return result

    def ack(self, cmd):
        body = {"nothing": 1} if notices.REQUEST_FIELDS[cmd] else {}
        result, frames, _ = self.fx.call(cmd, body)
        self.assertEqual(result, {"result": 0})
        self.assertEqual([frame.command for frame in frames], [cmd + 1])

    def test_category_ack_is_atomic_persistent_and_does_not_change_entitlements(self):
        pending = self.pending()
        for cmd in notices.RPC_SPECS:
            self.assertEqual(pending[cmd], [{"id": cmd, "num": 1, "time_valid": 10}])
        store = self.fx.plan._sqlite_runtime.store
        before = store.revision
        self.ack(32040)
        self.ack(32040)
        self.assertEqual(store.revision, before + 1)
        with patch.object(store, "commit", side_effect=StoreError("test-only")):
            with self.assertRaises(InitializationError):
                self.ack(32060)
        self.fx.cold()
        self.assertEqual(self.pending(), {cmd: rows for cmd, rows in pending.items() if cmd != 32040})
        for cmd in notices.RPC_SPECS:
            self.ack(cmd)
        self.fx.cold()
        self.assertEqual(self.pending(), {})
        self.assertEqual(self.fx.plan._sqlite_runtime.store.revision, before + 6)
        frame = next(row for row in self.fx.init_frames if row.command == 32009)
        profile = self.fx.plan._codec.decode("p32_pb.sc_32009", frame.body)
        for cmd, (_, _, source, _) in notices.RPC_SPECS.items():
            self.assertIn(self.item(cmd, 10), profile[source])
            self.assertIn(self.item(100000 + cmd, 0), profile[source])

    def test_new_expiry_for_acknowledged_id_is_not_suppressed(self):
        self.ack(32040)
        store = self.fx.plan._settings_store
        _, _, field, _ = notices.RPC_SPECS[32040]
        new_term = {field: [self.item(32040, 20)]}
        self.assertEqual(notices.pending_notifications(new_term, 19, store), [])
        expected = {"id": 32040, "num": 1, "time_valid": 20}
        self.assertEqual(notices.pending_notifications(new_term, 20, store), [
            (32007, "p32_pb.sc_32007", {"icon_frame_list": [expected]})])

