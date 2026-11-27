from pathlib import Path
import hashlib
import json
import subprocess
import sys
from unittest.mock import patch

import pytest

from tools.deploy.save_storage import read_sqlite_save
from v5_server.business.h09_sqlite_store import (
    SQLiteStateStore, StoreError, canonical, import_validated_legacy,
)


def test_sqlite_metadata_is_bounded_and_identity_checked(tmp_path):
    binding = {name: str(i) * 64 for i, name in enumerate(
        ("session_config_sha256", "seed_sha256", "content_config_sha256"), 1)}
    state = {"format_version": 7, "binding": binding, "revision": 4,
             "role_transactions": [{"kind": "test"}] * 50,
             "daily_sign_claims": [], "seven_day_sign_claims": [], "monthly_card_claims": []}
    metadata = {"nickname": "Player", "level": 42, "origin": "inherited"}
    domain = {"version": 1, "ruleset_id": "metadata-v1", "context_sha256": "4" * 64,
              "frontier": {}, "payload": canonical(metadata)}
    path = (tmp_path / "save.sqlite3").resolve()
    import_validated_legacy(path, state=state, original_json=canonical(state), save_id="fixture",
                            binding=binding, domains={"metadata": domain})
    with patch.object(SQLiteStateStore, "read_history", side_effect=AssertionError("history read")):
        result = read_sqlite_save(path, binding, "fixture", metadata=True)
    assert (result["revision"], result["transaction_count"], result["nickname"]) == (4, 50, "Player")
    with pytest.raises(StoreError):
        read_sqlite_save(path, binding, "wrong")
    missing = (tmp_path / "missing.sqlite3").resolve()
    with pytest.raises(StoreError):
        read_sqlite_save(missing, binding, "fixture")
    assert not missing.exists()


def test_sqlite_metadata_rejects_noncanonical_or_wrong_types(tmp_path):
    binding = {name: str(i) * 64 for i, name in enumerate(
        ("session_config_sha256", "seed_sha256", "content_config_sha256"), 1)}
    state = {"format_version": 7, "binding": binding, "revision": 0,
             "role_transactions": [], "daily_sign_claims": [],
             "seven_day_sign_claims": [], "monthly_card_claims": []}
    domain = {"version": 1, "ruleset_id": "metadata-v1", "context_sha256": "4" * 64,
              "frontier": {}, "payload": canonical({"nickname": "P", "level": True, "origin": "new"})}
    path = (tmp_path / "save.db").resolve()
    import_validated_legacy(path, state=state, original_json=canonical(state), save_id="fixture",
                            binding=binding, domains={"metadata": domain})
    with pytest.raises(ValueError):
        read_sqlite_save(path, binding, "fixture", metadata=True)


def test_pinned_isolated_cli_reads_identity_and_fails_for_wrong_pin(tmp_path):
    root = Path(__file__).resolve().parents[2]
    def spec(path, content=None):
        if content is not None:
            path.write_bytes(canonical(content))
        return {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    roles = {name: {"sha256": str(i) * 64} for i, name in enumerate(
        ("local_session_config", "seed", "content_config"), 1)}
    binding = {"session_config_sha256": "1" * 64, "seed_sha256": "2" * 64,
               "content_config_sha256": "3" * 64}
    state = {"format_version": 7, "binding": binding, "revision": 2,
             "role_transactions": [], "daily_sign_claims": [],
             "seven_day_sign_claims": [], "monthly_card_claims": []}
    domain = {"version": 1, "ruleset_id": "metadata-v1", "context_sha256": "4" * 64,
              "frontier": {}, "payload": canonical({"nickname": "P", "level": 2, "origin": "new"})}
    save = (tmp_path / "save.sqlite3").resolve()
    import_validated_legacy(save, state=state, original_json=canonical(state), save_id="fixture",
                            binding=binding, domains={"metadata": domain})
    roles["settings_store_config"] = spec(tmp_path / "config.json", {
        "format_version": 8, "storage_kind": "sqlite-events-v1", "path": str(save),
        "binding": binding, "save_id": "fixture", "archive_text_policy": {},
        **{key: "4" * 64 for key in ("navigation_catalog_sha256", "progression_catalog_sha256",
            "daily_sign_asset_sha256", "seven_day_activity_asset_sha256", "reward_capture_sha256",
            "role_gift_rules_sha256")}})
    paths = {"v5_server": "v5_server/__init__.py", "v5_server.business": "v5_server/business/__init__.py",
             **{"v5_server.business." + name: "v5_server/business/" + name + ".py" for name in
                ("h06_session", "h09_history", "h09_sqlite_schema", "h09_sqlite_store")}}
    approved = spec(tmp_path / "approved.json", {"artifacts": roles,
                    "modules": {key: spec(root / path) for key, path in paths.items()}})
    deployment = spec(tmp_path / "deployment.json", {"installation_id": "fixture"})
    profile = spec(tmp_path / "profile.json", {"format_version": 4, "store_kind": "sqlite-events-v1",
                   "store_path": str(save), "approved_manifest": approved, "deployment_instance": deployment,
                   "python": {}, "client_plan_template": {}, "launch_files": {}, "guard_hashes": {},
                   "data_root": str(tmp_path), "ttl_seconds": None, "client_adapter_manifest": {}})
    args = [sys.executable, "-I", "-S", "-B", "-X", "utf8", str(root / "tools/deploy/save_storage.py"),
            "--profile", profile["path"], "--profile-sha", profile["sha256"]]
    result = subprocess.run(args, capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["revision"] == 2
    args[-1] = "0" * 64
    assert subprocess.run(args, capture_output=True, timeout=10).returncode != 0
