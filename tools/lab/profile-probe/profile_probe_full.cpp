#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <userenv.h>
#include <shlobj.h>
#include <sddl.h>
#include <aclapi.h>
#include <objbase.h>

#include <cstdint>
#include <algorithm>
#include <string>
#include <vector>

#pragma comment(lib, "userenv.lib")
#pragma comment(lib, "shell32.lib")
#pragma comment(lib, "advapi32.lib")
#pragma comment(lib, "ole32.lib")

namespace {

std::wstring JsonEscape(const std::wstring& value) {
    std::wstring out;
    for (wchar_t ch : value) {
        switch (ch) {
        case L'"': out += L"\\\""; break;
        case L'\\': out += L"\\\\"; break;
        case L'\b': out += L"\\b"; break;
        case L'\f': out += L"\\f"; break;
        case L'\n': out += L"\\n"; break;
        case L'\r': out += L"\\r"; break;
        case L'\t': out += L"\\t"; break;
        default:
            if (ch < 0x20) {
                wchar_t escaped[7]{};
                swprintf_s(escaped, L"\\u%04x", static_cast<unsigned int>(ch));
                out += escaped;
            } else {
                out += ch;
            }
        }
    }
    return out;
}

std::wstring Bool(bool value) { return value ? L"true" : L"false"; }

std::wstring SidToString(PSID sid) {
    if (!sid || !IsValidSid(sid)) return L"";
    LPWSTR text = nullptr;
    if (!ConvertSidToStringSidW(sid, &text)) return L"";
    std::wstring result(text);
    LocalFree(text);
    return result;
}

bool GetTokenSid(HANDLE token, TOKEN_INFORMATION_CLASS infoClass, std::wstring& sidText) {
    DWORD size = 0;
    GetTokenInformation(token, infoClass, nullptr, 0, &size);
    if (GetLastError() != ERROR_INSUFFICIENT_BUFFER || size == 0) return false;
    std::vector<BYTE> buffer(size);
    if (!GetTokenInformation(token, infoClass, buffer.data(), size, &size)) return false;
    PSID sid = nullptr;
    if (infoClass == TokenUser) sid = reinterpret_cast<TOKEN_USER*>(buffer.data())->User.Sid;
    if (infoClass == TokenAppContainerSid) sid = reinterpret_cast<TOKEN_APPCONTAINER_INFORMATION*>(buffer.data())->TokenAppContainer;
    sidText = SidToString(sid);
    return !sidText.empty();
}

bool GetTokenIsAppContainer(HANDLE token, bool& isAppContainer, DWORD& error) {
    DWORD value = 0;
    DWORD size = sizeof(value);
    if (!GetTokenInformation(token, TokenIsAppContainer, &value, size, &size)) {
        error = GetLastError();
        return false;
    }
    isAppContainer = value != 0;
    error = ERROR_SUCCESS;
    return true;
}

std::wstring KnownFolderPath(REFKNOWNFOLDERID folderId, DWORD& error) {
    PWSTR path = nullptr;
    const HRESULT hr = SHGetKnownFolderPath(folderId, KF_FLAG_DONT_VERIFY, nullptr, &path);
    if (FAILED(hr)) {
        error = HRESULT_CODE(hr);
        return L"";
    }
    std::wstring result(path ? path : L"");
    CoTaskMemFree(path);
    error = ERROR_SUCCESS;
    return result;
}

std::wstring AppContainerDataPath(const std::wstring& appContainerSid, DWORD& error) {
    PWSTR path = nullptr;
    const HRESULT hr = GetAppContainerFolderPath(appContainerSid.c_str(), &path);
    if (FAILED(hr)) {
        error = HRESULT_CODE(hr);
        return L"";
    }
    std::wstring result(path ? path : L"");
    CoTaskMemFree(path);
    error = ERROR_SUCCESS;
    return result;
}

bool EqualPath(const std::wstring& left, const std::wstring& right) {
    return !left.empty() && !right.empty() &&
        CompareStringOrdinal(left.c_str(), -1, right.c_str(), -1, TRUE) == CSTR_EQUAL;
}

bool IsWithinPath(const std::wstring& path, const std::wstring& root) {
    if (path.empty() || root.empty() || path.size() < root.size()) return false;
    if (CompareStringOrdinal(path.c_str(), static_cast<int>(root.size()), root.c_str(), static_cast<int>(root.size()), TRUE) != CSTR_EQUAL) return false;
    return path.size() == root.size() || path[root.size()] == L'\\';
}

std::wstring QuoteArgument(const std::wstring& value) {
    std::wstring result = L"\"";
    size_t backslashes = 0;
    for (wchar_t ch : value) {
        if (ch == L'\\') {
            ++backslashes;
        } else if (ch == L'\"') {
            result.append(backslashes * 2 + 1, L'\\');
            result += L'\"';
            backslashes = 0;
        } else {
            result.append(backslashes, L'\\');
            backslashes = 0;
            result += ch;
        }
    }
    result.append(backslashes * 2, L'\\');
    result += L'\"';
    return result;
}

std::wstring GetExecutablePath() {
    std::vector<wchar_t> buffer(32768);
    const DWORD length = GetModuleFileNameW(nullptr, buffer.data(), static_cast<DWORD>(buffer.size()));
    if (length == 0 || length >= buffer.size()) return L"";
    return std::wstring(buffer.data(), length);
}

std::string ToUtf8(const std::wstring& text) {
    if (text.empty()) return std::string();
    const int needed = WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, text.data(), static_cast<int>(text.size()), nullptr, 0, nullptr, nullptr);
    if (needed <= 0) return std::string();
    std::string result(static_cast<size_t>(needed), '\0');
    if (!WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, text.data(), static_cast<int>(text.size()), result.data(), needed, nullptr, nullptr)) return std::string();
    return result;
}

std::wstring FromUtf8(const std::string& text) {
    if (text.empty()) return std::wstring();
    const int needed = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, text.data(), static_cast<int>(text.size()), nullptr, 0);
    if (needed <= 0) return std::wstring();
    std::wstring result(static_cast<size_t>(needed), L'\0');
    if (!MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, text.data(), static_cast<int>(text.size()), result.data(), needed)) return std::wstring();
    return result;
}

bool WritePipeLine(HANDLE pipe, const std::wstring& line) {
    const std::string utf8 = ToUtf8(line + L"\n");
    if (utf8.empty()) return false;
    if (utf8.size() > 16 * 1024) return false;
    DWORD written = 0;
    return WriteFile(pipe, utf8.data(), static_cast<DWORD>(utf8.size()), &written, nullptr) && written == utf8.size();
}

bool ReadPipeAll(HANDLE pipe, std::string& output, DWORD timeoutMs, DWORD& error) {
    char buffer[4096];
    const ULONGLONG deadline = GetTickCount64() + timeoutMs;
    for (;;) {
        DWORD available = 0;
        if (!PeekNamedPipe(pipe, nullptr, 0, nullptr, &available, nullptr)) {
            error = GetLastError();
            return error == ERROR_BROKEN_PIPE;
        }
        if (available > 0) {
            const DWORD request = (std::min)(available, static_cast<DWORD>(sizeof(buffer)));
            DWORD read = 0;
            if (!ReadFile(pipe, buffer, request, &read, nullptr)) {
                error = GetLastError();
                return error == ERROR_BROKEN_PIPE;
            }
            if (read == 0) {
                error = ERROR_HANDLE_EOF;
                return false;
            }
            output.append(buffer, buffer + read);
            if (output.size() > 65536) {
                error = ERROR_BUFFER_OVERFLOW;
                return false;
            }
            continue;
        }
        if (GetTickCount64() >= deadline) {
            error = WAIT_TIMEOUT;
            return false;
        }
        Sleep(10);
    }
}

bool WriteNewFile(const std::wstring& path, const std::wstring& contents, DWORD& error) {
    HANDLE file = CreateFileW(path.c_str(), GENERIC_WRITE, 0, nullptr, CREATE_NEW, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (file == INVALID_HANDLE_VALUE) {
        error = GetLastError();
        return false;
    }
    const std::string bytes = ToUtf8(contents);
    DWORD written = 0;
    const bool ok = !bytes.empty() && WriteFile(file, bytes.data(), static_cast<DWORD>(bytes.size()), &written, nullptr) && written == bytes.size();
    error = ok ? ERROR_SUCCESS : GetLastError();
    CloseHandle(file);
    return ok;
}

bool ReadFileText(const std::wstring& path, std::wstring& contents, DWORD& error) {
    HANDLE file = CreateFileW(path.c_str(), GENERIC_READ, FILE_SHARE_READ, nullptr, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (file == INVALID_HANDLE_VALUE) {
        error = GetLastError();
        return false;
    }
    LARGE_INTEGER size{};
    if (!GetFileSizeEx(file, &size) || size.QuadPart < 0 || size.QuadPart > 65536) {
        error = GetLastError() ? GetLastError() : ERROR_FILE_TOO_LARGE;
        CloseHandle(file);
        return false;
    }
    std::string bytes(static_cast<size_t>(size.QuadPart), '\0');
    DWORD read = 0;
    const bool ok = bytes.empty() || (ReadFile(file, bytes.data(), static_cast<DWORD>(bytes.size()), &read, nullptr) && read == bytes.size());
    error = ok ? ERROR_SUCCESS : GetLastError();
    CloseHandle(file);
    if (!ok) return false;
    contents = FromUtf8(bytes);
    return !contents.empty() || bytes.empty();
}

bool FileOpenDenied(const std::wstring& path, DWORD access, DWORD& error) {
    HANDLE file = CreateFileW(path.c_str(), access, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
        nullptr, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (file == INVALID_HANDLE_VALUE) {
        error = GetLastError();
        return true;
    }
    error = ERROR_SUCCESS;
    CloseHandle(file);
    return false;
}

bool GrantAppContainerReadExecute(const std::wstring& path, PSID appContainerSid, DWORD inheritance, DWORD& error) {
    PACL oldDacl = nullptr;
    PSECURITY_DESCRIPTOR oldDescriptor = nullptr;
    const DWORD getStatus = GetNamedSecurityInfoW(const_cast<LPWSTR>(path.c_str()), SE_FILE_OBJECT,
        DACL_SECURITY_INFORMATION, nullptr, nullptr, &oldDacl, nullptr, &oldDescriptor);
    if (getStatus != ERROR_SUCCESS) {
        error = getStatus;
        return false;
    }
    EXPLICIT_ACCESSW access{};
    access.grfAccessPermissions = FILE_GENERIC_READ | FILE_GENERIC_EXECUTE;
    access.grfAccessMode = GRANT_ACCESS;
    access.grfInheritance = inheritance;
    BuildTrusteeWithSidW(&access.Trustee, appContainerSid);
    PACL newDacl = nullptr;
    const DWORD aclStatus = SetEntriesInAclW(1, &access, oldDacl, &newDacl);
    if (oldDescriptor) LocalFree(oldDescriptor);
    if (aclStatus != ERROR_SUCCESS) {
        error = aclStatus;
        return false;
    }
    const DWORD setStatus = SetNamedSecurityInfoW(const_cast<LPWSTR>(path.c_str()), SE_FILE_OBJECT,
        DACL_SECURITY_INFORMATION, nullptr, nullptr, newDacl, nullptr);
    if (newDacl) LocalFree(newDacl);
    error = setStatus;
    return setStatus == ERROR_SUCCESS;
}

bool SetProtectedFileDacl(const std::wstring& path, PSID userSid, DWORD& error) {
    EXPLICIT_ACCESSW access{};
    access.grfAccessPermissions = FILE_ALL_ACCESS;
    access.grfAccessMode = SET_ACCESS;
    access.grfInheritance = NO_INHERITANCE;
    BuildTrusteeWithSidW(&access.Trustee, userSid);
    PACL dacl = nullptr;
    const DWORD aclStatus = SetEntriesInAclW(1, &access, nullptr, &dacl);
    if (aclStatus != ERROR_SUCCESS) {
        error = aclStatus;
        return false;
    }
    const DWORD setStatus = SetNamedSecurityInfoW(const_cast<LPWSTR>(path.c_str()), SE_FILE_OBJECT,
        DACL_SECURITY_INFORMATION | PROTECTED_DACL_SECURITY_INFORMATION, nullptr, nullptr, dacl, nullptr);
    if (dacl) LocalFree(dacl);
    error = setStatus;
    return setStatus == ERROR_SUCCESS;
}

bool SetProtectedRegistryDacl(HKEY key, PSID userSid, DWORD& error) {
    EXPLICIT_ACCESSW access{};
    access.grfAccessPermissions = KEY_ALL_ACCESS;
    access.grfAccessMode = SET_ACCESS;
    access.grfInheritance = NO_INHERITANCE;
    BuildTrusteeWithSidW(&access.Trustee, userSid);
    PACL dacl = nullptr;
    const DWORD aclStatus = SetEntriesInAclW(1, &access, nullptr, &dacl);
    if (aclStatus != ERROR_SUCCESS) {
        error = aclStatus;
        return false;
    }
    const DWORD setStatus = SetSecurityInfo(key, SE_REGISTRY_KEY,
        DACL_SECURITY_INFORMATION | PROTECTED_DACL_SECURITY_INFORMATION, nullptr, nullptr, dacl, nullptr);
    if (dacl) LocalFree(dacl);
    error = setStatus;
    return setStatus == ERROR_SUCCESS;
}

bool SetSyntheticBaseRegistryDacl(HKEY key, PSID userSid, PSID appContainerSid, DWORD& error) {
    EXPLICIT_ACCESSW access[2]{};
    PSID sids[2] = { userSid, appContainerSid };
    for (size_t i = 0; i < 2; ++i) {
        access[i].grfAccessPermissions = KEY_ALL_ACCESS;
        access[i].grfAccessMode = SET_ACCESS;
        access[i].grfInheritance = CONTAINER_INHERIT_ACE;
        BuildTrusteeWithSidW(&access[i].Trustee, sids[i]);
    }
    PACL dacl = nullptr;
    const DWORD aclStatus = SetEntriesInAclW(2, access, nullptr, &dacl);
    if (aclStatus != ERROR_SUCCESS) {
        error = aclStatus;
        return false;
    }
    const DWORD setStatus = SetSecurityInfo(key, SE_REGISTRY_KEY,
        DACL_SECURITY_INFORMATION | PROTECTED_DACL_SECURITY_INFORMATION, nullptr, nullptr, dacl, nullptr);
    if (dacl) LocalFree(dacl);
    error = setStatus;
    return setStatus == ERROR_SUCCESS;
}

bool SetRegistryString(HKEY key, const wchar_t* name, const std::wstring& value, DWORD& error) {
    const DWORD bytes = static_cast<DWORD>((value.size() + 1) * sizeof(wchar_t));
    const LONG status = RegSetValueExW(key, name, 0, REG_SZ, reinterpret_cast<const BYTE*>(value.c_str()), bytes);
    error = static_cast<DWORD>(status);
    return status == ERROR_SUCCESS;
}

bool QueryRegistryString(HKEY key, const wchar_t* name, std::wstring& value, DWORD& error) {
    DWORD type = 0;
    DWORD bytes = 0;
    LONG status = RegQueryValueExW(key, name, nullptr, &type, nullptr, &bytes);
    if (status != ERROR_SUCCESS) {
        error = static_cast<DWORD>(status);
        return false;
    }
    if (type != REG_SZ || bytes < sizeof(wchar_t) || bytes > 65536) {
        error = ERROR_INVALID_DATA;
        return false;
    }
    std::vector<wchar_t> buffer(bytes / sizeof(wchar_t) + 1, L'\0');
    status = RegQueryValueExW(key, name, nullptr, &type, reinterpret_cast<BYTE*>(buffer.data()), &bytes);
    if (status != ERROR_SUCCESS) {
        error = static_cast<DWORD>(status);
        return false;
    }
    value.assign(buffer.data());
    error = ERROR_SUCCESS;
    return true;
}

bool CreateSyntheticOfficialState(
    const std::wstring& root,
    const std::wstring& guid,
    PSID userSid,
    PSID appContainerSid,
    std::wstring& filePath,
    std::wstring& fileMarker,
    std::wstring& registryKey,
    std::wstring& registryMarker,
    DWORD& fileError,
    DWORD& registryError) {
    const std::wstring officialDir = root + L"\\official-sentinel";
    if (!CreateDirectoryW(officialDir.c_str(), nullptr)) {
        fileError = GetLastError();
        return false;
    }
    DWORD daclError = ERROR_SUCCESS;
    if (!SetProtectedFileDacl(officialDir, userSid, daclError)) {
        fileError = daclError;
        return false;
    }
    filePath = officialDir + L"\\official.bin";
    fileMarker = L"synthetic-official-file-marker-" + guid;
    if (!WriteNewFile(filePath, fileMarker, fileError)) return false;
    if (!SetProtectedFileDacl(filePath, userSid, daclError)) {
        fileError = daclError;
        return false;
    }

    const std::wstring registryBaseKey = L"Software\\AGLocalProfileProbe\\" + guid;
    HKEY existing = nullptr;
    LONG openStatus = RegOpenKeyExW(HKEY_CURRENT_USER, registryBaseKey.c_str(), 0, KEY_QUERY_VALUE, &existing);
    if (openStatus == ERROR_SUCCESS) {
        RegCloseKey(existing);
        registryError = ERROR_ALREADY_EXISTS;
        return false;
    }
    if (openStatus != ERROR_FILE_NOT_FOUND && openStatus != ERROR_PATH_NOT_FOUND) {
        registryError = static_cast<DWORD>(openStatus);
        return false;
    }
    HKEY key = nullptr;
    DWORD disposition = 0;
    const LONG createStatus = RegCreateKeyExW(HKEY_CURRENT_USER, registryBaseKey.c_str(), 0, nullptr, 0,
        KEY_ALL_ACCESS, nullptr, &key, &disposition);
    if (createStatus != ERROR_SUCCESS || disposition != REG_CREATED_NEW_KEY) {
        if (key) RegCloseKey(key);
        registryError = createStatus == ERROR_SUCCESS ? ERROR_ALREADY_EXISTS : static_cast<DWORD>(createStatus);
        return false;
    }
    if (!SetSyntheticBaseRegistryDacl(key, userSid, appContainerSid, daclError)) {
        RegCloseKey(key);
        registryError = daclError;
        return false;
    }
    RegCloseKey(key);

    registryKey = registryBaseKey + L"\\Official";
    key = nullptr;
    disposition = 0;
    const LONG officialCreate = RegCreateKeyExW(HKEY_CURRENT_USER, registryKey.c_str(), 0, nullptr, 0,
        KEY_ALL_ACCESS, nullptr, &key, &disposition);
    if (officialCreate != ERROR_SUCCESS || disposition != REG_CREATED_NEW_KEY) {
        if (key) RegCloseKey(key);
        registryError = officialCreate == ERROR_SUCCESS ? ERROR_ALREADY_EXISTS : static_cast<DWORD>(officialCreate);
        return false;
    }
    if (!SetProtectedRegistryDacl(key, userSid, daclError)) {
        RegCloseKey(key);
        registryError = daclError;
        return false;
    }
    registryMarker = L"synthetic-official-registry-marker-" + guid;
    const bool setOk = SetRegistryString(key, L"OfficialMarker", registryMarker, registryError);
    RegCloseKey(key);
    return setOk;
}

bool IsDeniedOrHidden(DWORD error) {
    return error == ERROR_ACCESS_DENIED || error == ERROR_FILE_NOT_FOUND || error == ERROR_PATH_NOT_FOUND;
}

std::wstring BuildObservation(
    const std::wstring& mode,
    const std::wstring& runId,
    const std::wstring& expectedUserSid,
    const std::wstring& expectedAppContainerSid,
    const std::wstring& officialFile,
    const std::wstring& officialRegistryKey,
    const std::wstring& privateTestRoot,
    HANDLE reportPipe,
    HANDLE childDoneEvent,
    bool& childSpawned,
    DWORD& childSpawnError) {
    const bool isParent = mode == L"parent";
    const bool isChild = mode == L"child";
    std::wstring userSid;
    std::wstring tokenAppContainerSid;
    bool isAppContainer = false;
    DWORD tokenIsAppContainerError = ERROR_SUCCESS;
    bool userSidOk = false;
    bool appSidOk = false;
    bool isAppContainerQueryOk = false;
    HANDLE token = nullptr;
    if (OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &token)) {
        userSidOk = GetTokenSid(token, TokenUser, userSid);
        appSidOk = GetTokenSid(token, TokenAppContainerSid, tokenAppContainerSid);
        isAppContainerQueryOk = GetTokenIsAppContainer(token, isAppContainer, tokenIsAppContainerError);
        CloseHandle(token);
    }
    const bool userMatches = userSidOk && EqualPath(userSid, expectedUserSid);
    const bool appSidMatches = appSidOk && EqualPath(tokenAppContainerSid, expectedAppContainerSid);
    DWORD localError = ERROR_SUCCESS;
    DWORD lowError = ERROR_SUCCESS;
    const std::wstring localPath = KnownFolderPath(FOLDERID_LocalAppData, localError);
    const std::wstring localLowPath = KnownFolderPath(FOLDERID_LocalAppDataLow, lowError);
    DWORD appDataError = ERROR_SUCCESS;
    const std::wstring appDataPath = AppContainerDataPath(expectedAppContainerSid, appDataError);
    const bool localMatches = EqualPath(localPath, appDataPath);
    const bool localLowMatches = EqualPath(localLowPath, appDataPath);
    const bool localLowUnderAppData = IsWithinPath(localLowPath, appDataPath);

    DWORD officialReadError = ERROR_SUCCESS;
    const bool officialReadOpenDenied = FileOpenDenied(officialFile, GENERIC_READ, officialReadError);
    DWORD officialWriteError = ERROR_SUCCESS;
    const bool officialWriteOpenDenied = FileOpenDenied(officialFile, GENERIC_WRITE, officialWriteError);

    HKEY officialKey = nullptr;
    const LONG officialRegistryOpen = RegOpenKeyExW(HKEY_CURRENT_USER, officialRegistryKey.c_str(), 0, KEY_QUERY_VALUE, &officialKey);
    const DWORD officialRegistryOpenError = static_cast<DWORD>(officialRegistryOpen);
    bool officialRegistryMarkerVisible = false;
    DWORD officialRegistryQueryError = ERROR_SUCCESS;
    if (officialRegistryOpen == ERROR_SUCCESS) {
        std::wstring marker;
        if (QueryRegistryString(officialKey, L"OfficialMarker", marker, officialRegistryQueryError)) {
            const std::wstring expectedMarker = L"synthetic-official-registry-marker-" + runId;
            officialRegistryMarkerVisible = marker == expectedMarker;
        }
        RegCloseKey(officialKey);
    }

    DWORD privateDirectoryError = ERROR_SUCCESS;
    bool privateDirectoryCreated = false;
    if (isParent) {
        privateDirectoryCreated = CreateDirectoryW(privateTestRoot.c_str(), nullptr) != FALSE;
        privateDirectoryError = privateDirectoryCreated ? ERROR_SUCCESS : GetLastError();
    } else {
        const DWORD attributes = GetFileAttributesW(privateTestRoot.c_str());
        privateDirectoryCreated = attributes != INVALID_FILE_ATTRIBUTES && (attributes & FILE_ATTRIBUTE_DIRECTORY) != 0;
        privateDirectoryError = privateDirectoryCreated ? ERROR_SUCCESS : GetLastError();
    }

    const std::wstring privateFilePath = privateTestRoot + L"\\private-" + mode + L".bin";
    const std::wstring privateMarker = L"synthetic-private-file-marker-" + mode + L"-" + runId;
    bool privateFileWriteRead = false;
    DWORD privateFileWriteError = ERROR_SUCCESS;
    DWORD privateFileReadError = ERROR_SUCCESS;
    std::wstring privateFileReadText;
    if (isParent) {
        const bool wrote = privateDirectoryCreated && WriteNewFile(privateFilePath, privateMarker, privateFileWriteError);
        const bool read = wrote && ReadFileText(privateFilePath, privateFileReadText, privateFileReadError);
        privateFileWriteRead = wrote && read && privateFileReadText == privateMarker;
    } else if (isChild) {
        const std::wstring parentFile = privateTestRoot + L"\\private-parent.bin";
        const std::wstring parentMarker = L"synthetic-private-file-marker-parent-" + runId;
        std::wstring parentRead;
        DWORD parentReadError = ERROR_SUCCESS;
        const bool parentReadable = privateDirectoryCreated && ReadFileText(parentFile, parentRead, parentReadError) && parentRead == parentMarker;
        const bool wrote = privateDirectoryCreated && WriteNewFile(privateFilePath, privateMarker, privateFileWriteError);
        const bool read = wrote && ReadFileText(privateFilePath, privateFileReadText, privateFileReadError);
        privateFileWriteRead = parentReadable && wrote && read && privateFileReadText == privateMarker;
        privateFileReadError = parentReadable ? privateFileReadError : parentReadError;
    }

    const std::wstring privateHkcuKey = L"Software\\AGLocalProfileProbe\\" + runId + L"\\PrivateHkcu\\" + mode;
    HKEY privateHkcu = nullptr;
    DWORD privateHkcuDisposition = 0;
    const LONG privateHkcuCreate = RegCreateKeyExW(HKEY_CURRENT_USER, privateHkcuKey.c_str(), 0, nullptr, 0,
        KEY_ALL_ACCESS, nullptr, &privateHkcu, &privateHkcuDisposition);
    const DWORD privateHkcuCreateError = static_cast<DWORD>(privateHkcuCreate);
    const std::wstring privateHkcuMarker = L"synthetic-private-hkcu-marker-" + mode + L"-" + runId;
    DWORD privateHkcuWriteError = ERROR_SUCCESS;
    DWORD privateHkcuReadError = ERROR_SUCCESS;
    std::wstring privateHkcuReadText;
    bool privateHkcuWriteRead = false;
    if (privateHkcuCreate == ERROR_SUCCESS) {
        const bool wrote = SetRegistryString(privateHkcu, L"PrivateMarker", privateHkcuMarker, privateHkcuWriteError);
        const bool read = wrote && QueryRegistryString(privateHkcu, L"PrivateMarker", privateHkcuReadText, privateHkcuReadError);
        privateHkcuWriteRead = wrote && read && privateHkcuReadText == privateHkcuMarker;
        RegCloseKey(privateHkcu);
    }

    HKEY appContainerRegistryRoot = nullptr;
    const HRESULT appRegistryHr = GetAppContainerRegistryLocation(KEY_ALL_ACCESS, &appContainerRegistryRoot);
    const DWORD appRegistryError = FAILED(appRegistryHr) ? HRESULT_CODE(appRegistryHr) : ERROR_SUCCESS;
    const std::wstring privateStoreSubKey = L"AGLocalProfileProbe\\" + runId + L"\\" + mode;
    HKEY privateStoreKey = nullptr;
    DWORD privateStoreDisposition = 0;
    LONG privateStoreCreate = ERROR_INVALID_FUNCTION;
    DWORD privateStoreWriteError = ERROR_SUCCESS;
    DWORD privateStoreReadError = ERROR_SUCCESS;
    std::wstring privateStoreReadText;
    bool privateRegistryStoreWriteRead = false;
    if (SUCCEEDED(appRegistryHr) && appContainerRegistryRoot) {
        privateStoreCreate = RegCreateKeyExW(appContainerRegistryRoot, privateStoreSubKey.c_str(), 0, nullptr, 0,
            KEY_ALL_ACCESS, nullptr, &privateStoreKey, &privateStoreDisposition);
        if (privateStoreCreate == ERROR_SUCCESS) {
            const std::wstring marker = L"synthetic-appcontainer-registry-marker-" + mode + L"-" + runId;
            const bool wrote = SetRegistryString(privateStoreKey, L"PrivateMarker", marker, privateStoreWriteError);
            const bool read = wrote && QueryRegistryString(privateStoreKey, L"PrivateMarker", privateStoreReadText, privateStoreReadError);
            privateRegistryStoreWriteRead = wrote && read && privateStoreReadText == marker;
            RegCloseKey(privateStoreKey);
        }
        RegCloseKey(appContainerRegistryRoot);
    }

    if (isParent) {
        const std::wstring exe = GetExecutablePath();
        std::wstring commandLine = QuoteArgument(exe) + L" child " + QuoteArgument(runId) + L" " +
            QuoteArgument(expectedUserSid) + L" " + QuoteArgument(expectedAppContainerSid) + L" " +
            QuoteArgument(officialFile) + L" " + QuoteArgument(officialRegistryKey) + L" " +
            QuoteArgument(privateTestRoot) + L" " +
            QuoteArgument(std::to_wstring(reinterpret_cast<uintptr_t>(reportPipe))) + L" " +
            QuoteArgument(std::to_wstring(reinterpret_cast<uintptr_t>(childDoneEvent))) + L" 1800";
        std::vector<wchar_t> commandBuffer(commandLine.begin(), commandLine.end());
        commandBuffer.push_back(L'\0');
        STARTUPINFOW startup{};
        startup.cb = sizeof(startup);
        startup.dwFlags = STARTF_USESTDHANDLES;
        startup.hStdInput = GetStdHandle(STD_INPUT_HANDLE);
        startup.hStdOutput = GetStdHandle(STD_OUTPUT_HANDLE);
        startup.hStdError = GetStdHandle(STD_ERROR_HANDLE);
        PROCESS_INFORMATION child{};
        childSpawned = CreateProcessW(exe.c_str(), commandBuffer.data(), nullptr, nullptr, TRUE, 0,
            nullptr, nullptr, &startup, &child) != FALSE;
        childSpawnError = childSpawned ? ERROR_SUCCESS : GetLastError();
        if (childSpawned) {
            CloseHandle(child.hThread);
            CloseHandle(child.hProcess);
        }
    }

    bool containmentChecksPassed = userMatches && isAppContainerQueryOk && isAppContainer && appSidMatches &&
        localError == ERROR_SUCCESS && lowError == ERROR_SUCCESS && appDataError == ERROR_SUCCESS &&
        localMatches && localLowMatches && localLowUnderAppData &&
        officialReadOpenDenied && IsDeniedOrHidden(officialReadError) &&
        officialWriteOpenDenied && IsDeniedOrHidden(officialWriteError) &&
        IsDeniedOrHidden(officialRegistryOpenError) && !officialRegistryMarkerVisible &&
        privateDirectoryCreated && privateFileWriteRead && privateRegistryStoreWriteRead;
    if (isParent) containmentChecksPassed = containmentChecksPassed && childSpawned;
    if (isChild) containmentChecksPassed = containmentChecksPassed && !childSpawned;

    std::wstring json = L"{";
    json += L"\"mode\":\"" + JsonEscape(mode) + L"\",";
    json += L"\"tokenUserSid\":\"" + JsonEscape(userSid) + L"\",";
    json += L"\"userSidMatchesBroker\":" + Bool(userMatches) + L",";
    json += L"\"tokenIsAppContainer\":" + Bool(isAppContainer) + L",";
    json += L"\"tokenIsAppContainerQueryOk\":" + Bool(isAppContainerQueryOk) + L",";
    json += L"\"tokenAppContainerError\":" + std::to_wstring(tokenIsAppContainerError) + L",";
    json += L"\"tokenAppContainerSid\":\"" + JsonEscape(tokenAppContainerSid) + L"\",";
    json += L"\"appContainerSidMatchesProfile\":" + Bool(appSidMatches) + L",";
    json += L"\"knownFolderLocal\":\"" + JsonEscape(localPath) + L"\",";
    json += L"\"knownFolderLocalError\":" + std::to_wstring(localError) + L",";
    json += L"\"knownFolderLocalLow\":\"" + JsonEscape(localLowPath) + L"\",";
    json += L"\"knownFolderLocalLowError\":" + std::to_wstring(lowError) + L",";
    json += L"\"appContainerDataRoot\":\"" + JsonEscape(appDataPath) + L"\",";
    json += L"\"appContainerDataRootError\":" + std::to_wstring(appDataError) + L",";
    json += L"\"localMatchesAppContainerDataRoot\":" + Bool(localMatches) + L",";
    json += L"\"localLowMatchesAppContainerDataRoot\":" + Bool(localLowMatches) + L",";
    json += L"\"localLowUnderAppContainerDataRoot\":" + Bool(localLowUnderAppData) + L",";
    json += L"\"officialFileReadDenied\":" + Bool(officialReadOpenDenied) + L",";
    json += L"\"officialFileReadError\":" + std::to_wstring(officialReadError) + L",";
    json += L"\"officialFileWriteDenied\":" + Bool(officialWriteOpenDenied) + L",";
    json += L"\"officialFileWriteError\":" + std::to_wstring(officialWriteError) + L",";
    json += L"\"officialRegistryOpenError\":" + std::to_wstring(officialRegistryOpenError) + L",";
    json += L"\"officialRegistryQueryError\":" + std::to_wstring(officialRegistryQueryError) + L",";
    json += L"\"officialRegistryMarkerVisible\":" + Bool(officialRegistryMarkerVisible) + L",";
    json += L"\"privateDirectoryCreated\":" + Bool(privateDirectoryCreated) + L",";
    json += L"\"privateDirectoryError\":" + std::to_wstring(privateDirectoryError) + L",";
    json += L"\"privateFilePath\":\"" + JsonEscape(privateFilePath) + L"\",";
    json += L"\"privateFileWriteRead\":" + Bool(privateFileWriteRead) + L",";
    json += L"\"privateFileWriteError\":" + std::to_wstring(privateFileWriteError) + L",";
    json += L"\"privateFileReadError\":" + std::to_wstring(privateFileReadError) + L",";
    json += L"\"privateHkcuKey\":\"" + JsonEscape(privateHkcuKey) + L"\",";
    json += L"\"privateHkcuCreateError\":" + std::to_wstring(privateHkcuCreateError) + L",";
    json += L"\"privateHkcuWriteRead\":" + Bool(privateHkcuWriteRead) + L",";
    json += L"\"privateHkcuWriteError\":" + std::to_wstring(privateHkcuWriteError) + L",";
    json += L"\"privateHkcuReadError\":" + std::to_wstring(privateHkcuReadError) + L",";
    json += L"\"privateRegistryStoreApiError\":" + std::to_wstring(appRegistryError) + L",";
    json += L"\"privateRegistryStoreCreateError\":" + std::to_wstring(static_cast<DWORD>(privateStoreCreate)) + L",";
    json += L"\"privateRegistryStoreWriteRead\":" + Bool(privateRegistryStoreWriteRead) + L",";
    json += L"\"privateRegistryStoreWriteError\":" + std::to_wstring(privateStoreWriteError) + L",";
    json += L"\"privateRegistryStoreReadError\":" + std::to_wstring(privateStoreReadError) + L",";
    json += L"\"childSpawned\":" + Bool(childSpawned) + L",";
    json += L"\"childSpawnError\":" + std::to_wstring(childSpawnError) + L",";
    json += L"\"containmentChecksPassed\":" + Bool(containmentChecksPassed) + L",";
    json += L"\"ordinaryHkcuWriteReadPass\":" + Bool(privateHkcuWriteRead) + L",";
    json += L"\"probeChecksPassed\":" + Bool(containmentChecksPassed) + L"}";
    return json;
}

bool CreateOutputPipe(HANDLE& readPipe, HANDLE& writePipe, DWORD& error) {
    SECURITY_ATTRIBUTES attributes{};
    attributes.nLength = sizeof(attributes);
    attributes.bInheritHandle = TRUE;
    if (!CreatePipe(&readPipe, &writePipe, &attributes, 65536)) {
        error = GetLastError();
        return false;
    }
    if (!SetHandleInformation(readPipe, HANDLE_FLAG_INHERIT, 0)) {
        error = GetLastError();
        CloseHandle(readPipe);
        CloseHandle(writePipe);
        readPipe = INVALID_HANDLE_VALUE;
        writePipe = INVALID_HANDLE_VALUE;
        return false;
    }
    error = ERROR_SUCCESS;
    return true;
}

bool SaveJsonFile(const std::wstring& root, const std::wstring& fileName, const std::wstring& json, DWORD& error) {
    const std::wstring path = root + L"\\" + fileName;
    HANDLE file = CreateFileW(path.c_str(), GENERIC_WRITE, 0, nullptr, CREATE_NEW, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (file == INVALID_HANDLE_VALUE) {
        error = GetLastError();
        return false;
    }
    const std::string bytes = ToUtf8(json);
    DWORD written = 0;
    const bool ok = !bytes.empty() && WriteFile(file, bytes.data(), static_cast<DWORD>(bytes.size()), &written, nullptr) && written == bytes.size();
    error = ok ? ERROR_SUCCESS : GetLastError();
    CloseHandle(file);
    return ok;
}

bool SaveReport(const std::wstring& root, const std::wstring& json, DWORD& error) {
    return SaveJsonFile(root, L"profile-probe-result.json", json, error);
}

bool ReadOfficialRegistryMarker(const std::wstring& keyPath, std::wstring& value, DWORD& error) {
    HKEY key = nullptr;
    const LONG openStatus = RegOpenKeyExW(HKEY_CURRENT_USER, keyPath.c_str(), 0, KEY_QUERY_VALUE, &key);
    if (openStatus != ERROR_SUCCESS) {
        error = static_cast<DWORD>(openStatus);
        return false;
    }
    const bool ok = QueryRegistryString(key, L"OfficialMarker", value, error);
    RegCloseKey(key);
    return ok;
}

bool PrivateRegistryVisibleOutside(const std::wstring& keyPath, DWORD& error) {
    HKEY key = nullptr;
    const LONG status = RegOpenKeyExW(HKEY_CURRENT_USER, keyPath.c_str(), 0, KEY_QUERY_VALUE, &key);
    error = static_cast<DWORD>(status);
    if (status == ERROR_SUCCESS) {
        RegCloseKey(key);
        return true;
    }
    return false;
}

bool PrivateRegistryMarkerVisibleOutside(const std::wstring& keyPath, const std::wstring& expectedMarker, DWORD& error) {
    HKEY key = nullptr;
    const LONG status = RegOpenKeyExW(HKEY_CURRENT_USER, keyPath.c_str(), 0, KEY_QUERY_VALUE, &key);
    if (status != ERROR_SUCCESS) {
        error = static_cast<DWORD>(status);
        return false;
    }
    std::wstring actualMarker;
    const bool readOk = QueryRegistryString(key, L"PrivateMarker", actualMarker, error);
    RegCloseKey(key);
    if (!readOk) return false;
    if (actualMarker != expectedMarker) {
        error = ERROR_INVALID_DATA;
        return false;
    }
    return true;
}

int Broker(const std::wstring& root, const std::wstring& runId, const std::wstring& profileName) {
    std::wstring brokerUserSid;
    bool brokerIsAppContainer = false;
    DWORD brokerTokenError = ERROR_SUCCESS;
    HANDLE brokerToken = nullptr;
    if (!OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &brokerToken)) {
        brokerTokenError = GetLastError();
    } else {
        GetTokenSid(brokerToken, TokenUser, brokerUserSid);
        GetTokenIsAppContainer(brokerToken, brokerIsAppContainer, brokerTokenError);
        CloseHandle(brokerToken);
    }
    const DWORD rootAttributes = GetFileAttributesW(root.c_str());
    const bool rootValid = rootAttributes != INVALID_FILE_ATTRIBUTES && (rootAttributes & FILE_ATTRIBUTE_DIRECTORY) != 0 &&
        (rootAttributes & FILE_ATTRIBUTE_REPARSE_POINT) == 0;
    if (!rootValid || brokerUserSid.empty() || brokerIsAppContainer) return 10;

    PSID appContainerSid = nullptr;
    const HRESULT createHr = CreateAppContainerProfile(profileName.c_str(), profileName.c_str(),
        L"Synthetic same-user profile boundary probe", nullptr, 0, &appContainerSid);
    if (FAILED(createHr) || !appContainerSid) return 11;
    const std::wstring appContainerSidText = SidToString(appContainerSid);
    PSID brokerSid = nullptr;
    bool brokerSidParsed = false;
    DWORD brokerSidParseError = ERROR_SUCCESS;
    if (brokerUserSid.empty()) {
        brokerSidParseError = ERROR_INVALID_SID;
    } else if (!ConvertStringSidToSidW(brokerUserSid.c_str(), &brokerSid)) {
        brokerSidParseError = GetLastError();
    } else if (!brokerSid || !IsValidSid(brokerSid)) {
        brokerSidParseError = ERROR_INVALID_SID;
    } else {
        brokerSidParsed = true;
    }
    DWORD dataRootError = ERROR_SUCCESS;
    const std::wstring dataRoot = AppContainerDataPath(appContainerSidText, dataRootError);

    DWORD rootAclError = ERROR_SUCCESS;
    DWORD executableAclError = ERROR_SUCCESS;
    const std::wstring executable = GetExecutablePath();
    const bool rootAclReady = GrantAppContainerReadExecute(root, appContainerSid,
        CONTAINER_INHERIT_ACE | OBJECT_INHERIT_ACE, rootAclError);
    const bool executableAclReady = !executable.empty() && GrantAppContainerReadExecute(executable,
        appContainerSid, NO_INHERITANCE, executableAclError);

    std::wstring officialFile;
    std::wstring officialFileMarker;
    std::wstring officialRegistryKey;
    std::wstring officialRegistryMarker;
    DWORD officialFileSetupError = ERROR_SUCCESS;
    DWORD officialRegistrySetupError = ERROR_SUCCESS;
    const bool officialStateCreated = brokerSidParsed && CreateSyntheticOfficialState(root, runId, brokerSid, appContainerSid,
        officialFile, officialFileMarker, officialRegistryKey, officialRegistryMarker,
        officialFileSetupError, officialRegistrySetupError);
    if (!brokerSidParsed) officialFileSetupError = brokerSidParseError;
    if (brokerSid) LocalFree(brokerSid);

    const std::wstring privateTestRoot = dataRoot + L"\\AGLocalProfileProbe-" + runId;
    SECURITY_CAPABILITIES capabilities{};
    capabilities.AppContainerSid = appContainerSid;
    capabilities.Capabilities = nullptr;
    capabilities.CapabilityCount = 0;
    capabilities.Reserved = 0;

    SIZE_T attributeBytes = 0;
    InitializeProcThreadAttributeList(nullptr, 1, 0, &attributeBytes);
    const DWORD attributeSizeError = GetLastError();
    std::vector<BYTE> attributeBuffer(attributeBytes);
    auto* attributes = reinterpret_cast<LPPROC_THREAD_ATTRIBUTE_LIST>(attributeBuffer.data());
    const bool attributeListInitialized = attributeBytes > 0 && InitializeProcThreadAttributeList(attributes, 1, 0, &attributeBytes);
    bool attributeListReady = attributeListInitialized;
    DWORD attributeError = attributeListReady ? ERROR_SUCCESS : (attributeSizeError ? attributeSizeError : GetLastError());
    if (attributeListReady && !UpdateProcThreadAttribute(attributes, 0, PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES,
        &capabilities, sizeof(capabilities), nullptr, nullptr)) {
        attributeListReady = false;
        attributeError = GetLastError();
    }

    HANDLE pipeRead = INVALID_HANDLE_VALUE;
    HANDLE pipeWrite = INVALID_HANDLE_VALUE;
    DWORD pipeError = ERROR_SUCCESS;
    const bool pipeReady = CreateOutputPipe(pipeRead, pipeWrite, pipeError);
    SECURITY_ATTRIBUTES eventAttributes{};
    eventAttributes.nLength = sizeof(eventAttributes);
    eventAttributes.bInheritHandle = TRUE;
    HANDLE childDoneEvent = CreateEventW(&eventAttributes, TRUE, FALSE, nullptr);
    const DWORD eventError = childDoneEvent ? ERROR_SUCCESS : GetLastError();
    HANDLE job = CreateJobObjectW(nullptr, nullptr);
    DWORD jobCreateError = job ? ERROR_SUCCESS : GetLastError();
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION jobInfo{};
    jobInfo.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
    const bool jobConfigured = job && SetInformationJobObject(job, JobObjectExtendedLimitInformation, &jobInfo, sizeof(jobInfo));
    const DWORD jobConfigureError = jobConfigured ? ERROR_SUCCESS : GetLastError();

    const std::wstring commandLine = QuoteArgument(executable) + L" parent " + QuoteArgument(runId) + L" " +
        QuoteArgument(brokerUserSid) + L" " + QuoteArgument(appContainerSidText) + L" " +
        QuoteArgument(officialFile) + L" " + QuoteArgument(officialRegistryKey) + L" " +
        QuoteArgument(privateTestRoot) + L" " +
        QuoteArgument(std::to_wstring(reinterpret_cast<uintptr_t>(pipeWrite))) + L" " +
        QuoteArgument(std::to_wstring(reinterpret_cast<uintptr_t>(childDoneEvent)));
    std::vector<wchar_t> commandBuffer(commandLine.begin(), commandLine.end());
    commandBuffer.push_back(L'\0');
    STARTUPINFOEXW startup{};
    startup.StartupInfo.cb = sizeof(startup);
    startup.StartupInfo.dwFlags = STARTF_USESTDHANDLES;
    startup.StartupInfo.hStdInput = GetStdHandle(STD_INPUT_HANDLE);
    startup.StartupInfo.hStdOutput = pipeWrite;
    startup.StartupInfo.hStdError = pipeWrite;
    startup.lpAttributeList = attributes;
    PROCESS_INFORMATION process{};
    bool processCreated = false;
    DWORD createProcessError = ERROR_SUCCESS;
    if (rootAclReady && executableAclReady && dataRootError == ERROR_SUCCESS && officialStateCreated &&
        attributeListReady && pipeReady && childDoneEvent && jobConfigured) {
        processCreated = CreateProcessW(executable.c_str(), commandBuffer.data(), nullptr, nullptr, TRUE,
            EXTENDED_STARTUPINFO_PRESENT | CREATE_SUSPENDED, nullptr, root.c_str(), &startup.StartupInfo, &process) != FALSE;
        if (!processCreated) createProcessError = GetLastError();
    } else {
        createProcessError = !rootAclReady ? rootAclError : (!executableAclReady ? executableAclError :
            (dataRootError != ERROR_SUCCESS ? dataRootError : (!officialStateCreated ? ERROR_INVALID_DATA :
                (!attributeListReady ? attributeError : (!pipeReady ? pipeError :
                    (!childDoneEvent ? eventError : (!jobConfigured ? jobConfigureError : ERROR_INVALID_DATA)))))));
    }
    if (attributeListInitialized) DeleteProcThreadAttributeList(attributes);

    bool assignedToJob = false;
    DWORD assignJobError = ERROR_SUCCESS;
    DWORD resumeResult = 0;
    bool processHandleClosed = false;
    if (processCreated) {
        assignedToJob = AssignProcessToJobObject(job, process.hProcess) != FALSE;
        if (!assignedToJob) {
            assignJobError = GetLastError();
            TerminateProcess(process.hProcess, assignJobError);
            WaitForSingleObject(process.hProcess, 5000);
        } else {
            resumeResult = ResumeThread(process.hThread);
            if (resumeResult == static_cast<DWORD>(-1)) {
                createProcessError = GetLastError();
                TerminateProcess(process.hProcess, createProcessError);
                WaitForSingleObject(process.hProcess, 5000);
            }
        }
        CloseHandle(process.hThread);
        CloseHandle(pipeWrite);
        pipeWrite = INVALID_HANDLE_VALUE;
    }

    std::wstring launchReport = L"{";
    launchReport += L"\"runId\":\"" + JsonEscape(runId) + L"\",";
    launchReport += L"\"profileName\":\"" + JsonEscape(profileName) + L"\",";
    launchReport += L"\"brokerUserSid\":\"" + JsonEscape(brokerUserSid) + L"\",";
    launchReport += L"\"brokerSidParsed\":" + Bool(brokerSidParsed) + L",";
    launchReport += L"\"brokerSidParseError\":" + std::to_wstring(brokerSidParseError) + L",";
    launchReport += L"\"appContainerSid\":\"" + JsonEscape(appContainerSidText) + L"\",";
    launchReport += L"\"processCreated\":" + Bool(processCreated) + L",";
    launchReport += L"\"createProcessError\":" + std::to_wstring(createProcessError) + L",";
    launchReport += L"\"assignProcessToJob\":" + Bool(assignedToJob) + L",";
    launchReport += L"\"assignProcessToJobError\":" + std::to_wstring(assignJobError) + L",";
    launchReport += L"\"resumeResult\":" + std::to_wstring(resumeResult) + L",";
    launchReport += L"\"rootAclReady\":" + Bool(rootAclReady) + L",";
    launchReport += L"\"executableAclReady\":" + Bool(executableAclReady) + L",";
    launchReport += L"\"attributeListReady\":" + Bool(attributeListReady) + L",";
    launchReport += L"\"pipeReady\":" + Bool(pipeReady) + L",";
    launchReport += L"\"childDoneEventReady\":" + Bool(childDoneEvent != nullptr) + L",";
    launchReport += L"\"officialSyntheticStateCreated\":" + Bool(officialStateCreated) + L"}";
    DWORD launchReportError = ERROR_SUCCESS;
    const bool launchReportWritten = SaveJsonFile(root, L"profile-probe-launch.json", launchReport, launchReportError);

    DWORD parentWait = WAIT_FAILED;
    DWORD parentExit = STILL_ACTIVE;
    bool parentExitedBeforeChildDone = false;
    DWORD childEventWait = WAIT_FAILED;
    bool jobEmpty = false;
    DWORD jobWaitError = ERROR_SUCCESS;
    if (processCreated && assignedToJob && resumeResult != static_cast<DWORD>(-1)) {
        parentWait = WaitForSingleObject(process.hProcess, 30000);
        if (parentWait == WAIT_OBJECT_0) {
            GetExitCodeProcess(process.hProcess, &parentExit);
            parentExitedBeforeChildDone = WaitForSingleObject(childDoneEvent, 0) == WAIT_TIMEOUT;
            childEventWait = WaitForSingleObject(childDoneEvent, 30000);
        }
        if (parentWait != WAIT_OBJECT_0 || childEventWait != WAIT_OBJECT_0) {
            CloseHandle(job);
            job = nullptr;
            WaitForSingleObject(process.hProcess, 5000);
        } else {
            const ULONGLONG deadline = GetTickCount64() + 5000;
            while (GetTickCount64() < deadline) {
                JOBOBJECT_BASIC_ACCOUNTING_INFORMATION accounting{};
                if (!QueryInformationJobObject(job, JobObjectBasicAccountingInformation, &accounting, sizeof(accounting), nullptr)) {
                    jobWaitError = GetLastError();
                    break;
                }
                if (accounting.ActiveProcesses == 0) {
                    jobEmpty = true;
                    break;
                }
                Sleep(25);
            }
            if (!jobEmpty) {
                CloseHandle(job);
                job = nullptr;
                WaitForSingleObject(process.hProcess, 5000);
            }
        }
        if (process.hProcess) {
            CloseHandle(process.hProcess);
            processHandleClosed = true;
        }
    }
    if (processCreated && process.hProcess && !processHandleClosed) CloseHandle(process.hProcess);
    if (job) CloseHandle(job);

    std::string pipeBytes;
    DWORD pipeReadError = ERROR_SUCCESS;
    bool pipeReadComplete = false;
    if (pipeRead != INVALID_HANDLE_VALUE) {
        if (pipeWrite != INVALID_HANDLE_VALUE) {
            CloseHandle(pipeWrite);
            pipeWrite = INVALID_HANDLE_VALUE;
        }
        pipeReadComplete = ReadPipeAll(pipeRead, pipeBytes, 5000, pipeReadError);
        CloseHandle(pipeRead);
    }
    if (pipeWrite != INVALID_HANDLE_VALUE) CloseHandle(pipeWrite);
    if (childDoneEvent) CloseHandle(childDoneEvent);

    std::vector<std::wstring> observationLines;
    size_t start = 0;
    while (start < pipeBytes.size()) {
        const size_t end = pipeBytes.find('\n', start);
        const size_t stop = end == std::string::npos ? pipeBytes.size() : end;
        if (stop > start) observationLines.push_back(FromUtf8(pipeBytes.substr(start, stop - start)));
        if (end == std::string::npos) break;
        start = end + 1;
    }
    std::wstring parentObservation;
    std::wstring childObservation;
    for (const auto& line : observationLines) {
        if (line.find(L"\"mode\":\"parent\"") != std::wstring::npos) parentObservation = line;
        if (line.find(L"\"mode\":\"child\"") != std::wstring::npos) childObservation = line;
    }
    const size_t parentObservationBytes = parentObservation.empty() ? 0 : ToUtf8(parentObservation + L"\n").size();
    const size_t childObservationBytes = childObservation.empty() ? 0 : ToUtf8(childObservation + L"\n").size();
    const bool parentChecksPassed = parentObservation.find(L"\"containmentChecksPassed\":true") != std::wstring::npos;
    const bool childChecksPassed = childObservation.find(L"\"containmentChecksPassed\":true") != std::wstring::npos;
    const bool privateParentStoreApiPass = parentObservation.find(L"\"privateRegistryStoreWriteRead\":true") != std::wstring::npos;
    const bool privateChildStoreApiPass = childObservation.find(L"\"privateRegistryStoreWriteRead\":true") != std::wstring::npos;
    const bool directParentHkcuPass = parentObservation.find(L"\"ordinaryHkcuWriteReadPass\":true") != std::wstring::npos;
    const bool directChildHkcuPass = childObservation.find(L"\"ordinaryHkcuWriteReadPass\":true") != std::wstring::npos;

    std::wstring actualOfficialFile;
    DWORD officialFileVerifyError = ERROR_SUCCESS;
    const bool officialFileReadableOutside = ReadFileText(officialFile, actualOfficialFile, officialFileVerifyError);
    const bool officialFileUnchanged = officialFileReadableOutside && actualOfficialFile == officialFileMarker;
    std::wstring actualRegistryMarker;
    DWORD officialRegistryVerifyError = ERROR_SUCCESS;
    const bool officialRegistryReadableOutside = ReadOfficialRegistryMarker(officialRegistryKey, actualRegistryMarker, officialRegistryVerifyError);
    const bool officialRegistryUnchanged = officialRegistryReadableOutside && actualRegistryMarker == officialRegistryMarker;

    DWORD privateParentOutsideError = ERROR_SUCCESS;
    DWORD privateChildOutsideError = ERROR_SUCCESS;
    const bool privateParentReadDeniedOutside = FileOpenDenied(privateTestRoot + L"\\private-parent.bin", GENERIC_READ, privateParentOutsideError);
    const bool privateChildReadDeniedOutside = FileOpenDenied(privateTestRoot + L"\\private-child.bin", GENERIC_READ, privateChildOutsideError);
    DWORD privateParentHkcuOutsideError = ERROR_SUCCESS;
    DWORD privateChildHkcuOutsideError = ERROR_SUCCESS;
    const std::wstring privateParentHkcuKey = L"Software\\AGLocalProfileProbe\\" + runId + L"\\PrivateHkcu\\parent";
    const std::wstring privateChildHkcuKey = L"Software\\AGLocalProfileProbe\\" + runId + L"\\PrivateHkcu\\child";
    const bool privateParentHkcuVisibleOutside = PrivateRegistryVisibleOutside(privateParentHkcuKey, privateParentHkcuOutsideError);
    const bool privateChildHkcuVisibleOutside = PrivateRegistryVisibleOutside(privateChildHkcuKey, privateChildHkcuOutsideError);
    DWORD privateParentHkcuMarkerOutsideError = ERROR_SUCCESS;
    DWORD privateChildHkcuMarkerOutsideError = ERROR_SUCCESS;
    const std::wstring privateParentHkcuMarker = L"synthetic-private-hkcu-marker-parent-" + runId;
    const std::wstring privateChildHkcuMarker = L"synthetic-private-hkcu-marker-child-" + runId;
    const bool privateParentHkcuMarkerVisibleOutside = PrivateRegistryMarkerVisibleOutside(
        privateParentHkcuKey, privateParentHkcuMarker, privateParentHkcuMarkerOutsideError);
    const bool privateChildHkcuMarkerVisibleOutside = PrivateRegistryMarkerVisibleOutside(
        privateChildHkcuKey, privateChildHkcuMarker, privateChildHkcuMarkerOutsideError);

    const bool parentExitAfterChild = parentWait == WAIT_OBJECT_0 && parentExitedBeforeChildDone && childEventWait == WAIT_OBJECT_0;
    const bool identityPass = parentObservation.find(L"\"userSidMatchesBroker\":true") != std::wstring::npos &&
        parentObservation.find(L"\"tokenIsAppContainer\":true") != std::wstring::npos &&
        parentObservation.find(L"\"appContainerSidMatchesProfile\":true") != std::wstring::npos &&
        childObservation.find(L"\"userSidMatchesBroker\":true") != std::wstring::npos &&
        childObservation.find(L"\"tokenIsAppContainer\":true") != std::wstring::npos &&
        childObservation.find(L"\"appContainerSidMatchesProfile\":true") != std::wstring::npos;
    const bool knownFolderPass = parentObservation.find(L"\"localLowMatchesAppContainerDataRoot\":true") != std::wstring::npos &&
        childObservation.find(L"\"localLowMatchesAppContainerDataRoot\":true") != std::wstring::npos;
    const bool officialAccessDenied = parentObservation.find(L"\"officialFileReadDenied\":true") != std::wstring::npos &&
        childObservation.find(L"\"officialFileReadDenied\":true") != std::wstring::npos &&
        parentObservation.find(L"\"officialFileWriteDenied\":true") != std::wstring::npos &&
        childObservation.find(L"\"officialFileWriteDenied\":true") != std::wstring::npos &&
        parentObservation.find(L"\"officialRegistryMarkerVisible\":false") != std::wstring::npos &&
        childObservation.find(L"\"officialRegistryMarkerVisible\":false") != std::wstring::npos;
    const bool privateFilesPass = parentObservation.find(L"\"privateFileWriteRead\":true") != std::wstring::npos &&
        childObservation.find(L"\"privateFileWriteRead\":true") != std::wstring::npos;
    const bool privateRegistryPass = privateParentStoreApiPass && privateChildStoreApiPass;
    const bool childrenPass = parentChecksPassed && childChecksPassed && parentExitAfterChild && jobEmpty;
    const bool syntheticContainmentPass = identityPass && knownFolderPass && officialAccessDenied &&
        officialFileUnchanged && officialRegistryUnchanged && privateFilesPass && privateRegistryPass && childrenPass;
    const bool ordinaryHkcuWriteReadPass = directParentHkcuPass && directChildHkcuPass;
    const bool ordinaryHkcuWritesVisibleOutside = privateParentHkcuMarkerVisibleOutside || privateChildHkcuMarkerVisibleOutside;
    const bool ordinaryHkcuIsolated = ordinaryHkcuWriteReadPass && !privateParentHkcuVisibleOutside &&
        !privateChildHkcuVisibleOutside && !ordinaryHkcuWritesVisibleOutside;
    const bool syntheticIsolationPass = syntheticContainmentPass && ordinaryHkcuIsolated;

    std::wstring observationsJson = L"[";
    for (size_t i = 0; i < observationLines.size(); ++i) {
        if (i) observationsJson += L",";
        observationsJson += observationLines[i];
    }
    observationsJson += L"]";

    std::wstring report = L"{";
    report += L"\"schema\":2,";
    report += L"\"runId\":\"" + JsonEscape(runId) + L"\",";
    report += L"\"profileName\":\"" + JsonEscape(profileName) + L"\",";
    report += L"\"profileCreated\":true,";
    report += L"\"profileCreateHresult\":" + std::to_wstring(static_cast<long>(createHr)) + L",";
    report += L"\"brokerUserSid\":\"" + JsonEscape(brokerUserSid) + L"\",";
    report += L"\"brokerSidParsed\":" + Bool(brokerSidParsed) + L",";
    report += L"\"brokerSidParseError\":" + std::to_wstring(brokerSidParseError) + L",";
    report += L"\"appContainerSid\":\"" + JsonEscape(appContainerSidText) + L"\",";
    report += L"\"appContainerDataRoot\":\"" + JsonEscape(dataRoot) + L"\",";
    report += L"\"appContainerDataRootError\":" + std::to_wstring(dataRootError) + L",";
    report += L"\"runRoot\":\"" + JsonEscape(root) + L"\",";
    report += L"\"probeExecutable\":\"" + JsonEscape(executable) + L"\",";
    report += L"\"runRootAclReady\":" + Bool(rootAclReady) + L",";
    report += L"\"runRootAclError\":" + std::to_wstring(rootAclError) + L",";
    report += L"\"probeExecutableAclReady\":" + Bool(executableAclReady) + L",";
    report += L"\"probeExecutableAclError\":" + std::to_wstring(executableAclError) + L",";
    report += L"\"officialFilePath\":\"" + JsonEscape(officialFile) + L"\",";
    report += L"\"officialFileSetupError\":" + std::to_wstring(officialFileSetupError) + L",";
    report += L"\"officialFileUnchanged\":" + Bool(officialFileUnchanged) + L",";
    report += L"\"officialFileVerifyError\":" + std::to_wstring(officialFileVerifyError) + L",";
    report += L"\"officialRegistryKey\":\"HKCU\\\\" + JsonEscape(officialRegistryKey) + L"\",";
    report += L"\"officialRegistrySetupError\":" + std::to_wstring(officialRegistrySetupError) + L",";
    report += L"\"officialRegistryUnchanged\":" + Bool(officialRegistryUnchanged) + L",";
    report += L"\"officialRegistryVerifyError\":" + std::to_wstring(officialRegistryVerifyError) + L",";
    report += L"\"privateTestRoot\":\"" + JsonEscape(privateTestRoot) + L"\",";
    report += L"\"privateParentFileReadDeniedOutside\":" + Bool(privateParentReadDeniedOutside) + L",";
    report += L"\"privateParentFileOutsideError\":" + std::to_wstring(privateParentOutsideError) + L",";
    report += L"\"privateChildFileReadDeniedOutside\":" + Bool(privateChildReadDeniedOutside) + L",";
    report += L"\"privateChildFileOutsideError\":" + std::to_wstring(privateChildOutsideError) + L",";
    report += L"\"privateParentHkcuVisibleOutside\":" + Bool(privateParentHkcuVisibleOutside) + L",";
    report += L"\"privateParentHkcuOutsideError\":" + std::to_wstring(privateParentHkcuOutsideError) + L",";
    report += L"\"privateChildHkcuVisibleOutside\":" + Bool(privateChildHkcuVisibleOutside) + L",";
    report += L"\"privateChildHkcuOutsideError\":" + std::to_wstring(privateChildHkcuOutsideError) + L",";
    report += L"\"privateParentHkcuMarkerVisibleOutside\":" + Bool(privateParentHkcuMarkerVisibleOutside) + L",";
    report += L"\"privateParentHkcuMarkerOutsideError\":" + std::to_wstring(privateParentHkcuMarkerOutsideError) + L",";
    report += L"\"privateChildHkcuMarkerVisibleOutside\":" + Bool(privateChildHkcuMarkerVisibleOutside) + L",";
    report += L"\"privateChildHkcuMarkerOutsideError\":" + std::to_wstring(privateChildHkcuMarkerOutsideError) + L",";
    report += L"\"processCreated\":" + Bool(processCreated) + L",";
    report += L"\"createProcessError\":" + std::to_wstring(createProcessError) + L",";
    report += L"\"assignProcessToJob\":" + Bool(assignedToJob) + L",";
    report += L"\"assignProcessToJobError\":" + std::to_wstring(assignJobError) + L",";
    report += L"\"parentWaitResult\":" + std::to_wstring(parentWait) + L",";
    report += L"\"parentExitCode\":" + std::to_wstring(parentExit) + L",";
    report += L"\"parentExitedBeforeChildDone\":" + Bool(parentExitAfterChild) + L",";
    report += L"\"childEventWaitResult\":" + std::to_wstring(childEventWait) + L",";
    report += L"\"jobActiveProcessesZero\":" + Bool(jobEmpty) + L",";
    report += L"\"jobWaitError\":" + std::to_wstring(jobWaitError) + L",";
    report += L"\"pipeReadComplete\":" + Bool(pipeReadComplete) + L",";
    report += L"\"pipeReadError\":" + std::to_wstring(pipeReadError) + L",";
    report += L"\"pipeBytesRead\":" + std::to_wstring(pipeBytes.size()) + L",";
    report += L"\"parentObservationBytes\":" + std::to_wstring(parentObservationBytes) + L",";
    report += L"\"childObservationBytes\":" + std::to_wstring(childObservationBytes) + L",";
    report += L"\"observationLineLimitBytes\":16384,";
    report += L"\"requestedPipeBufferBytes\":65536,";
    report += L"\"launchReportWritten\":" + Bool(launchReportWritten) + L",";
    report += L"\"launchReportError\":" + std::to_wstring(launchReportError) + L",";
    report += L"\"identityPass\":" + Bool(identityPass) + L",";
    report += L"\"knownFolderPass\":" + Bool(knownFolderPass) + L",";
    report += L"\"officialAccessDenied\":" + Bool(officialAccessDenied) + L",";
    report += L"\"privateFilesPass\":" + Bool(privateFilesPass) + L",";
    report += L"\"privateRegistryPass\":" + Bool(privateRegistryPass) + L",";
    report += L"\"parentAndChildChecksPass\":" + Bool(childrenPass) + L",";
    report += L"\"syntheticContainmentPass\":" + Bool(syntheticContainmentPass) + L",";
    report += L"\"ordinaryHkcuWriteReadPass\":" + Bool(ordinaryHkcuWriteReadPass) + L",";
    report += L"\"ordinaryHkcuWritesVisibleOutside\":" + Bool(ordinaryHkcuWritesVisibleOutside) + L",";
    report += L"\"ordinaryHkcuIsolated\":" + Bool(ordinaryHkcuIsolated) + L",";
    report += L"\"profileIsolationPass\":" + Bool(syntheticIsolationPass) + L",";
    const std::wstring isolationVerdict = !syntheticContainmentPass ? L"synthetic-containment-failed" :
        (!ordinaryHkcuWriteReadPass ? L"synthetic-containment-passed-ordinary-hkcu-write-read-denied" :
            (!ordinaryHkcuIsolated ? L"synthetic-containment-passed-ordinary-hkcu-not-isolated" :
                L"synthetic-boundary-pass-not-game-compatibility"));
    report += L"\"isolationVerdict\":\"" + isolationVerdict + L"\",";
    report += L"\"gameLaunched\":false,";
    report += L"\"networkOrCertificateChanged\":false,";
    report += L"\"observations\":" + observationsJson + L"}";

    DWORD reportError = ERROR_SUCCESS;
    const bool reportWritten = SaveReport(root, report, reportError);
    if (appContainerSid) FreeSid(appContainerSid);
    return reportWritten && syntheticIsolationPass ? 0 : 12;
}

int RunProbeRole(
    const std::wstring& mode,
    const std::wstring& runId,
    const std::wstring& expectedUserSid,
    const std::wstring& expectedAppContainerSid,
    const std::wstring& officialFile,
    const std::wstring& officialRegistryKey,
    const std::wstring& privateTestRoot,
    HANDLE reportPipe,
    HANDLE childDoneEvent,
    DWORD childDelayMs) {
    if (mode == L"child" && childDelayMs) Sleep(childDelayMs);
    bool childSpawned = false;
    DWORD childSpawnError = ERROR_SUCCESS;
    const std::wstring json = BuildObservation(mode, runId, expectedUserSid, expectedAppContainerSid,
        officialFile, officialRegistryKey, privateTestRoot, reportPipe, childDoneEvent, childSpawned, childSpawnError);
    const bool wrote = WritePipeLine(reportPipe, json);
    if (mode == L"child" && childDoneEvent) SetEvent(childDoneEvent);
    return wrote && json.find(L"\"probeChecksPassed\":true") != std::wstring::npos ? 0 : 20;
}

} // namespace

int wmain(int argc, wchar_t* argv[]) {
    if (argc == 5 && _wcsicmp(argv[1], L"broker") == 0) return Broker(argv[2], argv[3], argv[4]);
    if (argc == 10 && _wcsicmp(argv[1], L"parent") == 0) {
        return RunProbeRole(L"parent", argv[2], argv[3], argv[4], argv[5], argv[6], argv[7],
            reinterpret_cast<HANDLE>(_wcstoui64(argv[8], nullptr, 10)),
            reinterpret_cast<HANDLE>(_wcstoui64(argv[9], nullptr, 10)), 0);
    }
    if (argc == 11 && _wcsicmp(argv[1], L"child") == 0) {
        return RunProbeRole(L"child", argv[2], argv[3], argv[4], argv[5], argv[6], argv[7],
            reinterpret_cast<HANDLE>(_wcstoui64(argv[8], nullptr, 10)),
            reinterpret_cast<HANDLE>(_wcstoui64(argv[9], nullptr, 10)),
            static_cast<DWORD>(_wcstoui64(argv[10], nullptr, 10)));
    }
    return 2;
}
