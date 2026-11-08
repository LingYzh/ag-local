import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("settings_metadata_sources_test", ROOT / "tools/deploy/settings_metadata.py")
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)
f = helper.f


class BundleSourcesOnlyTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="ag-source-bundle-"))
        self.bundle = self.root / "bundle"
        (self.bundle / "runtime").mkdir(parents=True)
        (self.bundle / "application").mkdir()
        self.python_bytes = b"trusted-python"
        (self.bundle / "runtime/python.exe").write_bytes(self.python_bytes)
        (self.bundle / "runtime/lock.json").write_bytes(b"lock")
        (self.bundle / "application/source.py").write_bytes(b"source")
        self.external = self.root / "python.exe"
        self.external.write_bytes(self.python_bytes)
        self.client = self.root / "client"
        self.client.mkdir()
        rows = []
        for relative in ("runtime/python.exe", "runtime/lock.json", "application/source.py"):
            raw = (self.bundle / relative).read_bytes()
            rows.append({"path": relative, "sha256": hashlib.sha256(raw).hexdigest(), "size": len(raw), "role": "runtime" if relative.startswith("runtime/") else "source"})
        def ref(index):
            return {"path": rows[index]["path"], "sha256": rows[index]["sha256"]}
        manifest = {"format_version": 1, "files": rows, "artifacts": {role: ref(2) for role in f.PUBLIC_ROLES},
            "modules": {"fixture": ref(2)}, "bootstrap": ref(2), "launch_files": [ref(2)],
            "runtime": {"root": "runtime", "files": [{k: row[k] for k in ("path", "sha256", "size")} for row in rows[:2]], "executable": ref(0), "lock": ref(1)},
            "native": {"adapter": ref(2), "broker": ref(2), "qualification": ref(2), "client_sha256": "a" * 64}}
        raw = json.dumps(manifest).encode()
        (self.bundle / "bundle-manifest.json").write_bytes(raw)
        self.sha = hashlib.sha256(raw).hexdigest()

    def identify(self, executable=None):
        from tools.lab import deployment_instance
        argv = ["helper", "identify", "--bundle", str(self.bundle), "--bundle-sha", self.sha,
                "--external-runtime", "--client", str(self.client)]
        with patch.object(helper.sys, "argv", argv), patch.object(helper.sys, "executable", str(executable or self.external)), \
             patch.object(deployment_instance, "identify_client_images", return_value={"client_build": "baseline-307-321"}):
            return helper.main()

    def test_default_still_rejects_runtime_tampering(self):
        (self.bundle / "runtime/lock.json").write_bytes(b"tampered")
        with self.assertRaises(Exception):
            f.bundle_inputs(self.bundle, self.sha)
        self.assertTrue(self.identify()["valid"])

    def test_external_rejects_source_tampering(self):
        (self.bundle / "application/source.py").write_bytes(b"tampered")
        with self.assertRaises(Exception):
            self.identify()

    def test_external_rejects_unlisted_application_file(self):
        (self.bundle / "application/extra.py").write_bytes(b"extra")
        with self.assertRaises(Exception):
            self.identify()

    def test_external_rejects_wrong_or_bundled_executable(self):
        self.external.write_bytes(b"wrong")
        with self.assertRaises(Exception):
            self.identify()
        with self.assertRaises(Exception):
            self.identify(self.bundle / "runtime/python.exe")


if __name__ == "__main__":
    unittest.main()
