"""Prepare observer or lab-shadow requests; current-user games remain forbidden."""
from __future__ import annotations

import argparse
import ctypes as C
from ctypes import wintypes as W
import hashlib
import json
import os
from pathlib import Path
import socket
import sys
import uuid
import winreg


class Adapter(C.Structure):
    _fields_ = [("size", W.DWORD), ("version", W.DWORD), ("mode", W.DWORD), ("reserved", W.DWORD),
                ("nonce", C.c_ubyte * 16), ("expectedSid", W.WCHAR * 184),
                ("sourceGameDir", W.WCHAR * 1024), ("privateLowBase", W.WCHAR * 1024),
                ("sourceReg", W.WCHAR * 512), ("privateReg", W.WCHAR * 512),
                ("tracePath", W.WCHAR * 1024), ("readyEvent", W.WCHAR * 256)]


class Request(C.Structure):
    _fields_ = [("size", W.DWORD), ("version", W.DWORD), ("exeSha256", C.c_ubyte * 32),
                ("adapterSha256", C.c_ubyte * 32), ("clientExe", W.WCHAR * 1024),
                ("adapterDll", W.WCHAR * 1024), ("workingDir", W.WCHAR * 1024),
                ("runDir", W.WCHAR * 1024), ("instanceId", W.WCHAR * 128),
                ("manifestSha256", W.WCHAR * 65), ("adapter", Adapter)]


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def plain(path: Path) -> Path:
    absolute = Path(os.path.abspath(path))
    if ".." in path.parts or str(absolute).startswith("\\\\"):
        raise ValueError("invalid-path")
    for parent in (absolute, *absolute.parents):
        if parent.lstat().st_file_attributes & 0x400:
            raise ValueError("reparse-path")
    return absolute


def account_sid(name: str) -> str:
    api = C.WinDLL("advapi32", use_last_error=True)
    api.LookupAccountNameW.argtypes = [W.LPCWSTR, W.LPCWSTR, W.LPVOID, C.POINTER(W.DWORD), W.LPWSTR, C.POINTER(W.DWORD), C.POINTER(W.DWORD)]
    api.ConvertSidToStringSidW.argtypes = [W.LPVOID, C.POINTER(W.LPWSTR)]
    kernel = C.WinDLL("kernel32", use_last_error=True)
    kernel.LocalFree.argtypes = [W.LPVOID]
    size, domain_size, kind = W.DWORD(), W.DWORD(), W.DWORD()
    api.LookupAccountNameW(None, name, None, C.byref(size), None, C.byref(domain_size), C.byref(kind))
    if not 1 <= size.value <= 1024 or not 1 <= domain_size.value <= 1024:
        raise ValueError("account-size")
    value, domain = C.create_string_buffer(size.value), C.create_unicode_buffer(domain_size.value)
    if not api.LookupAccountNameW(None, name, value, C.byref(size), domain, C.byref(domain_size), C.byref(kind)):
        raise ValueError("account-lookup")
    string = W.LPWSTR()
    if not api.ConvertSidToStringSidW(value, C.byref(string)):
        raise ValueError("sid-string")
    try:
        return string.value
    finally:
        kernel.LocalFree(string)


def current_profile() -> tuple[str, Path]:
    # Resolve the actual token and Known Folder, not inherited USERPROFILE vars.
    import importlib.util
    spec = importlib.util.spec_from_file_location("shadow_state_preparer", Path(__file__).with_name("prepare-shadow-state.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    shell, ole = C.WinDLL("shell32"), C.WinDLL("ole32")
    shell.SHGetKnownFolderPath.argtypes = [W.LPVOID, W.DWORD, W.HANDLE, C.POINTER(W.LPWSTR)]
    shell.SHGetKnownFolderPath.restype = C.c_long
    ole.CoTaskMemFree.argtypes = [W.LPVOID]
    folder_id = C.create_string_buffer(uuid.UUID("A520A1A4-1780-4FF6-BD18-167343C5AF16").bytes_le, 16)
    value = W.LPWSTR()
    if shell.SHGetKnownFolderPath(folder_id, 0, None, C.byref(value)) != 0:
        raise ValueError("actual-known-folder")
    try:
        return module.actual_sid(), plain(Path(value.value) / "yongshi" / "AetherGazer")
    finally:
        ole.CoTaskMemFree(value)


def prepare(build: Path, output: Path, mode: str, runtime: Path | None = None, resume: Path | None = None,
            repair_cleared_sdk_cache: bool = False) -> dict:
    if type(repair_cleared_sdk_cache) is not bool or (repair_cleared_sdk_cache and
            (mode not in ("legacy-shadow", "current-user") or resume is None)):
        raise ValueError("repair-requires-isolated-resume")
    assert C.sizeof(W.WCHAR) == 2 and C.sizeof(Adapter) == 9104 and C.sizeof(Request) == 17756
    assert Request.adapter.offset == 8652
    build = plain(build)
    proof = json.loads((build / "build-result.json").read_text(encoding="utf-8-sig"))
    for name, expected in proof["files"].items():
        if digest(plain(build / name)) != expected:
            raise ValueError("build-pin-mismatch")
    if output.exists():
        raise ValueError("new-output-required")
    plain(output.parent)
    output.mkdir()
    output = plain(output)
    (output / "private-low").mkdir()
    request = Request(size=C.sizeof(Request), version=1)
    modes = {"legacy": 1, "current-user": 2, "synthetic": 3, "legacy-shadow": 4, "synthetic-shadow": 5}
    if mode not in modes:
        raise ValueError("unsupported-mode")
    synthetic = mode.startswith("synthetic")
    shadow = mode.endswith("-shadow") or mode == "current-user"
    if mode == "current-user" and not proof.get("currentUserGameAdmitted"):
        raise ValueError("current-user-lab-admission-required")
    request.adapter = Adapter(size=C.sizeof(Adapter), version=1, mode=modes[mode])
    nonce = uuid.uuid4().bytes
    request.adapter.nonce[:] = nonce
    if synthetic:
        name = os.environ["USERNAME"]
        expected_sid = account_sid(socket.gethostname() + "\\" + name)
        instance = str(uuid.uuid4())
        source_reg = "Software\\AGLocalAdapterTests\\" + instance + "\\source"
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, source_reg, access=winreg.KEY_ALL_ACCESS) as key:
            winreg.SetValueEx(key, "UserPwd", 0, winreg.REG_SZ, "synthetic-source-sentinel")
            if shadow:
                winreg.SetValueEx(key, "UserID_h123", 0, winreg.REG_SZ, "synthetic-source-user-sentinel")
                winreg.SetValueEx(key, "allowHDR", 0, winreg.REG_DWORD, 1)
        source_dir = output / "source-data"
        source_dir.mkdir()
        (source_dir / "sample.dat").write_bytes(b"synthetic-source-file")
        if shadow and "web-probe.dll" in proof["files"]:
            web = output / "web-probe"
            web.mkdir()
            (web / "zf_cef.dll").write_bytes((build / "web-probe.dll").read_bytes())
        client, cwd, manifest = build / "test-probe.exe", output, "0" * 64
    else:
        if runtime is None:
            raise ValueError("runtime-required")
        binding = json.loads(plain(runtime).read_text(encoding="utf-8-sig"))
        profile_path = plain(Path(binding["profilePath"]))
        if digest(profile_path) != binding["profileSha256"]:
            raise ValueError("profile-pin")
        profile = json.loads(profile_path.read_bytes())
        deployment_path = plain(Path(profile["deployment_instance"]["path"]))
        if digest(deployment_path) != profile["deployment_instance"]["sha256"]:
            raise ValueError("deployment-pin")
        layout = json.loads(deployment_path.read_bytes())
        if layout["strategy"] != "legacy-account" or layout["account_name"] != "AGLocalLab":
            raise ValueError("legacy-account-required")
        if mode == "current-user":
            expected_sid, source_dir = current_profile()
        else:
            expected_sid = account_sid(socket.gethostname() + "\\AGLocalLab")
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\ProfileList\\" + expected_sid) as key:
                source_profile = os.path.expandvars(winreg.QueryValueEx(key, "ProfileImagePath")[0])
            source_dir = plain(Path(source_profile) / "AppData/LocalLow/yongshi/AetherGazer")
        client = plain(Path(layout["client_root"]) / "AetherGazer.exe")
        if digest(client) != "99a8b1f556afbe881025ba8c771ad6b2680984130232639c137f428918673524":
            raise ValueError("unsupported-game")
        owner = json.loads((Path(layout["control_root"]) / "manual-service-current.json").read_bytes())
        if owner["status"] != "running" or not owner["private_identity_verified"] or owner["profile_sha256"] != binding["profileSha256"]:
            raise ValueError("verified-running-service-required")
        instance, manifest, cwd = owner["instance"], owner["manifest_sha256"], client.parent
        source_reg = "Software\\yongshi\\AetherGazer"
        (output / "selected-runtime.json").write_text(json.dumps(binding), encoding="utf-8")
    request.adapter.expectedSid = expected_sid
    request.adapter.sourceGameDir = str(source_dir)
    request.adapter.privateLowBase = str(output / "private-low")
    request.adapter.sourceReg = source_reg
    private_guid = instance if synthetic and shadow else str(uuid.uuid4())
    request.adapter.privateReg = "Software\\AGLocalAdapterTests\\" + private_guid + "\\private"
    resume_proof = None
    if resume is not None:
        if mode not in ("legacy-shadow", "current-user"):
            raise ValueError("resume-only-isolated-state")
        resume = plain(resume)
        prior_plan = json.loads((resume / "request-plan.json").read_bytes())
        prior_context_path = plain(resume / "context.private.json")
        prior_context = json.loads(prior_context_path.read_bytes())
        exited_path = plain(resume / "broker-exited.json")
        exited = json.loads(exited_path.read_bytes())
        if (resume.parent != output.parent or prior_plan["mode"] != mode
                or digest(prior_context_path) != prior_plan["contextSha256"]
                or prior_context["expectedSid"] != expected_sid
                or prior_context["sourceGameDir"] != str(source_dir)
                or prior_plan["instanceId"] != instance or prior_plan["manifestSha256"] != manifest
                or exited["nonce"] != prior_plan["nonce"] or exited.get("instanceId") != instance
                or exited.get("manifestSha256") != manifest or exited.get("event") != "exited"
                or exited.get("jobEmpty") is not True or exited.get("forcedTermination") is not False
                or type(exited.get("exitCode")) is not int or exited["exitCode"] != 0):
            raise ValueError("resume-lifecycle-or-identity")
        request.adapter.privateLowBase = str(plain(Path(prior_context["privateLowBase"])))
        request.adapter.privateReg = prior_context["privateReg"]
        resume_proof = {"run": str(resume), "exitedSha256": digest(exited_path),
                        "contextSha256": digest(prior_context_path)}
    if synthetic and shadow:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, request.adapter.privateReg, access=winreg.KEY_ALL_ACCESS):
            pass
    request.adapter.tracePath = str(output / "adapter-events.jsonl")
    request.adapter.readyEvent = "Local\\AGLocalAdapter-" + nonce.hex()
    request.clientExe, request.adapterDll, request.workingDir, request.runDir = str(client), str(build / "adapter.dll"), str(cwd), str(output)
    request.instanceId, request.manifestSha256 = instance, manifest
    request.exeSha256[:] = bytes.fromhex(digest(client))
    request.adapterSha256[:] = bytes.fromhex(digest(build / "adapter.dll"))
    raw = bytes(request)
    with (output / "request.bin").open("xb") as stream:
        stream.write(raw)
    report = {"version": 1, "mode": mode, "nonce": nonce.hex(), "instanceId": instance,
              "manifestSha256": manifest, "requestSha256": hashlib.sha256(raw).hexdigest(),
              "brokerPath": str(build / "broker.exe"), "brokerSha256": digest(build / "broker.exe"),
              "isolationReady": False, "currentUserGameAdmitted": mode == "current-user"}
    with (output / "context.private.json").open("x", encoding="utf-8") as stream:
        json.dump({"expectedSid": expected_sid, "sourceGameDir": str(source_dir),
                   "privateLowBase": request.adapter.privateLowBase, "privateReg": request.adapter.privateReg,
                   "resume": resume_proof, "repairClearedSdkCache": repair_cleared_sdk_cache}, stream)
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import login_state_policy
    with (output / "policy.json").open("x", encoding="utf-8") as stream:
        json.dump(login_state_policy.manifest(), stream)
    report["contextSha256"] = digest(output / "context.private.json")
    report["policySha256"] = digest(output / "policy.json")
    if shadow and not synthetic:
        report["statePreparerSha256"] = digest(Path(__file__).with_name("prepare-shadow-state.py"))
    if mode == "current-user":
        report["labAdmissionSha256"] = proof["labAdmissionSha256"]
    with (output / "request-plan.json").open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--mode", required=True, choices=("synthetic", "legacy", "synthetic-shadow", "legacy-shadow", "current-user"))
    parser.add_argument("--runtime", type=Path)
    parser.add_argument("--resume", type=Path)
    parser.add_argument("--repair-cleared-sdk-cache", action="store_true")
    args = parser.parse_args()
    print(json.dumps(prepare(args.build, args.output, args.mode, args.runtime, args.resume,
                             args.repair_cleared_sdk_cache)))
