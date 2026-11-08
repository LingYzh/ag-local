#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <shlobj.h>
#include <shellapi.h>
#include <knownfolders.h>
#include <sddl.h>
#include <intrin.h>
#include <winternl.h>
#include <detours.h>
#include <string>
#include <cstdio>
#include <cwctype>
#include "adapter.h"
#include "policy.generated.h"
#include "registry_view.h"
#include "network_guard.h"

// Scoped, trusted-client adaptation. Trace modes forward calls; guarded modes
// redirect the configured game view and deny selected fallback/child paths.
// Alias paths and unhooked native APIs remain outside this mechanism's scope.
static AdapterConfigV1 cfg;
static std::wstring rootPath;
static std::wstring sourceNtPath;
static HANDLE traceFile=INVALID_HANDLE_VALUE;
static SRWLOCK logLock=SRWLOCK_INIT;
static constexpr DWORD kMaxTraceBytes=16u*1024u*1024u;
static DWORD budget=0;
static bool truncated=false;
static __declspec(thread) bool inFileHook=false;
static __declspec(thread) bool inRegistry=false;
struct RegistryScope {RegistryScope(){inRegistry=true;}~RegistryScope(){inRegistry=false;}};
static RegistryView* registryView=nullptr;
static bool shadow(){return cfg.mode==kModeIsolate||cfg.mode==kModeLabShadow||cfg.mode==kModeSyntheticShadow;}
static std::wstring privateNtPath;
static auto realFolder=SHGetKnownFolderPath;
static auto realLegacy=SHGetFolderPathW;
static auto realOpenW=RegOpenKeyExW; static auto realOpenA=RegOpenKeyExA;
static auto realCreateW=RegCreateKeyExW; static auto realCreateA=RegCreateKeyExA;
static auto realQueryW=RegQueryValueExW; static auto realQueryA=RegQueryValueExA;
static auto realSetW=RegSetValueExW; static auto realSetA=RegSetValueExA;
static auto realDeleteW=RegDeleteValueW; static auto realDeleteA=RegDeleteValueA;
static auto realGetW=RegGetValueW; static auto realGetA=RegGetValueA;
static auto realEnumW=RegEnumValueW; static auto realEnumA=RegEnumValueA;
static auto realEnumKeyW=RegEnumKeyExW; static auto realEnumKeyA=RegEnumKeyExA;
static auto realDeleteTreeW=RegDeleteTreeW; static auto realDeleteTreeA=RegDeleteTreeA;
static auto realOpenSimpleW=RegOpenKeyW; static auto realOpenSimpleA=RegOpenKeyA;
static auto realCreateSimpleW=RegCreateKeyW; static auto realCreateSimpleA=RegCreateKeyA;
static auto realDeleteKeyW=RegDeleteKeyW; static auto realDeleteKeyA=RegDeleteKeyA;
static auto realDeleteKeyExW=RegDeleteKeyExW; static auto realDeleteKeyExA=RegDeleteKeyExA;
static auto realDeleteKeyTxW=RegDeleteKeyTransactedW; static auto realDeleteKeyTxA=RegDeleteKeyTransactedA;
static auto realInfoW=RegQueryInfoKeyW; static auto realInfoA=RegQueryInfoKeyA;
static auto realClose=RegCloseKey;
static auto realShellW=ShellExecuteW; static auto realShellA=ShellExecuteA; static auto realShellExW=ShellExecuteExW;
static auto realShellExA=ShellExecuteExA;
static auto realProcessW=CreateProcessW; static auto realProcessA=CreateProcessA; static auto realProcessUserW=CreateProcessAsUserW;
using QueryKey=LONG (NTAPI*)(HANDLE,int,PVOID,ULONG,PULONG);
static QueryKey queryKey;
using QueryObject=LONG (NTAPI*)(HANDLE,int,PVOID,ULONG,PULONG);
static QueryObject queryObject;
using NtCreateFileFn=NTSTATUS (NTAPI*)(PHANDLE,ACCESS_MASK,POBJECT_ATTRIBUTES,PIO_STATUS_BLOCK,PLARGE_INTEGER,ULONG,ULONG,ULONG,ULONG,PVOID,ULONG);
using NtOpenFileFn=NTSTATUS (NTAPI*)(PHANDLE,ACCESS_MASK,POBJECT_ATTRIBUTES,PIO_STATUS_BLOCK,ULONG,ULONG);
static NtCreateFileFn realNtCreateFile;
static NtOpenFileFn realNtOpenFile;
using LdrLoadDllFn=NTSTATUS(NTAPI*)(PWSTR,PULONG,PUNICODE_STRING,PHANDLE);
static LdrLoadDllFn realLdrLoadDll;
using NtCloseFn=NTSTATUS(NTAPI*)(HANDLE);
using NtSetInformationFileFn=NTSTATUS(NTAPI*)(HANDLE,PIO_STATUS_BLOCK,PVOID,ULONG,FILE_INFORMATION_CLASS);
static NtCloseFn realNtClose;
static NtSetInformationFileFn realNtSetInformationFile;
static bool term(const wchar_t* s,size_t n){return wmemchr(s,0,n)!=nullptr;}
static bool currentSidMatches(){
 HANDLE t=nullptr; DWORD n=0; if(!OpenProcessToken(GetCurrentProcess(),TOKEN_QUERY,&t))return false;
 GetTokenInformation(t,TokenUser,nullptr,0,&n); if(!n||n>65536){CloseHandle(t);return false;}
 BYTE* b=new BYTE[n]; bool ok=!!GetTokenInformation(t,TokenUser,b,n,&n); LPWSTR sid=nullptr;
 if(ok)ok=!!ConvertSidToStringSidW(reinterpret_cast<TOKEN_USER*>(b)->User.Sid,&sid);
 if(ok)ok=wcscmp(sid,cfg.expectedSid)==0; if(sid)LocalFree(sid); delete[] b;CloseHandle(t);return ok;
}
static bool keyPath(HKEY h,std::wstring& path){
 if(h==HKEY_CURRENT_USER){path=L"\\REGISTRY\\USER\\";path+=cfg.expectedSid;return true;}
 BYTE b[8192];ULONG n=0;if(!h||queryKey(h,3,b,sizeof b,&n)<0)return false;
 struct N{ULONG length;WCHAR name[1];};auto* k=reinterpret_cast<N*>(b);
 if((k->length&1)||k->length>sizeof b-sizeof(ULONG))return false;
 path.assign(k->name,k->length/sizeof(WCHAR));return true;
}
static bool inTree(const std::wstring& p,const std::wstring& root){
 return !root.empty()&&p.size()>=root.size()&&!_wcsnicmp(p.c_str(),root.c_str(),root.size())&&
   (p.size()==root.size()||p[root.size()]==L'\\');
}
static bool fileInTree(const std::wstring& p,const std::wstring& root){return !root.empty()&&p.size()>=root.size()&&!_wcsnicmp(p.c_str(),root.c_str(),root.size())&&(p.size()==root.size()||p[root.size()]==L'\\'||p[root.size()]==L':');}
static bool target(HKEY h){std::wstring p;if(!keyPath(h,p))return false;
 return inTree(p,rootPath);
}
static bool targetRelative(HKEY h,LPCWSTR sub){std::wstring p;if(!keyPath(h,p))return false;if(sub&&*sub){if(p.back()!=L'\\')p+=L'\\';p+=sub;}return inTree(p,rootPath);}
static bool targetRelative(HKEY h,LPCSTR sub){if(!sub)return targetRelative(h,static_cast<LPCWSTR>(nullptr));int n=MultiByteToWideChar(CP_ACP,0,sub,-1,nullptr,0);if(n<=0||n>32768)return false;std::wstring s(static_cast<size_t>(n),L'\0');if(!MultiByteToWideChar(CP_ACP,0,sub,-1,&s[0],n))return false;return targetRelative(h,s.c_str());}
static bool sourceAncestor(HKEY h,LPCWSTR sub){std::wstring p;if(!keyPath(h,p))return false;if(sub&&*sub){if(p.back()!=L'\\')p+=L'\\';p+=sub;}return p.size()<rootPath.size()&&inTree(rootPath,p);}
static bool sourceAncestor(HKEY h,LPCSTR sub){if(!sub)return sourceAncestor(h,static_cast<LPCWSTR>(nullptr));int n=MultiByteToWideChar(CP_ACP,0,sub,-1,nullptr,0);if(n<=0||n>32768)return false;std::wstring s(static_cast<size_t>(n),L'\0');if(!MultiByteToWideChar(CP_ACP,0,sub,-1,&s[0],n))return false;return sourceAncestor(h,s.c_str());}
static bool writeFrame(const char* line,DWORD length){
 static const char marker[]="{\"op\":\"truncated\"}\r\n";
 bool ok=true;AcquireSRWLockExclusive(&logLock);
 if(!truncated){
  if(length>kMaxTraceBytes-budget-(sizeof(marker)-1)){
   DWORD written=0;ok=!!WriteFile(traceFile,marker,sizeof(marker)-1,&written,nullptr)&&written==sizeof(marker)-1;
   if(ok)budget+=written;truncated=true;
  }else{DWORD written=0;ok=!!WriteFile(traceFile,line,length,&written,nullptr)&&written==length;if(ok)budget+=written;else truncated=true;}
 }
 ReleaseSRWLockExclusive(&logLock);return ok;
}
struct LaunchInfo { DWORD error; bool success, userData, profile, childChecked, childMatches; DWORD childPid=0; char childImage[64]="unknown"; };
static void record(const char* op,LONG result,DWORD flags,void* caller,const char* category=nullptr,const char* stackModule=nullptr,ULONG_PTR stackOffset=0,const LaunchInfo* launch=nullptr){
 HMODULE m=nullptr;char mod[MAX_PATH]="unknown";
 if(caller&&GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS|GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,reinterpret_cast<LPCWSTR>(caller),&m)){
  WCHAR p[MAX_PATH];DWORD n=GetModuleFileNameW(m,p,MAX_PATH);if(n&&n<MAX_PATH){const WCHAR* x=wcsrchr(p,L'\\');x=x?x+1:p;size_t i=0;for(;x[i]&&i<MAX_PATH-1;i++){WCHAR c=x[i];mod[i]=((c>=L'a'&&c<=L'z')||(c>=L'A'&&c<=L'Z')||(c>=L'0'&&c<=L'9')||c==L'.'||c==L'-'||c==L'_')?static_cast<char>(c):'_';}mod[i]=0;}}
 char line[768];int n;
 if(launch)n=sprintf_s(line,"{\"op\":\"%s\",\"result\":%ld,\"success\":%s,\"lastError\":%lu,\"module\":\"%s\",\"offset\":%llu,\"category\":\"%s\",\"hasUserDataDir\":%s,\"hasProfileDirectory\":%s,\"childSidChecked\":%s,\"childSidMatches\":%s,\"childPid\":%lu,\"childImage\":\"%s\"}\r\n",op,result,launch->success?"true":"false",launch->error,mod,m?static_cast<unsigned long long>(reinterpret_cast<ULONG_PTR>(caller)-reinterpret_cast<ULONG_PTR>(m)):0,category?category:"other",launch->userData?"true":"false",launch->profile?"true":"false",launch->childChecked?"true":"false",launch->childMatches?"true":"false",launch->childPid,launch->childImage);
 else n=sprintf_s(line,"{\"op\":\"%s\",\"result\":%ld,\"flags\":%lu,\"module\":\"%s\",\"offset\":%llu,\"category\":\"%s\",\"stackModule\":\"%s\",\"stackOffset\":%llu}\r\n",op,result,flags,mod,m?static_cast<unsigned long long>(reinterpret_cast<ULONG_PTR>(caller)-reinterpret_cast<ULONG_PTR>(m)):0,category?category:"none",stackModule?stackModule:"none",static_cast<unsigned long long>(stackOffset));
 if(n>0)writeFrame(line,static_cast<DWORD>(n));
}
static void networkLog(const char* op,long result){record(op,result,0,nullptr);}
// Emit only the first matching module and relative address, never parameters.
static void gameStack(const char*& label,ULONG_PTR& offset){
 void* frames[12];USHORT count=CaptureStackBackTrace(0,12,frames,nullptr);
 for(USHORT i=0;i<count;i++){
  HMODULE module=nullptr;if(!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS|GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,reinterpret_cast<LPCWSTR>(frames[i]),&module))continue;
  WCHAR path[MAX_PATH];DWORD n=GetModuleFileNameW(module,path,MAX_PATH);if(!n||n>=MAX_PATH)continue;
  const WCHAR* leaf=wcsrchr(path,L'\\');leaf=leaf?leaf+1:path;
  const char* hit=!_wcsicmp(leaf,L"GameAssembly.dll")?"GameAssembly.dll":!_wcsicmp(leaf,L"UnityPlayer.dll")?"UnityPlayer.dll":!_wcsnicmp(leaf,L"zf_cef",6)?"zf_cef":nullptr;
  if(hit){label=hit;offset=reinterpret_cast<ULONG_PTR>(frames[i])-reinterpret_cast<ULONG_PTR>(module);return;}
 }
}
static bool logicalMatch(const wchar_t* value,const wchar_t* name){
 if(!value)return false;size_t n=wcslen(name);if(wcsncmp(value,name,n))return false;const wchar_t* s=value+n;
 if(!*s)return true;if(s[0]!=L'_'||s[1]!=L'h')return false;s+=2;unsigned digits=0;
 while(*s>=L'0'&&*s<=L'9'){++s;++digits;}return !*s&&digits>=1&&digits<=10;
}
static void regCategory(LPCWSTR value,char (&out)[128]){
 static const wchar_t* const login[]={L"UserID",L"UserPwd",L"AccountID",L"SelectServer",L"RegionServerId",L"SERVER_DEFAULT_SELECT_INDEX"};
 for(const wchar_t* name:login)if(logicalMatch(value,name)){sprintf_s(out,"login:%ls",name);return;}
 for(const wchar_t* name:kSharedPrefs)if(logicalMatch(value,name)){sprintf_s(out,"shared:%ls",name);return;}
 strcpy_s(out,"private_unknown");
}
static void regCategory(LPCSTR value,char (&out)[128]){
 if(!value){strcpy_s(out,"private_unknown");return;}int n=MultiByteToWideChar(CP_ACP,0,value,-1,nullptr,0);
 if(n<=0||n>32768){strcpy_s(out,"private_unknown");return;}std::wstring s(static_cast<size_t>(n),L'\0');
 if(!MultiByteToWideChar(CP_ACP,0,value,-1,&s[0],n)){strcpy_s(out,"private_unknown");return;}regCategory(s.c_str(),out);
}
struct LaunchClass {const char* category;bool userData,profile;};
static std::wstring safeLower(LPCWSTR s){
 if(!s)return {};size_t n=wcsnlen_s(s,32768);if(n==32768)return {};std::wstring result(s,n);
 for(auto& c:result)if(c>=L'A'&&c<=L'Z')c+=L'a'-L'A';return result;
}
static std::wstring safeLower(LPCSTR s){
 if(!s)return {};size_t length=strnlen_s(s,32768);if(length==32768)return {};
 int n=MultiByteToWideChar(CP_ACP,0,s,static_cast<int>(length),nullptr,0);if(n<=0)return {};
 std::wstring result(static_cast<size_t>(n),L'\0');if(!MultiByteToWideChar(CP_ACP,0,s,static_cast<int>(length),&result[0],n))return {};
 for(auto& c:result)if(c>=L'A'&&c<=L'Z')c+=L'a'-L'A';return result;
}
static LaunchClass classifyLaunch(const std::wstring& exe,const std::wstring& args){
 const std::wstring all=exe+L" "+args;const char* type="other";
 if(all.find(L"zf_cef")!=std::wstring::npos||all.find(L"cef")!=std::wstring::npos)type="CEF";
 else if(all.find(L"chrome")!=std::wstring::npos)type="Chrome";
 else if(all.find(L"msedge")!=std::wstring::npos||all.find(L"microsoft-edge:")!=std::wstring::npos)type="Edge";
 else if(all.find(L"http://")!=std::wstring::npos||all.find(L"https://")!=std::wstring::npos)type="URL";
 return {type,all.find(L"--user-data-dir")!=std::wstring::npos,all.find(L"--profile-directory")!=std::wstring::npos};
}
static void inspectChild(HANDLE process,LaunchInfo& info){
 WCHAR image[32768];DWORD length=_countof(image);
 if(process&&QueryFullProcessImageNameW(process,0,image,&length)){
  const WCHAR* leaf=wcsrchr(image,L'\\');leaf=leaf?leaf+1:image;
  // Only executable leaves, never command lines, arguments, or full user paths.
  size_t i=0;for(;leaf[i]&&i<sizeof(info.childImage)-1;i++){
   WCHAR c=leaf[i];info.childImage[i]=(c<128&&((c>=L'a'&&c<=L'z')||(c>=L'A'&&c<=L'Z')||(c>=L'0'&&c<=L'9')||c==L'.'||c==L'_'||c==L'-'))?static_cast<char>(c):'_';
  }info.childImage[i]=0;info.childPid=GetProcessId(process);
 }
 HANDLE token=nullptr;DWORD size=0;if(!process||!OpenProcessToken(process,TOKEN_QUERY,&token))return;
 GetTokenInformation(token,TokenUser,nullptr,0,&size);if(!size||size>65536){CloseHandle(token);return;}
 BYTE* b=new BYTE[size];LPWSTR sid=nullptr;bool ok=!!GetTokenInformation(token,TokenUser,b,size,&size);
 if(ok)ok=!!ConvertSidToStringSidW(reinterpret_cast<TOKEN_USER*>(b)->User.Sid,&sid);
 if(ok){info.childChecked=true;info.childMatches=wcscmp(sid,cfg.expectedSid)==0;}
 if(sid)LocalFree(sid);delete[] b;CloseHandle(token);
}
static HINSTANCE WINAPI shellW(HWND h,LPCWSTR op,LPCWSTR file,LPCWSTR args,LPCWSTR dir,INT show){
 DWORD before=GetLastError();void* caller=_ReturnAddress();LaunchClass k=classifyLaunch(safeLower(file),safeLower(args));SetLastError(before);
 HINSTANCE r=realShellW(h,op,file,args,dir,show);DWORD error=GetLastError();INT_PTR code=reinterpret_cast<INT_PTR>(r);LaunchInfo info{error,code>32,k.userData,k.profile,false,false};
 record("shell_execute_w",code>32?0:static_cast<LONG>(code),0,caller,k.category,nullptr,0,&info);SetLastError(error);return r;
}
static HINSTANCE WINAPI shellA(HWND h,LPCSTR op,LPCSTR file,LPCSTR args,LPCSTR dir,INT show){
 DWORD before=GetLastError();void* caller=_ReturnAddress();LaunchClass k=classifyLaunch(safeLower(file),safeLower(args));SetLastError(before);
 HINSTANCE r=realShellA(h,op,file,args,dir,show);DWORD error=GetLastError();INT_PTR code=reinterpret_cast<INT_PTR>(r);LaunchInfo info{error,code>32,k.userData,k.profile,false,false};
 record("shell_execute_a",code>32?0:static_cast<LONG>(code),0,caller,k.category,nullptr,0,&info);SetLastError(error);return r;
}
static BOOL WINAPI shellExW(SHELLEXECUTEINFOW* p){
 DWORD before=GetLastError();void* caller=_ReturnAddress();LaunchClass k=classifyLaunch(safeLower(p?p->lpFile:nullptr),safeLower(p?p->lpParameters:nullptr));SetLastError(before);
 BOOL r=realShellExW(p);DWORD error=GetLastError();LaunchInfo info{error,!!r,k.userData,k.profile,false,false};
 if(r&&p&&(p->fMask&SEE_MASK_NOCLOSEPROCESS))inspectChild(p->hProcess,info);
 record("shell_execute_ex_w",r?1:0,0,caller,k.category,nullptr,0,&info);SetLastError(error);return r;
}
static BOOL WINAPI processW(LPCWSTR app,LPWSTR cmd,LPSECURITY_ATTRIBUTES pa,LPSECURITY_ATTRIBUTES ta,BOOL inherit,DWORD flags,LPVOID env,LPCWSTR dir,LPSTARTUPINFOW si,LPPROCESS_INFORMATION pi){
 DWORD before=GetLastError();void* caller=_ReturnAddress();LaunchClass k=classifyLaunch(safeLower(app),safeLower(cmd));SetLastError(before);
 BOOL r=realProcessW(app,cmd,pa,ta,inherit,flags,env,dir,si,pi);DWORD error=GetLastError();LaunchInfo info{error,!!r,k.userData,k.profile,false,false};if(r&&pi)inspectChild(pi->hProcess,info);
 record("create_process_w",r?1:0,0,caller,k.category,nullptr,0,&info);SetLastError(error);return r;
}
static BOOL WINAPI processA(LPCSTR app,LPSTR cmd,LPSECURITY_ATTRIBUTES pa,LPSECURITY_ATTRIBUTES ta,BOOL inherit,DWORD flags,LPVOID env,LPCSTR dir,LPSTARTUPINFOA si,LPPROCESS_INFORMATION pi){
 DWORD before=GetLastError();void* caller=_ReturnAddress();LaunchClass k=classifyLaunch(safeLower(app),safeLower(cmd));SetLastError(before);
 BOOL r=realProcessA(app,cmd,pa,ta,inherit,flags,env,dir,si,pi);DWORD error=GetLastError();LaunchInfo info{error,!!r,k.userData,k.profile,false,false};if(r&&pi)inspectChild(pi->hProcess,info);
 record("create_process_a",r?1:0,0,caller,k.category,nullptr,0,&info);SetLastError(error);return r;
}
static BOOL WINAPI processUserW(HANDLE token,LPCWSTR app,LPWSTR cmd,LPSECURITY_ATTRIBUTES pa,LPSECURITY_ATTRIBUTES ta,BOOL inherit,DWORD flags,LPVOID env,LPCWSTR dir,LPSTARTUPINFOW si,LPPROCESS_INFORMATION pi){
 DWORD before=GetLastError();void* caller=_ReturnAddress();LaunchClass k=classifyLaunch(safeLower(app),safeLower(cmd));SetLastError(before);
 BOOL r=realProcessUserW(token,app,cmd,pa,ta,inherit,flags,env,dir,si,pi);DWORD error=GetLastError();LaunchInfo info{error,!!r,k.userData,k.profile,false,false};if(r&&pi)inspectChild(pi->hProcess,info);
 record("create_process_as_user_w",r?1:0,0,caller,k.category,nullptr,0,&info);SetLastError(error);return r;
}
static HRESULT WINAPI kf(REFKNOWNFOLDERID id,DWORD f,HANDLE t,PWSTR* o){void* c=_ReturnAddress();HRESULT r=realFolder(id,f,t,o);if(id==FOLDERID_LocalAppDataLow)record(t?"known_low_token":"known_low",r,f,c);return r;}
static HRESULT WINAPI shadowFolder(REFKNOWNFOLDERID id,DWORD f,HANDLE token,PWSTR* out){
 if(id!=FOLDERID_LocalAppDataLow)return realFolder(id,f,token,out);
 HRESULT r=E_INVALIDARG;if(out)*out=nullptr;
 if(out&&f==0&&!token){size_t bytes=(wcslen(cfg.privateLowBase)+1)*sizeof(WCHAR);auto* p=static_cast<PWSTR>(CoTaskMemAlloc(bytes));if(p){memcpy(p,cfg.privateLowBase,bytes);*out=p;r=S_OK;}else r=E_OUTOFMEMORY;}
 record("shadow_known_low",r,f,_ReturnAddress());return r;
}
static HINSTANCE WINAPI denyShellW(HWND,LPCWSTR,LPCWSTR file,LPCWSTR args,LPCWSTR,INT){auto k=classifyLaunch(safeLower(file),safeLower(args));LaunchInfo info{ERROR_ACCESS_DENIED,false,k.userData,k.profile,false,false};record("shadow_shell_denied",SE_ERR_ACCESSDENIED,0,_ReturnAddress(),k.category,nullptr,0,&info);SetLastError(ERROR_ACCESS_DENIED);return reinterpret_cast<HINSTANCE>(SE_ERR_ACCESSDENIED);}
static HINSTANCE WINAPI denyShellA(HWND,LPCSTR,LPCSTR file,LPCSTR args,LPCSTR,INT){auto k=classifyLaunch(safeLower(file),safeLower(args));LaunchInfo info{ERROR_ACCESS_DENIED,false,k.userData,k.profile,false,false};record("shadow_shell_denied",SE_ERR_ACCESSDENIED,0,_ReturnAddress(),k.category,nullptr,0,&info);SetLastError(ERROR_ACCESS_DENIED);return reinterpret_cast<HINSTANCE>(SE_ERR_ACCESSDENIED);}
static BOOL WINAPI denyShellExW(SHELLEXECUTEINFOW* p){auto k=classifyLaunch(safeLower(p?p->lpFile:nullptr),safeLower(p?p->lpParameters:nullptr));LaunchInfo info{ERROR_ACCESS_DENIED,false,k.userData,k.profile,false,false};record("shadow_shell_ex_denied",0,0,_ReturnAddress(),k.category,nullptr,0,&info);SetLastError(ERROR_ACCESS_DENIED);return FALSE;}
static BOOL WINAPI denyShellExA(SHELLEXECUTEINFOA* p){auto k=classifyLaunch(safeLower(p?p->lpFile:nullptr),safeLower(p?p->lpParameters:nullptr));LaunchInfo info{ERROR_ACCESS_DENIED,false,k.userData,k.profile,false,false};record("shadow_shell_ex_denied",0,0,_ReturnAddress(),k.category,nullptr,0,&info);SetLastError(ERROR_ACCESS_DENIED);return FALSE;}
static BOOL WINAPI denyProcessW(LPCWSTR app,LPWSTR cmd,LPSECURITY_ATTRIBUTES,LPSECURITY_ATTRIBUTES,BOOL,DWORD,LPVOID,LPCWSTR,LPSTARTUPINFOW,LPPROCESS_INFORMATION){auto k=classifyLaunch(safeLower(app),safeLower(cmd));LaunchInfo info{ERROR_ACCESS_DENIED,false,k.userData,k.profile,false,false};record("shadow_process_denied",0,0,_ReturnAddress(),k.category,nullptr,0,&info);SetLastError(ERROR_ACCESS_DENIED);return FALSE;}
static BOOL WINAPI denyProcessA(LPCSTR app,LPSTR cmd,LPSECURITY_ATTRIBUTES,LPSECURITY_ATTRIBUTES,BOOL,DWORD,LPVOID,LPCSTR,LPSTARTUPINFOA,LPPROCESS_INFORMATION){auto k=classifyLaunch(safeLower(app),safeLower(cmd));LaunchInfo info{ERROR_ACCESS_DENIED,false,k.userData,k.profile,false,false};record("shadow_process_denied",0,0,_ReturnAddress(),k.category,nullptr,0,&info);SetLastError(ERROR_ACCESS_DENIED);return FALSE;}
static BOOL WINAPI denyProcessUserW(HANDLE,LPCWSTR app,LPWSTR cmd,LPSECURITY_ATTRIBUTES,LPSECURITY_ATTRIBUTES,BOOL,DWORD,LPVOID,LPCWSTR,LPSTARTUPINFOW,LPPROCESS_INFORMATION){auto k=classifyLaunch(safeLower(app),safeLower(cmd));LaunchInfo info{ERROR_ACCESS_DENIED,false,k.userData,k.profile,false,false};record("shadow_process_denied",0,0,_ReturnAddress(),k.category,nullptr,0,&info);SetLastError(ERROR_ACCESS_DENIED);return FALSE;}
static HRESULT WINAPI legacy(HWND h,int id,HANDLE t,DWORD f,LPWSTR p){void* c=_ReturnAddress();HRESULT r=realLegacy(h,id,t,f,p);record("shgetfolderpathw",r,static_cast<DWORD>(id),c);return r;}
static LSTATUS WINAPI ow(HKEY h,LPCWSTR s,DWORD o,REGSAM a,PHKEY p){void* c=_ReturnAddress();bool hit=targetRelative(h,s);LSTATUS r=realOpenW(h,s,o,a,p);if(hit||(r==0&&p&&target(*p)))record("open_w",r,a,c);return r;}
static LSTATUS WINAPI oa(HKEY h,LPCSTR s,DWORD o,REGSAM a,PHKEY p){void* c=_ReturnAddress();bool hit=targetRelative(h,s);LSTATUS r=realOpenA(h,s,o,a,p);if(hit||(r==0&&p&&target(*p)))record("open_a",r,a,c);return r;}
static LSTATUS WINAPI cw(HKEY h,LPCWSTR s,DWORD z,LPWSTR cl,DWORD o,REGSAM a,LPSECURITY_ATTRIBUTES sa,PHKEY p,LPDWORD d){void* c=_ReturnAddress();LSTATUS r=realCreateW(h,s,z,cl,o,a,sa,p,d);if(target(h)||(r==0&&p&&target(*p)))record("create_w",r,a,c);return r;}
static LSTATUS WINAPI ca(HKEY h,LPCSTR s,DWORD z,LPSTR cl,DWORD o,REGSAM a,LPSECURITY_ATTRIBUTES sa,PHKEY p,LPDWORD d){void* c=_ReturnAddress();LSTATUS r=realCreateA(h,s,z,cl,o,a,sa,p,d);if(target(h)||(r==0&&p&&target(*p)))record("create_a",r,a,c);return r;}
static LSTATUS WINAPI qw(HKEY h,LPCWSTR n,LPDWORD x,LPDWORD t,LPBYTE d,LPDWORD s){void* c=_ReturnAddress();bool hit=target(h);LSTATUS r=realQueryW(h,n,x,t,d,s);if(hit){char cat[128];regCategory(n,cat);record("query_w",r,0,c,cat);}return r;}
static LSTATUS WINAPI qa(HKEY h,LPCSTR n,LPDWORD x,LPDWORD t,LPBYTE d,LPDWORD s){void* c=_ReturnAddress();bool hit=target(h);LSTATUS r=realQueryA(h,n,x,t,d,s);if(hit){char cat[128];regCategory(n,cat);record("query_a",r,0,c,cat);}return r;}
static LSTATUS WINAPI sw(HKEY h,LPCWSTR n,DWORD x,DWORD t,const BYTE* d,DWORD s){void* c=_ReturnAddress();bool hit=target(h);LSTATUS r=realSetW(h,n,x,t,d,s);if(hit){char cat[128];regCategory(n,cat);record("set_w",r,t,c,cat);}return r;}
static LSTATUS WINAPI sa(HKEY h,LPCSTR n,DWORD x,DWORD t,const BYTE* d,DWORD s){void* c=_ReturnAddress();bool hit=target(h);LSTATUS r=realSetA(h,n,x,t,d,s);if(hit){char cat[128];regCategory(n,cat);record("set_a",r,t,c,cat);}return r;}
static LSTATUS WINAPI dw(HKEY h,LPCWSTR n){void* c=_ReturnAddress();bool hit=target(h);LSTATUS r=realDeleteW(h,n);if(hit){char cat[128];regCategory(n,cat);record("delete_w",r,0,c,cat);}return r;}
static LSTATUS WINAPI da(HKEY h,LPCSTR n){void* c=_ReturnAddress();bool hit=target(h);LSTATUS r=realDeleteA(h,n);if(hit){char cat[128];regCategory(n,cat);record("delete_a",r,0,c,cat);}return r;}
static LSTATUS WINAPI gw(HKEY h,LPCWSTR k,LPCWSTR n,DWORD f,LPDWORD t,PVOID d,LPDWORD s){void* c=_ReturnAddress();bool hit=targetRelative(h,k);LSTATUS r=realGetW(h,k,n,f,t,d,s);if(hit){char cat[128];regCategory(n,cat);record("get_w",r,f,c,cat);}return r;}
static LSTATUS WINAPI ga(HKEY h,LPCSTR k,LPCSTR n,DWORD f,LPDWORD t,PVOID d,LPDWORD s){void* c=_ReturnAddress();bool hit=targetRelative(h,k);LSTATUS r=realGetA(h,k,n,f,t,d,s);if(hit){char cat[128];regCategory(n,cat);record("get_a",r,f,c,cat);}return r;}
static LSTATUS WINAPI evw(HKEY h,DWORD i,LPWSTR n,LPDWORD l,LPDWORD z,LPDWORD t,LPBYTE d,LPDWORD s){void* c=_ReturnAddress();bool hit=target(h);LSTATUS r=realEnumW(h,i,n,l,z,t,d,s);if(hit)record("enum_value_w",r,0,c);return r;}
static LSTATUS WINAPI eva(HKEY h,DWORD i,LPSTR n,LPDWORD l,LPDWORD z,LPDWORD t,LPBYTE d,LPDWORD s){void* c=_ReturnAddress();bool hit=target(h);LSTATUS r=realEnumA(h,i,n,l,z,t,d,s);if(hit)record("enum_value_a",r,0,c);return r;}
static LSTATUS WINAPI ekw(HKEY h,DWORD i,LPWSTR n,LPDWORD l,LPDWORD z,LPWSTR cl,LPDWORD cs,PFILETIME ft){void* c=_ReturnAddress();bool hit=target(h);LSTATUS r=realEnumKeyW(h,i,n,l,z,cl,cs,ft);if(hit)record("enum_key_w",r,0,c);return r;}
static LSTATUS WINAPI eka(HKEY h,DWORD i,LPSTR n,LPDWORD l,LPDWORD z,LPSTR cl,LPDWORD cs,PFILETIME ft){void* c=_ReturnAddress();bool hit=target(h);LSTATUS r=realEnumKeyA(h,i,n,l,z,cl,cs,ft);if(hit)record("enum_key_a",r,0,c);return r;}
static LSTATUS WINAPI dtw(HKEY h,LPCWSTR s){void* c=_ReturnAddress();bool hit=targetRelative(h,s);LSTATUS r=realDeleteTreeW(h,s);if(hit)record("delete_tree_w",r,0,c);return r;}
static LSTATUS WINAPI dta(HKEY h,LPCSTR s){void* c=_ReturnAddress();bool hit=targetRelative(h,s);LSTATUS r=realDeleteTreeA(h,s);if(hit)record("delete_tree_a",r,0,c);return r;}
static LSTATUS WINAPI osw(HKEY h,LPCWSTR s,PHKEY p){void* c=_ReturnAddress();bool hit=targetRelative(h,s);LSTATUS r=realOpenSimpleW(h,s,p);if(hit||(r==0&&p&&target(*p)))record("open_simple_w",r,0,c);return r;}
static LSTATUS WINAPI osa(HKEY h,LPCSTR s,PHKEY p){void* c=_ReturnAddress();bool hit=targetRelative(h,s);LSTATUS r=realOpenSimpleA(h,s,p);if(hit||(r==0&&p&&target(*p)))record("open_simple_a",r,0,c);return r;}
static LSTATUS WINAPI csw(HKEY h,LPCWSTR s,PHKEY p){void* c=_ReturnAddress();LSTATUS r=realCreateSimpleW(h,s,p);if(target(h)||(r==0&&p&&target(*p)))record("create_simple_w",r,0,c);return r;}
static LSTATUS WINAPI csa(HKEY h,LPCSTR s,PHKEY p){void* c=_ReturnAddress();LSTATUS r=realCreateSimpleA(h,s,p);if(target(h)||(r==0&&p&&target(*p)))record("create_simple_a",r,0,c);return r;}
static LSTATUS WINAPI dkw(HKEY h,LPCWSTR s){void* c=_ReturnAddress();bool hit=targetRelative(h,s);LSTATUS r=realDeleteKeyW(h,s);if(hit)record("delete_key_w",r,0,c);return r;}
static LSTATUS WINAPI dka(HKEY h,LPCSTR s){void* c=_ReturnAddress();bool hit=targetRelative(h,s);LSTATUS r=realDeleteKeyA(h,s);if(hit)record("delete_key_a",r,0,c);return r;}
static LSTATUS WINAPI iqw(HKEY h,LPWSTR cl,LPDWORD l,LPDWORD z,LPDWORD sk,LPDWORD msk,LPDWORD mcl,LPDWORD v,LPDWORD mv,LPDWORD md,LPDWORD sd,PFILETIME ft){void* c=_ReturnAddress();bool hit=target(h);LSTATUS r=realInfoW(h,cl,l,z,sk,msk,mcl,v,mv,md,sd,ft);if(hit)record("info_w",r,0,c);return r;}
static LSTATUS WINAPI iqa(HKEY h,LPSTR cl,LPDWORD l,LPDWORD z,LPDWORD sk,LPDWORD msk,LPDWORD mcl,LPDWORD v,LPDWORD mv,LPDWORD md,LPDWORD sd,PFILETIME ft){void* c=_ReturnAddress();bool hit=target(h);LSTATUS r=realInfoA(h,cl,l,z,sk,msk,mcl,v,mv,md,sd,ft);if(hit)record("info_a",r,0,c);return r;}
static LSTATUS WINAPI ck(HKEY h){void* c=_ReturnAddress();bool hit=target(h);LSTATUS r=realClose(h);if(hit)record("close",r,0,c);return r;}
// All registry operations, including fallback calls, run under the TLS bypass:
// Advapi trampolines can invoke another hooked Advapi entry point internally.
#define SHREG(expr, fallback, unsafe) \
 if(inRegistry)return (fallback); \
 RegistryScope scope;{RegistryResult result=(expr);if(result.handled){record("shadow_registry",result.status,0,_ReturnAddress());return result.status;} \
 if(unsafe){record("shadow_unmapped_source_denied",ERROR_ACCESS_DENIED,0,_ReturnAddress());return ERROR_ACCESS_DENIED;}return (fallback);}
static LSTATUS WINAPI sow(HKEY h,LPCWSTR s,DWORD o,REGSAM a,PHKEY p){SHREG(registryView->OpenW(h,s,o,a,p),realOpenW(h,s,o,a,p),targetRelative(h,s));}
static LSTATUS WINAPI soa(HKEY h,LPCSTR s,DWORD o,REGSAM a,PHKEY p){SHREG(registryView->OpenA(h,s,o,a,p),realOpenA(h,s,o,a,p),targetRelative(h,s));}
static LSTATUS WINAPI scw(HKEY h,LPCWSTR s,DWORD z,LPWSTR cl,DWORD o,REGSAM a,LPSECURITY_ATTRIBUTES sa,PHKEY p,LPDWORD d){SHREG(registryView->CreateW(h,s,z,cl,o,a,sa,p,d),realCreateW(h,s,z,cl,o,a,sa,p,d),targetRelative(h,s));}
static LSTATUS WINAPI sca(HKEY h,LPCSTR s,DWORD z,LPSTR cl,DWORD o,REGSAM a,LPSECURITY_ATTRIBUTES sa,PHKEY p,LPDWORD d){SHREG(registryView->CreateA(h,s,z,cl,o,a,sa,p,d),realCreateA(h,s,z,cl,o,a,sa,p,d),targetRelative(h,s));}
static LSTATUS WINAPI sosw(HKEY h,LPCWSTR s,PHKEY p){SHREG(registryView->OpenW(h,s,0,KEY_READ,p),realOpenSimpleW(h,s,p),targetRelative(h,s));}
static LSTATUS WINAPI sosa(HKEY h,LPCSTR s,PHKEY p){SHREG(registryView->OpenA(h,s,0,KEY_READ,p),realOpenSimpleA(h,s,p),targetRelative(h,s));}
static LSTATUS WINAPI scsw(HKEY h,LPCWSTR s,PHKEY p){SHREG(registryView->CreateW(h,s,0,nullptr,0,KEY_ALL_ACCESS,nullptr,p,nullptr),realCreateSimpleW(h,s,p),targetRelative(h,s));}
static LSTATUS WINAPI scsa(HKEY h,LPCSTR s,PHKEY p){SHREG(registryView->CreateA(h,s,0,nullptr,0,KEY_ALL_ACCESS,nullptr,p,nullptr),realCreateSimpleA(h,s,p),targetRelative(h,s));}
static LSTATUS WINAPI sqw(HKEY h,LPCWSTR n,LPDWORD r,LPDWORD t,LPBYTE d,LPDWORD z){SHREG(registryView->QueryW(h,n,r,t,d,z),realQueryW(h,n,r,t,d,z),target(h));}
static LSTATUS WINAPI sqa(HKEY h,LPCSTR n,LPDWORD r,LPDWORD t,LPBYTE d,LPDWORD z){SHREG(registryView->QueryA(h,n,r,t,d,z),realQueryA(h,n,r,t,d,z),target(h));}
static LSTATUS WINAPI ssw(HKEY h,LPCWSTR n,DWORD r,DWORD t,const BYTE* d,DWORD z){SHREG(registryView->SetW(h,n,r,t,d,z),realSetW(h,n,r,t,d,z),target(h));}
static LSTATUS WINAPI ssa(HKEY h,LPCSTR n,DWORD r,DWORD t,const BYTE* d,DWORD z){SHREG(registryView->SetA(h,n,r,t,d,z),realSetA(h,n,r,t,d,z),target(h));}
static LSTATUS WINAPI sdw(HKEY h,LPCWSTR n){SHREG(registryView->DeleteValueW(h,n),realDeleteW(h,n),target(h));}
static LSTATUS WINAPI sda(HKEY h,LPCSTR n){SHREG(registryView->DeleteValueA(h,n),realDeleteA(h,n),target(h));}
static LSTATUS WINAPI sgw(HKEY h,LPCWSTR s,LPCWSTR n,DWORD f,LPDWORD t,PVOID d,LPDWORD z){SHREG(registryView->GetW(h,s,n,f,t,d,z),realGetW(h,s,n,f,t,d,z),targetRelative(h,s));}
static LSTATUS WINAPI sga(HKEY h,LPCSTR s,LPCSTR n,DWORD f,LPDWORD t,PVOID d,LPDWORD z){SHREG(registryView->GetA(h,s,n,f,t,d,z),realGetA(h,s,n,f,t,d,z),targetRelative(h,s));}
static LSTATUS WINAPI sevw(HKEY h,DWORD i,LPWSTR n,LPDWORD z,LPDWORD r,LPDWORD t,LPBYTE d,LPDWORD b){SHREG(registryView->EnumValueW(h,i,n,z,r,t,d,b),realEnumW(h,i,n,z,r,t,d,b),target(h));}
static LSTATUS WINAPI seva(HKEY h,DWORD i,LPSTR n,LPDWORD z,LPDWORD r,LPDWORD t,LPBYTE d,LPDWORD b){SHREG(registryView->EnumValueA(h,i,n,z,r,t,d,b),realEnumA(h,i,n,z,r,t,d,b),target(h));}
static LSTATUS WINAPI sekw(HKEY h,DWORD i,LPWSTR n,LPDWORD z,LPDWORD r,LPWSTR c,LPDWORD cs,PFILETIME f){SHREG(registryView->EnumKeyW(h,i,n,z,r,c,cs,f),realEnumKeyW(h,i,n,z,r,c,cs,f),target(h));}
static LSTATUS WINAPI seka(HKEY h,DWORD i,LPSTR n,LPDWORD z,LPDWORD r,LPSTR c,LPDWORD cs,PFILETIME f){SHREG(registryView->EnumKeyA(h,i,n,z,r,c,cs,f),realEnumKeyA(h,i,n,z,r,c,cs,f),target(h));}
static LSTATUS WINAPI siqw(HKEY h,LPWSTR cl,LPDWORD l,LPDWORD z,LPDWORD sk,LPDWORD msk,LPDWORD mcl,LPDWORD v,LPDWORD mv,LPDWORD md,LPDWORD sd,PFILETIME ft){SHREG(registryView->InfoW(h,cl,l,z,sk,msk,mcl,v,mv,md,sd,ft),realInfoW(h,cl,l,z,sk,msk,mcl,v,mv,md,sd,ft),target(h));}
static LSTATUS WINAPI siqa(HKEY h,LPSTR cl,LPDWORD l,LPDWORD z,LPDWORD sk,LPDWORD msk,LPDWORD mcl,LPDWORD v,LPDWORD mv,LPDWORD md,LPDWORD sd,PFILETIME ft){SHREG(registryView->InfoA(h,cl,l,z,sk,msk,mcl,v,mv,md,sd,ft),realInfoA(h,cl,l,z,sk,msk,mcl,v,mv,md,sd,ft),target(h));}
static LSTATUS WINAPI sdtw(HKEY h,LPCWSTR s){if(!inRegistry&&sourceAncestor(h,s)){record("shadow_registry_ancestor_denied",ERROR_ACCESS_DENIED,0,_ReturnAddress());return ERROR_ACCESS_DENIED;}SHREG(registryView->DeleteTreeW(h,s),realDeleteTreeW(h,s),targetRelative(h,s));}
static LSTATUS WINAPI sdta(HKEY h,LPCSTR s){if(!inRegistry&&sourceAncestor(h,s)){record("shadow_registry_ancestor_denied",ERROR_ACCESS_DENIED,0,_ReturnAddress());return ERROR_ACCESS_DENIED;}SHREG(registryView->DeleteTreeA(h,s),realDeleteTreeA(h,s),targetRelative(h,s));}
static LSTATUS WINAPI sdkw(HKEY h,LPCWSTR s){if(!inRegistry&&sourceAncestor(h,s)){record("shadow_registry_ancestor_denied",ERROR_ACCESS_DENIED,0,_ReturnAddress());return ERROR_ACCESS_DENIED;}SHREG(registryView->DeleteKeyW(h,s),realDeleteKeyW(h,s),targetRelative(h,s));}
static LSTATUS WINAPI sdka(HKEY h,LPCSTR s){if(!inRegistry&&sourceAncestor(h,s)){record("shadow_registry_ancestor_denied",ERROR_ACCESS_DENIED,0,_ReturnAddress());return ERROR_ACCESS_DENIED;}SHREG(registryView->DeleteKeyA(h,s),realDeleteKeyA(h,s),targetRelative(h,s));}
static LSTATUS WINAPI sdkexw(HKEY h,LPCWSTR s,REGSAM a,DWORD r){if(inRegistry)return realDeleteKeyExW(h,s,a,r);RegistryScope scope;if(targetRelative(h,s)||sourceAncestor(h,s)){record("shadow_registry_extended_delete_denied",ERROR_ACCESS_DENIED,0,_ReturnAddress());return ERROR_ACCESS_DENIED;}return realDeleteKeyExW(h,s,a,r);}
static LSTATUS WINAPI sdkexa(HKEY h,LPCSTR s,REGSAM a,DWORD r){if(inRegistry)return realDeleteKeyExA(h,s,a,r);RegistryScope scope;if(targetRelative(h,s)||sourceAncestor(h,s)){record("shadow_registry_extended_delete_denied",ERROR_ACCESS_DENIED,0,_ReturnAddress());return ERROR_ACCESS_DENIED;}return realDeleteKeyExA(h,s,a,r);}
static LSTATUS WINAPI sdktxw(HKEY h,LPCWSTR s,REGSAM a,DWORD r,HANDLE tx,PVOID p){if(inRegistry)return realDeleteKeyTxW(h,s,a,r,tx,p);RegistryScope scope;if(targetRelative(h,s)||sourceAncestor(h,s)){record("shadow_registry_transacted_delete_denied",ERROR_ACCESS_DENIED,0,_ReturnAddress());return ERROR_ACCESS_DENIED;}return realDeleteKeyTxW(h,s,a,r,tx,p);}
static LSTATUS WINAPI sdktxa(HKEY h,LPCSTR s,REGSAM a,DWORD r,HANDLE tx,PVOID p){if(inRegistry)return realDeleteKeyTxA(h,s,a,r,tx,p);RegistryScope scope;if(targetRelative(h,s)||sourceAncestor(h,s)){record("shadow_registry_transacted_delete_denied",ERROR_ACCESS_DENIED,0,_ReturnAddress());return ERROR_ACCESS_DENIED;}return realDeleteKeyTxA(h,s,a,r,tx,p);}
static LSTATUS WINAPI sclose(HKEY h){SHREG(registryView->Close(h),realClose(h),false);}
#undef SHREG
static NTSTATUS NTAPI snclose(HANDLE h){
 if(inRegistry||!registryView)return realNtClose(h);NTSTATUS s=realNtClose(h);
 if(s>=0){RegistryScope scope;registryView->ForgetClosedHandle(static_cast<HKEY>(h));}return s;
}
static bool ntPathFromDos(const std::wstring& input,std::wstring& result){
 std::wstring p=input;
 if(p.compare(0,4,L"\\??\\")==0)p.erase(0,4);
 else if(p.compare(0,12,L"\\DosDevices\\")==0)p.erase(0,12);
 if(p.size()>=3&&p[1]==L':'&&p[2]==L'\\'){
  WCHAR drive[3]={p[0],L':',0},device[4096];if(!QueryDosDeviceW(drive,device,_countof(device)))return false;
  result=device;result+=p.substr(2);return true;
 }
 if(p.size()>=8&&!_wcsnicmp(p.c_str(),L"\\Device\\",8)){result=p;return true;}
 return false;
}
// Classify only; never alter an object name or block a call. Unresolvable
// paths are explicitly counted instead of being asserted to be unrelated.
static int classifyFile(POBJECT_ATTRIBUTES oa,const char** label){
 if(!oa||!oa->ObjectName||!oa->ObjectName->Buffer||(oa->ObjectName->Length&1)||oa->ObjectName->Length>32766)return 2;
 UNICODE_STRING* u=oa->ObjectName;std::wstring p(u->Buffer,u->Length/sizeof(WCHAR));
 if(oa->RootDirectory){
  BYTE b[8192];ULONG needed=0;if(queryObject(oa->RootDirectory,1,b,sizeof b,&needed)<0)return 2;
  auto* name=reinterpret_cast<UNICODE_STRING*>(b);auto begin=reinterpret_cast<ULONG_PTR>(b), end=begin+sizeof b, addr=reinterpret_cast<ULONG_PTR>(name->Buffer);
  if(!name->Buffer||(name->Length&1)||addr<begin||addr>end||name->Length>end-addr)return 2;
  std::wstring base(name->Buffer,name->Length/sizeof(WCHAR));if(base.empty())return 2;if(!p.empty()){if(base.back()!=L'\\')base+=L'\\';base+=p;}p=base;
 }
 std::wstring nt;if(!ntPathFromDos(p,nt))return 2;
 if(nt.find(L"\\..\\")!=std::wstring::npos||nt.find(L"\\.\\")!=std::wstring::npos||
    (nt.size()>=3&&nt.compare(nt.size()-3,3,L"\\..")==0)||(nt.size()>=2&&nt.compare(nt.size()-2,2,L"\\.")==0))return 2;
 if(fileInTree(nt,privateNtPath)){*label="private";return 3;}
 if(!fileInTree(nt,sourceNtPath))return 0;
 const wchar_t* leaf=wcsrchr(nt.c_str(),L'\\');leaf=leaf?leaf+1:nt.c_str();
 *label=!_wcsicmp(leaf,L"ys_prefs.json")?"ys_prefs":!_wcsicmp(leaf,L"ys_mix_prefs.json")?"ys_mix":!_wcsicmp(leaf,L"sys_config.ini")?"sys_config":"other";
 return 1;
}
static bool unresolvedFilePath(POBJECT_ATTRIBUTES oa){
 if(!oa||!oa->ObjectName||!oa->ObjectName->Buffer)return false;
 if(oa->RootDirectory){DWORD t=GetFileType(oa->RootDirectory);return t!=FILE_TYPE_PIPE&&t!=FILE_TYPE_CHAR;}
 UNICODE_STRING* u=oa->ObjectName;if((u->Length&1)||u->Length>32766)return true;
 std::wstring p(u->Buffer,u->Length/sizeof(WCHAR));
 if(p.size()>=4&&!_wcsnicmp(p.c_str(),L"\\??\\",4)){
  const wchar_t* x=p.c_str()+4;if(!_wcsnicmp(x,L"PIPE\\",5)||!_wcsnicmp(x,L"MAILSLOT\\",9))return false;return true;
 }
 return p.size()>=8&&!_wcsnicmp(p.c_str(),L"\\Device\\",8)&&
   !(!_wcsnicmp(p.c_str(),L"\\Device\\NamedPipe",17)||!_wcsnicmp(p.c_str(),L"\\Device\\Mailslot",16));
}
static NTSTATUS NTAPI nfcreate(PHANDLE h,ACCESS_MASK access,POBJECT_ATTRIBUTES oa,PIO_STATUS_BLOCK io,PLARGE_INTEGER alloc,ULONG attr,ULONG share,ULONG disposition,ULONG options,PVOID ea,ULONG eaLength){
 if(inFileHook)return realNtCreateFile(h,access,oa,io,alloc,attr,share,disposition,options,ea,eaLength);
 inFileHook=true;void* c=_ReturnAddress();const char* label="none";int kind=classifyFile(oa,&label);bool denied=shadow()&&((options&0x2000)!=0||kind==1||(kind==2&&unresolvedFilePath(oa)));
 NTSTATUS r=denied?static_cast<NTSTATUS>(0xC0000022L):realNtCreateFile(h,access,oa,io,alloc,attr,share,disposition,options,ea,eaLength);
 if(kind){const char* stack=nullptr;ULONG_PTR offset=0;if(kind==1)gameStack(stack,offset);record(denied?"shadow_nt_create_denied":kind==1?"nt_create_source":kind==3?"shadow_nt_create_private":"nt_create_unresolved",r,access,c,label,stack,offset);}inFileHook=false;return r;
}
static NTSTATUS NTAPI nfopen(PHANDLE h,ACCESS_MASK access,POBJECT_ATTRIBUTES oa,PIO_STATUS_BLOCK io,ULONG share,ULONG options){
 if(inFileHook)return realNtOpenFile(h,access,oa,io,share,options);
 inFileHook=true;void* c=_ReturnAddress();const char* label="none";int kind=classifyFile(oa,&label);bool denied=shadow()&&((options&0x2000)!=0||kind==1||(kind==2&&unresolvedFilePath(oa)));
 NTSTATUS r=denied?static_cast<NTSTATUS>(0xC0000022L):realNtOpenFile(h,access,oa,io,share,options);
 if(kind){const char* stack=nullptr;ULONG_PTR offset=0;if(kind==1)gameStack(stack,offset);record(denied?"shadow_nt_open_denied":kind==1?"nt_open_source":kind==3?"shadow_nt_open_private":"nt_open_unresolved",r,access,c,label,stack,offset);}inFileHook=false;return r;
}
static bool objectPath(HANDLE h,std::wstring& path){
 BYTE b[8192];ULONG n=0;if(queryObject(h,1,b,sizeof b,&n)<0)return false;
 auto* u=reinterpret_cast<UNICODE_STRING*>(b);auto lo=reinterpret_cast<ULONG_PTR>(b),hi=lo+sizeof b,p=reinterpret_cast<ULONG_PTR>(u->Buffer);
 if(!u->Buffer||(u->Length&1)||p<lo||p>hi||u->Length>hi-p)return false;
 path.assign(u->Buffer,u->Length/sizeof(WCHAR));return !path.empty();
}
struct RenameOrLink {ULONG flags;HANDLE root;ULONG nameBytes;WCHAR name[1];};
static NTSTATUS NTAPI nfset(HANDLE file,PIO_STATUS_BLOCK io,PVOID data,ULONG length,FILE_INFORMATION_CLASS kind){
 if(inFileHook)return realNtSetInformationFile(file,io,data,length,kind);
 inFileHook=true;void* caller=_ReturnAddress();unsigned type=static_cast<unsigned>(kind);
 bool rename=(type==10||type==11||type==56||type==57||type==65||type==66||type==72||type==73);
 bool disposition=(type==13||type==64);bool deny=false;std::wstring sourceHandle;
 bool known=objectPath(file,sourceHandle);std::wstring sourceHandleNt;
 if(known)known=ntPathFromDos(sourceHandle,sourceHandleNt);
 if(known&&(fileInTree(sourceHandleNt,sourceNtPath)||((rename||disposition)&&fileInTree(sourceNtPath,sourceHandleNt))))deny=true;
 if(!known&&(rename||disposition)){DWORD t=GetFileType(file);if(t!=FILE_TYPE_PIPE&&t!=FILE_TYPE_CHAR)deny=true;}
 if(rename&&!deny){
  const size_t header=offsetof(RenameOrLink,name);auto* r=static_cast<RenameOrLink*>(data);
  if(!r||length<header||r->nameBytes>length-header||(r->nameBytes&1)||r->nameBytes>32766)deny=true;
  else{
   std::wstring name(r->name,r->nameBytes/sizeof(WCHAR));std::wstring full;
   if(r->root){std::wstring rootName,rootNt;if(!name.empty()&&name[0]==L'\\'){if(!ntPathFromDos(name,rootNt))deny=true;}else if(!objectPath(r->root,rootName)||!ntPathFromDos(rootName,rootNt))deny=true;else{if(!rootNt.empty()&&rootNt.back()!=L'\\')rootNt+=L'\\';rootNt+=name;}if(!deny&&(rootNt.find(L"\\..")!=std::wstring::npos||rootNt.find(L"\\.\\")!=std::wstring::npos||fileInTree(rootNt,sourceNtPath)||fileInTree(sourceNtPath,rootNt)))deny=true;}
   else{
    if(!name.empty()&&name[0]!=L'\\'){if(!known)deny=true;else{auto slash=sourceHandleNt.find_last_of(L'\\');if(slash==std::wstring::npos)deny=true;else name=sourceHandleNt.substr(0,slash+1)+name;}}
    if(!deny){std::wstring nt;if(!ntPathFromDos(name,nt)||nt.find(L"\\..")!=std::wstring::npos||nt.find(L"\\.\\")!=std::wstring::npos)deny=true;else if(fileInTree(nt,sourceNtPath)||fileInTree(sourceNtPath,nt))deny=true;}
   }
  }
 }
 NTSTATUS result=deny?static_cast<NTSTATUS>(0xC0000022L):realNtSetInformationFile(file,io,data,length,kind);
 if(deny)record("shadow_nt_set_denied",result,type,caller);inFileHook=false;return result;
}
static bool testKey(){
 const wchar_t* prefix=L"Software\\AGLocalAdapterTests\\";size_t n=wcslen(prefix);
 if(wcsncmp(cfg.sourceReg,prefix,n)||wcslen(cfg.sourceReg+n)!=43)return false;
 const wchar_t* s=cfg.sourceReg+n;for(int i=0;i<36;i++){if(i==8||i==13||i==18||i==23){if(s[i]!=L'-')return false;}else if(!((s[i]>=L'0'&&s[i]<=L'9')||(s[i]>=L'a'&&s[i]<=L'f')||(s[i]>=L'A'&&s[i]<=L'F')))return false;}
 return !wcscmp(s+36,L"\\source");
}
static bool validPrivateKey(){
 if(cfg.mode==kModeIsolate){
  const wchar_t* production=L"Software\\AGLocal\\Instances\\";size_t n=wcslen(production);const wchar_t* p=cfg.privateReg;
  if(!wcsncmp(p,production,n)){
   if(wcslen(p+n)!=48)return false;const wchar_t* id=p+n;
   for(int i=0;i<36;i++){
    if(i==8||i==13||i==18||i==23){if(id[i]!=L'-')return false;}
    else if(!((id[i]>=L'0'&&id[i]<=L'9')||(id[i]>=L'a'&&id[i]<=L'f')))return false;
   }
   if(id[14]!=L'4'||!(id[19]==L'8'||id[19]==L'9'||id[19]==L'a'||id[19]==L'b')||wcscmp(id+36,L"\\PlayerPrefs"))return false;
   std::wstring suffix=L"\\client-state\\";suffix.append(id,36);suffix+=L"\\LocalLow";size_t len=wcslen(cfg.privateLowBase);
   return len>suffix.size()&&!wcscmp(cfg.privateLowBase+len-suffix.size(),suffix.c_str());
  }
 }
 const wchar_t* prefix=L"Software\\AGLocalAdapterTests\\";size_t n=wcslen(prefix);const wchar_t* p=cfg.privateReg;
 if(wcsncmp(p,prefix,n)||wcslen(p+n)!=44)return false;p+=n;
 for(int i=0;i<36;i++){if(i==8||i==13||i==18||i==23){if(p[i]!=L'-')return false;}else if(!((p[i]>=L'0'&&p[i]<=L'9')||(p[i]>=L'a'&&p[i]<=L'f')||(p[i]>=L'A'&&p[i]<=L'F')))return false;}
 if(wcscmp(p+36,L"\\private"))return false;
 return cfg.mode!=kModeSyntheticShadow||(!_wcsnicmp(cfg.sourceReg,cfg.privateReg,n+36));
}
static bool isLabAccount(){
 WCHAR machine[MAX_COMPUTERNAME_LENGTH+1];DWORD n=_countof(machine);if(!GetComputerNameW(machine,&n))return false;
 std::wstring name=std::wstring(machine)+L"\\AGLocalLab";DWORD sidBytes=0,domainSize=0;SID_NAME_USE kind;
 LookupAccountNameW(nullptr,name.c_str(),nullptr,&sidBytes,nullptr,&domainSize,&kind);
 if(!sidBytes||!domainSize)return false;BYTE* sid=new BYTE[sidBytes];WCHAR* domain=new WCHAR[domainSize];
 bool ok=!!LookupAccountNameW(nullptr,name.c_str(),sid,&sidBytes,domain,&domainSize,&kind)&&kind==SidTypeUser;
 LPWSTR text=nullptr;if(ok)ok=!!ConvertSidToStringSidW(sid,&text);if(ok)ok=!wcscmp(text,cfg.expectedSid);
 if(text)LocalFree(text);delete[] sid;delete[] domain;return ok;
}
static bool existingDirectory(const WCHAR* path,bool allowAbsent=false){
 WCHAR full[32768];DWORD n=GetFullPathNameW(path,_countof(full),full,nullptr);if(!n||n>=_countof(full)||_wcsicmp(full,path))return false;
 std::wstring part=path;for(;;){
  DWORD attrs=GetFileAttributesW(part.c_str());
  if(attrs==INVALID_FILE_ATTRIBUTES){DWORD error=GetLastError();if(!allowAbsent||(error!=ERROR_FILE_NOT_FOUND&&error!=ERROR_PATH_NOT_FOUND))return false;}
  else if(!(attrs&FILE_ATTRIBUTE_DIRECTORY)||(attrs&FILE_ATTRIBUTE_REPARSE_POINT))return false;
  if(part.size()<=3)return attrs!=INVALID_FILE_ATTRIBUTES;
  size_t slash=part.find_last_of(L'\\');if(slash==std::wstring::npos)return false;part.resize(slash<=2?3:slash);
 }
}
static bool sdkWebLibrary(PUNICODE_STRING name){
 if(!name||!name->Buffer||(name->Length&1)||name->Length>32766)return false;
 std::wstring leaf(name->Buffer,name->Length/sizeof(WCHAR));size_t slash=leaf.find_last_of(L"\\/");if(slash!=std::wstring::npos)leaf.erase(0,slash+1);
 for(auto& c:leaf)if(c>=L'A'&&c<=L'Z')c+=L'a'-L'A';
 return leaf==L"zf_cef.dll"||leaf==L"zfproxyweb.dll"||leaf==L"libcef.dll"||leaf==L"zf_cef"||leaf==L"zfproxyweb"||leaf==L"libcef";
}
static NTSTATUS NTAPI guardedLoadDll(PWSTR search,PULONG flags,PUNICODE_STRING name,PHANDLE result){
 if(sdkWebLibrary(name)){if(result)*result=nullptr;record("shadow_library_denied",static_cast<LONG>(0xC0000135L),0,_ReturnAddress(),"SDK-web");return static_cast<NTSTATUS>(0xC0000135L);}
 return realLdrLoadDll(search,flags,name,result);
}
BOOL WINAPI DllMain(HINSTANCE,DWORD reason,LPVOID){
 if(reason!=DLL_PROCESS_ATTACH)return TRUE;if(DetourIsHelperProcess())return TRUE;if(!DetourRestoreAfterWith())return FALSE;
 DWORD n=0;auto* p=static_cast<AdapterConfigV1*>(DetourFindPayloadEx(kAdapterPayloadGuid,&n));if(!p||n!=sizeof cfg)return FALSE;cfg=*p;
 if(cfg.size!=sizeof cfg||cfg.version!=1||cfg.reserved||(cfg.mode!=1&&cfg.mode!=2&&cfg.mode!=3&&cfg.mode!=4&&cfg.mode!=5)||
 !term(cfg.expectedSid,_countof(cfg.expectedSid))||!term(cfg.sourceReg,_countof(cfg.sourceReg))||!term(cfg.privateReg,_countof(cfg.privateReg))||!term(cfg.sourceGameDir,_countof(cfg.sourceGameDir))||!term(cfg.privateLowBase,_countof(cfg.privateLowBase))||!term(cfg.tracePath,_countof(cfg.tracePath))||!term(cfg.readyEvent,_countof(cfg.readyEvent))||
 ((cfg.mode==1||cfg.mode==2||cfg.mode==4)&&_wcsicmp(cfg.sourceReg,L"Software\\yongshi\\AetherGazer"))||((cfg.mode==3||cfg.mode==5)&&!testKey())||!currentSidMatches())return FALSE;
 if(shadow()){
  if(!validPrivateKey()||!existingDirectory(cfg.sourceGameDir,cfg.mode==kModeIsolate)||!existingDirectory(cfg.privateLowBase))return FALSE;
  if(cfg.mode==kModeIsolate||cfg.mode==kModeLabShadow){PWSTR realLow=nullptr;if((cfg.mode==kModeLabShadow&&!isLabAccount())||FAILED(realFolder(FOLDERID_LocalAppDataLow,0,nullptr,&realLow))||!realLow)return FALSE;
   std::wstring expected=realLow;CoTaskMemFree(realLow);expected+=L"\\yongshi\\AetherGazer";if(_wcsicmp(expected.c_str(),cfg.sourceGameDir))return FALSE;}
  HKEY test=nullptr;if(realOpenW(HKEY_CURRENT_USER,cfg.privateReg,0,KEY_READ,&test)!=ERROR_SUCCESS)return FALSE;realClose(test);
 }
 rootPath=L"\\REGISTRY\\USER\\";rootPath+=cfg.expectedSid;rootPath+=L"\\";rootPath+=cfg.sourceReg;
 HMODULE ntdll=GetModuleHandleW(L"ntdll.dll");
 queryKey=reinterpret_cast<QueryKey>(GetProcAddress(ntdll,"NtQueryKey"));queryObject=reinterpret_cast<QueryObject>(GetProcAddress(ntdll,"NtQueryObject"));
 realNtCreateFile=reinterpret_cast<NtCreateFileFn>(GetProcAddress(ntdll,"NtCreateFile"));realNtOpenFile=reinterpret_cast<NtOpenFileFn>(GetProcAddress(ntdll,"NtOpenFile"));
 realNtClose=reinterpret_cast<NtCloseFn>(GetProcAddress(ntdll,"NtClose"));realNtSetInformationFile=reinterpret_cast<NtSetInformationFileFn>(GetProcAddress(ntdll,"NtSetInformationFile"));
 realLdrLoadDll=reinterpret_cast<LdrLoadDllFn>(GetProcAddress(ntdll,"LdrLoadDll"));
 if(!queryKey||!queryObject||!realNtCreateFile||!realNtOpenFile||!ntPathFromDos(cfg.sourceGameDir,sourceNtPath))return FALSE;
 while(!sourceNtPath.empty()&&sourceNtPath.back()==L'\\')sourceNtPath.pop_back();
 if(sourceNtPath.empty())return FALSE;
 if(shadow()){
  if(!realNtClose||!realNtSetInformationFile||!realLdrLoadDll||!ntPathFromDos(cfg.privateLowBase,privateNtPath))return FALSE;
  while(!privateNtPath.empty()&&privateNtPath.back()==L'\\')privateNtPath.pop_back();
  if(privateNtPath.empty()||inTree(privateNtPath,sourceNtPath)||inTree(sourceNtPath,privateNtPath))return FALSE;
  RegistryRealApi a{realOpenW,realCreateW,realClose,realQueryW,realQueryA,realSetW,realSetA,realDeleteW,realDeleteA,realGetW,realGetA,realEnumW,realEnumA,realEnumKeyW,realEnumKeyA,realInfoW,realInfoA,realDeleteTreeW,realDeleteTreeA,realDeleteKeyW,realDeleteKeyA};
  registryView=new RegistryView();if(registryView->Init(cfg.sourceReg,cfg.privateReg,a)!=ERROR_SUCCESS)return FALSE;
 }
 traceFile=CreateFileW(cfg.tracePath,FILE_APPEND_DATA,FILE_SHARE_READ,nullptr,CREATE_NEW,FILE_ATTRIBUTE_NORMAL,nullptr);if(traceFile==INVALID_HANDLE_VALUE)return FALSE;
 char nonce[33];for(int i=0;i<16;i++)sprintf_s(nonce+i*2,3,"%02x",cfg.nonce[i]);
 if(DetourTransactionBegin()!=NO_ERROR||DetourUpdateThread(GetCurrentThread())!=NO_ERROR)return FALSE;
#define A(x,y) if(DetourAttach(&(PVOID&)x,y)!=NO_ERROR){DetourTransactionAbort();return FALSE;}
 if(shadow()){
  if(!AttachNetworkGuards(networkLog)){DetourTransactionAbort();return FALSE;}
  A(realLdrLoadDll,guardedLoadDll);
  A(realFolder,shadowFolder);A(realOpenW,sow);A(realOpenA,soa);A(realCreateW,scw);A(realCreateA,sca);A(realQueryW,sqw);A(realQueryA,sqa);A(realSetW,ssw);A(realSetA,ssa);A(realDeleteW,sdw);A(realDeleteA,sda);A(realGetW,sgw);A(realGetA,sga);A(realEnumW,sevw);A(realEnumA,seva);A(realEnumKeyW,sekw);A(realEnumKeyA,seka);A(realDeleteTreeW,sdtw);A(realDeleteTreeA,sdta);A(realOpenSimpleW,sosw);A(realOpenSimpleA,sosa);A(realCreateSimpleW,scsw);A(realCreateSimpleA,scsa);A(realDeleteKeyW,sdkw);A(realDeleteKeyA,sdka);A(realInfoW,siqw);A(realInfoA,siqa);A(realClose,sclose);A(realNtClose,snclose);A(realNtSetInformationFile,nfset);
  A(realDeleteKeyExW,sdkexw);A(realDeleteKeyExA,sdkexa);A(realDeleteKeyTxW,sdktxw);A(realDeleteKeyTxA,sdktxa);
  A(realShellW,denyShellW);A(realShellA,denyShellA);A(realShellExW,denyShellExW);A(realShellExA,denyShellExA);A(realProcessW,denyProcessW);A(realProcessA,denyProcessA);A(realProcessUserW,denyProcessUserW);
 }else{
  A(realFolder,kf);A(realOpenW,ow);A(realOpenA,oa);A(realCreateW,cw);A(realCreateA,ca);A(realQueryW,qw);A(realQueryA,qa);A(realSetW,sw);A(realSetA,sa);A(realDeleteW,dw);A(realDeleteA,da);A(realGetW,gw);A(realGetA,ga);A(realEnumW,evw);A(realEnumA,eva);A(realEnumKeyW,ekw);A(realEnumKeyA,eka);A(realDeleteTreeW,dtw);A(realDeleteTreeA,dta);A(realOpenSimpleW,osw);A(realOpenSimpleA,osa);A(realCreateSimpleW,csw);A(realCreateSimpleA,csa);A(realDeleteKeyW,dkw);A(realDeleteKeyA,dka);A(realInfoW,iqw);A(realInfoA,iqa);A(realClose,ck);A(realShellW,shellW);A(realShellA,shellA);A(realShellExW,shellExW);A(realProcessW,processW);A(realProcessA,processA);A(realProcessUserW,processUserW);
 }
 A(realLegacy,legacy);A(realNtCreateFile,nfcreate);A(realNtOpenFile,nfopen);
#undef A
 if(DetourTransactionCommit()!=NO_ERROR)return FALSE;
 char header[384];int headerLength=sprintf_s(header,"{\"op\":\"header\",\"version\":1,\"pid\":%lu,\"nonce\":\"%s\",\"maxBytes\":%lu,\"isolationReady\":false,\"processNetworkGuardInstalled\":%s,\"networkPolicy\":\"%s\"}\r\n",GetCurrentProcessId(),nonce,kMaxTraceBytes,shadow()?"true":"false",shadow()?"process-loopback-v1":"observe");
 if(headerLength<=0||!writeFrame(header,static_cast<DWORD>(headerLength)))return FALSE;
 HANDLE event=OpenEventW(EVENT_MODIFY_STATE,FALSE,cfg.readyEvent);if(!event)return FALSE;
 record(shadow()?"shadow_guards_installed_isolation_false":"telemetry_installed_isolation_false",0,0,nullptr);BOOL ok=SetEvent(event);CloseHandle(event);return ok;
}
