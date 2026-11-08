#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <objbase.h>
#include <detours.h>
#include <cstdio>
#include <string>
static bool waitChild(PROCESS_INFORMATION& child, const std::wstring& report, DWORD& exitCode){
 DWORD wait=WaitForSingleObject(child.hProcess,30000); bool timeout=wait==WAIT_TIMEOUT;
 if(wait!=WAIT_OBJECT_0){
  TerminateProcess(child.hProcess,0xE0000001); WaitForSingleObject(child.hProcess,5000);
 }
 exitCode=STILL_ACTIVE; BOOL got=GetExitCodeProcess(child.hProcess,&exitCode);
 char text[160]; int n=sprintf_s(text,"wait=%lu timeout=%d exit=%lu exitRead=%d\n",wait,timeout?1:0,exitCode,got?1:0);
 HANDLE f=CreateFileW(report.c_str(),GENERIC_WRITE,0,nullptr,CREATE_NEW,0,nullptr);
 bool wrote=false; if(f!=INVALID_HANDLE_VALUE){DWORD bytes=0; wrote=WriteFile(f,text,n,&bytes,nullptr)&&bytes==(DWORD)n; CloseHandle(f);}
 CloseHandle(child.hThread); CloseHandle(child.hProcess);
 return wait==WAIT_OBJECT_0 && got && wrote;
}
int wmain(int argc,wchar_t** argv){
 if(argc!=2){puts("expected isolated output folder");return 2;}
 wchar_t exe[MAX_PATH],dll[MAX_PATH]; GetModuleFileNameW(nullptr,exe,MAX_PATH); wchar_t* p=wcsrchr(exe,L'\\'); if(!p)return 2; p[1]=0; wcscpy_s(dll,exe); wcscat_s(dll,L"adapter.dll"); wcscat_s(exe,L"probe.exe");
 GUID g; if(CoCreateGuid(&g)!=S_OK)return 2; wchar_t guid[40]; StringFromGUID2(g,guid,40); std::wstring id(guid+1); id.pop_back(); std::wstring key=L"Software\\CodexSyntheticLoginAdapter\\"+id; std::wstring source=key+L"\\source";
 std::wstring registryFile=std::wstring(argv[1])+L"\\registry.txt";
 HANDLE report=CreateFileW(registryFile.c_str(),GENERIC_WRITE,0,nullptr,CREATE_NEW,0,nullptr); if(report==INVALID_HANDLE_VALUE)return 2;
 char keyA[256]; int n=WideCharToMultiByte(CP_ACP,0,key.c_str(),-1,keyA,256,nullptr,nullptr); DWORD written=0;
 if(!n || !WriteFile(report,keyA,n-1,&written,nullptr) || written!=(DWORD)(n-1)){CloseHandle(report); return 2;} CloseHandle(report);
 HKEY h; if(RegCreateKeyExW(HKEY_CURRENT_USER,source.c_str(),0,nullptr,0,KEY_ALL_ACCESS,nullptr,&h,nullptr)!=ERROR_SUCCESS)return 2;
 const char sent[]="source-sentinel"; RegSetValueExA(h,"UserPwd",0,REG_SZ,(const BYTE*)sent,sizeof(sent)); const wchar_t sentId[]=L"source-id-sentinel"; RegSetValueExW(h,L"UserID",0,REG_SZ,(const BYTE*)sentId,sizeof(sentId)); RegCloseKey(h);
 std::wstring goodMarker=std::wstring(argv[1])+L"\\entry-ok"; std::wstring badMarker=std::wstring(argv[1])+L"\\entry-invalid"; SetEnvironmentVariableW(L"LAP_ENTRY",goodMarker.c_str()); SetEnvironmentVariableW(L"LAP_KEY",key.c_str()); SetEnvironmentVariableW(L"LAP_FOLDER",argv[1]); SetEnvironmentVariableW(L"LAP_READY",nullptr);
 char dllA[MAX_PATH]; if(!WideCharToMultiByte(CP_ACP,WC_NO_BEST_FIT_CHARS,dll,-1,dllA,MAX_PATH,nullptr,nullptr))return 2;
 STARTUPINFOW si={sizeof(si)}; PROCESS_INFORMATION pi={};
 if(!DetourCreateProcessWithDllExW(exe,nullptr,nullptr,nullptr,TRUE,0,nullptr,nullptr,&si,&pi,dllA,nullptr)){printf("launch failed %lu\n",GetLastError());return 2;}
 DWORD code=STILL_ACTIVE; bool finished=waitChild(pi,std::wstring(argv[1])+L"\\process-ok.txt",code); wprintf(L"registry=%ls\n",key.c_str()); printf("child exit=%lu\n",code);
 auto reject=[&](const wchar_t* label,const wchar_t* k,const wchar_t* dir)->bool {
  std::wstring marker=std::wstring(argv[1])+L"\\entry-invalid-"+label;
  SetEnvironmentVariableW(L"LAP_ENTRY",marker.c_str()); SetEnvironmentVariableW(L"LAP_KEY",k); SetEnvironmentVariableW(L"LAP_FOLDER",dir); SetEnvironmentVariableW(L"LAP_READY",nullptr);
  PROCESS_INFORMATION child={}; bool failed=false;
  if(!DetourCreateProcessWithDllExW(exe,nullptr,nullptr,nullptr,TRUE,0,nullptr,nullptr,&si,&child,dllA,nullptr)) failed=true;
  else {DWORD exitCode=STILL_ACTIVE; std::wstring status=std::wstring(argv[1])+L"\\process-"+label+L".txt"; bool done=waitChild(child,status,exitCode); failed=done && exitCode!=0;}
  bool absent=GetFileAttributesW(marker.c_str())==INVALID_FILE_ATTRIBUTES;
  wprintf(L"reject %ls=%ls\n",label,failed&&absent?L"PASS":L"FAIL"); return failed&&absent;
 };
 std::wstring badGuid=L"Software\\CodexSyntheticLoginAdapter\\"+std::wstring(36,L'Z');
 std::wstring longKey(300,L'A');
 bool invalid=reject(L"guid",badGuid.c_str(),argv[1]);
 invalid=reject(L"relative",key.c_str(),L"relative-path")&&invalid;
 invalid=reject(L"truncated",longKey.c_str(),argv[1])&&invalid;
 return !finished||code||!invalid?1:0;
}
