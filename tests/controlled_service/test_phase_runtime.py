"""Synthetic admission failures must occur before a business module is imported."""
import copy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

_BUILDER_PATH = Path(__file__).resolve().parents[2] / "tools/runtime/build_phase_manifest.py"
_BUILDER_SPEC = importlib.util.spec_from_file_location("build_phase_manifest", _BUILDER_PATH)
manifest_builder = importlib.util.module_from_spec(_BUILDER_SPEC)
_BUILDER_SPEC.loader.exec_module(manifest_builder)
_RUNTIME_PATH = Path(__file__).resolve().parents[2] / "v5_server/bootstrap/phase_runtime.py"
_RUNTIME_SPEC = importlib.util.spec_from_file_location("phase_runtime", _RUNTIME_PATH)
runtime = importlib.util.module_from_spec(_RUNTIME_SPEC)
_RUNTIME_SPEC.loader.exec_module(runtime)


def spec(path):
    return {"path": str(path.resolve()), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


class PhaseAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.base = self.root / "runtime"
        self.base.mkdir()
        exe = self.base / "python.exe"
        exe.write_bytes(b"synthetic interpreter")
        lib = self.base / "stdlib.zip"
        lib.write_bytes(b"synthetic stdlib")
        self.entry = self.root / "probe.py"
        self.entry.write_text('raise RuntimeError("never executed during admission")', encoding="utf-8")
        init = self.root / "__init__.py"
        init.write_bytes(b"")
        lock = self.root / "runtime-lock.json"
        lock.write_text(json.dumps({"format_version": 1, "implementation": "CPython", "python": "3.14.6",
                                    "installed_dependencies": [], "site_enabled": False}), encoding="utf-8")
        self.contract = {
            "format_version": 1, "phase": "sdk", "disabled_phases": list(runtime.PHASES[1:]),
            "listeners": [{"capability": "sdk", "address": "127.0.0.1", "port": 18102}],
            "handlers": {"sdk": ["synthetic_probe"]}, "required_roles": [], "artifacts": {},
            "entry": "v5_server.probe", "modules": {"v5_server": spec(init), "v5_server.probe": spec(self.entry)},
            "runtime": {"executable": spec(exe), "base_prefix": str(self.base),
                        "search_paths": [str(lib), str(self.base)], "files": [spec(exe), spec(lib)], "lock": spec(lock)},
            "environment": {"AG_LOCAL_TEST": "synthetic"}, "cwd": str(self.root),
            "bootstrap": spec(Path(runtime.__file__))}

    def admitted(self, contract=None, *, env=None, paths=None, flags=None):
        contract = contract or self.contract
        raw = json.dumps(contract).encode()
        flags = flags or SimpleNamespace(isolated=True, no_site=True, dont_write_bytecode=True)
        # A minimal synthetic interpreter boundary; real subprocess validation is separate.
        with (patch.object(runtime.sys, "flags", flags),
              patch.object(runtime.sys, "executable", self.contract["runtime"]["executable"]["path"]),
              patch.object(runtime.sys, "base_prefix", str(self.base)),
              patch.object(runtime.sys, "path", paths or self.contract["runtime"]["search_paths"]),
              patch.dict(runtime.sys.modules, {runtime.__name__: runtime}, clear=True),
              patch.dict(runtime.os.environ, env or self.contract["environment"], clear=True),
              patch.object(runtime.Path, "cwd", return_value=self.root),
              patch.object(runtime.platform, "python_version", return_value="3.14.6"),
              patch.object(runtime.platform, "python_implementation", return_value="CPython")):
            return runtime.admit(raw, hashlib.sha256(raw).hexdigest())

    def initialization_contract(self):
        contract = copy.deepcopy(self.contract)
        contract["format_version"] = 2
        contract["phase"] = "initialization"
        contract["enabled_phases"] = list(runtime.INITIALIZATION_ENABLED_PHASES)
        contract["disabled_phases"] = ["hall"]
        contract["listeners"] = [
            {"capability": capability, "address": "127.0.0.1", "port": port}
            for capability, port in (("sdk", 18102), ("gateway", 18183), ("authentication", 18184))]
        contract["handlers"] = {"sdk": ["synthetic_sdk"], "gateway": [10038],
                                 "authentication": [10038]}
        roles = ["schema", "login_plan", "seed", "content_config", "protocol_overlay"]
        contract["required_roles"] = roles
        contract["artifacts"] = {}
        for role in roles:
            path = self.root / f"{role}.json"
            path.write_text(json.dumps({"synthetic_role": role}), encoding="utf-8")
            contract["artifacts"][role] = spec(path)
        return contract

    def test_current_stage_admits_without_future_roles(self):
        manifest, finder, artifacts = self.admitted()
        self.assertEqual(manifest["phase"], "sdk")
        self.assertEqual(set(manifest), {
            "format_version", "phase", "disabled_phases", "listeners", "handlers", "required_roles",
            "artifacts", "entry", "modules", "runtime", "environment", "cwd", "bootstrap"})
        self.assertEqual(dict(artifacts), {})
        self.assertEqual(finder.sources["v5_server.probe"][0], self.entry.read_bytes())
        # Hash-check and use are the same immutable captured bytes, even after a replacement.
        self.entry.write_bytes(b"replacement")
        self.assertNotEqual(finder.sources["v5_server.probe"][0], self.entry.read_bytes())

    def test_default_phase_and_capability_contract_is_stable(self):
        self.assertEqual(runtime.PHASES, ("sdk", "gateway", "authentication", "initialization", "hall"))
        self.assertEqual(runtime.LEGACY_PHASES, ("sdk", "gateway", "authentication"))
        self.assertEqual(runtime.CAPABILITIES, {
            "sdk": {"sdk"}, "gateway": {"sdk", "gateway"},
            "authentication": {"sdk", "gateway", "authentication"},
            "initialization": {"sdk", "gateway", "authentication"}})

    def test_initialization_v2_admits_shared_listeners_and_later_roles(self):
        contract = self.initialization_contract()
        manifest, finder, artifacts = self.admitted(contract)
        self.assertEqual(manifest["enabled_phases"], ["sdk", "gateway", "authentication", "initialization"])
        self.assertEqual(manifest["disabled_phases"], ["hall"])
        self.assertEqual({row["capability"] for row in manifest["listeners"]},
                         {"sdk", "gateway", "authentication"})
        self.assertEqual(set(artifacts), set(contract["required_roles"]))
        self.assertEqual(finder.sources["v5_server.probe"][0], self.entry.read_bytes())

    def test_initialization_v2_rejects_invalid_phase_declarations_and_roles(self):
        invalid = []
        for phase in ("sdk", "authentication", "hall"):
            contract = self.initialization_contract()
            contract["phase"] = phase
            invalid.append(contract)
        contract = self.initialization_contract()
        del contract["enabled_phases"]
        invalid.append(contract)
        for enabled in (["sdk", "gateway", "authentication"],
                        ["sdk", "gateway", "authentication", "initialization", "hall"]):
            contract = self.initialization_contract()
            contract["enabled_phases"] = enabled
            invalid.append(contract)
        contract = self.initialization_contract()
        contract["disabled_phases"] = ["initialization", "hall"]
        invalid.append(contract)
        for format_version in (2.0, True):
            contract = self.initialization_contract()
            contract["format_version"] = format_version
            invalid.append(contract)
        for role in runtime.INITIALIZATION_REQUIRED_ROLES:
            contract = self.initialization_contract()
            contract["required_roles"].remove(role)
            del contract["artifacts"][role]
            invalid.append(contract)
        contract = self.initialization_contract()
        contract["listeners"] = contract["listeners"][:2] + [
            {"capability": "initialization", "address": "127.0.0.1", "port": 18184}]
        invalid.append(contract)
        contract = self.initialization_contract()
        contract["listeners"][2]["port"] = contract["listeners"][1]["port"]
        invalid.append(contract)
        contract = self.initialization_contract()
        contract["listeners"][0]["address"] = "0.0.0.0"
        invalid.append(contract)
        contract = self.initialization_contract()
        contract["handlers"]["initialization"] = ["fake_listener"]
        invalid.append(contract)
        for contract in invalid:
            with self.subTest(contract=contract), self.assertRaises(runtime.AdmissionError):
                self.admitted(contract)

    def test_initialization_v2_requires_a_verified_entry_module(self):
        contract = self.initialization_contract()
        contract["modules"]["v5_server.probe"]["sha256"] = "0" * 64
        with self.assertRaisesRegex(runtime.AdmissionError, "FILE_HASH_MISMATCH"):
            self.admitted(contract)

    def test_v2_admission_failure_does_not_import_entry_or_emit_ready(self):
        contract = self.initialization_contract()
        marker = self.root / "READY"
        self.entry.write_text(f"open({str(marker)!r}, 'w').write('READY')", encoding="utf-8")
        contract["modules"]["v5_server.probe"] = spec(self.entry)
        contract["required_roles"].remove("content_config")
        del contract["artifacts"]["content_config"]
        raw = json.dumps(contract).encode()
        manifest_path = self.root / "phase-manifest.json"
        manifest_path.write_bytes(raw)
        class Parser:
            def __init__(self, **_kwargs):
                pass

            def add_argument(self, *_args, **_kwargs):
                pass

            def parse_args(self):
                return SimpleNamespace(manifest=manifest_path,
                                       manifest_sha256=hashlib.sha256(raw).hexdigest(),
                                       instance_id="synthetic-instance")

        flags = SimpleNamespace(isolated=True, no_site=True, dont_write_bytecode=True)
        with (patch.object(runtime.argparse, "ArgumentParser", Parser),
              patch.object(runtime.sys, "flags", flags),
              patch.object(runtime.sys, "executable", self.contract["runtime"]["executable"]["path"]),
              patch.object(runtime.sys, "base_prefix", str(self.base)),
              patch.object(runtime.sys, "path", self.contract["runtime"]["search_paths"]),
              patch.dict(runtime.sys.modules, {runtime.__name__: runtime}, clear=True),
              patch.dict(runtime.os.environ, self.contract["environment"], clear=True),
              patch.object(runtime.Path, "cwd", return_value=self.root),
              patch.object(runtime.platform, "python_version", return_value="3.14.6"),
              patch.object(runtime.platform, "python_implementation", return_value="CPython"),
              patch.object(runtime.sys, "stderr", new_callable=io.StringIO)):
            self.assertEqual(runtime.main(), 1)
        self.assertFalse(marker.exists())

    def test_builder_emits_v2_only_for_initialization(self):
        interpreter = self.base / "python.exe"
        lib = self.base / "stdlib.zip"
        observed = {"base": str(self.base), "paths": [str(lib), str(self.base)],
                    "python": "3.14.6", "implementation": "CPython"}
        probe = SimpleNamespace(stdout=json.dumps(observed))
        with patch.object(manifest_builder.subprocess, "run", return_value=probe):
            init_output = self.root / "init-snapshot"
            manifest_spec, _ = manifest_builder.build(
                self.initialization_config(), interpreter, hashlib.sha256(interpreter.read_bytes()).hexdigest(),
                init_output, self.root)
            init_manifest = json.loads(Path(manifest_spec["path"]).read_text(encoding="utf-8"))
            self.assertEqual(init_manifest["format_version"], 2)
            self.assertEqual(init_manifest["enabled_phases"], ["sdk", "gateway", "authentication", "initialization"])
            self.assertEqual(init_manifest["disabled_phases"], ["hall"])
            self.assertEqual({row["capability"] for row in init_manifest["listeners"]},
                             {"sdk", "gateway", "authentication"})
            legacy_config = {"phase": "sdk", "entry": "v5_server.probe", "modules": {}, "artifacts": {},
                             "listeners": [{"capability": "sdk", "address": "127.0.0.1", "port": 18102}],
                             "handlers": {"sdk": ["synthetic_sdk"]}}
            legacy_output = self.root / "legacy-snapshot"
            legacy_spec, _ = manifest_builder.build(
                legacy_config, interpreter, hashlib.sha256(interpreter.read_bytes()).hexdigest(),
                legacy_output, self.root)
            legacy_manifest = json.loads(Path(legacy_spec["path"]).read_text(encoding="utf-8"))
            self.assertEqual(legacy_manifest["format_version"], 1)
            self.assertNotIn("enabled_phases", legacy_manifest)

    def test_builder_rejects_unsafe_initialization_declarations(self):
        interpreter = self.base / "python.exe"
        invalid = []
        config = self.initialization_config()
        config["listeners"] = config["listeners"][:2]
        invalid.append(config)
        config = self.initialization_config()
        config["listeners"][2]["capability"] = "initialization"
        invalid.append(config)
        config = self.initialization_config()
        config["listeners"][2]["port"] = config["listeners"][1]["port"]
        invalid.append(config)
        config = self.initialization_config()
        config["listeners"][0]["address"] = "0.0.0.0"
        invalid.append(config)
        config = self.initialization_config()
        config["handlers"]["initialization"] = ["fake_listener"]
        invalid.append(config)
        config = self.initialization_config()
        del config["artifacts"]["content_config"]
        invalid.append(config)
        expected_hash = hashlib.sha256(interpreter.read_bytes()).hexdigest()
        for index, config in enumerate(invalid):
            with self.subTest(config=config), self.assertRaises(ValueError):
                manifest_builder.build(config, interpreter, expected_hash,
                                       self.root / f"invalid-snapshot-{index}", self.root)

    def initialization_config(self):
        contract = self.initialization_contract()
        return {"phase": contract["phase"], "entry": contract["entry"], "modules": {
                    name: spec_path["path"] for name, spec_path in contract["modules"].items()},
                "artifacts": {name: artifact["path"] for name, artifact in contract["artifacts"].items()},
                "listeners": contract["listeners"], "handlers": contract["handlers"]}

    def test_entry_tamper_blocks_import(self):
        self.entry.write_bytes(b"replacement")
        with self.assertRaisesRegex(runtime.AdmissionError, "FILE_HASH_MISMATCH"):
            self.admitted()

    def test_dependency_tamper_blocks_import(self):
        Path(self.contract["modules"]["v5_server"]["path"]).write_bytes(b"replacement")
        with self.assertRaisesRegex(runtime.AdmissionError, "FILE_HASH_MISMATCH"):
            self.admitted()

    def test_runtime_content_tamper_blocks_import(self):
        (self.base / "stdlib.zip").write_bytes(b"replacement")
        with self.assertRaisesRegex(runtime.AdmissionError, "FILE_HASH_MISMATCH"):
            self.admitted()

    def test_unlocked_runtime_file_blocks_import(self):
        (self.base / "undeclared.py").write_bytes(b"replacement")
        with self.assertRaisesRegex(runtime.AdmissionError, "RUNTIME_FILE_SET"):
            self.admitted()

    def test_environment_deviation_blocks_import(self):
        with self.assertRaisesRegex(runtime.AdmissionError, "ENVIRONMENT_MISMATCH"):
            self.admitted(env={"AG_LOCAL_TEST": "synthetic", "PYTHONPATH": "undeclared"})

    def test_search_path_deviation_blocks_import(self):
        with self.assertRaisesRegex(runtime.AdmissionError, "MODULE_PATH_MISMATCH"):
            self.admitted(paths=[str(self.root)])

    def test_missing_entry_blocks_import(self):
        self.entry.unlink()
        with self.assertRaises(FileNotFoundError):
            self.admitted()

    def test_stage_role_and_listener_contract(self):
        bad = []
        c = copy.deepcopy(self.contract)
        c["phase"] = "hall"
        bad.append(c)
        c = copy.deepcopy(self.contract)
        c["phase"] = "initialization"
        bad.append(c)
        c = copy.deepcopy(self.contract)
        c["listeners"][0]["address"] = "0.0.0.0"
        bad.append(c)
        c = copy.deepcopy(self.contract)
        c["listeners"][0]["capability"] = "authentication"
        bad.append(c)
        c = copy.deepcopy(self.contract)
        c["disabled_phases"] = []
        bad.append(c)
        c = copy.deepcopy(self.contract)
        c["required_roles"] = ["seed"]
        c["artifacts"] = {"seed": self.contract["modules"]["v5_server"]}
        bad.append(c)
        c = copy.deepcopy(self.contract)
        c["handlers"] = {"sdk": []}
        bad.append(c)
        for c in bad:
            with self.subTest(contract=c), self.assertRaises(runtime.AdmissionError):
                self.admitted(c)

    def test_gateway_requires_schema_only_for_enabled_stage(self):
        c = copy.deepcopy(self.contract)
        c["phase"] = "gateway"
        c["disabled_phases"] = ["sdk", "authentication", "initialization", "hall"]
        c["listeners"][0]["capability"] = "gateway"
        c["handlers"] = {"gateway": [10038]}
        with self.assertRaisesRegex(runtime.AdmissionError, "SCHEMA_ROLE_REQUIRED"):
            self.admitted(c)
        c["required_roles"] = ["schema"]
        c["artifacts"] = {"schema": spec(self.entry)}
        self.assertEqual(self.admitted(c)[0]["phase"], "gateway")

    def test_no_site_required(self):
        with self.assertRaisesRegex(runtime.AdmissionError, "ISOLATION_FLAGS"):
            self.admitted(flags=SimpleNamespace(isolated=True, no_site=False, dont_write_bytecode=True))

    def test_manifest_digest_is_pinned(self):
        with self.assertRaisesRegex(runtime.AdmissionError, "MANIFEST_HASH_MISMATCH"):
            runtime.admit(b"{}", "0" * 64)
