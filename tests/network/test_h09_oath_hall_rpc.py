from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
NETWORK_TESTS = ROOT / "tests" / "network"
for _path in (ROOT, NETWORK_TESTS):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from test_h08_hall_interaction_rpc import (
    _DAY_ONE,
    _HallPlan,
    _PROFILE,
    _attach_initialized_game,
    _values as _hall_values,
)
from test_h08_oath_story_reads import _row as _oath_row
from v5_server.business import h08_oath_story_read_rules as oath_rules
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_account_snapshot import OwnAccountConnection
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame


_SCHEMA_PATH = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
_HERO_ID = 1095
_OTHER_HERO_ID = 1096
_OATH_TASK_ID = 109501


def _values():
    values = _hall_values(progress=1, flag=1)
    other = deepcopy(values[14009]["hero_info_list"][0])
    other["hero_base_info"]["id"] = _OTHER_HERO_ID
    values[14009]["hero_info_list"].append(other)
    values[14501] = {"hero_oath": [_oath_row(_HERO_ID, 1)]}
    values[14503] = {
        "assignment_list": [
            {
                "id": ident,
                "progress": 0 if ident == _OATH_TASK_ID else rule["need"],
                "complete_flag": 0,
                "expired_timestamp": 0,
            }
            for ident, rule in oath_rules.OATH_TASKS.items()
            if rule["hero_id"] == _HERO_ID and rule["level"] == 1
        ],
        "send_type": 0,
    }
    values[32009] = deepcopy(_PROFILE)
    values[32009]["poster_girl"] = _OTHER_HERO_ID
    return values


class H09OathHallRpcTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _send(self, connection: OwnAccountConnection, command: int, payload: dict):
        namespace = f"p{command // 1000}_pb"
        frame = ClientFrame(
            command,
            connection._last_request_index + 1,
            connection._highest_server_index,
            self.codec.encode(f"{namespace}.cs_{command}", payload),
            8,
        )
        responses = connection.handle(frame)
        connection.responses_sent(responses)
        return frame, responses

    def _assignment_provider(self, plan: _HallPlan):
        settings = plan._settings_store.snapshot()
        _day, _days, balances, sources = plan._daily_sign_snapshot(
            _DAY_ONE, settings, include_role_transactions=False,
        )
        overlays = {}
        plan._role_projection(
            _DAY_ONE,
            settings,
            balances,
            sources,
            provider_overlays=overlays,
            provider_commands={14503},
        )
        return overlays[14503]

    def test_completed_daily_task_still_commits_oath_touch_for_pinned_poster(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / "settings.json"
        plan = _HallPlan(path, self.codec, _values(), _DAY_ONE)
        self.addCleanup(plan._settings_store.close)
        plan._navigation_catalog = None
        plan._settings_store._allowed_skins = {_HERO_ID: set(), _OTHER_HERO_ID: set()}
        save_setting = plan._save_setting

        def save_with_poster(kind, *values):
            if kind == "poster":
                plan._settings_store.commit_poster(*values)
            else:
                save_setting(kind, *values)

        plan._save_setting = save_with_poster
        connection, _broker = _attach_initialized_game(plan, _DAY_ONE)
        self.addCleanup(connection.close)

        # The source profile initially points at an unrelated owned hero.
        # Select 1095 through the ordinary profile RPC, then touch the hall.
        _select, selected = self._send(
            connection, 32016, {"poster_girl": _HERO_ID},
        )
        self.assertIn(32017, [row.command for row in selected])
        self.assertEqual(plan._settings_store.snapshot()["poster"], _HERO_ID)

        for expected_progress in (1, 2, 3):
            before = plan._settings_store.snapshot()
            request, responses = self._send(connection, 32054, {})
            commands = [row.command for row in responses]
            self.assertEqual(commands, [14503, 32055])
            self.assertEqual(request.command, 32054)
            self.assertEqual(
                self.codec.decode("p32_pb.sc_32055", responses[-1].body),
                {"result": 0},
            )
            assignment = self.codec.decode("p14_pb.sc_14503", responses[0].body)
            task = next(row for row in assignment["assignment_list"]
                        if row["id"] == _OATH_TASK_ID)
            self.assertEqual((task["progress"], task["complete_flag"]),
                             (expected_progress, 0))

            committed = plan._settings_store.snapshot()
            self.assertEqual(committed["revision"], before["revision"] + 1)
            self.assertEqual(
                committed["role_transactions"][-1],
                {
                    "kind": "hall_interaction",
                    "target_id": 1,
                    "items": [],
                    "timestamp": _DAY_ONE,
                    "request": {"hero_id": _HERO_ID},
                },
            )
            self.assertEqual(
                next(row for row in self._assignment_provider(plan)["assignment_list"]
                     if row["id"] == _OATH_TASK_ID)["progress"],
                expected_progress,
            )

        # A later poster selection must not reinterpret the earlier hall
        # touches during replay from the current 32009 profile.
        _select, selected = self._send(
            connection, 32016, {"poster_girl": _OTHER_HERO_ID},
        )
        self.assertIn(32017, [row.command for row in selected])
        self.assertEqual(
            next(row for row in self._assignment_provider(plan)["assignment_list"]
                 if row["id"] == _OATH_TASK_ID)["progress"],
            3,
        )

        unchanged = plan._settings_store.snapshot()
        _request, repeated = self._send(connection, 32054, {})
        self.assertEqual([row.command for row in repeated], [32055])
        self.assertEqual(plan._settings_store.snapshot(), unchanged)


if __name__ == "__main__":
    unittest.main()
