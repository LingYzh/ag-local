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

    def initialization_v3_contract(self):
        contract = self.initialization_contract()
        contract["format_version"] = 3
        contract["listeners"].append(
            {"capability": "battle_udp", "address": "127.0.0.1", "port": 18186}
        )
        contract["handlers"]["battle_udp"] = [100, 123, 130, 132]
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

    def test_initialization_v3_admits_fourth_battle_udp_listener(self):
        contract = self.initialization_v3_contract()
        manifest, _finder, _artifacts = self.admitted(contract)
        self.assertEqual(manifest["format_version"], 3)
        self.assertEqual(
            [row["capability"] for row in manifest["listeners"]],
            ["sdk", "gateway", "authentication", "battle_udp"],
        )
        self.assertEqual(
            manifest["listeners"][3],
            {"capability": "battle_udp", "address": "127.0.0.1", "port": 18186},
        )
        self.assertEqual(manifest["handlers"]["battle_udp"], [100, 123, 130, 132])

    def test_initialization_v3_rejects_missing_or_colliding_battle_udp_listener(self):
        missing = self.initialization_v3_contract()
        missing["listeners"].pop()
        with self.assertRaisesRegex(runtime.AdmissionError, "PHASE_CAPABILITY_MISMATCH"):
            self.admitted(missing)

        collision = self.initialization_v3_contract()
        collision["listeners"][3]["port"] = collision["listeners"][2]["port"]
        with self.assertRaisesRegex(runtime.AdmissionError, "LISTENER_PORT_COLLISION"):
            self.admitted(collision)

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

    def test_mail_catalog_uses_verified_bytes_and_rejects_missing_or_changed_declarations(self):
        name = "v5_server.business.h08_mail_catalog"
        contract = self.initialization_contract()
        package = Path(contract["modules"]["v5_server"]["path"])
        catalog = self.root / "h08_mail_catalog.py"
        catalog.write_bytes(b"VALUE = 'verified catalog'\n")
        contract["modules"]["v5_server.business"] = spec(package)
        contract["modules"][name] = spec(catalog)
        _, finder, _ = self.admitted(contract)
        catalog.write_bytes(b"VALUE = 'unapproved replacement'\n")
        module_spec = finder.find_spec(name)
        module = importlib.util.module_from_spec(module_spec)
        finder.exec_module(module)
        self.assertEqual(module.VALUE, "verified catalog")
        with self.assertRaisesRegex(runtime.AdmissionError, "FILE_HASH_MISMATCH"):
            self.admitted(contract)
        del contract["modules"][name]
        _, previous_finder, _ = self.admitted(contract)
        with self.assertRaisesRegex(runtime.AdmissionError, "UNDECLARED_MODULE"):
            previous_finder.find_spec(name)

    def test_item_use_module_uses_verified_bytes_and_rejects_missing_declaration(self):
        name = "v5_server.business.h08_item_use"
        contract = self.initialization_contract()
        package = Path(contract["modules"]["v5_server"]["path"])
        item_use = self.root / "h08_item_use.py"
        item_use.write_bytes(b"VALUE = 'verified item use'\n")
        contract["modules"]["v5_server.business"] = spec(package)
        contract["modules"][name] = spec(item_use)
        _, finder, _ = self.admitted(contract)
        item_use.write_bytes(b"VALUE = 'unapproved replacement'\n")
        module_spec = finder.find_spec(name)
        module = importlib.util.module_from_spec(module_spec)
        finder.exec_module(module)
        self.assertEqual(module.VALUE, "verified item use")
        with self.assertRaisesRegex(runtime.AdmissionError, "FILE_HASH_MISMATCH"):
            self.admitted(contract)
        del contract["modules"][name]
        _, previous_finder, _ = self.admitted(contract)
        with self.assertRaisesRegex(runtime.AdmissionError, "UNDECLARED_MODULE"):
            previous_finder.find_spec(name)

    def test_builder_hash_binds_mail_catalog_without_importing_its_source(self):
        config = self.initialization_config()
        catalog = self.root / "h08_mail_catalog.py"
        catalog.write_bytes(b"raise RuntimeError('catalog must not run during build')\n")
        name = "v5_server.business.h08_mail_catalog"
        config["modules"][name] = str(catalog)
        interpreter = self.base / "python.exe"
        observed = {"base": str(self.base), "paths": [str(self.base / "stdlib.zip"), str(self.base)],
                    "python": "3.14.6", "implementation": "CPython"}
        with patch.object(manifest_builder.subprocess, "run", return_value=SimpleNamespace(stdout=json.dumps(observed))):
            manifest_spec, _ = manifest_builder.build(
                config, interpreter, hashlib.sha256(interpreter.read_bytes()).hexdigest(),
                self.root / "mail-catalog-snapshot", self.root)
        manifest = json.loads(Path(manifest_spec["path"]).read_text(encoding="utf-8"))
        self.assertEqual(manifest["modules"][name], spec(catalog))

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

    def test_builder_emits_v3_when_battle_udp_is_declared(self):
        interpreter = self.base / "python.exe"
        config = self.initialization_config()
        config["listeners"].append(
            {"capability": "battle_udp", "address": "127.0.0.1", "port": 18186}
        )
        config["handlers"]["battle_udp"] = [100, 123, 130, 132]
        observed = {
            "base": str(self.base),
            "paths": [str(self.base / "stdlib.zip"), str(self.base)],
            "python": "3.14.6",
            "implementation": "CPython",
        }
        with patch.object(
            manifest_builder.subprocess,
            "run",
            return_value=SimpleNamespace(stdout=json.dumps(observed)),
        ):
            manifest_spec, _ = manifest_builder.build(
                config,
                interpreter,
                hashlib.sha256(interpreter.read_bytes()).hexdigest(),
                self.root / "init-v3-snapshot",
                self.root,
            )
        manifest = json.loads(Path(manifest_spec["path"]).read_text(encoding="utf-8"))
        self.assertEqual(manifest["format_version"], 3)
        self.assertEqual(
            [row["capability"] for row in manifest["listeners"]],
            ["sdk", "gateway", "authentication", "battle_udp"],
        )
        self.assertEqual(manifest["handlers"]["battle_udp"], [100, 123, 130, 132])

    def test_builder_reuses_hash_approved_runtime_without_probe_or_walk(self):
        interpreter = self.base / "python.exe"
        config = {"phase": "sdk", "entry": "v5_server.probe", "modules": {}, "artifacts": {},
                  "listeners": [{"capability": "sdk", "address": "127.0.0.1", "port": 18102}],
                  "handlers": {"sdk": ["synthetic_sdk"]}}
        approved_runtime = copy.deepcopy(self.contract["runtime"])
        approved_lock = Path(approved_runtime["lock"]["path"]).read_bytes()
        output = self.root / "approved-runtime-snapshot"
        expected_hash = hashlib.sha256(interpreter.read_bytes()).hexdigest()

        with (patch.object(manifest_builder.subprocess, "run", side_effect=AssertionError("probe called")),
              patch.object(manifest_builder.os, "walk", side_effect=AssertionError("walk called"))):
            manifest_spec, _ = manifest_builder.build(
                config, interpreter, expected_hash, output, self.root,
                approved_runtime=approved_runtime)

        manifest = json.loads(Path(manifest_spec["path"]).read_text(encoding="utf-8"))
        self.assertEqual(manifest["runtime"]["executable"], approved_runtime["executable"])
        self.assertEqual(manifest["runtime"]["base_prefix"], approved_runtime["base_prefix"])
        self.assertEqual(manifest["runtime"]["search_paths"], approved_runtime["search_paths"])
        self.assertEqual(manifest["runtime"]["files"], approved_runtime["files"])
        self.assertEqual((output / "runtime-lock.json").read_bytes(), approved_lock)
        self.assertEqual(manifest["runtime"]["lock"]["sha256"], hashlib.sha256(approved_lock).hexdigest())

    def test_default_builder_lock_bytes_keep_platform_newlines(self):
        interpreter = self.base / "python.exe"
        lib = self.base / "stdlib.zip"
        observed = {"base": str(self.base), "paths": [str(lib), str(self.base)],
                    "python": "3.14.6", "implementation": "CPython"}
        probe = SimpleNamespace(stdout=json.dumps(observed))
        config = {"phase": "sdk", "entry": "v5_server.probe", "modules": {}, "artifacts": {},
                  "listeners": [{"capability": "sdk", "address": "127.0.0.1", "port": 18102}],
                  "handlers": {"sdk": ["synthetic_sdk"]}}
        output = self.root / "default-lock-newline-snapshot"
        with patch.object(manifest_builder.subprocess, "run", return_value=probe):
            manifest_spec, _ = manifest_builder.build(
                config, interpreter, hashlib.sha256(interpreter.read_bytes()).hexdigest(),
                output, self.root)

        lock = {"format_version": 1, "implementation": "CPython", "python": "3.14.6",
                "installed_dependencies": [], "site_enabled": False}
        expected_path = self.root / "expected-runtime-lock.json"
        expected_path.write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
        expected = expected_path.read_bytes()
        self.assertEqual((output / "runtime-lock.json").read_bytes(), expected)
        manifest = json.loads(Path(manifest_spec["path"]).read_text(encoding="utf-8"))
        self.assertEqual(manifest["runtime"]["lock"]["sha256"], hashlib.sha256(expected).hexdigest())

    def test_builder_rejects_approved_executable_or_lock_mismatch(self):
        interpreter = self.base / "python.exe"
        expected_hash = hashlib.sha256(interpreter.read_bytes()).hexdigest()
        config = {"phase": "sdk", "entry": "v5_server.probe", "modules": {}, "artifacts": {},
                  "listeners": [{"capability": "sdk", "address": "127.0.0.1", "port": 18102}],
                  "handlers": {"sdk": ["synthetic_sdk"]}}
        approved_runtime = copy.deepcopy(self.contract["runtime"])
        approved_runtime["executable"]["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "approved interpreter declaration mismatch"):
            manifest_builder.build(config, interpreter, expected_hash,
                                   self.root / "bad-approved-executable", self.root,
                                   approved_runtime=approved_runtime)

        approved_runtime = copy.deepcopy(self.contract["runtime"])
        approved_runtime["lock"]["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "approved runtime lock hash mismatch"):
            manifest_builder.build(config, interpreter, expected_hash,
                                   self.root / "bad-approved-lock", self.root,
                                   approved_runtime=approved_runtime)

    def test_builder_rejects_approved_runtime_lock_with_extra_structure(self):
        interpreter = self.base / "python.exe"
        expected_hash = hashlib.sha256(interpreter.read_bytes()).hexdigest()
        config = {"phase": "sdk", "entry": "v5_server.probe", "modules": {}, "artifacts": {},
                  "listeners": [{"capability": "sdk", "address": "127.0.0.1", "port": 18102}],
                  "handlers": {"sdk": ["synthetic_sdk"]}}
        approved_runtime = copy.deepcopy(self.contract["runtime"])
        lock_path = Path(approved_runtime["lock"]["path"])
        original_lock = lock_path.read_bytes()
        try:
            lock_path.write_text(json.dumps({
                "format_version": 1, "implementation": "CPython", "python": "3.14.6",
                "installed_dependencies": [], "site_enabled": False, "unexpected": True,
            }), encoding="utf-8")
            approved_runtime["lock"]["sha256"] = hashlib.sha256(lock_path.read_bytes()).hexdigest()
            with self.assertRaisesRegex(ValueError, "approved runtime lock structure invalid"):
                manifest_builder.build(config, interpreter, expected_hash,
                                       self.root / "bad-approved-lock-structure", self.root,
                                       approved_runtime=approved_runtime)
        finally:
            lock_path.write_bytes(original_lock)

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
