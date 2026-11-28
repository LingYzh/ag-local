"""Pinned current-user client initialization, preview and owned launch."""
from __future__ import annotations

import argparse
import ctypes as C
from ctypes import wintypes as W
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import types
import uuid


class QuietParser(argparse.ArgumentParser):
    def error(self, _message):
        raise ValueError("invalid-arguments")


def emit_bootstrap_failure():
    if "--desktop" in sys.argv:
        def option(name):
            try:
                return sys.argv[sys.argv.index(name) + 1]
            except (ValueError, IndexError):
                return ""
        print(json.dumps({"kind": "failure", "version": 1, "operationId": option("--operation-id"),
                          "instanceId": option("--expected-instance"), "manifestSha256": option("--expected-manifest"),
                          "code": "CLIENT_LAUNCH_FAILED", "mayHaveStarted": False}, separators=(",", ":")), flush=True)
    else:
        print('{"error":"client-bootstrap","client_started":false}', flush=True)


def bootstrap_runtime():
    """Pin the helper before executing it, including direct Python CLI calls."""
    parser = QuietParser(add_help=False)
    parser.add_argument("--deployment", required=True)
    parser.add_argument("--deployment-sha", required=True)
    parser.add_argument("--expected-profile-sha")
    args, _ = parser.parse_known_args()
    def no_duplicates(rows):
        value = {}
        for key, item in rows:
            if key in value:
                raise ValueError("duplicate")
            value[key] = item
        return value
    def bad_constant(_):
        raise ValueError("constant")
    def file_bytes(value, maximum):
        path = Path(value)
        if not path.is_absolute() or str(path).startswith("\\\\") or ".." in path.parts:
            raise ValueError("path")
        path = Path(os.path.abspath(path))
        for part in (path, *path.parents):
            if getattr(part.lstat(), "st_file_attributes", 0) & 0x400:
                raise ValueError("reparse")
        if not path.is_file() or path.stat().st_size > maximum:
            raise ValueError("size")
        raw = path.read_bytes()
        return path, raw
    if not re.fullmatch(r"[0-9a-f]{64}", args.deployment_sha):
        raise ValueError("deployment-hash")
    deployment, raw = file_bytes(args.deployment, 32768)
    if hashlib.sha256(raw).hexdigest() != args.deployment_sha:
        raise ValueError("deployment-pin")
    layout = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=no_duplicates, parse_constant=bad_constant)
    if layout.get("format_version") != 2 or layout.get("strategy") != "current-user-lightweight":
        raise ValueError("deployment-strategy")
    app = Path(layout["application_root"])
    own, own_bytes = file_bytes(__file__, 1024 * 1024)
    if own != app / "tools/lab/current_user_client.py":
        raise ValueError("client-origin")
    _, profile_bytes = file_bytes(Path(layout["control_root"]) / "profile.json", 128 * 1024)
    profile_digest = hashlib.sha256(profile_bytes).hexdigest()
    if args.expected_profile_sha and args.expected_profile_sha != profile_digest:
        raise ValueError("profile-pin")
    profile = json.loads(profile_bytes.decode("utf-8-sig"), object_pairs_hook=no_duplicates, parse_constant=bad_constant)
    if (profile.get("format_version") not in (3, 4) or profile.get("deployment_instance") !=
            {"path": str(deployment), "sha256": args.deployment_sha}):
        raise ValueError("profile-binding")
    executable, executable_bytes = file_bytes(profile["python"]["path"], 512 * 1024 * 1024)
    if (os.path.normcase(str(executable)) != os.path.normcase(os.path.abspath(sys.executable)) or
            hashlib.sha256(executable_bytes).hexdigest() != profile["python"]["sha256"]):
        raise ValueError("python-pin")
    files = profile["launch_files"]
    if hashlib.sha256(own_bytes).hexdigest() != files["tools/lab/current_user_client.py"]:
        raise ValueError("client-pin")
    helper, helper_bytes = file_bytes(app / "tools/lab/current_user_runtime.py", 1024 * 1024)
    if hashlib.sha256(helper_bytes).hexdigest() != files["tools/lab/current_user_runtime.py"]:
        raise ValueError("runtime-pin")
    module = types.ModuleType("aglocal_current_user_runtime")
    module.__file__ = str(helper)
    sys.modules[module.__name__] = module
    exec(compile(helper_bytes, str(helper), "exec"), module.__dict__)
    return module


try:
    runtime = bootstrap_runtime()
except Exception:
    emit_bootstrap_failure()
    raise SystemExit(1)


class Adapter(C.Structure):
    _fields_ = [("size", W.DWORD), ("version", W.DWORD), ("mode", W.DWORD), ("reserved", W.DWORD), ("nonce", C.c_ubyte * 16),
                ("expectedSid", W.WCHAR * 184), ("sourceGameDir", W.WCHAR * 1024), ("privateLowBase", W.WCHAR * 1024),
                ("sourceReg", W.WCHAR * 512), ("privateReg", W.WCHAR * 512), ("tracePath", W.WCHAR * 1024), ("readyEvent", W.WCHAR * 256)]


class Request(C.Structure):
    _fields_ = [("size", W.DWORD), ("version", W.DWORD), ("exeSha256", C.c_ubyte * 32), ("adapterSha256", C.c_ubyte * 32),
                ("clientExe", W.WCHAR * 1024), ("adapterDll", W.WCHAR * 1024), ("workingDir", W.WCHAR * 1024), ("runDir", W.WCHAR * 1024),
                ("instanceId", W.WCHAR * 128), ("manifestSha256", W.WCHAR * 65), ("adapter", Adapter)]


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def manager_event(args, kind, **extra):
    if args.desktop:
        print(json.dumps({"kind": kind, "version": 1, "operationId": args.operation_id,
                          "instanceId": args.expected_instance, "manifestSha256": args.expected_manifest, **extra},
                         ensure_ascii=True, separators=(",", ":")), flush=True)


def child_identity(pid, created, image):
    kernel = C.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [W.DWORD, W.BOOL, W.DWORD]
    kernel.OpenProcess.restype = W.HANDLE
    kernel.GetProcessTimes.argtypes = [W.HANDLE, C.POINTER(W.FILETIME), C.POINTER(W.FILETIME), C.POINTER(W.FILETIME), C.POINTER(W.FILETIME)]
    kernel.QueryFullProcessImageNameW.argtypes = [W.HANDLE, W.DWORD, W.LPWSTR, C.POINTER(W.DWORD)]
    kernel.CloseHandle.argtypes = [W.HANDLE]
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        return False
    try:
        birth, exit_time, ktime, utime = W.FILETIME(), W.FILETIME(), W.FILETIME(), W.FILETIME()
        if not kernel.GetProcessTimes(handle, C.byref(birth), C.byref(exit_time), C.byref(ktime), C.byref(utime)):
            return False
        name, size = C.create_unicode_buffer(32768), W.DWORD(32768)
        return bool(((birth.dwHighDateTime << 32) | birth.dwLowDateTime) == created and
                    kernel.QueryFullProcessImageNameW(handle, 0, name, C.byref(size)) and
                    os.path.normcase(os.path.abspath(name.value)) == os.path.normcase(str(image)))
    finally:
        kernel.CloseHandle(handle)


def verify_started(event, request, data, nonce, client, adapter, run):
    runtime.require(type(event) is dict and event.get("event") == "started" and event.get("nonce") == nonce and
                    event.get("instanceId") == request.instanceId and event.get("manifestSha256") == request.manifestSha256 and
                    event.get("imageSha256") == runtime.sha(client) and event.get("adapterSha256") == runtime.sha(adapter) and
                    event.get("telemetryInstalled") is True and event.get("currentUserGameAdmitted") is True and
                    event.get("shadowGuardsInstalled") is True and event.get("isolationReady") is False and
                    event.get("mode") == "current-user-experiment" and type(event.get("clientPid")) is int and event["clientPid"] > 0 and
                    type(event.get("clientCreationTime")) is int and event["clientCreationTime"] > 0, "broker-started")
    runtime.require(event == runtime.read_json(runtime.plain(run / "broker-started.json", directory=False)), "broker-started-receipt")
    with (run / "adapter-events.jsonl").open("rb") as stream:
        header = json.loads(stream.readline(4097))
    runtime.require(header.get("op") == "header" and header.get("pid") == event["clientPid"] and
                    header.get("nonce") == nonce and header.get("isolationReady") is False and
                    child_identity(event["clientPid"], event["clientCreationTime"], client), "broker-child-identity")
    if data["adapter"].get("format_version") == 2:
        runtime.require(event.get("processNetworkGuardInstalled") is True and header.get("processNetworkGuardInstalled") is True and
                        event.get("networkPolicy") == header.get("networkPolicy") == "process-loopback-v1", "broker-network-guard")


def verify_exited(event, started, run):
    keys = ("nonce", "instanceId", "manifestSha256", "clientPid", "clientCreationTime", "imageSha256", "adapterSha256")
    runtime.require(type(event) is dict and event.get("event") == "exited" and all(event.get(k) == started.get(k) for k in keys) and
                    event.get("exitCode") == 0 and event.get("jobEmpty") is True and event.get("forcedTermination") is False and
                    event == runtime.read_json(runtime.plain(run / "broker-exited.json", directory=False)), "broker-exited")


def create_request(data, binding, run):
    runtime.require(C.sizeof(Adapter) == 9104 and C.sizeof(Request) == 17756, "broker-abi")
    layout, spec = data["layout"], data["adapter"]
    client = runtime.plain(Path(layout["client_root"]) / "AetherGazer.exe", directory=False)
    runtime.require(runtime.sha(client) == spec["client_sha256"], "client-pin")
    adapter = runtime.pinned(data["app"] / spec["adapter"]["path"], spec["adapter"]["sha256"])
    broker = runtime.pinned(data["app"] / spec["broker"]["path"], spec["broker"]["sha256"])
    low = runtime.plain(Path(layout["state_root"]) / "LocalLow", directory=True)
    source = runtime.ensure_state_source_disjoint(layout["state_root"])
    runtime.require(not (source == low or source in low.parents or low in source.parents), "source-private-overlap")
    nonce = uuid.uuid4().bytes
    request = Request(size=C.sizeof(Request), version=1)
    request.exeSha256[:] = bytes.fromhex(spec["client_sha256"])
    request.adapterSha256[:] = bytes.fromhex(spec["adapter"]["sha256"])
    request.clientExe, request.adapterDll, request.workingDir, request.runDir = str(client), str(adapter), str(client.parent), str(run)
    request.instanceId, request.manifestSha256 = binding["instanceId"], binding["manifestSha256"]
    request.adapter = Adapter(size=C.sizeof(Adapter), version=1, mode=2)
    request.adapter.nonce[:] = nonce
    request.adapter.expectedSid = layout["current_user_sid"]
    request.adapter.sourceGameDir = str(source)
    request.adapter.privateLowBase = str(low)
    request.adapter.sourceReg = runtime.REG_GAME
    request.adapter.privateReg = layout["registry_key"]
    request.adapter.tracePath = str(run / "adapter-events.jsonl")
    request.adapter.readyEvent = "Local\\AGLocalAdapter-" + nonce.hex()
    runtime.write_new(run / "broker-request.private.bin", bytes(request))
    return request, nonce.hex(), client, adapter, broker


def backup_store(data, run):
    path = runtime.plain(data["profile"]["store_path"], directory=False)
    if data["profile"].get("format_version") == 4:
        from v5_server.business.h09_sqlite_store import SQLiteStateStore
        spec = data["approved"]["artifacts"]["settings_store_config"]
        config = runtime.read_json(runtime.pinned(spec["path"], spec["sha256"]))
        runtime.require(config.get("format_version") == 8 and config.get("storage_kind") == "sqlite-events-v1"
                        and config.get("path") == str(path)
                        and config.get("save_id") == data["layout"]["installation_id"], "store-binding")
        destination = run / "settings-before.private.sqlite3"
        with SQLiteStateStore(path, binding=config["binding"], save_id=config["save_id"], readonly=True) as source:
            runtime.require(source.is_import_sealed(), "store-unsealed")
            revision, commit = source.revision, source.commit_id
            source.backup(destination)
        with SQLiteStateStore(destination, binding=config["binding"], save_id=config["save_id"], readonly=True) as backup:
            runtime.require(backup.is_import_sealed() and (backup.revision, backup.commit_id) == (revision, commit),
                            "store-backup-mismatch")
        return commit
    before = path.stat()
    runtime.require(before.st_size <= 512 * 1024 * 1024, "store-size")
    raw = path.read_bytes()
    after = path.stat()
    runtime.require(len(raw) == before.st_size and (before.st_size, before.st_mtime_ns) == (after.st_size, after.st_mtime_ns), "store-raced")
    runtime.write_new(run / "settings-before.private.json", raw)
    return hashlib.sha256(raw).hexdigest()


def run_broker(args, data, binding, run, run_id, state):
    request, nonce, client, adapter, broker = create_request(data, binding, run)
    environment = os.environ.copy()
    for key in tuple(environment):
        if key.casefold() in {"http_proxy", "https_proxy", "all_proxy", "no_proxy"}:
            del environment[key]
    proxy = "http://127.0.0.1:" + str(binding["port"])
    for key in ("http_proxy", "https_proxy", "all_proxy"):
        environment[key] = proxy
    environment["no_proxy"] = ""
    process = subprocess.Popen([str(broker), str(run / "broker-request.private.bin")], cwd=str(run), env=environment,
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    state["mayHaveStarted"] = True
    err_parts = []
    def drain_error():
        while True:
            block = process.stderr.read(4096)
            if not block:
                return
            err_parts.append(block)
    reader = threading.Thread(target=drain_error, daemon=True)
    lines = []
    started_at = None
    completed = False
    try:
        reader.start()
        first = process.stdout.readline(16385)
        runtime.require(0 < len(first) <= 16384 and first.endswith(b"\n"), "broker-output")
        started = json.loads(first)
        lines.append(first)
        verify_started(started, request, data, nonce, client, adapter, run)
        started_at = now()
        runtime.write_json_new(run / "client-started.json", {"runId": run_id, "startedAt": started_at,
                               "instanceId": binding["instanceId"], "manifestSha256": binding["manifestSha256"],
                               "pid": started["clientPid"], "creationTime": started["clientCreationTime"], "nonce": nonce,
                               "imageSha256": started["imageSha256"], "adapterSha256": started["adapterSha256"], "sdkState": runtime.state_metadata(data)})
        manager_event(args, "started", runId=run_id, startedAt=started_at)
        second = process.stdout.readline(16385)
        runtime.require(0 < len(second) <= 16384 and second.endswith(b"\n"), "broker-output")
        lines.append(second)
        exited = json.loads(second)
        verify_exited(exited, started, run)
        remainder = process.stdout.read(16385)
        runtime.require(not remainder, "broker-extra-output")
        runtime.require(process.wait() == 0, "broker-exit")
        reader.join()
        runtime.require(not b"".join(err_parts), "broker-stderr")
        if data["adapter"].get("format_version") == 2:
            runtime.process_network_config(data)
        exited_at = now()
        runtime.write_new(run / "broker-stdout.jsonl", b"".join(lines))
        runtime.write_json_new(run / "client-exit.json", {"runId": run_id, "startedAt": started_at, "exitedAt": exited_at,
                               "exitCode": 0, "jobEmpty": True, "forcedTermination": False, "sdkState": runtime.state_metadata(data)})
        manager_event(args, "closed", runId=run_id, startedAt=started_at, exitedAt=exited_at, exitCode=0)
        completed = True
        return {"runId": run_id, "startedAt": started_at, "exitedAt": exited_at, "exitCode": 0, "jobEmpty": True}
    finally:
        # Once created, never terminate the broker or its owned client on an
        # error. Continue draining and wait for its normal lifecycle.
        if process.poll() is None:
            while True:
                try:
                    process.stdout.read()
                    break
                except KeyboardInterrupt:
                    continue
                except Exception:
                    break
            while True:
                try:
                    process.wait()
                    break
                except KeyboardInterrupt:
                    continue
        if reader.ident is not None:
            reader.join()
        if not completed:
            # A broker creation may have started a client even if its protocol
            # failed.  Record only what is known; do not invent a closed event.
            try:
                runtime.write_json_new(run / "client-failure.json", {
                    "runId": run_id, "startedAt": started_at,
                    "instanceId": binding["instanceId"], "manifestSha256": binding["manifestSha256"],
                    "mayHaveStarted": True, "normalExitVerified": False,
                    "brokerExitCode": process.returncode,
                })
            except Exception:
                pass  # Preserve the original failure and never fabricate a receipt.


def execute(args, state):
    data = runtime.verified_inputs(args.deployment, args.deployment_sha)
    runtime.ensure_state_source_disjoint(data["layout"]["state_root"])
    if args.mode == "initialize":
        return {"initialized": True, "state": runtime.initialize(data), "client_started": False}
    runtime.check_state(data)
    binding = (runtime.preview_service_binding(data) if args.mode == "preview" else
               runtime.service_binding(data, args.expected_instance, args.expected_manifest, args.expected_profile_sha))
    runtime.verify_network(data)
    runtime.verify_trust(data, binding)
    if args.mode == "preview":
        return {"mode": "Preview", "plan_valid": True, "static_bindings_verified": True, "listeners_available": True, "service_health_verified": True,
                "client_started": False, "helper_started": False, "credentials_requested": False, "current_user": True}
    source = runtime.ensure_state_source_disjoint(data["layout"]["state_root"])
    with runtime.Lease(data["layout"]["state_root"]):
        fresh = runtime.verified_inputs(args.deployment, args.deployment_sha)
        runtime.require(fresh["profileSha256"] == data["profileSha256"] and fresh["layout"] == data["layout"] and
                        fresh["adapter"] == data["adapter"], "service-binding")
        runtime.check_state(fresh)
        second = runtime.service_binding(fresh, binding["instanceId"], binding["manifestSha256"], binding["profileSha256"])
        runtime.require(second == binding, "service-binding")
        logs = runtime.plain(data["layout"]["client_logs_root"], directory=True)
        run_id = str(uuid.uuid4())
        run = logs / run_id
        run.mkdir()
        runtime.plain(run, directory=True)
        if fresh["profile"].get("format_version") != 4 or args.backup_store:
            backup_store(fresh, run)
        runtime.sync_game_config(fresh["layout"]["state_root"], source)
        manager_event(args, "progress", stage="launching")
        with runtime.ClientImageLocks(fresh):
            return run_broker(args, fresh, binding, run, run_id, state)


def main():
    parser = QuietParser(description=__doc__)
    parser.add_argument("--deployment", required=True, type=Path)
    parser.add_argument("--deployment-sha", required=True)
    parser.add_argument("--mode", choices=("preview", "initialize", "launch"), required=True)
    parser.add_argument("--operation-id")
    parser.add_argument("--expected-instance")
    parser.add_argument("--expected-manifest")
    parser.add_argument("--expected-profile-sha")
    parser.add_argument("--desktop", action="store_true")
    parser.add_argument("--backup-store", action="store_true",
                        help="Create a private pre-launch SQLite backup (format 4).")
    try:
        args = parser.parse_args()
    except Exception:
        emit_bootstrap_failure()
        return 1
    state = {"mayHaveStarted": False}
    if args.desktop:
        manager_event(args, "progress", stage="checking")
    try:
        if args.desktop:
            runtime.require(args.mode == "launch" and all((args.operation_id, args.expected_instance, args.expected_manifest, args.expected_profile_sha)), "desktop-arguments")
        result = execute(args, state)
        if not args.desktop:
            print(json.dumps(result, ensure_ascii=True, separators=(",", ":")), flush=True)
        return 0
    except Exception as error:
        code = "CLIENT_MONITOR_FAILED" if state["mayHaveStarted"] else "CLIENT_LAUNCH_FAILED"
        if not state["mayHaveStarted"] and isinstance(error, runtime.ClientError) and str(error) in ("service-binding", "service-identity", "route-binding"):
            code = "CLIENT_BINDING_CHANGED"
        if args.desktop:
            manager_event(args, "failure", code=code, mayHaveStarted=state["mayHaveStarted"])
        else:
            # Fixed metadata only; never print SDK values or raw exceptions.
            detail = str(error) if isinstance(error, runtime.ClientError) and re.fullmatch(r"[a-z0-9-]{1,80}", str(error)) else "client-failed"
            print(json.dumps({"error": detail, "client_started": state["mayHaveStarted"]}, separators=(",", ":")), flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
