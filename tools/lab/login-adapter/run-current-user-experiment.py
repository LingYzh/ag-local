"""Run a pinned current-user experiment against an already-owned local service.

No service or credential lifecycle is controlled here. Source snapshots contain
file metadata and registry digests only; registry names and values stay in memory.
"""
from __future__ import annotations

import argparse
import base64
import ctypes as C
from ctypes import wintypes as W
import hashlib
import http.client
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import uuid
import winreg

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
QA = Path(r"D:\ag-local\qa\h08-login-adapter-real-20261107")
MAX_FILES, MAX_FILE_BYTES, MAX_REG_ITEMS = 10000, 512 * 1024 * 1024, 10000
HEX = re.compile(r"[0-9a-f]{64}\Z")
GUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\Z")
REG_ROOT = r"Software\yongshi\AetherGazer"


class Failure(Exception):
    pass


def require(condition: bool, code: str) -> None:
    if not condition:
        raise Failure(code)


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def plain(path: Path) -> Path:
    require(path.is_absolute() and not str(path).startswith("\\\\") and ".." not in path.parts, "path-scope")
    path = Path(os.path.abspath(path))
    for part in (path, *path.parents):
        require(not (part.lstat().st_file_attributes & 0x400), "reparse-path")
    return path


def read(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    require(type(value) is dict, "json-shape")
    return value


def write_new(path: Path, value: object) -> None:
    data = (json.dumps(value, ensure_ascii=True, indent=2, sort_keys=True) + "\n").encode("utf-8")
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def write_bytes_new(path: Path, data: bytes) -> None:
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def pinned(path: Path, expected: str, code: str) -> Path:
    require(type(expected) is str and HEX.fullmatch(expected) is not None, code)
    path = plain(path)
    require(path.is_file() and sha(path) == expected, code)
    return path


def shared_name(name: str, allow: set[str]) -> bool:
    if name in allow:
        return True
    match = re.fullmatch(r"(.*)_h[0-9]{1,10}", name)
    return bool(match and match.group(1) in allow)


def typed_value(value: object) -> object:
    if isinstance(value, bytes):
        return {"bytes": base64.b64encode(value).decode("ascii")}
    if type(value) in (str, int) or value is None:
        return value
    if type(value) is list and all(type(item) is str for item in value):
        return value
    raise Failure("registry-type-unsupported")


def snapshot_registry(policy: dict, root_name: str = REG_ROOT) -> dict:
    """Digest HKCU tree content without exporting registry names or values."""
    allowed = policy.get("shared_playerprefs")
    require(type(allowed) is list and all(type(n) is str for n in allowed), "policy-invalid")
    allowed = set(allowed)
    private: list[str] = []
    shared: list[str] = []
    count = 0

    def item_digest(item: object) -> str:
        return hashlib.sha256(json.dumps(item, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode("utf-8")).hexdigest()

    def walk(key: object, relative: str) -> None:
        nonlocal count
        subkeys, values, _ = winreg.QueryInfoKey(key)
        count += 1 + values
        require(count <= MAX_REG_ITEMS, "registry-snapshot-limit")
        private.append(item_digest(["key", relative]))
        for index in range(values):
            name, value, kind = winreg.EnumValue(key, index)
            encoded = typed_value(value)
            blob = json.dumps(["value", relative, name, kind, encoded], ensure_ascii=True, separators=(",", ":")).encode("utf-8")
            require(len(blob) <= MAX_FILE_BYTES, "registry-value-limit")
            digest = hashlib.sha256(blob).hexdigest()
            (shared if not relative and shared_name(name, allowed) else private).append(digest)
        children = [winreg.EnumKey(key, i) for i in range(subkeys)]
        for child in children:
            with winreg.OpenKey(key, child, 0, winreg.KEY_READ) as nested:
                walk(nested, relative + "\\" + child if relative else child)

    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, root_name, 0, winreg.KEY_READ)
    except FileNotFoundError:
        return {"exists": False, "privateHashes": [], "sharedHashes": [], "itemCount": 0}
    with key:
        walk(key, "")
    return {"exists": True, "privateHashes": sorted(private), "sharedHashes": sorted(shared), "itemCount": count}


def snapshot_files(root: Path) -> dict:
    """Hash ordinary files under the supplied directory, refusing reparse points."""
    root = plain(root)
    require(root.is_dir(), "source-directory-missing")
    files: dict[str, dict] = {}
    visited = 0
    for directory, dirs, names in os.walk(root, followlinks=False):
        for name in dirs + names:
            visited += 1
            require(visited <= MAX_FILES, "source-file-count-limit")
            path = Path(directory) / name
            stat = path.lstat()
            require(not (stat.st_file_attributes & 0x400), "source-reparse")
            if name in dirs:
                require(path.is_dir(), "source-entry-kind")
                continue
            require(path.is_file() and stat.st_size <= MAX_FILE_BYTES, "source-file-size")
            digest = sha(path)
            after = path.stat()
            require((stat.st_size, stat.st_mtime_ns) == (after.st_size, after.st_mtime_ns), "source-file-changed-during-snapshot")
            relative = str(path.relative_to(root)).replace("\\", "/")
            files[relative] = {"bytes": stat.st_size, "sha256": digest}
    return {"files": dict(sorted(files.items())), "fileCount": len(files)}


def snapshot_source(context: dict, policy: dict) -> dict:
    """Read-only helper for an independent mid-run snapshot."""
    return {"sdk": snapshot_files(Path(context["sourceGameDir"])), "registry": snapshot_registry(policy)}


def store_metadata(raw: bytes) -> dict:
    value = json.loads(raw)
    require(type(value) is dict and type(value.get("revision")) is int and value["revision"] >= 0, "store-shape")
    transactions = value.get("role_transactions", [])
    require(type(transactions) is list, "store-transactions")
    return {"sha256": hashlib.sha256(raw).hexdigest(), "revision": value["revision"], "transactions": len(transactions)}


class Adapter(C.Structure):
    _fields_ = [("size", W.DWORD), ("version", W.DWORD), ("mode", W.DWORD), ("reserved", W.DWORD), ("nonce", C.c_ubyte * 16),
                ("expectedSid", W.WCHAR * 184), ("sourceGameDir", W.WCHAR * 1024), ("privateLowBase", W.WCHAR * 1024),
                ("sourceReg", W.WCHAR * 512), ("privateReg", W.WCHAR * 512), ("tracePath", W.WCHAR * 1024), ("readyEvent", W.WCHAR * 256)]


class Request(C.Structure):
    _fields_ = [("size", W.DWORD), ("version", W.DWORD), ("exeSha256", C.c_ubyte * 32), ("adapterSha256", C.c_ubyte * 32),
                ("clientExe", W.WCHAR * 1024), ("adapterDll", W.WCHAR * 1024), ("workingDir", W.WCHAR * 1024), ("runDir", W.WCHAR * 1024),
                ("instanceId", W.WCHAR * 128), ("manifestSha256", W.WCHAR * 65), ("adapter", Adapter)]


def current_sid(preparer: Path) -> str:
    spec = importlib.util.spec_from_file_location("shadow_state_sid", preparer)
    require(spec is not None and spec.loader is not None, "sid-loader")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.actual_sid()


def verify_health(owner: dict, plan: dict, runtime: dict, layout: dict, profile: dict, approved: dict) -> tuple[dict, int]:
    require(owner.get("status") == "running" and owner.get("private_identity_verified") is True and
            owner.get("profile_sha256") == runtime["profileSha256"] and owner.get("instance") == plan["instanceId"] and
            owner.get("manifest_sha256") == plan["manifestSha256"], "owner-binding")
    output = plain(Path(owner["output"]))
    phase_path = pinned(output / "binding" / "phase-manifest.json", owner["manifest_sha256"], "phase-manifest-pin")
    phase = read(phase_path)
    route = read(plain(Path(layout["data_root"]) / "sdk-initialization-login.json"))
    require(route.get("instance_id") == plan["instanceId"] and route.get("manifest_sha256") == plan["manifestSha256"] and route.get("address") == "127.0.0.1", "route-binding")
    ports = [row["port"] for row in phase["listeners"] if row["capability"] == "sdk"]
    port = route.get("port")
    require(type(port) is int and 1024 <= port <= 65535 and ports == [port], "route-port")
    # Compile the exact profile-pinned service source, not a workspace copy or
    # a potentially stale bytecode cache, to reproduce its health contract.
    service_source = pinned(Path(layout["application_root"]) / "tools/lab/run_local_service.py",
                            profile["launch_files"]["tools/lab/run_local_service.py"], "service-source-pin")
    module_spec = importlib.util.spec_from_file_location("pinned_local_service_health", service_source)
    require(module_spec is not None, "service-source-load")
    module = importlib.util.module_from_spec(module_spec)
    source_bytes = service_source.read_bytes()
    require(hashlib.sha256(source_bytes).hexdigest() == profile["launch_files"]["tools/lab/run_local_service.py"], "service-source-pin")
    exec(compile(source_bytes, str(service_source), "exec"), module.__dict__)
    health_roles, mode = module.HEALTH_ROLES, module.MODE
    seed = phase["artifacts"]["local_sdk_cache_seed"]
    approved_seed = approved["artifacts"]["local_sdk_cache_seed"]
    require(seed["sha256"] == approved_seed["sha256"], "seed-manifest")
    seed_path = pinned(Path(seed["path"]), seed["sha256"], "seed-pin")
    seed_id = read(seed_path)["seed_id"]
    require(type(seed_id) is str and seed_id == route.get("local_seed_id"), "seed-identity")
    expected = {"instance": plan["instanceId"], "manifest_sha256": owner["manifest_sha256"], "mode": mode,
                "sdk_passed": False, "business_passed": False, "business_acceptance": False,
                "hall_passed": False, "local_seed_id": seed_id,
                **{field: phase["artifacts"][role]["sha256"] for role, field in health_roles.items()}}
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.request("GET", "/__ag_local_probe/status", headers={"X-AGLocal-Instance": plan["instanceId"]})
        response = connection.getresponse()
        data = response.read(4097)
        require(response.status == 200 and len(data) <= 4096 and json.loads(data) == expected, "health-identity")
    finally:
        connection.close()
    return phase, port


def verify_child(pid: int, created: int, expected_image: Path) -> bool:
    """Check only the broker-reported process handle and creation timestamp."""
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
        stamp = (birth.dwHighDateTime << 32) | birth.dwLowDateTime
        size = W.DWORD(32768)
        image = C.create_unicode_buffer(size.value)
        return bool(stamp == created and kernel.QueryFullProcessImageNameW(handle, 0, image, C.byref(size)) and
                    os.path.normcase(os.path.abspath(image.value)) == os.path.normcase(str(expected_image)))
    finally:
        kernel.CloseHandle(handle)


def actual_low() -> Path:
    shell, ole = C.WinDLL("shell32"), C.WinDLL("ole32")
    shell.SHGetKnownFolderPath.argtypes = [W.LPVOID, W.DWORD, W.HANDLE, C.POINTER(W.LPWSTR)]
    shell.SHGetKnownFolderPath.restype = C.c_long
    ole.CoTaskMemFree.argtypes = [W.LPVOID]
    folder = C.create_string_buffer(uuid.UUID("A520A1A4-1780-4FF6-BD18-167343C5AF16").bytes_le, 16)
    result = W.LPWSTR()
    require(shell.SHGetKnownFolderPath(folder, 0, None, C.byref(result)) == 0 and bool(result.value), "known-folder")
    try:
        return plain(Path(result.value) / "yongshi" / "AetherGazer")
    finally:
        ole.CoTaskMemFree(result)


def system_powershell() -> Path:
    kernel = C.WinDLL("kernel32", use_last_error=True)
    kernel.GetSystemDirectoryW.argtypes = [W.LPWSTR, W.UINT]
    buffer = C.create_unicode_buffer(32768)
    length = kernel.GetSystemDirectoryW(buffer, len(buffer))
    require(0 < length < len(buffer), "system-directory")
    return plain(Path(buffer.value) / "WindowsPowerShell/v1.0/powershell.exe")


def verify_resume(run: Path, plan: dict, context: dict) -> None:
    resume = context.get("resume")
    low = plain(Path(context["privateLowBase"]))
    if not resume:
        require(low == run / "private-low", "private-low-scope")
        return
    require(type(resume) is dict, "resume-shape")
    previous = plain(Path(resume["run"]))
    require(previous.parent == run.parent and previous != run, "resume-scope")
    old_context_path = pinned(previous / "context.private.json", resume["contextSha256"], "resume-context")
    old_exit_path = pinned(previous / "broker-exited.json", resume["exitedSha256"], "resume-exit")
    old_context, old_plan, old_exit = read(old_context_path), read(previous / "request-plan.json"), read(old_exit_path)
    require(old_plan.get("mode") == "current-user" and old_plan.get("instanceId") == plan["instanceId"] and
            old_plan.get("manifestSha256") == plan["manifestSha256"] and old_plan.get("nonce") == old_exit.get("nonce") and
            old_exit.get("exitCode") == 0 and old_exit.get("jobEmpty") is True and old_exit.get("forcedTermination") is False and
            old_context.get("expectedSid") == context["expectedSid"] and old_context.get("sourceGameDir") == context["sourceGameDir"] and
            old_context.get("privateLowBase") == context["privateLowBase"] and old_context.get("privateReg") == context["privateReg"], "resume-binding")


def validated_inputs(run: Path) -> dict:
    plan = read(run / "request-plan.json")
    require(plan.get("mode") == "current-user" and plan.get("currentUserGameAdmitted") is True and
            plan.get("isolationReady") is False and GUID.fullmatch(plan.get("instanceId", "")) is not None and
            re.fullmatch(r"[0-9a-f]{32}", plan.get("nonce", "")) is not None, "plan-admission")
    request_path = pinned(run / "request.bin", plan["requestSha256"], "request-pin")
    context_path = pinned(run / "context.private.json", plan["contextSha256"], "context-pin")
    policy_path = pinned(run / "policy.json", plan["policySha256"], "policy-pin")
    broker = pinned(Path(plan["brokerPath"]), plan["brokerSha256"], "broker-pin")
    proof = read(plain(broker.parent / "build-result.json"))
    require(proof.get("currentUserGameAdmitted") is True and proof.get("labAdmissionSha256") == plan.get("labAdmissionSha256"), "lab-admission")
    files = proof.get("files")
    require(type(files) is dict and {"broker.exe", "adapter.dll", "lab-admission.json"} <= set(files), "build-files")
    for name, expected in files.items():
        require(type(name) is str and Path(name).name == name and name not in (".", ".."), "build-file-name")
        pinned(broker.parent / name, expected, "build-file-pin")
    pinned(broker.parent / "lab-admission.json", plan["labAdmissionSha256"], "lab-admission-pin")
    require(sha(broker) == files["broker.exe"], "broker-build-pin")
    preparer = pinned(HERE / "prepare-shadow-state.py", plan["statePreparerSha256"], "preparer-pin")
    context, policy = read(context_path), read(policy_path)
    require(current_sid(preparer) == context.get("expectedSid"), "actual-sid")
    require(plain(Path(context["sourceGameDir"])) == actual_low(), "actual-source-directory")
    require(re.fullmatch(r"Software\\AGLocalAdapterTests\\[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\\private", context.get("privateReg", "")) is not None, "private-key-scope")
    verify_resume(run, plan, context)
    runtime = read(plain(run / "selected-runtime.json"))
    profile_path = pinned(Path(runtime["profilePath"]), runtime["profileSha256"], "profile-pin")
    profile = read(profile_path)
    python = pinned(Path(profile["python"]["path"]), profile["python"]["sha256"], "python-pin")
    require(os.path.normcase(str(python)) == os.path.normcase(os.path.abspath(sys.executable)) and
            os.path.samefile(python, sys.executable), "python-executable")
    layout = read(pinned(Path(profile["deployment_instance"]["path"]), profile["deployment_instance"]["sha256"], "deployment-pin"))
    require(layout.get("strategy") == "legacy-account" and layout.get("account_name") == "AGLocalLab" and
            os.path.normcase(layout["data_root"]) == os.path.normcase(profile["data_root"]), "deployment-binding")
    approved = read(pinned(Path(profile["approved_manifest"]["path"]), profile["approved_manifest"]["sha256"], "approved-manifest-pin"))
    for name, expected in profile["guard_hashes"].items():
        require(Path(name).name == name, "guard-name")
        pinned(Path(layout["data_root"]) / name, expected, "guard-pin")
    require(C.sizeof(Adapter) == 9104 and C.sizeof(Request) == 17756, "request-layout")
    raw = request_path.read_bytes()
    require(len(raw) == C.sizeof(Request), "request-size")
    request = Request.from_buffer_copy(raw)
    require(request.size == C.sizeof(Request) and request.version == 1 and request.adapter.size == C.sizeof(Adapter) and
            request.adapter.version == 1 and request.adapter.mode == 2 and request.adapter.reserved == 0 and
            bytes(request.adapter.nonce).hex() == plan["nonce"] and request.instanceId == plan["instanceId"] and
            request.manifestSha256 == plan["manifestSha256"] and request.adapter.expectedSid == context["expectedSid"] and
            request.adapter.sourceGameDir == context["sourceGameDir"] and request.adapter.privateLowBase == context["privateLowBase"] and
            request.adapter.sourceReg == REG_ROOT and request.adapter.privateReg == context["privateReg"] and
            request.adapter.tracePath == str(run / "adapter-events.jsonl") and
            request.adapter.readyEvent == "Local\\AGLocalAdapter-" + plan["nonce"] and request.runDir == str(run), "request-binding")
    client = plain(Path(layout["client_root"]) / "AetherGazer.exe")
    adapter = plain(broker.parent / "adapter.dll")
    require(os.path.samefile(client, request.clientExe) and os.path.samefile(adapter, request.adapterDll) and
            plain(Path(request.workingDir)) == client.parent and sha(client) == bytes(request.exeSha256).hex() and
            sha(adapter) == bytes(request.adapterSha256).hex(), "request-image-binding")
    owner_path = plain(Path(layout["control_root"]) / "manual-service-current.json")
    phase, port = verify_health(read(owner_path), plan, runtime, layout, profile, approved)
    return {"plan": plan, "context": context, "policy": policy, "request": request, "broker": broker,
            "preparer": preparer, "python": python, "profile": profile, "layout": layout, "approved": approved,
            "runtime": runtime, "ownerPath": owner_path, "phase": phase, "port": port, "client": client,
            "adapterSha256": sha(adapter), "clientSha256": sha(client)}


def windows_powershell_env() -> dict[str, str]:
    # PowerShell 7 can prepend incompatible module paths inherited by Windows
    # PowerShell 5.1. Let 5.1 construct its native module path for this child.
    env = os.environ.copy()
    for name in tuple(env):
        if name.casefold() == "psmodulepath":
            del env[name]
    return env


def invoke_checked(command: list[str], code: str, timeout: int = 120, *, powershell: bool = False) -> dict:
    result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, check=False,
                            env=windows_powershell_env() if powershell else None)
    require(result.returncode == 0 and len(result.stdout) <= 65536 and len(result.stderr) <= 65536, code)
    try:
        value = json.loads(result.stdout.decode("utf-8-sig"))
    except (ValueError, UnicodeError):
        raise Failure(code) from None
    require(type(value) is dict, code)
    return value


def verify_network_guard(data: dict) -> dict:
    root, profile = Path(data["layout"]["application_root"]), data["profile"]
    files = profile["launch_files"]
    for name in ("tools/lab/client-network-guard.ps1", "tools/lab/deployment-instance.ps1", "tools/lab/deployment_instance.py"):
        pinned(root / name, files[name], "network-guard-source-pin")
    command = [str(system_powershell()), "-NoProfile", "-NonInteractive", "-EP", "Bypass", "-File",
               str(root / "tools/lab/client-network-guard.ps1"), "-Mode", "Verify", "-DeploymentPath",
               profile["deployment_instance"]["path"], "-DeploymentSha256", profile["deployment_instance"]["sha256"]]
    result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120, check=False,
                            env=windows_powershell_env())
    # This pinned script's Verify contract is one exact ASCII line, not JSON.
    require(result.returncode == 0 and len(result.stdout) <= 65536 and len(result.stderr) <= 65536 and
            result.stdout.decode("utf-8-sig").strip() == "All three owned rules verified; no changes made.", "network-guard-verification")
    return {"verified": True, "scriptSha256": files["tools/lab/client-network-guard.ps1"]}


def verify_receipts(run: Path, data: dict, stdout: bytes, returncode: int, live_identity: bool) -> dict:
    require(returncode == 0 and len(stdout) <= 1024 * 1024, "broker-exit")
    try:
        lines = [json.loads(line) for line in stdout.decode("utf-8-sig").splitlines() if line.strip()]
    except (ValueError, UnicodeError):
        raise Failure("broker-output") from None
    require(len(lines) == 2 and all(type(x) is dict for x in lines), "broker-output")
    started, exited = lines
    require(started == read(run / "broker-started.json") and exited == read(run / "broker-exited.json") and
            started.get("event") == "started" and exited.get("event") == "exited", "receipt-mismatch")
    plan = data["plan"]
    fields = {"nonce": plan["nonce"], "instanceId": plan["instanceId"], "manifestSha256": plan["manifestSha256"],
              "imageSha256": data["clientSha256"], "adapterSha256": data["adapterSha256"]}
    require(all(started.get(k) == v and exited.get(k) == v for k, v in fields.items()) and
            type(started.get("clientPid")) is int and started["clientPid"] > 0 and
            type(started.get("clientCreationTime")) is int and started["clientCreationTime"] > 0 and
            all(exited.get(k) == started.get(k) for k in ("clientPid", "clientCreationTime")) and
            started.get("telemetryInstalled") is True and started.get("currentUserGameAdmitted") is True and
            started.get("mode") == "current-user-experiment" and started.get("shadowGuardsInstalled") is True and started.get("isolationReady") is False and
            exited.get("exitCode") == 0 and exited.get("jobEmpty") is True and exited.get("forcedTermination") is False and live_identity, "receipt-identity")
    trace = (run / "adapter-events.jsonl").open("rb")
    with trace:
        header = json.loads(trace.readline(4097))
    require(header.get("op") == "header" and header.get("pid") == started["clientPid"] and
            header.get("nonce") == plan["nonce"] and header.get("isolationReady") is False, "adapter-header")
    return {"pid": started["clientPid"], "creationTime": started["clientCreationTime"],
            "exitCode": exited["exitCode"], "jobEmpty": True, "forcedTermination": False, "identityVerifiedLive": True}


def stable_store(path: Path) -> bytes:
    path = plain(path)
    before = path.stat()
    require(path.is_file() and before.st_size <= MAX_FILE_BYTES, "store-size")
    raw = path.read_bytes()
    after = path.stat()
    require(len(raw) == before.st_size and (before.st_size, before.st_mtime_ns) == (after.st_size, after.st_mtime_ns), "store-changed-during-read")
    return raw


def same_private(a: dict, b: dict) -> bool:
    return (a["registry"]["exists"], a["registry"]["privateHashes"]) == (b["registry"]["exists"], b["registry"]["privateHashes"])


def same_shared(a: dict, b: dict) -> bool:
    return a["registry"]["sharedHashes"] == b["registry"]["sharedHashes"]


def experiment(run: Path, result: dict, fault_mix: bool = False) -> None:
    data = validated_inputs(run)
    plan, context, policy = data["plan"], data["context"], data["policy"]
    result.update(nonce=plan["nonce"], instanceId=plan["instanceId"], manifestSha256=plan["manifestSha256"],
                  adapterSha256=data["adapterSha256"], clientImageSha256=data["clientSha256"])
    before = snapshot_source(context, policy)
    write_new(run / "source-before.json", before)
    raw_store = stable_store(Path(data["profile"]["store_path"]))
    result["storeBefore"] = store_metadata(raw_store)
    write_bytes_new(run / "settings-before.private.json", raw_store)
    prepared = invoke_checked([str(data["python"]), "-B", "-I", "-X", "utf8", str(data["preparer"]), "--run", str(run)], "state-preparer-failed")
    require(prepared.get("nonce") == plan["nonce"] and prepared.get("sourceSdkCacheCopied") is False and
            prepared.get("sourceRegistryCopied") is False and
            (prepared.get("createdFromPinnedLocalSeed") is True or prepared.get("reusedPrivateState") is True), "state-preparer-result")
    trust = plain(HERE / "current-user-trust.ps1")
    result["trustVerifierSha256"] = sha(trust)
    verified = invoke_checked([str(system_powershell()), "-NoProfile", "-NonInteractive", "-EP", "Bypass", "-File", str(trust),
                               "-RunDirectory", str(run), "-Mode", "Verify"], "trust-verification-failed", powershell=True)
    certificates = verified.get("certificates")
    require(verified.get("mode") == "Verify" and verified.get("verified") is True and
            verified.get("actualSid") == context["expectedSid"] and verified.get("nonce") == plan["nonce"] and
            verified.get("instanceId") == plan["instanceId"] and verified.get("manifestSha256") == plan["manifestSha256"] and
            verified.get("contextSha256") == plan["contextSha256"] and verified.get("profileSha256") == data["runtime"]["profileSha256"] and
            verified.get("approvedManifestSha256") == data["profile"]["approved_manifest"]["sha256"] and
            verified.get("deploymentSha256") == data["profile"]["deployment_instance"]["sha256"] and
            type(certificates) is list and len(certificates) == 2 and {c.get("name") for c in certificates if type(c) is dict} == {"base", "open"} and
            all(c.get("match") is True and c.get("derSha256Match") is True and c.get("duplicateCount") == 1 for c in certificates), "trust-not-verified")
    result["networkGuard"] = verify_network_guard(data)
    # Recheck all pins, token, ownership and live health immediately before launch.
    fresh = validated_inputs(run)
    require(all(fresh[k] == data[k] for k in ("plan", "context", "policy", "phase", "port", "adapterSha256", "clientSha256")), "service-or-input-changed")
    data = fresh
    port = data["port"]
    after_preparation = snapshot_source(context, policy)
    require(before["sdk"] == after_preparation["sdk"] and same_private(before, after_preparation), "source-changed-before-launch")
    env = os.environ.copy()
    if fault_mix:
        fixture = read(plain(run / "fault-proxy-ready.json"))
        require(fixture.get("testOnly") is True and fixture.get("nonce") == plan["nonce"] and
                fixture.get("instanceId") == plan["instanceId"] and fixture.get("manifestSha256") == plan["manifestSha256"] and
                fixture.get("upstreamPort") == port and fixture.get("scriptSha256") == sha(HERE / "mix-fault-proxy.py") and
                type(fixture.get("port")) is int and 1024 <= fixture["port"] <= 65535, "fault-fixture-binding")
        probe = http.client.HTTPConnection("127.0.0.1", fixture["port"], timeout=3)
        try:
            probe.request("GET", "/__fault/status")
            reply = probe.getresponse()
            require(reply.status == 200 and json.loads(reply.read(4097)) == {"nonce": plan["nonce"], "instanceId": plan["instanceId"]}, "fault-fixture-health")
        finally:
            probe.close()
        port = fixture["port"]
        result["faultMixLogin"] = True
    proxy = "http://127.0.0.1:" + str(port)
    # Windows environment names are case-insensitive; remove inherited variants
    # before inserting one canonical copy, avoiding duplicate proxy entries.
    for name in tuple(env):
        if name.casefold() in {"http_proxy", "https_proxy", "all_proxy", "no_proxy"}:
            del env[name]
    for name in ("http_proxy", "https_proxy", "all_proxy"):
        env[name] = proxy
    env["no_proxy"] = ""
    process = subprocess.Popen([str(data["broker"]), str(run / "request.bin")], cwd=str(run), env=env,
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    stop = threading.Event()
    checks: list[dict] = []
    monitor = {"liveIdentity": False, "error": None, "privateChanged": False, "sdkChanged": False, "sharedChanged": False}
    launched = time.monotonic()

    def watch() -> None:
        next_snapshot = launched + 5
        while not stop.wait(0.25):
            if not monitor["liveIdentity"] and (run / "broker-started.json").is_file():
                try:
                    receipt = read(run / "broker-started.json")
                    if (receipt.get("nonce") == plan["nonce"] and receipt.get("instanceId") == plan["instanceId"] and
                            receipt.get("manifestSha256") == plan["manifestSha256"] and
                            type(receipt.get("clientPid")) is int and type(receipt.get("clientCreationTime")) is int):
                        monitor["liveIdentity"] = verify_child(receipt["clientPid"], receipt["clientCreationTime"], data["client"])
                except (OSError, ValueError, KeyError, Failure):
                    pass  # A receipt can still be in the middle of its initial write.
            if time.monotonic() >= next_snapshot:
                try:
                    current = snapshot_source(context, policy)
                    private_changed = not same_private(before, current)
                    sdk_changed = before["sdk"] != current["sdk"]
                    shared_changed = not same_shared(before, current)
                    monitor["privateChanged"] |= private_changed
                    monitor["sdkChanged"] |= sdk_changed
                    monitor["sharedChanged"] |= shared_changed
                    checks.append({"elapsedSeconds": round(time.monotonic() - launched, 1), "privateChanged": private_changed,
                                   "sdkChanged": sdk_changed, "sharedChanged": shared_changed})
                except Exception:
                    monitor["error"] = "during-snapshot-failed"
                    checks.append({"elapsedSeconds": round(time.monotonic() - launched, 1), "error": "snapshot-failed"})
                next_snapshot = time.monotonic() + 5

    watcher = threading.Thread(target=watch, name="current-user-observer", daemon=True)
    stdout, stderr = b"", b""
    try:
        watcher.start()
        print(json.dumps({"event": "broker-launched", "nonce": plan["nonce"]}), flush=True)
        while True:
            try:
                stdout, stderr = process.communicate()
                break
            except KeyboardInterrupt:
                # The created broker owns the client/job; never terminate it here.
                continue
    finally:
        if process.poll() is None:
            # If the controller itself encounters an error, still wait normally.
            while True:
                try:
                    stdout, stderr = process.communicate()
                    break
                except KeyboardInterrupt:
                    continue
        stop.set()
        if watcher.ident is not None:
            watcher.join()
    write_bytes_new(run / "broker-stdout.jsonl", stdout)
    write_bytes_new(run / "broker-stderr.txt", stderr)
    result["brokerExitCode"] = process.returncode
    result["duringChecks"] = checks
    result["monitorError"] = monitor["error"]
    receipt_error = None
    try:
        result["client"] = verify_receipts(run, data, stdout, process.returncode, monitor["liveIdentity"])
    except Failure as error:
        receipt_error = str(error)
    except Exception:
        receipt_error = "receipt-read-failed"
    after_error = None
    try:
        after = snapshot_source(context, policy)
        write_new(run / "source-after.json", after)
        result["sourceSdkUnchanged"] = before["sdk"] == after["sdk"] and not monitor["sdkChanged"] and monitor["error"] is None
        result["sourcePrivatePrefsUnchanged"] = same_private(before, after) and not monitor["privateChanged"] and monitor["error"] is None
        result["sharedChanged"] = not same_shared(before, after) or monitor["sharedChanged"] or not same_shared(before, after_preparation)
    except Exception:
        after_error = "after-snapshot-failed"
    store_error = None
    try:
        result["storeAfter"] = store_metadata(stable_store(Path(data["profile"]["store_path"])))
    except Exception:
        store_error = "after-store-metadata-failed"
    result["receiptError"], result["afterSnapshotError"], result["afterStoreError"] = receipt_error, after_error, store_error
    require(receipt_error is None, receipt_error or "receipt-invalid")
    require(after_error is None, after_error or "after-snapshot-failed")
    require(store_error is None, store_error or "after-store-metadata-failed")
    require(not stderr, "broker-stderr-not-empty")
    require(result["sourceSdkUnchanged"] and result["sourcePrivatePrefsUnchanged"], "source-state-changed")
    result["passed"] = True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--fault-mix", action="store_true", help="Use the nonce-bound loopback Mix-400 fixture; never ordinary production routing.")
    args = parser.parse_args()
    try:
        require(args.run.is_absolute() and args.run.parent == QA and re.fullmatch(r"[A-Za-z0-9-]+", args.run.name) is not None, "run-scope")
        run = plain(args.run)
        require(run.is_dir() and not (run / "current-user-result.json").exists(), "run-state")
    except Exception:
        print(json.dumps({"event": "failure", "code": "run-scope-or-state"}), flush=True)
        return 1
    result: dict = {"format_version": 1, "passed": False, "productionReady": False, "managerIntegrated": False,
                    "sourceSdkUnchanged": None, "sourcePrivatePrefsUnchanged": None, "sharedChanged": None,
                    "duringChecks": [], "client": None}
    try:
        experiment(run, result, args.fault_mix)
    except Failure as error:
        result["failureCode"] = str(error)
    except Exception:
        result["failureCode"] = "unexpected-experiment-failure"
    try:
        write_new(run / "current-user-result.json", result)
    except Exception:
        print(json.dumps({"event": "failure", "code": "result-write-failed"}), flush=True)
        return 1
    print(json.dumps({"event": "completed" if result["passed"] else "failure",
                      "code": None if result["passed"] else result.get("failureCode")}), flush=True)
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
