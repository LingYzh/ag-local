import ast
import json
from contextlib import nullcontext
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch


from v5_server.business.h09_sqlite_store import SQLiteStateStore, canonical, import_validated_legacy


def check_client_backup(tmp_path):
    source = Path(__file__).resolve().parents[2] / "tools/lab/current_user_client.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    node = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "backup_store")
    def require(condition, code):
        if not condition:
            raise ValueError(code)
    runtime = SimpleNamespace(plain=lambda path, directory=False: Path(path), pinned=lambda path, sha: Path(path),
                              read_json=lambda path: json.loads(path.read_bytes()), require=require)
    namespace = {"runtime": runtime}
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(source), "exec"), namespace)
    binding = {"session_config_sha256": "1" * 64, "seed_sha256": "2" * 64,
               "content_config_sha256": "3" * 64}
    state = {"format_version": 7, "binding": binding, "revision": 2, "role_transactions": [],
             "daily_sign_claims": [], "seven_day_sign_claims": [], "monthly_card_claims": []}
    database = (tmp_path / "save.sqlite3").resolve()
    import_validated_legacy(database, state=state, original_json=canonical(state), save_id="fixture",
                            binding=binding, domains={})
    with SQLiteStateStore(database, binding=binding, save_id="fixture") as store:
        store.seal_import()
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"format_version": 8, "storage_kind": "sqlite-events-v1",
                                  "path": str(database), "save_id": "fixture", "binding": binding}))
    data = {"profile": {"format_version": 4, "store_path": str(database)},
            "approved": {"artifacts": {"settings_store_config": {"path": str(config), "sha256": "fixture"}}},
            "layout": {"installation_id": "fixture"}}
    run = tmp_path / "run"
    run.mkdir()
    commit = namespace["backup_store"](data, run)
    backup = run / "settings-before.private.sqlite3"
    assert backup.exists() and not (run / "settings-before.private.json").exists()
    with SQLiteStateStore(backup, binding=binding, save_id="fixture", readonly=True) as saved:
        assert saved.revision == 2 and saved.commit_id == commit and saved.is_import_sealed()


def check_launch_backup_policy(tmp_path, version, opt_in, expected):
    source = Path(__file__).resolve().parents[2] / "tools/lab/current_user_client.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    node = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "execute")
    binding = {"instanceId": "instance", "manifestSha256": "manifest", "profileSha256": "profile"}
    data = {"profile": {"format_version": version}, "profileSha256": "profile",
            "layout": {"state_root": tmp_path, "client_logs_root": tmp_path}, "adapter": {}}
    source = tmp_path / "standard"
    runtime = SimpleNamespace(verified_inputs=lambda *a: data, ensure_state_source_disjoint=lambda *a: source,
                              sync_game_config=Mock(),
                              check_state=lambda *a: None, service_binding=lambda *a: binding,
                              verify_network=lambda *a: None, verify_trust=lambda *a: None,
                              Lease=lambda *a: nullcontext(), require=lambda condition, code: None if condition else (_ for _ in ()).throw(AssertionError(code)),
                              plain=lambda path, **kw: path, ClientImageLocks=lambda *a: nullcontext())
    backup = Mock()
    namespace = {"runtime": runtime, "backup_store": backup, "manager_event": Mock(),
                 "run_broker": Mock(return_value={"started": True}),
                 "uuid": SimpleNamespace(uuid4=lambda: "run")}
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(source), "exec"), namespace)
    args = SimpleNamespace(deployment="deployment", deployment_sha="sha", mode="launch",
                           expected_instance="instance", expected_manifest="manifest",
                           expected_profile_sha="profile", backup_store=opt_in)
    assert namespace["execute"](args, {}) == {"started": True}
    runtime.sync_game_config.assert_called_once_with(tmp_path, source)
    assert backup.called is expected
    if expected:
        backup.assert_called_once_with(data, tmp_path / "run")


def check_main_parses_backup_opt_in(flag, expected):
    import argparse
    import sys

    source = Path(__file__).resolve().parents[2] / "tools/lab/current_user_client.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    nodes = [node for node in tree.body if isinstance(node, (ast.ClassDef, ast.FunctionDef))
             and node.name in ("QuietParser", "main")]
    execute = Mock(return_value={})
    namespace = {"argparse": argparse, "Path": Path, "execute": execute, "json": json}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(source), "exec"), namespace)
    with patch.object(sys, "argv", ["client", "--deployment", "x", "--deployment-sha", "sha",
                                     "--mode", "launch", *flag]):
        assert namespace["main"]() == 0
    assert execute.call_args.args[0].backup_store is expected


class SqliteClientBackupTests(unittest.TestCase):
    def test_sqlite_backup(self):
        with tempfile.TemporaryDirectory() as directory:
            check_client_backup(Path(directory))

    def test_launch_policy(self):
        for version, flag, expected in ((4, False, False), (4, True, True),
                                        (3, False, True), (3, True, True)):
            with self.subTest(version=version, flag=flag), tempfile.TemporaryDirectory() as directory:
                check_launch_backup_policy(Path(directory), version, flag, expected)

    def test_cli_flag(self):
        for flag, expected in (([], False), (["--backup-store"], True)):
            with self.subTest(flag=flag):
                check_main_parses_backup_opt_in(flag, expected)
