import importlib.util
from pathlib import Path
import unittest


SOURCE = Path(__file__).resolve().parents[2] / "tools/lab/login_state_policy.py"
SPEC = importlib.util.spec_from_file_location("login_state_policy", SOURCE)
POLICY = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(POLICY)


class LoginStatePolicyTests(unittest.TestCase):
    def test_login_tickets_and_routes_remain_private(self):
        for name in ("UserID", "UserPwd", "AccountID", "SelectServer", "RegionServerId", "SERVER_DEFAULT_SELECT_INDEX"):
            self.assertEqual(POLICY.playerpref_scope(name), "private-login")
            self.assertEqual(POLICY.playerpref_scope(name + "_h1234567890"), "private-login")

    def test_near_names_and_unknown_settings_not_silently_shared(self):
        for name in ("UserPwd2", "userpwd", "UserPwd_h", "UserPwd_h123_extra", "UnknownLoginKey"):
            self.assertEqual(POLICY.playerpref_scope(name), "unclassified")
        self.assertEqual(POLICY.playerpref_scope("allowHDR_h123"), "shared-preference")
        self.assertEqual(POLICY.playerpref_scope("Screenmanager Resolution Width_h123"), "shared-preference")
        self.assertEqual(POLICY.playerpref_scope("Screenmanager UserPwd"), "unclassified")

    def test_exact_sdk_files_and_unknown_temp_files(self):
        self.assertEqual(POLICY.sdk_file_scope("YS_PREFS.JSON"), "private-login")
        self.assertEqual(POLICY.sdk_file_scope("ys_mix_prefs.json"), "private-login")
        self.assertEqual(POLICY.sdk_file_scope("sys_config.ini"), "private-game-config")
        for name in ("ys_prefs.json.tmp", "other/ys_prefs.json", "ys_prefs.json.backup"):
            self.assertEqual(POLICY.sdk_file_scope(name), "unclassified")

    def test_cannot_classify_traversal_or_devices_as_sdk_files(self):
        for name in ("../ys_prefs.json", "C:\\ys_prefs.json", "\\\\server\\share\\ys_prefs.json", "ys_prefs.json:stream", "x//ys_prefs.json", "ys_prefs.json\x00"):
            with self.assertRaises(ValueError):
                POLICY.sdk_file_scope(name)

    def test_policy_is_not_a_launch_admission_receipt(self):
        result = POLICY.manifest()
        self.assertFalse(result["native_adapter_ready"])
        self.assertFalse(result["current_user_game_admitted"])
        self.assertEqual(result["unclassified_action"], "private-until-classified")
        result["private_playerprefs"].clear()
        self.assertTrue(POLICY.manifest()["private_playerprefs"])


if __name__ == "__main__":
    unittest.main()
