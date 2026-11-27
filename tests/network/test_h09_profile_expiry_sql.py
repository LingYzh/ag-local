"""Profile entitlement expiry through the disposable policy10 SQLite fixture."""
from copy import deepcopy
from hashlib import sha256
from unittest import TestCase
from unittest.mock import patch

from tests.network.test_h09_rogueteam_run_sql import _borrow_policy10_fixture
from v5_server.business import h07_account_snapshot as account
from v5_server.business import h08_profile
from v5_server.business import h09_profile_expiry as expiry
from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h09_sqlite_store import canonical
from v5_server.network.framing import ClientFrame, FramingError


_TEST_ICON = 0x70000001
_TEST_FRAME = 0x70000002
_DEFAULT_ICON = expiry.RULES_DOCUMENT["native_defaults"]["icon"]["id"]
_DEFAULT_FRAME = expiry.RULES_DOCUMENT["native_defaults"]["icon_frame"]["id"]


def _entitlement(item_id, obtained_at, lasted_time):
    return {"id": item_id, "obtain_time": obtained_at, "lasted_time": lasted_time}


class ProfileExpirySqlTests(TestCase):
    def setUp(self):
        self.fx = _borrow_policy10_fixture(self)

    def _profile_owner(self):
        runtime = self.fx.plan._sqlite_runtime
        owner = runtime.role_state["gear_projectors"].get(expiry.PROVIDER_COMMAND)
        if owner is None:
            return None
        self.assertIsInstance(owner, h08_profile.Projector)
        self.assertIsInstance(owner._provider, dict)
        return owner

    def _install_test_entitlements(self, now, expires_at):
        runtime = self.fx.plan._sqlite_runtime
        owner = self._profile_owner()
        if owner is None:
            seed_provider = h08_profile._seed_provider(self.fx.plan)
            self.assertIsInstance(seed_provider, dict)
            owner = h08_profile.Projector({
                expiry.PROVIDER_COMMAND: deepcopy(seed_provider),
            })
            runtime.role_state["gear_projectors"][expiry.PROVIDER_COMMAND] = owner
        provider = deepcopy(owner._provider)
        obtained_at = max(1, now - 100)
        provider.update({
            "icon": _TEST_ICON,
            "icon_frame": _TEST_FRAME,
            "icon_list": [
                _entitlement(_TEST_ICON, obtained_at, expires_at),
                _entitlement(_DEFAULT_ICON, obtained_at, 0),
            ],
            "icon_frame_list": [
                _entitlement(_TEST_FRAME, obtained_at, expires_at),
                _entitlement(_DEFAULT_FRAME, obtained_at, 0),
            ],
        })
        # Validate the synthetic rows against the real 32009 response schema.
        self.fx.plan._codec.encode("p32_pb.sc_32009", provider)
        owner._provider = provider
        runtime.role_checkpoint.clear()
        return deepcopy(provider)

    def _snapshot(self):
        runtime = self.fx.plan._sqlite_runtime
        backend = runtime.store
        settings = backend.snapshot()
        fields = {key: value for key, value in settings.items() if key not in {
            "format_version", "binding", "revision", "role_transactions",
            "daily_sign_claims", "seven_day_sign_claims", "monthly_card_claims",
        }}
        _manifest, parts = runtime.parts.encode(runtime.role_state, runtime.task_state)
        receipts = tuple(backend._conn.execute(
            "SELECT receipt_key,family,input_sha256,source_seq,result_payload "
            "FROM claim_receipts ORDER BY receipt_key",
        ))
        owner = self._profile_owner()
        return {
            "revision": backend.revision,
            "commit_id": backend.commit_id,
            "heads": {name: head.count for name, head in backend.heads.items()},
            "fields": canonical(fields),
            "parts": {name: sha256(payload).hexdigest() for name, payload in parts.items()},
            "profile": None if owner is None else deepcopy(owner._provider),
            "receipts": receipts,
        }

    def _query(self):
        return self.fx.call(58002, {"nothing": 1})

    def _query_frame(self):
        self.fx.index += 1
        body = self.fx.plan._codec.encode("p58_pb.cs_58002", {"nothing": 1})
        return ClientFrame(
            58002,
            self.fx.index,
            self.fx.game._highest_server_index,
            body,
            8,
        )

    def test_unexpired_selected_entitlements_do_not_write_or_push_profile(self):
        now = self.fx.auth.NOW
        self._install_test_entitlements(now, now + 3600)
        before = self._snapshot()
        store = self.fx.plan._settings_store

        with patch.object(
            store, "commit_request_maintenance", wraps=store.commit_request_maintenance,
        ) as commit:
            response, frames, _request = self._query()

        self.assertEqual(response["result"], 0)
        self.assertNotIn(32009, [frame.command for frame in frames])
        commit.assert_not_called()
        self.assertEqual(self._snapshot(), before)

    def test_32009_push_preflight_failure_leaves_disposable_sqlite_unmodified(self):
        base_now = self.fx.auth.NOW
        persisted_before = self._snapshot()
        self._install_test_entitlements(base_now, base_now)
        store = self.fx.plan._settings_store
        frame = self._query_frame()
        encode = account.encode_server_frame

        def reject_profile_push(outbound):
            if outbound.command == 32009:
                raise FramingError("fixture 32009 profile push preflight failure")
            return encode(outbound)

        with patch.object(
            store, "commit_request_maintenance", wraps=store.commit_request_maintenance,
        ) as commit:
            with patch.object(account, "encode_server_frame", side_effect=reject_profile_push):
                with self.assertRaises(InitializationError):
                    self.fx.handle(frame)
            commit.assert_not_called()

        self.fx.cold()
        self.assertEqual(self._snapshot(), persisted_before)

    def test_due_entitlements_switch_selection_keep_ownership_and_survive_cold_reopen(self):
        now = self.fx.auth.NOW
        original_provider = self._install_test_entitlements(now, now)
        before = self._snapshot()
        store = self.fx.plan._settings_store

        response, frames, _request = self._query()
        self.assertEqual(response["result"], 0)
        self.assertIn(32009, [outbound.command for outbound in frames])
        profile_frame = next(outbound for outbound in frames if outbound.command == 32009)
        profile = self.fx.plan._codec.decode("p32_pb.sc_32009", profile_frame.body)
        self.assertEqual(profile["icon"], _DEFAULT_ICON)
        self.assertEqual(profile["icon_frame"], _DEFAULT_FRAME)
        self.assertEqual(profile["icon_list"], original_provider["icon_list"])
        self.assertEqual(profile["icon_frame_list"], original_provider["icon_frame_list"])

        after = self._snapshot()
        self.assertEqual(after["revision"], before["revision"] + 1)
        self.assertNotEqual(after["commit_id"], before["commit_id"])
        self.assertEqual(after["heads"]["role"], before["heads"]["role"] + 1)
        self.assertEqual(after["receipts"], before["receipts"])
        self.assertEqual(after["profile"]["icon"], _DEFAULT_ICON)
        self.assertEqual(after["profile"]["icon_frame"], _DEFAULT_FRAME)
        self.assertEqual(after["profile"]["icon_list"], original_provider["icon_list"])
        self.assertEqual(after["profile"]["icon_frame_list"], original_provider["icon_frame_list"])

        transitions = list(store.backend.read_history(
            store.backend.heads["role"], before["heads"]["role"], 1,
        ))
        self.assertEqual(len(transitions), 1)
        self.assertEqual(transitions[0]["kind"], expiry.TRANSACTION_KIND)
        self.assertEqual(transitions[0]["request"]["changes"], [
            {"field": "icon", "from": _TEST_ICON, "to": _DEFAULT_ICON, "expires": now},
            {
                "field": "icon_frame",
                "from": _TEST_FRAME,
                "to": _DEFAULT_FRAME,
                "expires": now,
            },
        ])

        duplicate_before = self._snapshot()
        duplicate, duplicate_frames, _request = self._query()
        self.assertEqual(duplicate["result"], 0)
        self.assertNotIn(32009, [outbound.command for outbound in duplicate_frames])
        self.assertEqual(self._snapshot(), duplicate_before)

        self.fx.cold()
        cold_before = self._snapshot()
        self.assertEqual(cold_before, duplicate_before)
        cold_duplicate, cold_frames, _request = self._query()
        self.assertEqual(cold_duplicate["result"], 0)
        self.assertNotIn(32009, [outbound.command for outbound in cold_frames])
        self.assertEqual(self._snapshot(), cold_before)


if __name__ == "__main__":
    import unittest
    unittest.main()
