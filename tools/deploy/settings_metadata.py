"""Read pinned save metadata and construct immutable client rebindings."""
import argparse
import json
import subprocess
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import first_run as f


def spec_read(spec, limit=f.MAX_JSON):
    f.require(type(spec) is dict and set(spec) == {"path", "sha256"}, "spec-invalid")
    raw = f.read(Path(spec["path"]), limit)
    f.require(f.digest(raw) == spec["sha256"], "spec-pin")
    return raw


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("metadata", "identify", "rebind"))
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--bundle-sha", required=True)
    parser.add_argument("--external-runtime", action="store_true")
    parser.add_argument("--runtime")
    parser.add_argument("--runtime-sha")
    parser.add_argument("--client")
    args = parser.parse_args()
    if args.external_runtime:
        bundle_root = f.plain(Path(args.bundle), directory=True)
        manifest_raw = f.read(bundle_root / "bundle-manifest.json")
        f.require(type(args.bundle_sha) is str and f.HASH.fullmatch(args.bundle_sha)
                  and f.digest(manifest_raw) == args.bundle_sha, "bundle-pin")
        manifest = f.parse(manifest_raw)
        runtime_exe = manifest["runtime"]["executable"]
        f.require(type(runtime_exe) is dict and set(runtime_exe) == {"path", "sha256"}
                  and runtime_exe["path"] == "runtime/python.exe" and type(runtime_exe["sha256"]) is str
                  and f.HASH.fullmatch(runtime_exe["sha256"]), "bundle-runtime-executable")
        runtime_root = f.plain(bundle_root / "runtime", directory=True)
        interpreter = f.plain(Path(sys.executable))
        f.require(not interpreter.is_relative_to(runtime_root)
                  and f.file_hash(interpreter) == runtime_exe["sha256"], "external-runtime-invalid")
    root, release, bundle_files = f.bundle_inputs(Path(args.bundle), args.bundle_sha, sources_only=args.external_runtime)
    sys.path.insert(0, str(root / "application"))
    from tools.lab import deployment_instance
    if args.mode == "identify":
        identified = deployment_instance.identify_client_images(Path(args.client), release["native"]["client_sha256"])
        return {"valid": True, "client_build": identified["client_build"]}
    f.require(type(args.runtime) is str and type(args.runtime_sha) is str
              and f.HASH.fullmatch(args.runtime_sha), "runtime-pin-invalid")
    runtime_path = f.plain(Path(args.runtime))
    runtime_raw = f.read(runtime_path)
    f.require(f.digest(runtime_raw) == args.runtime_sha, "runtime-pin")
    runtime = f.parse(runtime_raw)
    f.require(type(runtime) is dict and set(runtime) == {"version", "profilePath", "profileSha256", "entryPoint"}
              and type(runtime["version"]) is int and runtime["version"] == 1
              and type(runtime["profilePath"]) is str and type(runtime["profileSha256"]) is str
              and f.HASH.fullmatch(runtime["profileSha256"]) and type(runtime["entryPoint"]) is str,
              "runtime-contract")
    profile = f.parse(spec_read({"path": runtime["profilePath"], "sha256": runtime["profileSha256"]}))
    deployment = f.parse(spec_read(profile["deployment_instance"]))
    if args.mode == "metadata":
        if profile.get("format_version") == 4:
            f.require(profile.get("store_kind") == "sqlite-events-v1", "store-kind-invalid")
            approved = f.parse(spec_read(profile["approved_manifest"], 32 * 1024 * 1024))
            config = f.parse(spec_read(approved["artifacts"]["settings_store_config"]))
            f.require(config.get("format_version") == 8 and config.get("storage_kind") == "sqlite-events-v1"
                      and config.get("save_id") == deployment.get("installation_id")
                      and config.get("path") == profile.get("store_path")
                      and config.get("binding") == {
                          "session_config_sha256": approved["artifacts"]["local_session_config"]["sha256"],
                          "seed_sha256": approved["artifacts"]["seed"]["sha256"],
                          "content_config_sha256": approved["artifacts"]["content_config"]["sha256"]},
                      "store-binding-invalid")
            from tools.deploy.save_storage import read_sqlite_save
            value = read_sqlite_save(f.plain(Path(profile["store_path"])), config["binding"],
                                     config["save_id"], metadata=True)
            return {"valid": True, "nickname": value["nickname"], "level": value["level"],
                    "origin": value["origin"], "updated_at_ms": value["updated_at_ms"]}
        from v5_server.business.h07_gear_rpc import with_chapter_progress
        from v5_server.business.h07_task_rewards import project_task_state
        approved = f.parse(spec_read(profile["approved_manifest"], 32 * 1024 * 1024))
        seed = f.parse(spec_read(approved["artifacts"]["seed"], 32 * 1024 * 1024))
        records = seed["records"]
        values = {row["command"]: row["values"] for row in records}
        settings_path = f.plain(Path(profile["store_path"]))
        settings = f.parse(f.read(settings_path, 64 * 1024 * 1024))
        projected = project_task_state(with_chapter_progress(values, records), settings)
        nick = values[23009].get("nick")
        f.require(type(nick) is str and type(projected.user_level) is int, "metadata-invalid")
        origin = {"own-account-capture": "inherited", "generated-local-new-account": "new"}.get(seed.get("origin"))
        return {"valid": True, "nickname": nick, "level": projected.user_level, "origin": origin,
                "updated_at_ms": settings_path.stat().st_mtime_ns // 1000000}
    client = f.plain(Path(args.client), directory=True)
    adapter = f.parse(spec_read(profile["client_adapter_manifest"]))
    identified = deployment_instance.identify_client_images(client, adapter["client_sha256"])
    old_control = f.plain(Path(deployment["control_root"]), directory=True)
    data_root = f.plain(Path(deployment["data_root"]), directory=True)
    stable_control = f.plain(data_root.parent / "control", directory=True)
    f.require(old_control.is_relative_to(stable_control), "rebind-control-layout-invalid")
    new_control = stable_control / str(uuid.uuid4())
    new_control.mkdir()
    f.plain(new_control, directory=True)
    app = f.plain(Path(deployment["application_root"]), directory=True)
    native = f.plain(app / "tools" / "launcher" / "native", directory=True)
    # Only a deployment verified by the existing validator and bound to the
    # current token may authorize the narrowly scoped legacy ACL repair.
    verified = deployment_instance.load(profile["deployment_instance"]["path"],
                                          profile["deployment_instance"]["sha256"])
    current_sid = f.sid()
    f.require(verified.get("current_user_sid") == current_sid
              and verified.get("application_root") == str(app), "rebind-deployment-identity")
    helper_name = "application/tools/deploy/rebind-container.ps1"
    helper_row = bundle_files.get(helper_name)
    f.require(type(helper_row) is dict, "rebind-helper-unpinned")
    helper = f.relative(root, helper_name)
    f.require(f.file_hash(helper) == helper_row.get("sha256"), "rebind-helper-pin")
    result = f.powershell(helper, "-NativeDirectory", native, "-ExpectedSid", current_sid)
    container = f.plain(Path(result.get("container", "")), directory=True)
    f.require(container == native / "client-bindings", "rebind-container-invalid")
    adapter_dir = container / str(uuid.uuid4())
    adapter_dir.mkdir()
    f.plain(adapter_dir, directory=True)
    receipt = {"format_version": 2, "policy": "process-loopback-v1", "client_root": str(client),
               **identified, "adapter_sha256": adapter["adapter"]["sha256"],
               "broker_sha256": adapter["broker"]["sha256"], "configuration_lifetime": "owned-client-process"}
    receipt_spec = f.json_new(new_control / "process-network.json", receipt)
    adapter["network_policy"] = {"mode": "process-loopback-v1", "receipt_sha256": receipt_spec["sha256"]}
    adapter_spec = f.json_new(adapter_dir / "adapter-manifest.json", adapter)
    approved_spec = f.write_new(new_control / "approved-manifest.json", spec_read(profile["approved_manifest"], 32 * 1024 * 1024))
    deployment.update(control_root=str(new_control), client_root=str(client), network_guard_path=receipt_spec["path"],
                      adapter_manifest_path=adapter_spec["path"])
    deployment_spec = f.json_new(new_control / "deployment.json", deployment)
    profile.update(approved_manifest=approved_spec, deployment_instance=deployment_spec, client_adapter_manifest=adapter_spec)
    profile_spec = f.json_new(new_control / "profile.json", profile)
    runtime.update(profilePath=profile_spec["path"], profileSha256=profile_spec["sha256"])
    runtime_spec = f.json_new(new_control / "desktop-runtime.json", runtime)
    # Recheck every executable source pin in this process immediately before
    # starting the profile-bound interpreter. Node's earlier check is not a
    # substitute for these cross-process checks.
    approved = f.parse(spec_read(profile["approved_manifest"], 32 * 1024 * 1024))
    python_spec = profile["python"]
    f.require(type(python_spec) is dict and set(python_spec) == {"path", "sha256"}
              and type(python_spec["path"]) is str and type(python_spec["sha256"]) is str
              and f.HASH.fullmatch(python_spec["sha256"]), "python-spec-invalid")
    f.require(type(approved.get("runtime")) is dict
              and approved["runtime"].get("executable") == python_spec, "python-approved-binding")
    f.require(f.file_hash(Path(python_spec["path"])) == python_spec["sha256"], "python-pin")
    launch_files = profile["launch_files"]
    service_relative = "tools/lab/run_local_service.py"
    f.require(type(launch_files) is dict and service_relative in launch_files
              and runtime["entryPoint"] == str(app / service_relative), "launch-source-invalid")
    for relative, digest in launch_files.items():
        f.require(type(relative) is str and type(digest) is str and f.HASH.fullmatch(digest), "launch-source-invalid")
        source = f.relative(app, relative)
        f.require(f.file_hash(source) == digest, "launch-source-pin")
    # The profile binds its own interpreter and application root; the bundle
    # interpreter cannot validate those identity checks on their behalf.
    check = subprocess.run([profile["python"]["path"], "-B", "-I", "-X", "utf8", "-c",
        "import sys; sys.path.insert(0, sys.argv[1]); from tools.lab import run_local_service as s; s.load_profile(sys.argv[2])",
        str(app), profile_spec["path"]], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        creationflags=0x08000000 if sys.platform == "win32" else 0, check=False)
    f.require(check.returncode == 0, "rebind-profile-validation")
    return {"valid": True, "runtime_path": runtime_spec["path"], "runtime_sha256": runtime_spec["sha256"]}


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=True, separators=(",", ":")))
    except Exception as exc:
        print(type(exc).__name__ + ": " + str(exc), file=sys.stderr)
        sys.exit(1)
