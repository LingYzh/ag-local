"""Initialize or explicitly repair an isolated SDK cache from a pinned local seed."""
from __future__ import annotations

import argparse
import ctypes as C
from ctypes import wintypes as W
import hashlib
import json
import os
from pathlib import Path
import sys
import uuid
import winreg

MAX_CACHE_BYTES = 1024 * 1024
_MISSING = object()


def strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("cache-duplicate-key")
        result[key] = value
    return result


def bad_constant(_value):
    raise ValueError("cache-json-constant")


def cache_state(raw: bytes, seed, repair: bool) -> str:
    """Classify an owned cache; never return or print its sensitive contents."""
    if type(raw) is not bytes or len(raw) > MAX_CACHE_BYTES or type(repair) is not bool:
        raise ValueError("cache-size-or-repair-flag")
    try:
        value = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=strict_object, parse_constant=bad_constant)
        if type(value) is not dict or type(value.get("YS_SDK_ACCOUNT")) is not str:
            raise ValueError("cache-invalid")
        accounts = json.loads(value["YS_SDK_ACCOUNT"], object_pairs_hook=strict_object, parse_constant=bad_constant)
    except (UnicodeError, ValueError, RecursionError):
        raise ValueError("cache-invalid") from None
    if type(accounts) is not list:
        raise ValueError("cache-invalid-accounts")
    token = value.get("YS_SDK_TOKEN_KEY", _MISSING)
    if (token == seed.sdk_token and len(accounts) == 1 and type(accounts[0]) is dict
            and accounts[0].get("phone") == seed.phone and accounts[0].get("token") == seed.sdk_token):
        return "owned"
    if not repair:
        raise ValueError("resume-owned-local-cache")
    if set(value) - {"YS_SDK_ACCOUNT", "YS_SDK_TOKEN_KEY"} or (token is not _MISSING and token != ""):
        raise ValueError("cache-not-cleared-local")
    known = {"areaCode", "phone", "password", "lastLoginTime", "token", "isTimeout"}
    for account in accounts:
        if type(account) is not dict or set(account) - known or account.get("phone") != seed.phone:
            raise ValueError("cache-not-cleared-local")
        if account.get("token", "") not in ("", seed.sdk_token) or type(account.get("token", "")) is not str:
            raise ValueError("cache-not-cleared-local")
        if account.get("password", "") not in ("", seed.password) or type(account.get("password", "")) is not str:
            raise ValueError("cache-not-cleared-local")
        if "areaCode" in account and (type(account["areaCode"]) is not int or account["areaCode"] != 86):
            raise ValueError("cache-not-cleared-local")
        if "isTimeout" in account and type(account["isTimeout"]) is not bool:
            raise ValueError("cache-not-cleared-local")
        if "lastLoginTime" in account and (type(account["lastLoginTime"]) is not int or account["lastLoginTime"] < 0):
            raise ValueError("cache-not-cleared-local")
    return "cleared"


def atomic_repair(target: Path, replacement: bytes, before_sha256: str) -> str:
    """Deny concurrent writers, recheck the input hash, then atomically replace."""
    target = plain(target)
    if not target.is_file() or target.stat().st_size > MAX_CACHE_BYTES or len(replacement) > MAX_CACHE_BYTES:
        raise ValueError("cache-size-or-kind")
    kernel = C.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, W.LPVOID, W.DWORD, W.DWORD, W.HANDLE]
    kernel.CreateFileW.restype = W.HANDLE
    kernel.CloseHandle.argtypes = [W.HANDLE]
    kernel.ReplaceFileW.argtypes = [W.LPCWSTR, W.LPCWSTR, W.LPCWSTR, W.DWORD, W.LPVOID, W.LPVOID]
    kernel.ReplaceFileW.restype = W.BOOL
    class FileInfo(C.Structure):
        _fields_ = [("attributes", W.DWORD), ("created", W.FILETIME), ("accessed", W.FILETIME),
                    ("written", W.FILETIME), ("volume", W.DWORD), ("sizeHigh", W.DWORD), ("sizeLow", W.DWORD),
                    ("links", W.DWORD), ("indexHigh", W.DWORD), ("indexLow", W.DWORD)]
    kernel.GetFileInformationByHandle.argtypes = [W.HANDLE, C.POINTER(FileInfo)]
    kernel.GetFileInformationByHandle.restype = W.BOOL

    def identity(open_handle):
        info = FileInfo()
        if (not kernel.GetFileInformationByHandle(open_handle, C.byref(info))
                or info.attributes & (0x10 | 0x400)):
            raise ValueError("cache-reparse-or-kind")
        return info.volume, info.indexHigh, info.indexLow
    # Permit readers and replacement, but fail if another writer already holds
    # the file; do not permit new writers until our replacement has completed.
    handle = kernel.CreateFileW(str(target), 0x80000000, 0x1 | 0x4, None, 3, 0x00200000, None)
    if handle == C.c_void_p(-1).value:
        raise ValueError("cache-lock-failed")
    temporary = target.parent / (".aglocal-cache-repair-" + str(uuid.uuid4()) + ".tmp")
    created = False
    try:
        locked_identity = identity(handle)
        with temporary.open("xb") as stream:
            created = True
            stream.write(replacement)
            stream.flush()
            os.fsync(stream.fileno())
        plain(target)
        if sha(target) != before_sha256:
            raise ValueError("cache-changed-before-repair")
        check_handle = kernel.CreateFileW(str(target), 0x80000000, 0x1 | 0x2 | 0x4, None, 3, 0x00200000, None)
        if check_handle == C.c_void_p(-1).value:
            raise ValueError("cache-identity-check-failed")
        try:
            if identity(check_handle) != locked_identity:
                raise ValueError("cache-changed-before-repair")
        finally:
            kernel.CloseHandle(check_handle)
        # ReplaceFileW can replace an existing file while our read-only guard
        # permits delete sharing but denies concurrent write access.
        if not kernel.ReplaceFileW(str(target), str(temporary), None, 0, None, None):
            raise ValueError("cache-atomic-replace-failed")
        created = False
        after = sha(plain(target))
        if after != hashlib.sha256(replacement).hexdigest():
            raise ValueError("cache-repair-postcondition")
        return after
    finally:
        kernel.CloseHandle(handle)
        if created:
            temporary.unlink(missing_ok=True)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def plain(path: Path) -> Path:
    path = path.absolute()
    if str(path).startswith("\\\\") or ".." in path.parts:
        raise ValueError("path-scope")
    for part in (path, *path.parents):
        if part.lstat().st_file_attributes & 0x400:
            raise ValueError("reparse-path")
    return path


def actual_sid() -> str:
    api, kernel = C.WinDLL("advapi32", use_last_error=True), C.WinDLL("kernel32", use_last_error=True)
    api.OpenProcessToken.argtypes = [W.HANDLE, W.DWORD, C.POINTER(W.HANDLE)]
    api.GetTokenInformation.argtypes = [W.HANDLE, C.c_int, W.LPVOID, W.DWORD, C.POINTER(W.DWORD)]
    api.ConvertSidToStringSidW.argtypes = [W.LPVOID, C.POINTER(W.LPWSTR)]
    kernel.GetCurrentProcess.restype = W.HANDLE
    kernel.CloseHandle.argtypes = [W.HANDLE]
    kernel.LocalFree.argtypes = [W.LPVOID]
    token, size = W.HANDLE(), W.DWORD()
    if not api.OpenProcessToken(kernel.GetCurrentProcess(), 8, C.byref(token)):
        raise ValueError("token-open")
    try:
        api.GetTokenInformation(token, 1, None, 0, C.byref(size))
        if not 1 <= size.value <= 65536:
            raise ValueError("token-size")
        data = C.create_string_buffer(size.value)
        if not api.GetTokenInformation(token, 1, data, size, C.byref(size)):
            raise ValueError("token-query")
        sid = C.cast(data, C.POINTER(W.LPVOID))[0]
        text = W.LPWSTR()
        if not api.ConvertSidToStringSidW(sid, C.byref(text)):
            raise ValueError("token-sid")
        try:
            return text.value
        finally:
            kernel.LocalFree(text)
    finally:
        kernel.CloseHandle(token)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    args = parser.parse_args()
    run = plain(args.run)
    plan, context = read(run / "request-plan.json"), read(run / "context.private.json")
    if plan["mode"] not in ("legacy-shadow", "current-user") or sha(run / "context.private.json") != plan["contextSha256"]:
        raise ValueError("lab-shadow-context")
    if actual_sid() != context["expectedSid"]:
        raise ValueError("actual-sid")
    repair = context.get("repairClearedSdkCache", False)
    if type(repair) is not bool or (repair and not context.get("resume")):
        raise ValueError("repair-requires-isolated-resume")
    runtime = read(run / "selected-runtime.json")
    profile_path = plain(Path(runtime["profilePath"]))
    if sha(profile_path) != runtime["profileSha256"]:
        raise ValueError("profile-pin")
    profile = read(profile_path)
    manifest_path = plain(Path(profile["approved_manifest"]["path"]))
    if sha(manifest_path) != profile["approved_manifest"]["sha256"]:
        raise ValueError("manifest-pin")
    manifest = read(manifest_path)
    artifact = manifest["artifacts"]["local_sdk_cache_seed"]
    seed_path = plain(Path(artifact["path"]))
    if sha(seed_path) != artifact["sha256"]:
        raise ValueError("seed-pin")
    # The same shipped parser and serializer used by the approved local service.
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    from v5_server.business.local_sdk_cache_seed import parse_seed, serialize_cache
    seed = parse_seed(seed_path.read_bytes())
    cache = serialize_cache(seed)
    low = plain(Path(context["privateLowBase"]))
    source_dir = plain(Path(context["sourceGameDir"]))
    if low == source_dir or low in source_dir.parents or source_dir in low.parents:
        raise ValueError("source-private-overlap")
    private_reg = context["privateReg"]
    import re
    if not re.fullmatch(r"Software\\AGLocalAdapterTests\\[0-9a-f-]{36}\\private", private_reg):
        raise ValueError("private-key-scope")
    resume = context.get("resume")
    if resume:
        prior = plain(Path(resume["run"]))
        prior_context_path, exited_path = prior / "context.private.json", prior / "broker-exited.json"
        if (prior.parent != run.parent or low.name != "private-low" or low.parent.parent != run.parent
                or sha(prior_context_path) != resume["contextSha256"] or sha(exited_path) != resume["exitedSha256"]):
            raise ValueError("resume-proof-changed")
        old_context, old_plan, exited = read(prior_context_path), read(prior / "request-plan.json"), read(exited_path)
        if (old_context["privateLowBase"] != str(low) or old_context["privateReg"] != private_reg
                or old_context["expectedSid"] != context["expectedSid"]
                or old_context["sourceGameDir"] != context["sourceGameDir"] or old_plan["mode"] != plan["mode"]
                or old_plan["instanceId"] != plan["instanceId"] or old_plan["manifestSha256"] != plan["manifestSha256"]
                or exited.get("event") != "exited" or exited["nonce"] != old_plan["nonce"]
                or exited.get("instanceId") != plan["instanceId"] or exited.get("manifestSha256") != plan["manifestSha256"]
                or exited.get("jobEmpty") is not True or exited.get("forcedTermination") is not False
                or type(exited.get("exitCode")) is not int or exited["exitCode"] != 0):
            raise ValueError("resume-identity")
        target = plain(low / "yongshi" / "AetherGazer" / "ys_prefs.json")
        info = target.stat()
        if not target.is_file() or info.st_size > MAX_CACHE_BYTES:
            raise ValueError("cache-size-or-kind")
        raw = target.read_bytes()
        after_read = target.stat()
        if len(raw) != info.st_size or (info.st_size, info.st_mtime_ns) != (after_read.st_size, after_read.st_mtime_ns):
            raise ValueError("cache-changed-during-read")
        before_sha = hashlib.sha256(raw).hexdigest()
        state = cache_state(raw, seed, repair)
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, private_reg, access=winreg.KEY_READ):
            pass
        after_sha = atomic_repair(target, cache, before_sha) if state == "cleared" else before_sha
        if state == "owned" and sha(plain(target)) != before_sha:
            raise ValueError("cache-changed-before-reuse")
        result = {"format_version": 1, "nonce": plan["nonce"], "reusedPrivateState": True,
                  "cacheSha256": after_sha, "seedSha256": artifact["sha256"],
                  "sourceSdkCacheCopied": False, "sourceRegistryCopied": False, "stateRewritten": state == "cleared",
                  "repairedClearedLocalCache": state == "cleared", "beforeSha256": before_sha, "afterSha256": after_sha}
        with (run / "shadow-state-prepared.json").open("x", encoding="utf-8") as stream:
            json.dump(result, stream, indent=2)
        print(json.dumps(result))
        return 0
    if low != run / "private-low" or any(low.iterdir()):
        raise ValueError("fresh-private-low-required")
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, private_reg):
            pass
    except FileNotFoundError:
        pass
    else:
        raise ValueError("fresh-private-key-required")
    target_dir = low / "yongshi" / "AetherGazer"
    target_dir.mkdir(parents=True)
    target = target_dir / "ys_prefs.json"
    with target.open("xb") as stream:
        stream.write(cache)
        stream.flush()
        import os
        os.fsync(stream.fileno())
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, private_reg, access=winreg.KEY_READ | winreg.KEY_WRITE):
        pass
    result = {"format_version": 1, "nonce": plan["nonce"], "createdFromPinnedLocalSeed": True,
              "sourceSdkCacheCopied": False, "sourceRegistryCopied": False,
              "cacheSha256": sha(target), "seedSha256": artifact["sha256"], "identityValuesExported": False}
    with (run / "shadow-state-prepared.json").open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2)
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
