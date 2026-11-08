import hashlib
import importlib.util
import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("settings_metadata", ROOT / "tools/deploy/settings_metadata.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def make_spec(path, value):
    raw = json.dumps(value).encode()
    path.write_bytes(raw)
    return {"path": str(path), "sha256": hashlib.sha256(raw).hexdigest()}


def fixture(tmp_path, monkeypatch, mode):
    app = tmp_path / "application"
    native = app / "tools/launcher/native"
    native.mkdir(parents=True)
    control = tmp_path / "control"
    control.mkdir()
    data = tmp_path / "data"
    data.mkdir()
    client = tmp_path / "client"
    client.mkdir()
    store = tmp_path / "settings.json"
    store.write_text('{"format_version": 7}', encoding="utf8")
    seed = make_spec(tmp_path / "seed.json", {"origin": "own-account-capture", "records": [
        {"command": 23009, "values": {"nick": "Player", "total_exp": 140}},
        {"command": 24009, "values": {"user_chapter_list": [{"id": 1}]}},
        {"command": 24009, "values": {"user_chapter_list": [{"id": 2}]}}]})
    python = tmp_path / "python.exe"
    python.write_bytes(b"fixture-python")
    python_spec = {"path": str(python), "sha256": hashlib.sha256(python.read_bytes()).hexdigest()}
    service = app / "tools/lab/run_local_service.py"
    service.parent.mkdir(parents=True)
    service.write_bytes(b"fixture-source")
    launch_files = {"tools/lab/run_local_service.py": hashlib.sha256(service.read_bytes()).hexdigest()}
    approved = make_spec(control / "approved.json", {"artifacts": {"seed": seed}, "runtime": {"executable": python_spec}})
    adapter = make_spec(native / "adapter.json", {"client_sha256": "a" * 64,
        "adapter": {"sha256": "b" * 64}, "broker": {"sha256": "c" * 64}, "network_policy": {}})
    deployment = make_spec(control / "deployment.json", {"control_root": str(control), "data_root": str(data), "application_root": str(app),
        "client_root": str(client), "network_guard_path": "old", "adapter_manifest_path": adapter["path"]})
    profile = make_spec(control / "profile.json", {"approved_manifest": approved, "deployment_instance": deployment,
        "client_adapter_manifest": adapter, "store_path": str(store), "python": python_spec, "launch_files": launch_files})
    runtime_path = control / "desktop-runtime.json"
    runtime_spec = make_spec(runtime_path, {"version": 1, "profilePath": profile["path"], "profileSha256": profile["sha256"],
        "entryPoint": str(service)})
    helper = app / "tools/deploy/rebind-container.ps1"
    helper.parent.mkdir(parents=True)
    helper.write_bytes(b"pinned-helper")
    helper_name = "application/tools/deploy/rebind-container.ps1"
    monkeypatch.setattr(module.f, "bundle_inputs", lambda *_, **kwargs: (tmp_path, {"native": {"client_sha256": "a" * 64}},
        {helper_name: {"sha256": hashlib.sha256(b"pinned-helper").hexdigest()}}))
    from tools.lab import deployment_instance
    monkeypatch.setattr(deployment_instance, "load", lambda *_: {"current_user_sid": "fixture-sid", "application_root": str(app)})
    monkeypatch.setattr(module.f, "sid", lambda: "fixture-sid")
    def prepare_container(_helper, *arguments):
        native_path = Path(arguments[1])
        target = native_path / "client-bindings"
        target.mkdir(exist_ok=True)
        return {"valid": True, "container": str(target)}
    monkeypatch.setattr(module.f, "powershell", prepare_container)
    monkeypatch.setattr(module.sys, "argv", ["helper", mode, "--bundle", str(tmp_path), "--bundle-sha", "d" * 64,
        "--runtime", str(runtime_path), "--runtime-sha", runtime_spec["sha256"], "--client", str(client)])
    return app, control, client, store, runtime_path


def test_metadata_merges_chunked_records_and_projects_without_writes(tmp_path, monkeypatch):
    _, _, _, store, runtime = fixture(tmp_path, monkeypatch, "metadata")
    before = {p: p.read_bytes() for p in tmp_path.rglob("*.json")}
    from v5_server.business import h07_task_rewards
    seen = []
    def project(values, settings):
        seen.extend(values[24009]["user_chapter_list"])
        assert settings["format_version"] == 7
        return SimpleNamespace(user_level=11)
    monkeypatch.setattr(h07_task_rewards, "project_task_state", project)
    result = module.main()
    assert result["nickname"] == "Player" and result["level"] == 11 and result["origin"] == "inherited"
    assert seen == [{"id": 1}, {"id": 2}]
    assert all(path.read_bytes() == raw for path, raw in before.items())
    assert store.exists() and runtime.exists()


def test_rebind_writes_new_paths_and_preserves_originals(tmp_path, monkeypatch):
    app, control, client, store, runtime = fixture(tmp_path, monkeypatch, "rebind")
    before = {p: p.read_bytes() for p in tmp_path.rglob("*.json")}
    from tools.lab import deployment_instance
    monkeypatch.setattr(deployment_instance, "identify_client_images", lambda *_: {
        "client_build": "baseline-307-321", "client_images": {"AetherGazer.exe": "a" * 64}})
    monkeypatch.setattr(module.subprocess, "run", lambda *args, **kwargs: SimpleNamespace(returncode=0))
    result = module.main()
    new_runtime = Path(result["runtime_path"])
    assert new_runtime.parent.parent == control and new_runtime != runtime
    new_profile = json.loads(Path(json.loads(new_runtime.read_text())["profilePath"]).read_text())
    new_layout = json.loads(Path(new_profile["deployment_instance"]["path"]).read_text())
    assert new_layout["client_root"] == str(client) and new_profile["store_path"] == str(store)
    assert Path(new_profile["client_adapter_manifest"]["path"]).is_relative_to(app)
    assert all(path.read_bytes() == raw for path, raw in before.items())


class SettingsMetadataTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="ag-metadata-test-"))
        self.patches = []

    def setattr(self, obj, name, value):
        item = patch.object(obj, name, value)
        item.start()
        self.patches.append(item)

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()

    def test_metadata(self):
        test_metadata_merges_chunked_records_and_projects_without_writes(self.root, self)

    def test_rebind(self):
        test_rebind_writes_new_paths_and_preserves_originals(self.root, self)

    def test_runtime_pin_rejects_changed_bytes(self):
        for mode in ("metadata", "rebind"):
            with self.subTest(mode=mode):
                case = self.root / mode
                case.mkdir()
                _, _, _, _, runtime = fixture(case, self, mode)
                runtime.write_bytes(runtime.read_bytes() + b" ")
                before = {p: p.read_bytes() for p in case.rglob("*.json")}
                with self.assertRaises(Exception):
                    module.main()
                self.assertTrue(all(path.read_bytes() == raw for path, raw in before.items()))

    def test_runtime_contract_rejects_extra_field_even_with_matching_pin(self):
        _, _, _, _, runtime = fixture(self.root, self, "metadata")
        value = json.loads(runtime.read_text())
        value["extra"] = True
        runtime.write_text(json.dumps(value), encoding="utf8")
        self.setattr(module.sys, "argv", [*module.sys.argv[:-3], hashlib.sha256(runtime.read_bytes()).hexdigest(), *module.sys.argv[-2:]])
        with self.assertRaises(Exception):
            module.main()

    def test_rebind_rejects_corrupt_interpreter_and_source(self):
        for kind in ("python", "source"):
            with self.subTest(kind=kind):
                case = self.root / kind
                case.mkdir()
                app, _, _, _, _ = fixture(case, self, "rebind")
                target = case / "python.exe" if kind == "python" else app / "tools/lab/run_local_service.py"
                target.write_bytes(b"tampered")
                before = {p: p.read_bytes() for p in case.rglob("*.json")}
                from tools.lab import deployment_instance
                self.setattr(deployment_instance, "identify_client_images", lambda *_: {
                    "client_build": "baseline-307-321", "client_images": {"AetherGazer.exe": "a" * 64}})
                called = []
                self.setattr(module.subprocess, "run", lambda *args, **kwargs: called.append(True))
                with self.assertRaises(Exception):
                    module.main()
                self.assertFalse(called)
                self.assertTrue(all(path.read_bytes() == raw for path, raw in before.items()))

    def test_repeated_rebinds_are_siblings_and_preserve_store(self):
        _, control, client, store, _ = fixture(self.root, self, "rebind")
        before_store = store.read_bytes()
        from tools.lab import deployment_instance
        self.setattr(deployment_instance, "identify_client_images", lambda *_: {
            "client_build": "baseline-307-321", "client_images": {"AetherGazer.exe": "a" * 64}})
        self.setattr(module.subprocess, "run", lambda *args, **kwargs: SimpleNamespace(returncode=0))
        first = module.main()
        first_runtime = Path(first["runtime_path"])
        self.setattr(module.sys, "argv", ["helper", "rebind", "--bundle", str(self.root), "--bundle-sha", "d" * 64,
            "--runtime", str(first_runtime), "--runtime-sha", first["runtime_sha256"], "--client", str(client)])
        second = module.main()
        second_runtime = Path(second["runtime_path"])
        self.assertNotEqual(first_runtime.parent, second_runtime.parent)
        self.assertEqual(first_runtime.parent.parent, control)
        self.assertEqual(second_runtime.parent.parent, control)
        self.assertEqual(store.read_bytes(), before_store)

    def test_rebind_rejects_control_outside_stable_root(self):
        _, control, _, store, runtime = fixture(self.root, self, "rebind")
        before = store.read_bytes()
        displaced = self.root / "displaced-control"
        displaced.mkdir()
        value = json.loads(runtime.read_text())
        profile_path = control / "profile.json"
        profile = json.loads(profile_path.read_text())
        deployment_path = control / "deployment.json"
        deployment = json.loads(deployment_path.read_text())
        deployment["control_root"] = str(displaced)
        profile["deployment_instance"] = make_spec(deployment_path, deployment)
        profile_spec = make_spec(profile_path, profile)
        value["profileSha256"] = profile_spec["sha256"]
        runtime_spec = make_spec(runtime, value)
        self.setattr(module.sys, "argv", ["helper", "rebind", "--bundle", str(self.root), "--bundle-sha", "d" * 64,
            "--runtime", runtime_spec["path"], "--runtime-sha", runtime_spec["sha256"], "--client", str(self.root / "client")])
        from tools.lab import deployment_instance
        self.setattr(deployment_instance, "identify_client_images", lambda *_: {
            "client_build": "baseline-307-321", "client_images": {"AetherGazer.exe": "a" * 64}})
        with self.assertRaisesRegex(Exception, "rebind-control-layout-invalid"):
            module.main()
        self.assertEqual(list(displaced.iterdir()), [])
        self.assertEqual(store.read_bytes(), before)

    def test_rebind_validation_failure_preserves_originals(self):
        _, _, _, _, runtime = fixture(self.root, self, "rebind")
        before = {p: p.read_bytes() for p in self.root.rglob("*.json")}
        from tools.lab import deployment_instance
        self.setattr(deployment_instance, "identify_client_images", lambda *_: {
            "client_build": "baseline-307-321", "client_images": {"AetherGazer.exe": "a" * 64}})
        self.setattr(module.subprocess, "run", lambda *args, **kwargs: SimpleNamespace(returncode=1))
        with self.assertRaises(Exception):
            module.main()
        self.assertTrue(runtime.exists())
        self.assertTrue(all(path.read_bytes() == raw for path, raw in before.items()))

    def test_rebind_rejects_untrusted_helper_or_sid(self):
        from tools.lab import deployment_instance
        for kind in ("helper", "sid"):
            with self.subTest(kind=kind):
                case = self.root / kind
                case.mkdir()
                app, _, _, _, _ = fixture(case, self, "rebind")
                self.setattr(deployment_instance, "identify_client_images", lambda *_: {
                    "client_build": "baseline-307-321", "client_images": {"AetherGazer.exe": "a" * 64}})
                if kind == "helper":
                    (app / "tools/deploy/rebind-container.ps1").write_bytes(b"tampered")
                else:
                    self.setattr(module.f, "sid", lambda: "wrong-sid")
                invoked = []
                self.setattr(module.f, "powershell", lambda *_: invoked.append(True))
                with self.assertRaises(Exception):
                    module.main()
                self.assertFalse(invoked)


if __name__ == "__main__":
    unittest.main()
