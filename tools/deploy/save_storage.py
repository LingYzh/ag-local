"""Bounded, read-only access to SQLite save headers and display metadata."""
from pathlib import Path


def _cli():
    """--profile PATH --profile-sha SHA256; emits one JSON summary or exits nonzero."""
    import argparse
    import hashlib
    import json
    import sys
    from datetime import datetime, timezone

    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", required=True)
    parser.add_argument("--profile-sha", required=True)
    parser.add_argument("--display-metadata", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]

    def verified(path, expected, limit=16 * 1024 * 1024):
        if type(expected) is not str or len(expected) != 64 or any(c not in "0123456789abcdef" for c in expected):
            raise ValueError("pin-invalid")
        with Path(path).open("rb") as stream:
            raw = stream.read(limit + 1)
        if len(raw) > limit or hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError("pin-mismatch")
        return raw

    def obj(spec):
        return json.loads(verified(spec["path"], spec["sha256"]))

    profile = json.loads(verified(args.profile, args.profile_sha, 128 * 1024))
    profile_fields = {"format_version", "python", "approved_manifest", "client_plan_template", "launch_files",
                      "guard_hashes", "data_root", "store_path", "ttl_seconds", "deployment_instance",
                      "client_adapter_manifest", "store_kind"}
    if (type(profile) is not dict or set(profile) != profile_fields or profile.get("format_version") != 4
            or profile.get("store_kind") != "sqlite-events-v1"):
        raise ValueError("profile-invalid")
    approved = obj(profile["approved_manifest"])
    deployment = obj(profile["deployment_instance"])
    config = obj(approved["artifacts"]["settings_store_config"])
    binding = {key: approved["artifacts"][role]["sha256"] for key, role in (
        ("session_config_sha256", "local_session_config"), ("seed_sha256", "seed"),
        ("content_config_sha256", "content_config"))}
    config_fields = {"format_version", "path", "binding", "archive_text_policy", "navigation_catalog_sha256",
                     "progression_catalog_sha256", "daily_sign_asset_sha256", "seven_day_activity_asset_sha256",
                     "reward_capture_sha256", "role_gift_rules_sha256", "storage_kind", "save_id"}
    if (type(config) is not dict or set(config) != config_fields or config.get("format_version") != 8
            or config.get("storage_kind") != "sqlite-events-v1"
            or config.get("path") != profile.get("store_path") or config.get("binding") != binding
            or config.get("save_id") != deployment.get("installation_id")):
        raise ValueError("binding-invalid")
    for name in ("h09_history", "h09_sqlite_schema", "h09_sqlite_store"):
        spec = approved["modules"]["v5_server.business." + name]
        expected = root / "v5_server" / "business" / (name + ".py")
        if spec["path"] != str(expected):
            raise ValueError("module-path-invalid")
        verified(expected, spec["sha256"])
    for name, relative in (("v5_server", "v5_server/__init__.py"),
                           ("v5_server.business", "v5_server/business/__init__.py"),
                           ("v5_server.business.h06_session", "v5_server/business/h06_session.py")):
        spec = approved["modules"][name]
        expected = root / relative
        if spec["path"] != str(expected):
            raise ValueError("module-path-invalid")
        verified(expected, spec["sha256"])
    sys.path.insert(0, str(root))
    value = read_sqlite_save(profile["store_path"], binding, config["save_id"], metadata=True)
    if not 0 <= value["revision"] <= 2**53 - 1 or not 0 <= value["transaction_count"] <= 2**53 - 1:
        raise ValueError("summary-invalid")
    result = {"verified": True, "revision": value["revision"], "transactionCount": value["transaction_count"],
              "updatedAt": datetime.fromtimestamp(value["updated_at_ms"] / 1000, timezone.utc).isoformat()}
    if args.display_metadata:
        result.update(valid=True, nickname=value["nickname"], level=value["level"], origin=value["origin"],
                      updated_at_ms=value["updated_at_ms"])
    return result


def read_sqlite_save(path, binding, save_id, *, metadata=False):
    from v5_server.business.h09_sqlite_store import SQLiteStateStore, canonical, parse

    path = Path(path)
    with SQLiteStateStore(path, binding=binding, save_id=save_id, readonly=True) as store:
        result = {"revision": store.revision, "transaction_count": store.heads["role"].count,
                  "commit_id": store.commit_id, "updated_at_ms": path.stat().st_mtime_ns // 1000000}
        if metadata:
            domain = store.load_domain("metadata", require_current=True)
            if domain is None:
                raise ValueError("metadata-missing")
            raw = domain["payload"]
            value = parse(raw)
            if (type(value) is not dict or set(value) != {"nickname", "level", "origin"}
                    or type(value["nickname"]) is not str or type(value["level"]) is not int
                    or value["level"] < 0 or value["origin"] not in ("inherited", "new")
                    or canonical(value) != raw):
                raise ValueError("metadata-invalid")
            result.update(value)
        return result


if __name__ == "__main__":
    import json
    try:
        print(json.dumps(_cli(), ensure_ascii=True, separators=(",", ":")))
    except Exception:
        raise SystemExit(1)
