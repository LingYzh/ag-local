#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <shlobj.h>
#include <knownfolders.h>
#include <detours.h>
#include <string>
#include <cstring>
static HKEY src, priv;
static wchar_t folder[32768];
static auto realFolder = SHGetKnownFolderPath;
static auto realQA = RegQueryValueExA; static auto realQW = RegQueryValueExW;
static auto realSA = RegSetValueExA; static auto realSW = RegSetValueExW;
static auto realDA = RegDeleteValueA; static auto realDW = RegDeleteValueW;
static bool guidValid(const wchar_t* s){
 if(wcslen(s)!=36)return false;
 for(int i=0;i<36;i++){
  if(i==8 || i==13 || i==18 || i==23){if(s[i]!=L'-')return false;}
  else if(!((s[i]>=L'0'&&s[i]<=L'9')||(s[i]>=L'a'&&s[i]<=L'f')||(s[i]>=L'A'&&s[i]<=L'F')))return false;
 }
 return true;
}
static bool absoluteDir(const wchar_t* p){
 bool drive=((p[0]>=L'A'&&p[0]<=L'Z')||(p[0]>=L'a'&&p[0]<=L'z')) && p[1]==L':' && (p[2]==L'\\'||p[2]==L'/');
 bool unc=p[0]==L'\\' && p[1]==L'\\' && p[2]!=0;
 DWORD attr=GetFileAttributesW(p); return (drive||unc) && attr!=INVALID_FILE_ATTRIBUTES && (attr&FILE_ATTRIBUTE_DIRECTORY);
}
static bool pa(LPCSTR n){return n && (!_stricmp(n,"UserPwd") || !_stricmp(n,"UserID"));}
static bool pw(LPCWSTR n){return n && (!_wcsicmp(n,L"UserPwd") || !_wcsicmp(n,L"UserID"));}
static HKEY ka(HKEY h,LPCSTR n){return h==src && pa(n)?priv:h;}
static HKEY kw(HKEY h,LPCWSTR n){return h==src && pw(n)?priv:h;}
static LSTATUS WINAPI qa(HKEY h,LPCSTR n,LPDWORD r,LPDWORD t,LPBYTE d,LPDWORD s){return realQA(ka(h,n),n,r,t,d,s);}
static LSTATUS WINAPI qw(HKEY h,LPCWSTR n,LPDWORD r,LPDWORD t,LPBYTE d,LPDWORD s){return realQW(kw(h,n),n,r,t,d,s);}
static LSTATUS WINAPI sa(HKEY h,LPCSTR n,DWORD r,DWORD t,const BYTE*d,DWORD s){return realSA(ka(h,n),n,r,t,d,s);}
static LSTATUS WINAPI sw(HKEY h,LPCWSTR n,DWORD r,DWORD t,const BYTE*d,DWORD s){return realSW(kw(h,n),n,r,t,d,s);}
static LSTATUS WINAPI da(HKEY h,LPCSTR n){return realDA(ka(h,n),n);}
static LSTATUS WINAPI dw(HKEY h,LPCWSTR n){return realDW(kw(h,n),n);}
static HRESULT WINAPI kf(REFKNOWNFOLDERID id,DWORD flags,HANDLE token,PWSTR *out){
 if(id!=FOLDERID_LocalAppDataLow) return realFolder(id,flags,token,out);
 if(!out) return E_INVALIDARG; *out=nullptr;
 if(flags!=0 || token!=nullptr) return E_INVALIDARG;
 size_t bytes=(wcslen(folder)+1)*sizeof(wchar_t); *out=(PWSTR)CoTaskMemAlloc(bytes);
 if(!*out)return E_OUTOFMEMORY; memcpy(*out,folder,bytes); return S_OK;
}
extern "C" __declspec(dllexport) HKEY WINAPI ProbeSource(){return src;}
BOOL WINAPI DllMain(HINSTANCE, DWORD reason, LPVOID){
 if(reason!=DLL_PROCESS_ATTACH)return TRUE;
 if(DetourIsHelperProcess())return TRUE;
 if(!DetourRestoreAfterWith())return FALSE;
 wchar_t key[256]={}; wchar_t path[32768]={};
 DWORD kl=GetEnvironmentVariableW(L"LAP_KEY",key,256), pl=GetEnvironmentVariableW(L"LAP_FOLDER",path,32768);
 if(!kl || kl>=256 || !pl || pl>=32768)return FALSE;
 const wchar_t* prefix=L"Software\\CodexSyntheticLoginAdapter\\";
 if(wcsncmp(key,prefix,wcslen(prefix)) || !guidValid(key+wcslen(prefix)) || !absoluteDir(path))return FALSE;
 wcscpy_s(folder,path); std::wstring p=std::wstring(key)+L"\\private", s=std::wstring(key)+L"\\source";
 if(RegCreateKeyExW(HKEY_CURRENT_USER,s.c_str(),0,nullptr,0,KEY_ALL_ACCESS,nullptr,&src,nullptr)!=ERROR_SUCCESS)return FALSE;
 if(RegCreateKeyExW(HKEY_CURRENT_USER,p.c_str(),0,nullptr,0,KEY_ALL_ACCESS,nullptr,&priv,nullptr)!=ERROR_SUCCESS)return FALSE;
 if(DetourTransactionBegin()!=NO_ERROR || DetourUpdateThread(GetCurrentThread())!=NO_ERROR)return FALSE;
 LONG a=DetourAttach(&(PVOID&)realFolder,kf);
 if(a==NO_ERROR)a=DetourAttach(&(PVOID&)realQA,qa);
 if(a==NO_ERROR)a=DetourAttach(&(PVOID&)realQW,qw);
 if(a==NO_ERROR)a=DetourAttach(&(PVOID&)realSA,sa);
 if(a==NO_ERROR)a=DetourAttach(&(PVOID&)realSW,sw);
 if(a==NO_ERROR)a=DetourAttach(&(PVOID&)realDA,da);
 if(a==NO_ERROR)a=DetourAttach(&(PVOID&)realDW,dw);
 if(a!=NO_ERROR){DetourTransactionAbort(); return FALSE;}
 if(DetourTransactionCommit()!=NO_ERROR)return FALSE;
 SetEnvironmentVariableW(L"LAP_READY",L"beforeEntryReady"); return TRUE;
}
