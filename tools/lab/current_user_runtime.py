"""Verified current-user launch inputs and private state primitives.

This module does not install trust, start the service, or read the official SDK
cache. Callers must run it from the profile-pinned application snapshot.
"""
from __future__ import annotations

import base64
import ctypes as C
from ctypes import wintypes as W
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import types
import uuid
import winreg

MAX_CACHE = 1024 * 1024
HASH = re.compile(r"[0-9a-f]{64}\Z")
REG_GAME = r"Software\yongshi\AetherGazer"


class ClientError(Exception):
    pass


def require(condition, code):
    if not condition:
        raise ClientError(code)


def sha(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def plain(path, *, directory=None):
    path = Path(path)
    require(path.is_absolute() and not str(path).startswith("\\\\") and ".." not in path.parts, "path-invalid")
    path = Path(os.path.abspath(path))
    for component in (path, *path.parents):
        info = component.lstat()
        require(not (getattr(info, "st_file_attributes", 0) & 0x400), "path-reparse")
    if directory is not None:
        require(path.is_dir() if directory else path.is_file(), "path-kind")
    return path


def read_json(path):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, "json-duplicate")
            result[key] = value
        return result
    def bad_constant(_):
        raise ClientError("json-constant")
    value = json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=pairs, parse_constant=bad_constant)
    require(type(value) is dict, "json-shape")
    return value


def pinned(path, digest):
    require(type(digest) is str and HASH.fullmatch(digest), "pin-format")
    path = plain(path, directory=False)
    require(sha(path) == digest, "pin-mismatch")
    return path


def write_new(path, raw):
    with Path(path).open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def write_json_new(path, value):
    write_new(path, (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2) + "\n").encode())


def load_code(path, digest, name):
    path = pinned(path, digest)
    source = path.read_bytes()
    require(hashlib.sha256(source).hexdigest() == digest, "source-raced")
    module = types.ModuleType(name)
    module.__file__ = str(path)
    sys.modules[name] = module
    try:
        exec(compile(source, str(path), "exec"), module.__dict__)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


def actual_sid():
    api, kernel = C.WinDLL("advapi32", use_last_error=True), C.WinDLL("kernel32", use_last_error=True)
    api.OpenProcessToken.argtypes = [W.HANDLE, W.DWORD, C.POINTER(W.HANDLE)]
    api.GetTokenInformation.argtypes = [W.HANDLE, C.c_int, W.LPVOID, W.DWORD, C.POINTER(W.DWORD)]
    api.ConvertSidToStringSidW.argtypes = [W.LPVOID, C.POINTER(W.LPWSTR)]
    kernel.GetCurrentProcess.restype = W.HANDLE
    kernel.CloseHandle.argtypes = [W.HANDLE]
    kernel.LocalFree.argtypes = [W.LPVOID]
    token, size = W.HANDLE(), W.DWORD()
    require(bool(api.OpenProcessToken(kernel.GetCurrentProcess(), 8, C.byref(token))), "token-open")
    try:
        api.GetTokenInformation(token, 1, None, 0, C.byref(size))
        require(0 < size.value <= 65536, "token-size")
        data = C.create_string_buffer(size.value)
        require(bool(api.GetTokenInformation(token, 1, data, size, C.byref(size))), "token-query")
        sid = C.cast(data, C.POINTER(W.LPVOID))[0]
        text = W.LPWSTR()
        require(bool(api.ConvertSidToStringSidW(sid, C.byref(text))), "token-sid")
        try:
            return text.value
        finally:
            kernel.LocalFree(text)
    finally:
        kernel.CloseHandle(token)


def known_low():
    shell, ole = C.WinDLL("shell32"), C.WinDLL("ole32")
    shell.SHGetKnownFolderPath.argtypes = [W.LPVOID, W.DWORD, W.HANDLE, C.POINTER(W.LPWSTR)]
    shell.SHGetKnownFolderPath.restype = C.c_long
    ole.CoTaskMemFree.argtypes = [W.LPVOID]
    folder = C.create_string_buffer(uuid.UUID("A520A1A4-1780-4FF6-BD18-167343C5AF16").bytes_le, 16)
    value = W.LPWSTR()
    require(shell.SHGetKnownFolderPath(folder, 0, None, C.byref(value)) == 0 and bool(value.value), "known-folder")
    try:
        return source_under_low(Path(value.value))
    finally:
        ole.CoTaskMemFree(value)


def source_under_low(low):
    """Protect the original namespace even before an official first launch."""
    low = plain(low, directory=True)
    path = low
    for name in ("yongshi", "AetherGazer"):
        path = path / name
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        require(not (getattr(info, "st_file_attributes", 0) & 0x400) and path.is_dir(), "source-game-directory-kind")
    return path


def ensure_state_source_disjoint(state_root):
    """Check before taking a lease or otherwise writing private state."""
    root = plain(state_root, directory=True)
    source = known_low()
    # Resolve existing components as well as comparing the spelled paths.  The
    # source's final components are allowed to be absent and are never created.
    roots = (root, Path(os.path.realpath(root)))
    sources = (source, Path(os.path.realpath(source)))
    for private in roots:
        for official in sources:
            require(not (private == official or private in official.parents or official in private.parents),
                    "source-private-overlap")
    return source


def sync_game_config(state_root, source):
    """Mirror the standard client's settings before launching the private client."""
    name = "sys_config.ini"
    try:
        content = plain(source / name, directory=False).read_bytes()
    except FileNotFoundError:
        return
    directory = plain(Path(state_root) / "LocalLow" / "yongshi" / "AetherGazer", directory=True)
    target = directory / name
    try:
        if plain(target, directory=False).read_bytes() == content:
            return
    except FileNotFoundError:
        pass
    temporary = directory / f".{name}.{uuid.uuid4().hex}.tmp"
    try:
        write_new(temporary, content)
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def verified_inputs(deployment_path, deployment_sha):
    deployment_path = pinned(deployment_path, deployment_sha)
    initial = read_json(deployment_path)
    require(initial.get("format_version") == 2 and initial.get("strategy") == "current-user-lightweight", "deployment-strategy")
    app = plain(initial["application_root"], directory=True)
    profile_path = plain(Path(initial["control_root"]) / "profile.json", directory=False)
    preliminary = read_json(profile_path)
    require(preliminary.get("format_version") in (3, 4), "profile-version")
    expected_service = preliminary["launch_files"]["tools/lab/run_local_service.py"]
    service = load_code(app / "tools/lab/run_local_service.py", expected_service, "aglocal_pinned_service")
    profile, approved, template_raw, profile_sha = service.load_profile(profile_path)
    require(profile["deployment_instance"] == {"path": str(deployment_path), "sha256": deployment_sha}, "deployment-profile-binding")
    require(os.path.normcase(os.path.abspath(sys.executable)) == os.path.normcase(profile["python"]["path"]), "python-origin")
    deployment = load_code(app / "tools/lab/deployment_instance.py", profile["launch_files"]["tools/lab/deployment_instance.py"], "aglocal_pinned_deployment")
    layout = deployment.load(str(deployment_path), deployment_sha)
    require(layout == initial and layout["current_user_sid"] == actual_sid(), "current-sid")
    adapter_spec = profile["client_adapter_manifest"]
    require(adapter_spec["path"] == layout["adapter_manifest_path"], "adapter-manifest-binding")
    adapter = deployment.load_adapter_manifest(adapter_spec["path"], adapter_spec["sha256"], str(app))
    require(adapter["policy"]["sha256"] == profile["launch_files"]["tools/lab/login_state_policy.py"], "policy-pin")
    seed_spec = approved["artifacts"]["local_sdk_cache_seed"]
    seed_bytes = pinned(seed_spec["path"], seed_spec["sha256"]).read_bytes()
    seed_module = approved["modules"]["v5_server.business.local_sdk_cache_seed"]
    seed_code = load_code(seed_module["path"], seed_module["sha256"], "aglocal_pinned_seed")
    seed = seed_code.parse_seed(seed_bytes)
    return {"deploymentPath": deployment_path, "deploymentSha256": deployment_sha, "layout": layout, "profile": profile,
            "profileSha256": profile_sha, "approved": approved, "templateRaw": template_raw, "adapter": adapter,
            "service": service, "app": app, "seed": seed, "seedBytes": seed_bytes,
            "seedSha256": seed_spec["sha256"], "cacheBytes": seed_code.serialize_cache(seed)}


def owner_expected(data):
    layout = data["layout"]
    low = Path(layout["state_root"]) / "LocalLow"
    return {"format_version": 1, "installation_id": layout["installation_id"], "current_user_sid": layout["current_user_sid"],
            "seed_sha256": data["seedSha256"], "registry_key": layout["registry_key"], "private_low_base": str(low),
            "cache_path": str(low / "yongshi" / "AetherGazer" / "ys_prefs.json")}


def cache_state(raw, seed, allow_repair):
    require(type(raw) is bytes and len(raw) <= MAX_CACHE, "cache-size")
    def pairs(items):
        out = {}
        for key, value in items:
            require(key not in out, "cache-duplicate")
            out[key] = value
        return out
    def invalid(_):
        raise ClientError("cache-constant")
    try:
        value = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=pairs, parse_constant=invalid)
        require(type(value) is dict and type(value.get("YS_SDK_ACCOUNT")) is str, "cache-shape")
        accounts = json.loads(value["YS_SDK_ACCOUNT"], object_pairs_hook=pairs, parse_constant=invalid)
    except (UnicodeError, ValueError, RecursionError):
        raise ClientError("cache-invalid") from None
    require(type(accounts) is list, "cache-accounts")
    token = value.get("YS_SDK_TOKEN_KEY")
    if token == seed.sdk_token and len(accounts) == 1 and type(accounts[0]) is dict and accounts[0].get("phone") == seed.phone and accounts[0].get("token") == seed.sdk_token:
        return "owned"
    require(allow_repair and not (set(value) - {"YS_SDK_TOKEN_KEY", "YS_SDK_ACCOUNT"}) and
            ("YS_SDK_TOKEN_KEY" not in value or token == ""), "cache-not-local-cleared")
    known = {"areaCode", "phone", "password", "lastLoginTime", "token", "isTimeout"}
    for account in accounts:
        require(type(account) is dict and not (set(account) - known) and account.get("phone") == seed.phone and
                type(account.get("token", "")) is str and account.get("token", "") in ("", seed.sdk_token) and
                type(account.get("password", "")) is str and account.get("password", "") in ("", seed.password), "cache-not-local-cleared")
        require("areaCode" not in account or type(account["areaCode"]) is int and account["areaCode"] == 86, "cache-not-local-cleared")
        require("isTimeout" not in account or type(account["isTimeout"]) is bool, "cache-not-local-cleared")
        require("lastLoginTime" not in account or type(account["lastLoginTime"]) is int and account["lastLoginTime"] >= 0, "cache-not-local-cleared")
    return "cleared"


class Lease:
    """Exclusive, process-owned handle; no PID-based recovery or termination."""
    def __init__(self, root):
        self.root = plain(root, directory=True)
        self.path = self.root / "client.lock"
        self.existed = self.path.exists()
        if self.existed:
            plain(self.path, directory=False)
        self.kernel = C.WinDLL("kernel32", use_last_error=True)
        self.kernel.CreateFileW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, W.LPVOID, W.DWORD, W.DWORD, W.HANDLE]
        self.kernel.CreateFileW.restype = W.HANDLE
        self.kernel.CloseHandle.argtypes = [W.HANDLE]
        self.handle = self.kernel.CreateFileW(str(self.path), 0xC0000000, 0, None, 4, 0x00200000, None)
        require(self.handle != C.c_void_p(-1).value, "client-lease-busy")
        try:
            plain(self.path, directory=False)
        except BaseException:
            self.kernel.CloseHandle(self.handle)
            self.handle = None
            raise

    def close(self):
        if self.handle:
            self.kernel.CloseHandle(self.handle)
            self.handle = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def atomic_repair(target, replacement, before_sha):
    target = plain(target, directory=False)
    require(target.stat().st_size <= MAX_CACHE and len(replacement) <= MAX_CACHE, "cache-size")
    kernel = C.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, W.LPVOID, W.DWORD, W.DWORD, W.HANDLE]
    kernel.CreateFileW.restype = W.HANDLE
    kernel.CloseHandle.argtypes = [W.HANDLE]
    kernel.ReplaceFileW.argtypes = [W.LPCWSTR, W.LPCWSTR, W.LPCWSTR, W.DWORD, W.LPVOID, W.LPVOID]
    kernel.ReplaceFileW.restype = W.BOOL
    class FileInfo(C.Structure):
        _fields_ = [("attributes", W.DWORD), ("created", W.FILETIME), ("accessed", W.FILETIME), ("written", W.FILETIME),
                    ("volume", W.DWORD), ("sizeHigh", W.DWORD), ("sizeLow", W.DWORD), ("links", W.DWORD),
                    ("indexHigh", W.DWORD), ("indexLow", W.DWORD)]
    kernel.GetFileInformationByHandle.argtypes = [W.HANDLE, C.POINTER(FileInfo)]
    def identity(handle):
        info = FileInfo()
        require(bool(kernel.GetFileInformationByHandle(handle, C.byref(info))) and not (info.attributes & (0x10 | 0x400)), "cache-reparse")
        return info.volume, info.indexHigh, info.indexLow
    handle = kernel.CreateFileW(str(target), 0x80000000, 0x1 | 0x4, None, 3, 0x00200000, None)
    require(handle != C.c_void_p(-1).value, "cache-lock")
    temporary = target.parent / (".aglocal-cache-repair-" + str(uuid.uuid4()) + ".tmp")
    created = False
    try:
        original = identity(handle)
        with temporary.open("xb") as stream:
            created = True
            stream.write(replacement)
            stream.flush()
            os.fsync(stream.fileno())
        require(sha(plain(target, directory=False)) == before_sha, "cache-changed")
        check_handle = kernel.CreateFileW(str(target), 0x80000000, 0x1 | 0x2 | 0x4, None, 3, 0x00200000, None)
        require(check_handle != C.c_void_p(-1).value, "cache-identity")
        try:
            require(identity(check_handle) == original, "cache-changed")
        finally:
            kernel.CloseHandle(check_handle)
        require(bool(kernel.ReplaceFileW(str(target), str(temporary), None, 0, None, None)), "cache-replace")
        created = False
        after = sha(plain(target, directory=False))
        require(after == hashlib.sha256(replacement).hexdigest(), "cache-replace-check")
        return after
    finally:
        kernel.CloseHandle(handle)
        if created:
            temporary.unlink(missing_ok=True)


def key_exists(key):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_READ):
            return True
    except FileNotFoundError:
        return False


def check_state(data):
    root = plain(data["layout"]["state_root"], directory=True)
    expected = owner_expected(data)
    owner = read_json(plain(root / "state-owner.json", directory=False))
    require(owner == expected and key_exists(expected["registry_key"]), "state-owner")
    target = plain(expected["cache_path"], directory=False)
    require(target.stat().st_size <= MAX_CACHE, "cache-size")
    raw = target.read_bytes()
    require(cache_state(raw, data["seed"], False) == "owned", "cache-not-owned")
    return {"cacheSha256": hashlib.sha256(raw).hexdigest(), "seedSha256": data["seedSha256"], "stateRewritten": False}


def initialize(data):
    root = plain(data["layout"]["state_root"], directory=True)
    ensure_state_source_disjoint(root)
    expected = owner_expected(data)
    owner_path = root / "state-owner.json"
    if not owner_path.exists():
        require(not any(root.iterdir()) and not key_exists(expected["registry_key"]), "state-not-empty")
    with Lease(root) as lease:
        if not owner_path.exists():
            require(not lease.existed and {p.name for p in root.iterdir()} == {"client.lock"} and
                    not key_exists(expected["registry_key"]), "state-not-empty")
            low = root / "LocalLow"
            target_dir = low / "yongshi" / "AetherGazer"
            target_dir.mkdir(parents=True)
            target = target_dir / "ys_prefs.json"
            write_new(target, data["cacheBytes"])
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, expected["registry_key"], access=winreg.KEY_READ | winreg.KEY_WRITE):
                pass
            write_json_new(owner_path, expected)
            return {"created": True, "repaired": False, "cacheSha256": sha(target), "seedSha256": data["seedSha256"]}
        require(read_json(plain(owner_path, directory=False)) == expected and key_exists(expected["registry_key"]), "state-owner")
        target = plain(expected["cache_path"], directory=False)
        require(target.stat().st_size <= MAX_CACHE, "cache-size")
        before = target.read_bytes()
        state = cache_state(before, data["seed"], True)
        old = hashlib.sha256(before).hexdigest()
        new = atomic_repair(target, data["cacheBytes"], old) if state == "cleared" else old
        if state == "owned":
            require(sha(plain(target, directory=False)) == old, "cache-changed")
        else:
            write_json_new(root / ("state-repair-" + str(uuid.uuid4()) + ".json"),
                           {"format_version": 1, "beforeSha256": old, "afterSha256": new,
                            "seedSha256": data["seedSha256"], "repairedClearedLocalCache": True})
        return {"created": False, "repaired": state == "cleared", "beforeSha256": old, "afterSha256": new,
                "cacheSha256": new, "seedSha256": data["seedSha256"]}


def state_metadata(data):
    """Describe post-launch private cache without rewriting or disclosing it."""
    root = plain(data["layout"]["state_root"], directory=True)
    expected = owner_expected(data)
    require(read_json(plain(root / "state-owner.json", directory=False)) == expected, "state-owner")
    result = {"registryExists": key_exists(expected["registry_key"]), "seedSha256": data["seedSha256"], "cacheStatus": "missing"}
    target = Path(expected["cache_path"])
    if not target.exists():
        return result
    target = plain(target, directory=False)
    require(target.stat().st_size <= MAX_CACHE, "cache-size")
    raw = target.read_bytes()
    result["cacheSha256"] = hashlib.sha256(raw).hexdigest()
    try:
        result["cacheStatus"] = cache_state(raw, data["seed"], True)
    except (ClientError, ValueError):
        result["cacheStatus"] = "unclassified"
    return result


def service_binding(data, expected_instance=None, expected_manifest=None, expected_profile=None):
    layout, profile = data["layout"], data["profile"]
    owner = read_json(plain(Path(layout["control_root"]) / "manual-service-current.json", directory=False))
    require(owner.get("status") == "running" and owner.get("private_identity_verified") is True and
            owner.get("profile_sha256") == data["profileSha256"] and
            (expected_profile is None or expected_profile == data["profileSha256"]) and
            (expected_instance is None or owner.get("instance") == expected_instance) and
            (expected_manifest is None or owner.get("manifest_sha256") == expected_manifest), "service-binding")
    instance, manifest_sha = owner["instance"], owner["manifest_sha256"]
    require(type(instance) is str and re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", instance) and
            type(manifest_sha) is str and HASH.fullmatch(manifest_sha), "service-identity")
    output = plain(owner["output"], directory=True)
    phase_file = pinned(output / "binding" / "phase-manifest.json", manifest_sha)
    phase = read_json(phase_file)
    route = read_json(plain(Path(layout["data_root"]) / "sdk-initialization-login.json", directory=False))
    return _binding_health(data, instance, manifest_sha, output, phase, route)


def _binding_health(data, instance, manifest_sha, output, phase, route):
    layout, profile = data["layout"], data["profile"]
    ports = [r["port"] for r in phase["listeners"] if r["capability"] == "sdk"]
    require(route.get("instance_id") == instance and route.get("manifest_sha256") == manifest_sha and
            route.get("address") == "127.0.0.1" and ports == [route.get("port")] and
            route.get("local_seed_id") == data["seed"].seed_id and
            phase["artifacts"]["local_sdk_cache_seed"]["sha256"] == data["seedSha256"], "route-binding")
    for name, digest in profile["guard_hashes"].items():
        require(Path(name).name == name, "guard-name")
        pinned(Path(layout["data_root"]) / name, digest)
    try:
        data["service"].OwnedPhase(phase, {"sha256": manifest_sha}, output, instance).health(data["seed"].seed_id)
    except Exception:
        raise ClientError("service-binding") from None
    return {"instanceId": instance, "manifestSha256": manifest_sha, "profileSha256": data["profileSha256"],
            "port": route["port"], "route": route}


def preview_service_binding(data):
    """Validate the started phase before its running-owner record is published."""
    layout, profile = data["layout"], data["profile"]
    route = read_json(plain(Path(layout["data_root"]) / "sdk-initialization-login.json", directory=False))
    instance, manifest_sha = route.get("instance_id"), route.get("manifest_sha256")
    require(type(instance) is str and re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", instance) and
            type(manifest_sha) is str and HASH.fullmatch(manifest_sha), "service-identity")
    data_manifest = pinned(Path(layout["data_root"]) / "sdk-initialization-login-phase-manifest.json", manifest_sha)
    phase = read_json(data_manifest)
    output = plain(Path(layout["control_root"]) / ("initialization-login-manual-" + instance), directory=True)
    phase_cwd = plain(phase["cwd"], directory=True)
    require(os.path.normcase(str(output)) == os.path.normcase(str(phase_cwd)), "service-binding")
    pinned(output / "binding" / "phase-manifest.json", manifest_sha)
    name = "tools/lab/local_service_binding.py"
    helper = load_code(data["app"] / name, profile["launch_files"][name], "aglocal_pinned_binding")
    try:
        helper.validate_prepared_manifest(phase, data["approved"])
    except Exception:
        raise ClientError("service-binding") from None
    return _binding_health(data, instance, manifest_sha, output, phase, route)


def system_powershell():
    kernel = C.WinDLL("kernel32", use_last_error=True)
    kernel.GetSystemDirectoryW.argtypes = [W.LPWSTR, W.UINT]
    value = C.create_unicode_buffer(32768)
    n = kernel.GetSystemDirectoryW(value, len(value))
    require(0 < n < len(value), "system-directory")
    return plain(Path(value.value) / "WindowsPowerShell/v1.0/powershell.exe", directory=False)


def process_network_config(data):
    """Read the versioned, profile-bound process policy and client image set."""
    require(data["adapter"].get("format_version") == 2, "process-network-policy")
    policy = data["adapter"]["network_policy"]
    require(policy.get("mode") == "process-loopback-v1", "process-network-policy")
    name = "tools/lab/deployment_instance.py"
    helper = load_code(data["app"] / name, data["profile"]["launch_files"][name], "aglocal_network_deployment")
    return helper.load_process_network_config(
        data["layout"]["network_guard_path"], policy["receipt_sha256"], data["layout"]["client_root"],
        data["adapter"]["client_sha256"], data["adapter"]["adapter"]["sha256"], data["adapter"]["broker"]["sha256"])


class ClientImageLocks:
    """Hold the selected client's verified files read-only for the owned run."""
    # Unity opens these two indices with exclusive sharing during startup.
    # Keep their hashes in both full validations, without holding handles.
    UNLOCKED_INDICES = frozenset({
        "AetherGazer_Data/StreamingAssets/Windows/AssetHash_Info.bytes",
        "AetherGazer_Data/StreamingAssets/Windows/assethash_307_321_a66c600ea8c72f003e03969fdd352250.bytes",
    })
    def __init__(self, data):
        self.data, self.handles = data, []
        self.kernel = C.WinDLL("kernel32", use_last_error=True)
        self.kernel.CreateFileW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, W.LPVOID, W.DWORD, W.DWORD, W.HANDLE]
        self.kernel.CreateFileW.restype = W.HANDLE
        self.kernel.CloseHandle.argtypes = [W.HANDLE]

    def __enter__(self):
        if self.data["adapter"].get("format_version") != 2:
            return self
        configuration = process_network_config(self.data)
        try:
            for relative, expected in configuration["client_images"].items():
                path = plain(Path(self.data["layout"]["client_root"]).joinpath(*relative.split("/")), directory=False)
                if relative in self.UNLOCKED_INDICES:
                    require(sha(path) == expected, "client-image-changed")
                    continue
                # No write/delete sharing: an updater cannot replace a pinned
                # image between validation and the process loading it.
                handle = self.kernel.CreateFileW(str(path), 0x80000000, 1, None, 3, 0x00200000, None)
                require(handle != C.c_void_p(-1).value, "client-image-busy")
                self.handles.append(handle)
                require(sha(plain(path, directory=False)) == expected, "client-image-changed")
            process_network_config(self.data)
            return self
        except BaseException:
            self.close()
            raise

    def close(self):
        for handle in reversed(self.handles):
            self.kernel.CloseHandle(handle)
        self.handles.clear()

    def __exit__(self, *_):
        self.close()


def verify_network(data):
    if data["adapter"].get("format_version") == 2:
        process_network_config(data)
        return
    app, profile = data["app"], data["profile"]
    names = ("tools/lab/client-network-guard.ps1", "tools/lab/deployment-instance.ps1", "tools/lab/deployment_instance.py")
    for name in names:
        pinned(app / name, profile["launch_files"][name])
    environment = os.environ.copy()
    for name in tuple(environment):
        if name.casefold() == "psmodulepath":
            del environment[name]
    args = [str(system_powershell()), "-NoProfile", "-NonInteractive", "-EP", "Bypass", "-File", str(app / names[0]),
            "-Mode", "Verify", "-DeploymentPath", str(data["deploymentPath"]), "-DeploymentSha256", data["deploymentSha256"]]
    result = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            env=environment, timeout=120, check=False)
    require(result.returncode == 0 and len(result.stdout) <= 65536 and result.stdout.decode("utf-8-sig").strip() ==
            "All three owned rules verified; no changes made.", "network-guard")


def verify_trust(data, binding):
    route, approved = binding["route"], data["approved"]
    required = []
    for role, thumb_field, der_field in (("base_tls_certificate_pem", "certificate_thumbprint", "certificate_der_sha256"),
                                         ("open_tls_certificate_pem", "open_certificate_thumbprint", "open_certificate_der_sha256")):
        spec = approved["artifacts"][role]
        pem = pinned(spec["path"], spec["sha256"]).read_bytes()
        match = re.fullmatch(rb"\s*-----BEGIN CERTIFICATE-----\s*([A-Za-z0-9+/=\r\n]+)\s*-----END CERTIFICATE-----\s*", pem)
        require(match is not None, "certificate-pem")
        der = base64.b64decode(re.sub(rb"\s+", b"", match.group(1)), validate=True)
        thumb, digest = hashlib.sha1(der).hexdigest().upper(), hashlib.sha256(der).hexdigest()
        require(thumb == str(route[thumb_field]).upper() and digest == route[der_field], "certificate-binding")
        required.append((thumb, digest))
    class CertContext(C.Structure):
        _fields_ = [("encoding", W.DWORD), ("encoded", C.POINTER(C.c_ubyte)), ("length", W.DWORD),
                    ("info", W.LPVOID), ("store", W.HANDLE)]
    crypt = C.WinDLL("crypt32", use_last_error=True)
    crypt.CertOpenStore.argtypes = [W.LPVOID, W.DWORD, W.HANDLE, W.DWORD, W.LPVOID]
    crypt.CertOpenStore.restype = W.HANDLE
    crypt.CertEnumCertificatesInStore.argtypes = [W.HANDLE, C.POINTER(CertContext)]
    crypt.CertEnumCertificatesInStore.restype = C.POINTER(CertContext)
    crypt.CertCloseStore.argtypes = [W.HANDLE, W.DWORD]
    store_name = C.create_unicode_buffer("ROOT")
    # SYSTEM_W, CURRENT_USER | OPEN_EXISTING | READONLY.
    store = crypt.CertOpenStore(C.c_void_p(10), 0, None, 0x10000 | 0x4000 | 0x8000, C.cast(store_name, W.LPVOID))
    require(bool(store), "certificate-store")
    found = {item: 0 for item in required}
    try:
        previous = None
        while True:
            previous = crypt.CertEnumCertificatesInStore(store, previous)
            if not previous:
                require((C.get_last_error() & 0xFFFFFFFF) == 0x80092004, "certificate-enumeration")
                break
            item = previous.contents
            require(0 < item.length <= 1024 * 1024, "certificate-size")
            der = C.string_at(item.encoded, item.length)
            pair = (hashlib.sha1(der).hexdigest().upper(), hashlib.sha256(der).hexdigest())
            if pair in found:
                found[pair] += 1
    finally:
        crypt.CertCloseStore(store, 0)
    require(len(found) == 2 and all(found[x] == 1 for x in required), "certificate-untrusted")
