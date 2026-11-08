#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <shlobj.h>
#include <knownfolders.h>
#include <cstdio>
#include <cwchar>
#include <string>
typedef HKEY (WINAPI *GetHandle)();
static int failed=0;
static void check(bool x,const char* n){printf("%s: %s\n",n,x?"PASS":"FAIL"); if(!x)failed++;}
int main(){
 wchar_t marker[32768]={}; if(GetEnvironmentVariableW(L"LAP_ENTRY",marker,32768)){HANDLE f=CreateFileW(marker,GENERIC_WRITE,0,nullptr,CREATE_NEW,0,nullptr); if(f!=INVALID_HANDLE_VALUE)CloseHandle(f);}
 HANDLE token=nullptr; TOKEN_ELEVATION elevation={}; DWORD length=0; OpenProcessToken(GetCurrentProcess(),TOKEN_QUERY,&token); GetTokenInformation(token,TokenElevation,&elevation,sizeof(elevation),&length); if(token)CloseHandle(token); printf("token_elevated=%lu\n",elevation.TokenIsElevated);
 wchar_t ready[64]={},folder[32768]={},key[256]={}; GetEnvironmentVariableW(L"LAP_READY",ready,64); GetEnvironmentVariableW(L"LAP_FOLDER",folder,32768); GetEnvironmentVariableW(L"LAP_KEY",key,256);
 check(!wcscmp(ready,L"beforeEntryReady"),"beforeEntryReady");
 HMODULE mod=GetModuleHandleW(L"adapter.dll"); GetHandle get=mod?(GetHandle)GetProcAddress(mod,"ProbeSource"):nullptr;
 if(!get){check(false,"adapter handle");return 1;} HKEY h=get();
 CoInitializeEx(nullptr,COINIT_APARTMENTTHREADED); PWSTR out=nullptr; HRESULT hr=SHGetKnownFolderPath(FOLDERID_LocalAppDataLow,0,nullptr,&out); check(SUCCEEDED(hr)&&out&&!wcscmp(out,folder),"LocalLow redirect"); CoTaskMemFree(out);
 out=nullptr; hr=SHGetKnownFolderPath(FOLDERID_LocalAppDataLow,1,nullptr,&out); check(hr==E_INVALIDARG && !out,"unsupported flags reject");
 out=nullptr; hr=SHGetKnownFolderPath(FOLDERID_LocalAppData,0,nullptr,&out); wchar_t env[32768]={}; GetEnvironmentVariableW(L"LOCALAPPDATA",env,32768); check(SUCCEEDED(hr)&&out&&!_wcsicmp(out,env),"other folder unchanged"); CoTaskMemFree(out); CoUninitialize();
 const char a[]="private-a"; const wchar_t w[]=L"private-w"; DWORD type=0,size=0; char buf[64]={}; wchar_t wbuf[64]={};
 check(RegSetValueExA(h,"UserPwd",0,REG_SZ,(const BYTE*)a,sizeof(a))==ERROR_SUCCESS,"private set A");
 check(RegQueryValueExA(h,"UserPwd",nullptr,&type,nullptr,&size)==ERROR_SUCCESS && size==sizeof(a) && type==REG_SZ,"private size query A");
 size=1; check(RegQueryValueExA(h,"UserPwd",nullptr,&type,(BYTE*)buf,&size)==ERROR_MORE_DATA && size==sizeof(a),"private small buffer A");
 size=sizeof(buf); check(RegQueryValueExA(h,"UserPwd",nullptr,&type,(BYTE*)buf,&size)==ERROR_SUCCESS && !strcmp(buf,a),"private query A");
 check(RegSetValueExW(h,L"UserID",0,REG_SZ,(const BYTE*)w,sizeof(w))==ERROR_SUCCESS,"private set W");
 size=0; check(RegQueryValueExW(h,L"UserID",nullptr,&type,nullptr,&size)==ERROR_SUCCESS && size==sizeof(w),"private size query W");
 size=sizeof(wchar_t); check(RegQueryValueExW(h,L"UserID",nullptr,&type,(BYTE*)wbuf,&size)==ERROR_MORE_DATA && size==sizeof(w),"private small buffer W");
 size=sizeof(wbuf); check(RegQueryValueExW(h,L"UserID",nullptr,&type,(BYTE*)wbuf,&size)==ERROR_SUCCESS && !wcscmp(wbuf,w),"private query W");
 DWORD v=42; check(RegSetValueExW(h,L"allowHDR",0,REG_DWORD,(BYTE*)&v,sizeof(v))==ERROR_SUCCESS,"shared set W");
 HKEY raw; std::wstring src=std::wstring(key)+L"\\source"; check(RegOpenKeyExW(HKEY_CURRENT_USER,src.c_str(),0,KEY_READ,&raw)==ERROR_SUCCESS,"open raw source");
 size=sizeof(buf); memset(buf,0,sizeof(buf)); check(RegQueryValueExA(raw,"UserPwd",nullptr,&type,(BYTE*)buf,&size)==ERROR_SUCCESS && !strcmp(buf,"source-sentinel"),"source identity sentinel unchanged");
 size=sizeof(v); v=0; check(RegQueryValueExW(raw,L"allowHDR",nullptr,&type,(BYTE*)&v,&size)==ERROR_SUCCESS && v==42,"shared source updated"); size=sizeof(wbuf); check(RegQueryValueExW(raw,L"UserID",nullptr,&type,(BYTE*)wbuf,&size)==ERROR_SUCCESS && !wcscmp(wbuf,L"source-id-sentinel"),"source ID sentinel unchanged"); RegCloseKey(raw);
 check(RegDeleteValueA(h,"UserPwd")==ERROR_SUCCESS && RegDeleteValueW(h,L"UserID")==ERROR_SUCCESS,"private delete A W");
 size=sizeof(buf); check(RegQueryValueExA(h,"UserPwd",nullptr,&type,(BYTE*)buf,&size)==ERROR_FILE_NOT_FOUND && RegDeleteValueW(h,L"UserID")==ERROR_FILE_NOT_FOUND,"private missing errors");
 printf("result=%s\n",failed?"FAIL":"PASS"); return failed?1:0;
}

