#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <userenv.h>
#include <shlobj.h>
#include <sddl.h>
#include <objbase.h>
#include <aclapi.h>

#include <cstdint>
#include <string>
#include <vector>

#pragma comment(lib, "userenv.lib")
#pragma comment(lib, "shell32.lib")
#pragma comment(lib, "advapi32.lib")
#pragma comment(lib, "ole32.lib")

namespace {

std::wstring JsonEscape(const std::wstring& value) {
    std::wstring out;
    out.reserve(value.size() + 8);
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

std::wstring Bool(bool value) {
    return value ? L"true" : L"false";
}

std::wstring SidToString(PSID sid) {
    if (!sid || !IsValidSid(sid)) {
        return L"";
    }
    LPWSTR text = nullptr;
    if (!ConvertSidToStringSidW(sid, &text)) {
        return L"";
    }
    std::wstring result(text);
    LocalFree(text);
    return result;
}

bool GetTokenSid(HANDLE token, TOKEN_INFORMATION_CLASS infoClass, std::wstring& sidText) {
    DWORD size = 0;
    GetTokenInformation(token, infoClass, nullptr, 0, &size);
    if (GetLastError() != ERROR_INSUFFICIENT_BUFFER || size == 0) {
        return false;
    }
    std::vector<BYTE> buffer(size);
    if (!GetTokenInformation(token, infoClass, buffer.data(), size, &size)) {
        return false;
    }
    PSID sid = nullptr;
    if (infoClass == TokenUser) {
        sid = reinterpret_cast<TOKEN_USER*>(buffer.data())->User.Sid;
    } else if (infoClass == TokenAppContainerSid) {
        sid = reinterpret_cast<TOKEN_APPCONTAINER_INFORMATION*>(buffer.data())->TokenAppContainer;
    }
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
    if (left.empty() || right.empty()) {
        return false;
    }
    return CompareStringOrdinal(left.c_str(), -1, right.c_str(), -1, TRUE) == CSTR_EQUAL;
}

bool IsWithinPath(const std::wstring& path, const std::wstring& root) {
    if (path.empty() || root.empty() || path.size() < root.size()) {
        return false;
    }
    if (CompareStringOrdinal(path.c_str(), static_cast<int>(root.size()), root.c_str(), static_cast<int>(root.size()), TRUE) != CSTR_EQUAL) {
        return false;
    }
    return path.size() == root.size() || path[root.size()] == L'\\';
}

std::wstring QuoteArgument(const std::wstring& value) {
    std::wstring result = L"\"";
    size_t backslashes = 0;
    for (wchar_t ch : value) {
        if (ch == L'\\') {
            ++backslashes;
            continue;
        }
        if (ch == L'\"') {
            result.append(backslashes * 2 + 1, L'\\');
            result += L'\"';
            backslashes = 0;
            continue;
        }
        result.append(backslashes, L'\\');
        backslashes = 0;
        result += ch;
    }
    result.append(backslashes * 2, L'\\');
    result += L'\"';
    return result;
}

std::wstring GetExecutablePath() {
    std::vector<wchar_t> buffer(32768);
    const DWORD length = GetModuleFileNameW(nullptr, buffer.data(), static_cast<DWORD>(buffer.size()));
    if (length == 0 || length >= buffer.size()) {
        return L"";
    }
    return std::wstring(buffer.data(), length);
}

bool WriteWholeFile(const std::wstring& path, const std::string& bytes, DWORD& error) {
    HANDLE file = CreateFileW(path.c_str(), GENERIC_WRITE, 0, nullptr, CREATE_NEW, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (file == INVALID_HANDLE_VALUE) {
        error = GetLastError();
        return false;
    }
    DWORD written = 0;
    const bool ok = WriteFile(file, bytes.data(), static_cast<DWORD>(bytes.size()), &written, nullptr) && written == bytes.size();
    error = ok ? ERROR_SUCCESS : GetLastError();
    CloseHandle(file);
    return ok;
}

std::string ToUtf8(const std::wstring& text) {
    if (text.empty()) {
        return std::string();
    }
    const int needed = WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, text.data(), static_cast<int>(text.size()), nullptr, 0, nullptr, nullptr);
    if (needed <= 0) {
        return std::string();
    }
    std::string result(static_cast<size_t>(needed), '\0');
    if (!WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, text.data(), static_cast<int>(text.size()), result.data(), needed, nullptr, nullptr)) {
        return std::string();
    }
    return result;
}

std::wstring FromUtf8(const std::string& text) {
    if (text.empty()) {
        return std::wstring();
    }
    const int needed = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, text.data(), static_cast<int>(text.size()), nullptr, 0);
    if (needed <= 0) {
        return std::wstring();
    }
    std::wstring result(static_cast<size_t>(needed), L'\0');
    if (!MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, text.data(), static_cast<int>(text.size()), result.data(), needed)) {
        return std::wstring();
    }
    return result;
}

bool GrantAppContainerReadExecute(
    const std::wstring& path,
    PSID appContainerSid,
    DWORD inheritance,
    DWORD& error) {
    PACL oldDacl = nullptr;
    PSECURITY_DESCRIPTOR oldDescriptor = nullptr;
    const DWORD getStatus = GetNamedSecurityInfoW(
        const_cast<LPWSTR>(path.c_str()), SE_FILE_OBJECT, DACL_SECURITY_INFORMATION,
        nullptr, nullptr, &oldDacl, nullptr, &oldDescriptor);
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
    if (aclStatus != ERROR_SUCCESS) {
        if (oldDescriptor) LocalFree(oldDescriptor);
        error = aclStatus;
        return false;
    }

    const DWORD setStatus = SetNamedSecurityInfoW(
        const_cast<LPWSTR>(path.c_str()), SE_FILE_OBJECT, DACL_SECURITY_INFORMATION,
        nullptr, nullptr, newDacl, nullptr);
    if (newDacl) LocalFree(newDacl);
    if (oldDescriptor) LocalFree(oldDescriptor);
    error = setStatus;
    return setStatus == ERROR_SUCCESS;
}

bool WritePipeLine(HANDLE pipe, const std::wstring& line) {
    const std::string utf8 = ToUtf8(line + L"\n");
    if (utf8.empty()) {
        return false;
    }
    DWORD written = 0;
    return WriteFile(pipe, utf8.data(), static_cast<DWORD>(utf8.size()), &written, nullptr) && written == utf8.size();
}

bool ReadPipeAll(HANDLE pipe, std::string& output) {
    char buffer[4096];
    for (;;) {
        DWORD read = 0;
        if (!ReadFile(pipe, buffer, sizeof(buffer), &read, nullptr)) {
            const DWORD error = GetLastError();
            return error == ERROR_BROKEN_PIPE;
        }
        if (read == 0) {
            return true;
        }
        output.append(buffer, buffer + read);
        if (output.size() > 128 * 1024) {
            return false;
        }
    }
}

std::wstring RawObservationJson(
    const std::wstring& mode,
    const std::wstring& expectedUserSid,
    const std::wstring& expectedAppContainerSid) {
    std::wstring userSid;
    std::wstring tokenAppContainerSid;
    bool isAppContainer = false;
    DWORD tokenAppContainerError = ERROR_SUCCESS;
    DWORD localError = ERROR_SUCCESS;
    DWORD lowError = ERROR_SUCCESS;
    DWORD appDataError = ERROR_SUCCESS;
    bool userSidOk = false;
    bool appContainerSidOk = false;
    bool tokenIsAppContainerOk = false;

    HANDLE token = nullptr;
    if (OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &token)) {
        userSidOk = GetTokenSid(token, TokenUser, userSid);
        tokenIsAppContainerOk = GetTokenIsAppContainer(token, isAppContainer, tokenAppContainerError);
        appContainerSidOk = GetTokenSid(token, TokenAppContainerSid, tokenAppContainerSid);
        CloseHandle(token);
    }

    const std::wstring localPath = KnownFolderPath(FOLDERID_LocalAppData, localError);
    const std::wstring localLowPath = KnownFolderPath(FOLDERID_LocalAppDataLow, lowError);
    const std::wstring appDataPath = AppContainerDataPath(expectedAppContainerSid, appDataError);
    const bool userMatches = userSidOk && EqualPath(userSid, expectedUserSid);
    const bool appContainerMatches = appContainerSidOk && EqualPath(tokenAppContainerSid, expectedAppContainerSid);
    const bool localMatchesAppData = EqualPath(localPath, appDataPath);
    const bool localLowUnderAppData = IsWithinPath(localLowPath, appDataPath);
    const bool ok = userMatches && tokenIsAppContainerOk && isAppContainer && appContainerMatches &&
        localError == ERROR_SUCCESS && lowError == ERROR_SUCCESS && appDataError == ERROR_SUCCESS;

    std::wstring json = L"{";
    json += L"\"mode\":\"" + JsonEscape(mode) + L"\",";
    json += L"\"tokenUserSid\":\"" + JsonEscape(userSid) + L"\",";
    json += L"\"tokenUserSidQueryOk\":" + Bool(userSidOk) + L",";
    json += L"\"userSidMatchesBroker\":" + Bool(userMatches) + L",";
    json += L"\"tokenIsAppContainer\":" + Bool(isAppContainer) + L",";
    json += L"\"tokenIsAppContainerQueryOk\":" + Bool(tokenIsAppContainerOk) + L",";
    json += L"\"tokenIsAppContainerError\":" + std::to_wstring(tokenAppContainerError) + L",";
    json += L"\"tokenAppContainerSid\":\"" + JsonEscape(tokenAppContainerSid) + L"\",";
    json += L"\"tokenAppContainerSidQueryOk\":" + Bool(appContainerSidOk) + L",";
    json += L"\"appContainerSidMatchesProfile\":" + Bool(appContainerMatches) + L",";
    json += L"\"knownFolderLocal\":\"" + JsonEscape(localPath) + L"\",";
    json += L"\"knownFolderLocalError\":" + std::to_wstring(localError) + L",";
    json += L"\"knownFolderLocalLow\":\"" + JsonEscape(localLowPath) + L"\",";
    json += L"\"knownFolderLocalLowError\":" + std::to_wstring(lowError) + L",";
    json += L"\"appContainerDataRoot\":\"" + JsonEscape(appDataPath) + L"\",";
    json += L"\"appContainerDataRootError\":" + std::to_wstring(appDataError) + L",";
    json += L"\"localMatchesAppContainerDataRoot\":" + Bool(localMatchesAppData) + L",";
    json += L"\"localLowUnderAppContainerDataRoot\":" + Bool(localLowUnderAppData) + L",";
    json += L"\"probeChecksPassed\":" + Bool(ok) + L"}";
    return json;
}

struct PipeHandles {
    HANDLE read = INVALID_HANDLE_VALUE;
    HANDLE write = INVALID_HANDLE_VALUE;
};

bool CreateOutputPipe(PipeHandles& pipe, DWORD& error) {
    SECURITY_ATTRIBUTES attributes{};
    attributes.nLength = sizeof(attributes);
    attributes.bInheritHandle = TRUE;
    if (!CreatePipe(&pipe.read, &pipe.write, &attributes, 0)) {
        error = GetLastError();
        return false;
    }
    if (!SetHandleInformation(pipe.read, HANDLE_FLAG_INHERIT, 0)) {
        error = GetLastError();
        CloseHandle(pipe.read);
        CloseHandle(pipe.write);
        pipe.read = INVALID_HANDLE_VALUE;
        pipe.write = INVALID_HANDLE_VALUE;
        return false;
    }
    error = ERROR_SUCCESS;
    return true;
}

bool SaveReport(const std::wstring& root, const std::wstring& json, DWORD& error) {
    const std::wstring path = root + L"\\profile-probe-result.json";
    return WriteWholeFile(path, ToUtf8(json), error);
}

int Broker(const std::wstring& root, const std::wstring& runId, const std::wstring& profileName) {
    std::wstring brokerUserSid;
    bool brokerIsAppContainer = false;
    DWORD tokenError = ERROR_SUCCESS;
    HANDLE brokerToken = nullptr;
    if (!OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &brokerToken)) {
        tokenError = GetLastError();
    } else {
        GetTokenSid(brokerToken, TokenUser, brokerUserSid);
        GetTokenIsAppContainer(brokerToken, brokerIsAppContainer, tokenError);
        CloseHandle(brokerToken);
    }

    const DWORD rootAttributes = GetFileAttributesW(root.c_str());
    const bool rootValid = rootAttributes != INVALID_FILE_ATTRIBUTES &&
        (rootAttributes & FILE_ATTRIBUTE_DIRECTORY) != 0 &&
        (rootAttributes & FILE_ATTRIBUTE_REPARSE_POINT) == 0;
    if (!rootValid || brokerUserSid.empty() || brokerIsAppContainer) {
        const std::wstring report = L"{\"schema\":1,\"runId\":\"" + JsonEscape(runId) +
            L"\",\"profileName\":\"" + JsonEscape(profileName) + L"\",\"brokerUserSid\":\"" +
            JsonEscape(brokerUserSid) + L"\",\"brokerIsAppContainer\":" + Bool(brokerIsAppContainer) +
            L",\"preflightPassed\":false,\"preflightError\":" + std::to_wstring(tokenError ? tokenError : ERROR_INVALID_DATA) +
            L",\"identityProbePass\":false,\"isolationVerdict\":\"not-tested\",\"observations\":[]}";
        DWORD writeError = ERROR_SUCCESS;
        SaveReport(root, report, writeError);
        return 10;
    }

    PSID appContainerSid = nullptr;
    const HRESULT createHr = CreateAppContainerProfile(
        profileName.c_str(), profileName.c_str(), L"Synthetic same-user profile boundary probe", nullptr, 0, &appContainerSid);
    if (FAILED(createHr) || !appContainerSid) {
        const std::wstring report = L"{\"schema\":1,\"runId\":\"" + JsonEscape(runId) +
            L"\",\"profileName\":\"" + JsonEscape(profileName) + L"\",\"brokerUserSid\":\"" +
            JsonEscape(brokerUserSid) + L"\",\"profileCreated\":false,\"profileCreateHresult\":" +
            std::to_wstring(static_cast<unsigned long>(createHr)) +
            L",\"identityProbePass\":false,\"isolationVerdict\":\"not-tested\",\"observations\":[]}";
        DWORD writeError = ERROR_SUCCESS;
        SaveReport(root, report, writeError);
        return 11;
    }

    const std::wstring appContainerSidText = SidToString(appContainerSid);
    DWORD dataRootError = ERROR_SUCCESS;
    const std::wstring dataRoot = AppContainerDataPath(appContainerSidText, dataRootError);
    const std::wstring executable = GetExecutablePath();
    DWORD rootAclError = ERROR_SUCCESS;
    DWORD executableAclError = ERROR_SUCCESS;
    const bool rootAclReady = GrantAppContainerReadExecute(
        root, appContainerSid, CONTAINER_INHERIT_ACE | OBJECT_INHERIT_ACE, rootAclError);
    const bool executableAclReady = !executable.empty() && GrantAppContainerReadExecute(
        executable, appContainerSid, NO_INHERITANCE, executableAclError);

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
    bool attributeListReady = attributeBytes > 0 && InitializeProcThreadAttributeList(attributes, 1, 0, &attributeBytes);
    DWORD attributeError = attributeListReady ? ERROR_SUCCESS : GetLastError();
    if (attributeListReady && !UpdateProcThreadAttribute(
        attributes, 0, PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES, &capabilities, sizeof(capabilities), nullptr, nullptr)) {
        attributeListReady = false;
        attributeError = GetLastError();
    }

    PipeHandles pipe;
    DWORD pipeError = ERROR_SUCCESS;
    const bool pipeReady = CreateOutputPipe(pipe, pipeError);
    STARTUPINFOEXW startup{};
    startup.StartupInfo.cb = sizeof(startup);
    startup.StartupInfo.dwFlags = STARTF_USESTDHANDLES;
    startup.StartupInfo.hStdInput = GetStdHandle(STD_INPUT_HANDLE);
    startup.StartupInfo.hStdOutput = pipe.write;
    startup.StartupInfo.hStdError = pipe.write;
    startup.lpAttributeList = attributes;
    PROCESS_INFORMATION process{};

    std::wstring commandLine = QuoteArgument(executable) + L" probe " + QuoteArgument(runId) + L" " +
        QuoteArgument(brokerUserSid) + L" " + QuoteArgument(appContainerSidText);
    std::vector<wchar_t> command(commandLine.begin(), commandLine.end());
    command.push_back(L'\0');

    bool processCreated = false;
    DWORD createProcessError = ERROR_SUCCESS;
    if (attributeListReady && pipeReady && !executable.empty() && dataRootError == ERROR_SUCCESS && rootAclReady && executableAclReady) {
        processCreated = CreateProcessW(
            executable.c_str(), command.data(), nullptr, nullptr, TRUE,
            EXTENDED_STARTUPINFO_PRESENT, nullptr, root.c_str(), &startup.StartupInfo, &process) != FALSE;
        if (!processCreated) {
            createProcessError = GetLastError();
        }
    } else {
        createProcessError = !attributeListReady ? attributeError : (!pipeReady ? pipeError :
            (!rootAclReady ? rootAclError : (!executableAclReady ? executableAclError :
                (dataRootError != ERROR_SUCCESS ? dataRootError : ERROR_INVALID_DATA))));
    }

    if (attributeListReady) {
        DeleteProcThreadAttributeList(attributes);
    }

    DWORD waitResult = WAIT_FAILED;
    DWORD processExitCode = STILL_ACTIVE;
    std::string observationBytes;
    if (processCreated) {
        CloseHandle(process.hThread);
        CloseHandle(pipe.write);
        pipe.write = INVALID_HANDLE_VALUE;
        waitResult = WaitForSingleObject(process.hProcess, 30000);
        if (waitResult == WAIT_TIMEOUT) {
            TerminateProcess(process.hProcess, ERROR_TIMEOUT);
            WaitForSingleObject(process.hProcess, 5000);
            processExitCode = ERROR_TIMEOUT;
        } else if (waitResult == WAIT_OBJECT_0) {
            GetExitCodeProcess(process.hProcess, &processExitCode);
        }
        ReadPipeAll(pipe.read, observationBytes);
        CloseHandle(process.hProcess);
    }
    if (pipe.read != INVALID_HANDLE_VALUE) {
        CloseHandle(pipe.read);
    }
    if (pipe.write != INVALID_HANDLE_VALUE) {
        CloseHandle(pipe.write);
    }

    const std::string needleUser = "\"userSidMatchesBroker\":true";
    const std::string needleContainer = "\"tokenIsAppContainer\":true";
    const std::string needleSid = "\"appContainerSidMatchesProfile\":true";
    const bool observationReceived = observationBytes.find("\"mode\":\"probe\"") != std::string::npos;
    const bool userMatches = observationBytes.find(needleUser) != std::string::npos;
    const bool tokenIsContainer = observationBytes.find(needleContainer) != std::string::npos;
    const bool sidMatches = observationBytes.find(needleSid) != std::string::npos;
    const bool probeExitOk = processCreated && waitResult == WAIT_OBJECT_0 && processExitCode == 0;
    const bool identityPass = probeExitOk && observationReceived && userMatches && tokenIsContainer && sidMatches;

    std::wstring observationsJson = L"[]";
    const size_t first = observationBytes.find('{');
    const size_t last = observationBytes.rfind('}');
    if (first != std::string::npos && last != std::string::npos && last >= first) {
        observationsJson = L"[" + FromUtf8(observationBytes.substr(first, last - first + 1)) + L"]";
    }

    std::wstring report = L"{";
    report += L"\"schema\":1,";
    report += L"\"runId\":\"" + JsonEscape(runId) + L"\",";
    report += L"\"profileName\":\"" + JsonEscape(profileName) + L"\",";
    report += L"\"profileCreated\":true,";
    report += L"\"profileCreateHresult\":" + std::to_wstring(static_cast<unsigned long>(createHr)) + L",";
    report += L"\"brokerUserSid\":\"" + JsonEscape(brokerUserSid) + L"\",";
    report += L"\"appContainerSid\":\"" + JsonEscape(appContainerSidText) + L"\",";
    report += L"\"appContainerDataRoot\":\"" + JsonEscape(dataRoot) + L"\",";
    report += L"\"appContainerDataRootError\":" + std::to_wstring(dataRootError) + L",";
    report += L"\"runRootAclReady\":" + Bool(rootAclReady) + L",";
    report += L"\"runRootAclError\":" + std::to_wstring(rootAclError) + L",";
    report += L"\"probeExecutableAclReady\":" + Bool(executableAclReady) + L",";
    report += L"\"probeExecutableAclError\":" + std::to_wstring(executableAclError) + L",";
    report += L"\"probeProcessCreated\":" + Bool(processCreated) + L",";
    report += L"\"probeCreateProcessError\":" + std::to_wstring(createProcessError) + L",";
    report += L"\"probeWaitResult\":" + std::to_wstring(waitResult) + L",";
    report += L"\"probeExitCode\":" + std::to_wstring(processExitCode) + L",";
    report += L"\"probeObservationReceived\":" + Bool(observationReceived) + L",";
    report += L"\"identityProbePass\":" + Bool(identityPass) + L",";
    report += L"\"isolationVerdict\":\"not-tested-in-first-pass\",";
    report += L"\"observations\":";
    report += observationsJson;
    report += L"}";
    DWORD reportError = ERROR_SUCCESS;
    const bool reportWritten = SaveReport(root, report, reportError);

    if (appContainerSid) {
        FreeSid(appContainerSid);
    }
    if (!reportWritten) {
        return 12;
    }
    return identityPass ? 0 : 13;
}

int Probe(const std::wstring& runId, const std::wstring& expectedUserSid, const std::wstring& expectedAppContainerSid) {
    const std::wstring json = RawObservationJson(L"probe", expectedUserSid, expectedAppContainerSid);
    HANDLE output = GetStdHandle(STD_OUTPUT_HANDLE);
    const bool wrote = output != nullptr && output != INVALID_HANDLE_VALUE && WritePipeLine(output, json);
    return wrote && json.find(L"\"probeChecksPassed\":true") != std::wstring::npos ? 0 : 20;
}

} // namespace

int wmain(int argc, wchar_t* argv[]) {
    if (argc == 5 && _wcsicmp(argv[1], L"broker") == 0) {
        return Broker(argv[2], argv[3], argv[4]);
    }
    if (argc == 5 && _wcsicmp(argv[1], L"probe") == 0) {
        return Probe(argv[2], argv[3], argv[4]);
    }
    return 2;
}
