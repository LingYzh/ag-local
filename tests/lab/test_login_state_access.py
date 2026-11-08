"""Privacy and observation semantics for the offline Procmon CSV summarizer."""
import csv
import importlib.util
import io
import json
from pathlib import Path
import unittest


SOURCE = Path(__file__).resolve().parents[2] / "tools/research/login_state_access.py"
SPEC = importlib.util.spec_from_file_location("login_state_access", SOURCE)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def fixture(rows, encoding="utf-8-sig"):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(["Process Name", "Operation", "Path", "Result", "Detail"])
    writer.writerows(rows)
    return stream.getvalue().encode(encoding)


class LoginStateAccessTests(unittest.TestCase):
    def test_values_and_home_paths_do_not_escape(self):
        secret = "SENTINEL-NOT-FOR-EXPORT"
        raw = fixture([
            ["AetherGazer.exe", "ReadFile", r"C:\Users\private-user\AppData\LocalLow\yongshi\AetherGazer\ys_prefs.json", "SUCCESS", secret],
            ["AetherGazer.exe", "RegQueryValue", r"HKU\S-1-5-private\Software\yongshi\AetherGazer" + "\\" + secret, "SUCCESS", secret],
            ["ZFGameBrowser.exe", "WriteFile", r"C:\Users\private-user\Local Storage" + "\\" + secret, "SUCCESS", secret],
        ])
        result = MODULE.summarize(raw)
        text = json.dumps(result)
        self.assertNotIn(secret, text)
        self.assertNotIn("private-user", text)
        self.assertNotIn("S-1-5-private", text)
        self.assertEqual(result["selectedRows"], 3)

    def test_access_denied_and_open_do_not_count_as_content_io(self):
        path = r"C:\Users\test\AppData\LocalLow\yongshi\AetherGazer\ys_mix_prefs.json"
        raw = fixture([["AetherGazer.exe", op, path, status, ""] for op, status in [
            ("CreateFile", "SUCCESS"), ("WriteFile", "ACCESS DENIED"), ("ReadFile", "SUCCESS")]])
        row = MODULE.summarize(raw)["targets"][0]
        self.assertEqual(row["successfulReads"], 1)
        self.assertEqual(row["successfulMutations"], 0)
        self.assertEqual((row["firstRow"], row["lastRow"]), (1, 3))

    def test_utf16_atomic_rename_and_unknown_files(self):
        path = r"C:\Users\test\AppData\LocalLow\yongshi\AetherGazer\ys_prefs.json.tmp"
        raw = fixture([["AetherGazer.exe", "SetRenameInformationFile", path, "SUCCESS", "private destination"]], "utf-16")
        row = MODULE.summarize(raw)["targets"][0]
        self.assertEqual(row["scope"], "sdk-identity")
        self.assertEqual(row["successfulMutations"], 1)
        self.assertEqual(MODULE.classify(path.replace("ys_prefs.json.tmp", "account-private.json"))[0], "game-locallow-unclassified")

    def test_other_processes_ignored_and_missing_headers_rejected(self):
        self.assertEqual(MODULE.summarize(fixture([["unrelated.exe", "ReadFile", "private", "SUCCESS", "private"]]))["targets"], [])
        with self.assertRaises(ValueError):
            MODULE.summarize(b"Path,Detail\nprivate,private\n")

    def test_known_registry_names_map_to_logical_policy_without_values(self):
        raw = fixture([["AetherGazer.exe", "RegSetValue", r"HKU\S-1-5-private\Software\yongshi\AetherGazer\UserPwd_h123", "SUCCESS", "synthetic-secret"]])
        report = MODULE.summarize(raw)
        row = report["targets"][0]
        self.assertEqual(row["scope"], "game-playerprefs-private-login")
        self.assertEqual(row["target"], "UserPwd")
        self.assertNotIn("synthetic-secret", json.dumps(report))

    def test_other_user_profile_state_is_retained_as_unknown(self):
        for path, scope in ((r"HKU\private-sid\Software\OtherVendor\private-account", "other-user-registry-unclassified"),
                            (r"C:\Users\private-user\AppData\Local\OtherVendor\session.dat", "other-profile-file-unclassified")):
            classified = MODULE.classify(path)
            self.assertEqual(classified[0], scope)
            self.assertNotIn("private", classified[1])


if __name__ == "__main__":
    unittest.main()
