// Hash-pinned observer and current-user broker; current-user builds need Lab admission.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <sddl.h>
#include <bcrypt.h>
#include <detours.h>
#include <cstdio>
#include <string>
#include <vector>
#include <stdexcept>
#include <algorithm>
#include "broker-request.h"
#include "build-pins.h"

namespace {
struct Handle {
    HANDLE h;
    explicit Handle(HANDLE value = INVALID_HANDLE_VALUE): h(value) {}
    ~Handle() { if (h && h != INVALID_HANDLE_VALUE) CloseHandle(h); }
    Handle(const Handle&) = delete;
};
void check(bool yes, const char* message) { if (!yes) throw std::runtime_error(message); }
template<size_t N> std::wstring text(const WCHAR (&value)[N]) {
    auto end = std::find(value, value + N, L'\0');
    check(end != value + N, "unterminated-field"); return std::wstring(value, end);
}
std::string hex(const BYTE* bytes, size_t length) {
    const char* alphabet = "0123456789abcdef"; std::string out;
    for (size_t i = 0; i < length; ++i) { out += alphabet[bytes[i] >> 4]; out += alphabet[bytes[i] & 15]; }
    return out;
}
bool validGuid(const std::wstring& value) {
    if (value.size() != 36) return false;
    for (size_t i=0; i<36; ++i) {
        if (i==8 || i==13 || i==18 || i==23) { if(value[i]!=L'-') return false; }
        else if(std::wstring(L"0123456789abcdefABCDEF").find(value[i])==std::wstring::npos) return false;
    }
    return true;
}
std::wstring testRegistryGuid(const std::wstring& key,const std::wstring& leaf) {
    const std::wstring prefix=L"Software\\AGLocalAdapterTests\\";
    check(key.size()==prefix.size()+36+1+leaf.size() && key.find(prefix)==0 &&
          key.substr(prefix.size()+36)==L"\\"+leaf && validGuid(key.substr(prefix.size(),36)),"test-key-scope");
    return key.substr(prefix.size(),36);
}
bool productionRegistryGuid(const std::wstring& key,std::wstring& id) {
    const std::wstring prefix=L"Software\\AGLocal\\Instances\\", suffix=L"\\PlayerPrefs";
    if(key.size()!=prefix.size()+36+suffix.size() || key.compare(0,prefix.size(),prefix) || key.substr(prefix.size()+36)!=suffix)return false;
    id=key.substr(prefix.size(),36);
    if(!validGuid(id) || id[14]!=L'4' || std::wstring(L"89ab").find(id[19])==std::wstring::npos)return false;
    for(wchar_t c:id)if(c>=L'A'&&c<=L'F')return false;
    return true;
}
bool pathWithin(const std::wstring& path,const std::wstring& root) {
    return path.size()>=root.size() && !_wcsnicmp(path.c_str(),root.c_str(),root.size()) &&
           (path.size()==root.size() || path[root.size()]==L'\\');
}
HANDLE createStateLease(const std::wstring& current,const std::wstring& key,LPSECURITY_ATTRIBUTES security) {
    std::wstring stateId;if(!productionRegistryGuid(key,stateId))stateId=testRegistryGuid(key,L"private");
    auto name=L"Local\\AGLocal-Client-"+current+L"-"+stateId;
    HANDLE result=CreateMutexW(security,TRUE,name.c_str());DWORD error=GetLastError();
    if(!result)throw std::runtime_error("client-state-lease-create");
    if(error==ERROR_ALREADY_EXISTS){CloseHandle(result);throw std::runtime_error("client-state-already-owned");}
    return result;
}
void validatePrivateConfig(bool currentUser,bool synthetic,const std::wstring& key,const std::wstring& low,const std::wstring& run) {
    std::wstring id;
    if(currentUser && productionRegistryGuid(key,id)) {
        const std::wstring suffix=L"\\client-state\\"+id+L"\\LocalLow";
        check(low.size()>suffix.size() && low.compare(low.size()-suffix.size(),suffix.size(),suffix)==0,"production-private-low-scope");
        return;
    }
    auto ownerSlash=low.find_last_of(L'\\');
    check(ownerSlash!=std::wstring::npos && low.substr(ownerSlash)==L"\\private-low","private-low-scope");
    auto ownerRun=low.substr(0,ownerSlash);
    check(ownerRun.substr(0,ownerRun.find_last_of(L'\\'))==run.substr(0,run.find_last_of(L'\\')),"private-low-scope");
    auto privateId=testRegistryGuid(key,L"private");
    if(synthetic)check(!privateId.empty(),"synthetic-private-pair");
}
std::wstring plain(const std::wstring& path, bool directory, bool allowAbsent=false) {
    check(path.size()>3 && path[1]==L':' && path[2]==L'\\' && path.find_first_of(L"\"/\r\n")==std::wstring::npos &&
          path.find(L':',2)==std::wstring::npos, "path-not-local-canonical");
    wchar_t full[32768]; DWORD length=GetFullPathNameW(path.c_str(),32768,full,nullptr);
    check(length && length<32768 && path==full,"path-not-canonical");
    std::wstring part=path;
    for (;;) {
        DWORD attr=GetFileAttributesW(part.c_str());
        if(attr==INVALID_FILE_ATTRIBUTES){DWORD error=GetLastError();check(allowAbsent&&directory&&(error==ERROR_FILE_NOT_FOUND||error==ERROR_PATH_NOT_FOUND)&&part.size()>3,"path-missing-or-reparse");}
        else {check(!(attr&FILE_ATTRIBUTE_REPARSE_POINT),"path-missing-or-reparse");if(part==path)check(!!(attr&FILE_ATTRIBUTE_DIRECTORY)==directory,"path-kind");else check(!!(attr&FILE_ATTRIBUTE_DIRECTORY),"path-parent-kind");}
        if(part.size()<=3) break;
        size_t slash=part.find_last_of(L'\\'); part.resize(slash<=2?3:slash);
    }
    return path;
}
std::vector<BYTE> sha(HANDLE file) {
    BCRYPT_ALG_HANDLE alg=nullptr; BCRYPT_HASH_HANDLE hash=nullptr;
    check(BCryptOpenAlgorithmProvider(&alg,BCRYPT_SHA256_ALGORITHM,nullptr,0)==0,"sha-provider");
    bool ok=BCryptCreateHash(alg,&hash,nullptr,0,nullptr,0,0)==0; LARGE_INTEGER zero{};
    ok=ok && SetFilePointerEx(file,zero,nullptr,FILE_BEGIN); BYTE buffer[65536], result[32]; DWORD count=0;
    while(ok) { ok=!!ReadFile(file,buffer,sizeof(buffer),&count,nullptr); if(!ok || !count)break; ok=BCryptHashData(hash,buffer,count,0)==0; }
    ok=ok && BCryptFinishHash(hash,result,32,0)==0;
    if(hash)BCryptDestroyHash(hash); BCryptCloseAlgorithmProvider(alg,0); check(ok,"sha-read");
    return std::vector<BYTE>(result,result+32);
}
void image64(HANDLE file) {
    LARGE_INTEGER zero{}; check(!!SetFilePointerEx(file,zero,nullptr,FILE_BEGIN),"pe-seek");
    IMAGE_DOS_HEADER dos{}; DWORD n;
    check(ReadFile(file,&dos,sizeof(dos),&n,nullptr) && n==sizeof(dos) && dos.e_magic==IMAGE_DOS_SIGNATURE && dos.e_lfanew>0 && dos.e_lfanew<1048576,"pe-header");
    LARGE_INTEGER off{};off.QuadPart=dos.e_lfanew; check(!!SetFilePointerEx(file,off,nullptr,FILE_BEGIN),"pe-seek");
    DWORD signature; IMAGE_FILE_HEADER header{};
    check(ReadFile(file,&signature,4,&n,nullptr) && n==4 && signature==IMAGE_NT_SIGNATURE &&
          ReadFile(file,&header,sizeof(header),&n,nullptr) && n==sizeof(header) && header.Machine==IMAGE_FILE_MACHINE_AMD64,"pe-not-x64");
}
std::wstring sid(HANDLE process) {
    HANDLE raw=nullptr;check(!!OpenProcessToken(process,TOKEN_QUERY,&raw),"token-open");Handle token(raw);
    DWORD size=0;GetTokenInformation(raw,TokenUser,nullptr,0,&size);std::vector<BYTE> buf(size);
    check(!!GetTokenInformation(raw,TokenUser,buf.data(),size,&size),"token-user");LPWSTR value=nullptr;
    check(!!ConvertSidToStringSidW(reinterpret_cast<TOKEN_USER*>(buf.data())->User.Sid,&value),"token-sid");
    std::wstring out(value);LocalFree(value);return out;
}
std::wstring labSid() {
    wchar_t machine[MAX_COMPUTERNAME_LENGTH+1];DWORD length=MAX_COMPUTERNAME_LENGTH+1;
    check(!!GetComputerNameW(machine,&length),"machine-name");std::wstring account=std::wstring(machine)+L"\\AGLocalLab";
    DWORD a=0,b=0;SID_NAME_USE kind;LookupAccountNameW(nullptr,account.c_str(),nullptr,&a,nullptr,&b,&kind);
    std::vector<BYTE> bytes(a);std::vector<WCHAR> domain(b);
    check(LookupAccountNameW(nullptr,account.c_str(),bytes.data(),&a,domain.data(),&b,&kind) && kind==SidTypeUser,"lab-account");
    LPWSTR value=nullptr;check(!!ConvertSidToStringSidW(bytes.data(),&value),"lab-sid");std::wstring out(value);LocalFree(value);return out;
}
std::wstring labSource(const std::wstring& value) {
    auto key=L"SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\ProfileList\\"+value;
    wchar_t path[1024];DWORD type=0,size=sizeof(path);
    check(RegGetValueW(HKEY_LOCAL_MACHINE,key.c_str(),L"ProfileImagePath",RRF_RT_REG_SZ|RRF_RT_REG_EXPAND_SZ,&type,path,&size)==0,"lab-profile");
    return std::wstring(path)+L"\\AppData\\LocalLow\\yongshi\\AetherGazer";
}
std::wstring quote(const std::wstring& value) {
    std::wstring out=L"\"";size_t back=0;
    for(auto c:value) { if(c==L'\\'){++back;continue;}out.append(c==L'\"'?back*2+1:back,L'\\');back=0;out+=c; }
    out.append(back*2,L'\\');return out+L"\"";
}
void emit(const std::string& line){std::printf("%s\n",line.c_str());std::fflush(stdout);}
void save(const std::wstring& path,const std::string& line) {
    Handle file(CreateFileW(path.c_str(),GENERIC_WRITE,FILE_SHARE_READ,nullptr,CREATE_NEW,0,nullptr));DWORD n;
    check(file.h!=INVALID_HANDLE_VALUE && WriteFile(file.h,line.data(),static_cast<DWORD>(line.size()),&n,nullptr) && n==line.size() && FlushFileBuffers(file.h),"receipt-write");
}
ULONGLONG number(FILETIME value){return (ULONGLONG(value.dwHighDateTime)<<32)|value.dwLowDateTime;}
bool networkReady(const std::wstring& path,DWORD pid,const std::string& nonce) {
    Handle file(CreateFileW(path.c_str(),GENERIC_READ,FILE_SHARE_READ|FILE_SHARE_WRITE,nullptr,OPEN_EXISTING,FILE_FLAG_OPEN_REPARSE_POINT,nullptr));
    if(file.h==INVALID_HANDLE_VALUE)return false;
    BY_HANDLE_FILE_INFORMATION info{};
    if(!GetFileInformationByHandle(file.h,&info)||(info.dwFileAttributes&(FILE_ATTRIBUTE_DIRECTORY|FILE_ATTRIBUTE_REPARSE_POINT)))return false;
    char buffer[1024];DWORD count=0;
    if(!ReadFile(file.h,buffer,sizeof(buffer),&count,nullptr)||!count)return false;
    std::string first(buffer,count);auto end=first.find('\n');if(end==std::string::npos)return false;
    first.resize(end);if(!first.empty()&&first.back()=='\r')first.pop_back();
    const auto expected="{\"op\":\"header\",\"version\":1,\"pid\":"+std::to_string(pid)+
        ",\"nonce\":\""+nonce+"\",\"maxBytes\":16777216,\"isolationReady\":false,\"processNetworkGuardInstalled\":true,\"networkPolicy\":\"process-loopback-v1\"}";
    return first==expected;
}
}

int wmain(int argc,wchar_t** argv) {
    std::string nonce;bool launched=false;
    try {
        check(argc==2,"request-path-required");auto requestPath=plain(argv[1],false);
        Handle input(CreateFileW(requestPath.c_str(),GENERIC_READ,FILE_SHARE_READ,nullptr,OPEN_EXISTING,0,nullptr));
        LARGE_INTEGER length{};check(GetFileSizeEx(input.h,&length) && length.QuadPart==sizeof(BrokerRequestV1),"request-size");
        BrokerRequestV1 request{};DWORD count;
        check(ReadFile(input.h,&request,sizeof(request),&count,nullptr) && count==sizeof(request) && request.size==sizeof(request) && request.version==1,"request-format");
        check(request.adapter.size==sizeof(AdapterConfigV1) && request.adapter.version==kAdapterVersion && !request.adapter.reserved,"adapter-format");
        const bool currentUser=request.adapter.mode==2;
        const bool legacy=request.adapter.mode==1 || request.adapter.mode==4 || currentUser;
        const bool synthetic=request.adapter.mode==3 || request.adapter.mode==5;
        const bool shadow=request.adapter.mode==4 || request.adapter.mode==5 || currentUser;
        check(legacy || synthetic,"isolation-not-implemented");
        if(currentUser)check(kCurrentUserGameEnabled,"current-user-lab-admission-required");
        nonce=hex(request.adapter.nonce,16);check(nonce!=std::string(32,'0'),"nonce-empty");
        auto exe=plain(text(request.clientExe),false),dll=plain(text(request.adapterDll),false);
        auto cwd=plain(text(request.workingDir),true),run=plain(text(request.runDir),true);
        auto instance=text(request.instanceId),manifest=text(request.manifestSha256);
        check(validGuid(instance) && manifest.size()==64 && manifest.find_first_not_of(L"0123456789abcdef")==std::wstring::npos,"run-identity");
        auto current=sid(GetCurrentProcess());check(current==text(request.adapter.expectedSid),"expected-sid");
        if(legacy) {
            if(!currentUser)check(current==labSid(),"observe-requires-lab");
            check(!_wcsicmp(text(request.adapter.sourceGameDir).c_str(),labSource(current).c_str()) &&
                  !_wcsicmp(text(request.adapter.sourceReg).c_str(),L"Software\\yongshi\\AetherGazer"),"observe-source");
            check(hex(request.exeSha256,32)=="99a8b1f556afbe881025ba8c771ad6b2680984130232639c137f428918673524","unsupported-game");
        } else {
            check(exe.substr(exe.find_last_of(L'\\')+1)==L"test-probe.exe" && std::equal(request.exeSha256,request.exeSha256+32,kTestProbeSha),"synthetic-probe-anchor");
            testRegistryGuid(text(request.adapter.sourceReg),L"source");
        }
        check(std::equal(request.adapterSha256,request.adapterSha256+32,kAdapterSha),"adapter-build-anchor");
        auto source=plain(text(request.adapter.sourceGameDir),true,currentUser);auto low=plain(text(request.adapter.privateLowBase),true);
        if(shadow) {
            if(currentUser)check(!pathWithin(source,low)&&!pathWithin(low,source),"source-private-overlap");
            validatePrivateConfig(currentUser,synthetic,text(request.adapter.privateReg),low,run);
            auto privateId=synthetic?testRegistryGuid(text(request.adapter.privateReg),L"private"):std::wstring();
            if(synthetic)check(privateId==testRegistryGuid(text(request.adapter.sourceReg),L"source"),"synthetic-private-pair");
        }
        check(text(request.adapter.tracePath)==run+L"\\adapter-events.jsonl","trace-scope");
        check(text(request.adapter.readyEvent)==L"Local\\AGLocalAdapter-"+std::wstring(nonce.begin(),nonce.end()),"ready-name");
        Handle exeFile(CreateFileW(exe.c_str(),GENERIC_READ,FILE_SHARE_READ,nullptr,OPEN_EXISTING,0,nullptr));
        Handle dllFile(CreateFileW(dll.c_str(),GENERIC_READ,FILE_SHARE_READ,nullptr,OPEN_EXISTING,0,nullptr));
        check(exeFile.h!=INVALID_HANDLE_VALUE && dllFile.h!=INVALID_HANDLE_VALUE,"image-lock");
        check(sha(exeFile.h)==std::vector<BYTE>(request.exeSha256,request.exeSha256+32) && sha(dllFile.h)==std::vector<BYTE>(request.adapterSha256,request.adapterSha256+32),"image-hash");
        image64(exeFile.h);image64(dllFile.h);
        std::wstring descriptorText=L"D:P(A;;GA;;;SY)(A;;GA;;;"+current+L")";PSECURITY_DESCRIPTOR descriptor=nullptr;
        check(!!ConvertStringSecurityDescriptorToSecurityDescriptorW(descriptorText.c_str(),1,&descriptor,nullptr),"ready-acl");
        SECURITY_ATTRIBUTES security{sizeof(security),descriptor,FALSE};
        Handle stateLease;
        if(currentUser){
            try{stateLease.h=createStateLease(current,text(request.adapter.privateReg),&security);}
            catch(...){LocalFree(descriptor);throw;}
        }
        Handle ready(CreateEventW(&security,TRUE,FALSE,text(request.adapter.readyEvent).c_str()));DWORD error=GetLastError();LocalFree(descriptor);
        check(ready.h && error!=ERROR_ALREADY_EXISTS,"ready-event");
        Handle job(CreateJobObjectW(nullptr,nullptr));check(job.h!=nullptr,"job-create");
        JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits{};limits.BasicLimitInformation.LimitFlags=JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        check(!!SetInformationJobObject(job.h,JobObjectExtendedLimitInformation,&limits,sizeof(limits)),"job-limit");
        char dllAnsi[4096];BOOL replaced=FALSE;const UINT codePage=GetACP();
        // UTF-8 Windows locales prohibit lpUsedDefaultChar and the best-fit flag.
        check(WideCharToMultiByte(codePage,codePage==CP_UTF8?WC_ERR_INVALID_CHARS:WC_NO_BEST_FIT_CHARS,
              dll.c_str(),-1,dllAnsi,sizeof(dllAnsi),nullptr,codePage==CP_UTF8?nullptr:&replaced) && !replaced,"adapter-path-not-acp");
        auto command=quote(exe)+(synthetic?L" "+quote(text(request.adapter.sourceReg)):L" -logFile "+quote(run+L"\\Player.log"));
        // Do not let client diagnostics (which may contain SDK state) enter IPC.
        SECURITY_ATTRIBUTES inherit{sizeof(inherit),nullptr,TRUE};
        Handle nullIo(CreateFileW(L"NUL",GENERIC_READ|GENERIC_WRITE,FILE_SHARE_READ|FILE_SHARE_WRITE,&inherit,OPEN_EXISTING,0,nullptr));
        check(nullIo.h!=INVALID_HANDLE_VALUE,"null-stdio");
        SIZE_T attributeBytes=0;InitializeProcThreadAttributeList(nullptr,1,0,&attributeBytes);
        std::vector<BYTE> attributeMemory(attributeBytes);
        auto attributes=reinterpret_cast<LPPROC_THREAD_ATTRIBUTE_LIST>(attributeMemory.data());
        check(!!InitializeProcThreadAttributeList(attributes,1,0,&attributeBytes),"handle-list-init");
        check(!!UpdateProcThreadAttribute(attributes,0,PROC_THREAD_ATTRIBUTE_HANDLE_LIST,&nullIo.h,sizeof(nullIo.h),nullptr,nullptr),"handle-list");
        STARTUPINFOEXW startup{};startup.StartupInfo.cb=sizeof(startup);startup.lpAttributeList=attributes;
        startup.StartupInfo.dwFlags=STARTF_USESTDHANDLES;
        startup.StartupInfo.hStdInput=startup.StartupInfo.hStdOutput=startup.StartupInfo.hStdError=nullIo.h;
        PROCESS_INFORMATION process{};
        BOOL made=DetourCreateProcessWithDllExW(exe.c_str(),command.data(),nullptr,nullptr,TRUE,CREATE_SUSPENDED|EXTENDED_STARTUPINFO_PRESENT,
                                              nullptr,cwd.c_str(),&startup.StartupInfo,&process,dllAnsi,nullptr);
        DeleteProcThreadAttributeList(attributes);check(!!made,"process-create");
        Handle child(process.hProcess),thread(process.hThread);launched=true;
        auto failChild=[&](const char* message){TerminateProcess(child.h,0xe1000001);WaitForSingleObject(child.h,10000);throw std::runtime_error(message);};
        if(!AssignProcessToJobObject(job.h,child.h))failChild("job-assign");
        if(sid(child.h)!=current)failChild("child-sid");FILETIME created{},exit{},kernel{},user{};
        if(!GetProcessTimes(child.h,&created,&exit,&kernel,&user))failChild("child-times");
        if(!DetourCopyPayloadToProcess(child.h,kAdapterPayloadGuid,&request.adapter,sizeof(request.adapter)))failChild("payload-copy");
        if(ResumeThread(thread.h)==DWORD(-1))failChild("resume");
        HANDLE waits[]={ready.h,child.h};DWORD result=WaitForMultipleObjects(2,waits,FALSE,30000);
        if(result!=WAIT_OBJECT_0)failChild(result==WAIT_TIMEOUT?"telemetry-timeout":"child-before-telemetry");
        if(shadow&&!networkReady(text(request.adapter.tracePath),process.dwProcessId,nonce))failChild("network-guards-not-ready");
        std::string identity="\"nonce\":\""+nonce+"\",\"instanceId\":\""+std::string(instance.begin(),instance.end())+
            "\",\"manifestSha256\":\""+std::string(manifest.begin(),manifest.end())+"\",\"clientPid\":"+std::to_string(process.dwProcessId)+
            ",\"clientCreationTime\":"+std::to_string(number(created))+",\"imageSha256\":\""+hex(request.exeSha256,32)+
            "\",\"adapterSha256\":\""+hex(request.adapterSha256,32)+"\"";
        auto started="{\"event\":\"started\","+identity+",\"telemetryInstalled\":true,\"isolationReady\":false,\"currentUserGameAdmitted\":"+
            (currentUser?"true":"false")+",\"shadowGuardsInstalled\":"+(shadow?"true":"false")+
            ",\"processNetworkGuardInstalled\":"+(shadow?"true":"false")+",\"networkPolicy\":\""+(shadow?"process-loopback-v1":"observe")+"\",\"mode\":\""+
            (currentUser?"current-user-experiment":shadow?"lab-shadow":"observe")+"\"}";
        save(run+L"\\broker-started.json",started+"\n");emit(started);
        result=WaitForSingleObject(child.h,synthetic?10000:INFINITE);
        if(result!=WAIT_OBJECT_0)failChild("child-wait");DWORD code=STILL_ACTIVE;check(!!GetExitCodeProcess(child.h,&code),"child-exit-code");
        JOBOBJECT_BASIC_ACCOUNTING_INFORMATION accounting{};
        for(;;){check(!!QueryInformationJobObject(job.h,JobObjectBasicAccountingInformation,&accounting,sizeof(accounting),nullptr),"job-query");if(!accounting.ActiveProcesses)break;Sleep(200);}
        auto ended="{\"event\":\"exited\","+identity+",\"exitCode\":"+std::to_string(code)+",\"jobEmpty\":true,\"forcedTermination\":false}";
        save(run+L"\\broker-exited.json",ended+"\n");emit(ended);return code?1:0;
    }catch(const std::exception& error){emit("{\"event\":\"failure\",\"code\":\""+std::string(error.what())+"\",\"nonce\":\""+nonce+"\",\"processCreated\":"+(launched?"true":"false")+",\"isolationReady\":false}");return 2;}
}
