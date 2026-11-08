#include <windows.h>
#include <cstdio>
#include <shlobj.h>
#include <shellapi.h>
#include <knownfolders.h>
#include <winternl.h>
#include <cwchar>
#include <string>
#include "adapter.h"
#include "policy.generated.h"
int wmain(int argc,wchar_t** argv){
 if(argc==2){
  const wchar_t* prefix=L"Software\\AGLocalAdapterTests\\";size_t n=wcslen(prefix);
  if(wcsncmp(argv[1],prefix,n)||wcslen(argv[1]+n)!=43)return 3;
  const wchar_t* id=argv[1]+n;
  for(int i=0;i<36;i++){if(i==8||i==13||i==18||i==23){if(id[i]!=L'-')return 3;}else if(!((id[i]>=L'0'&&id[i]<=L'9')||(id[i]>=L'a'&&id[i]<=L'f')||(id[i]>=L'A'&&id[i]<=L'F')))return 3;}
  if(wcscmp(id+36,L"\\source"))return 3;
  HKEY source=nullptr, second=nullptr, relative=nullptr;
  if(RegOpenKeyExW(HKEY_CURRENT_USER,argv[1],0,KEY_ALL_ACCESS,&source)!=ERROR_SUCCESS)return 10;
  if(RegOpenKeyExW(HKEY_CURRENT_USER,argv[1],0,KEY_ALL_ACCESS,&second)!=ERROR_SUCCESS)return 11;
  if(RegOpenKeyExW(source,L"",0,KEY_ALL_ACCESS,&relative)!=ERROR_SUCCESS)return 12;
  DWORD value=7, size=sizeof value, type=0;
  if(RegSetValueExW(source,L"synthetic",0,REG_DWORD,reinterpret_cast<BYTE*>(&value),sizeof value)!=ERROR_SUCCESS)return 13;
  if(RegQueryValueExA(second,"synthetic",nullptr,&type,reinterpret_cast<BYTE*>(&value),&size)!=ERROR_SUCCESS||value!=7)return 14;
  if(RegDeleteValueW(relative,L"synthetic")!=ERROR_SUCCESS)return 15;
  for(const wchar_t* key:{L"UserID_h123",L"allowHDR_h5",L"dynamic-secret-test-name"}){
   if(RegSetValueExW(source,key,0,REG_DWORD,reinterpret_cast<BYTE*>(&value),sizeof value)!=ERROR_SUCCESS)return 32;
   size=sizeof value;if(RegQueryValueExW(source,key,nullptr,&type,reinterpret_cast<BYTE*>(&value),&size)!=ERROR_SUCCESS)return 33;
   if(RegDeleteValueW(source,key)!=ERROR_SUCCESS)return 34;
  }
  std::wstring missing=std::wstring(argv[1])+L"\\missing";HKEY absent=nullptr;
  if(RegOpenKeyExW(HKEY_CURRENT_USER,missing.c_str(),0,KEY_READ,&absent)!=ERROR_FILE_NOT_FOUND)return 17;
  std::wstring parentPath(argv[1]);parentPath.erase(parentPath.size()-7);
  HKEY parent=nullptr;if(RegOpenKeyExW(HKEY_CURRENT_USER,parentPath.c_str(),0,KEY_ALL_ACCESS,&parent)!=ERROR_SUCCESS)return 18;
  DWORD missingSize=0;
  if(RegGetValueW(parent,L"source\\missing",L"missing",RRF_RT_ANY,nullptr,nullptr,&missingSize)!=ERROR_FILE_NOT_FOUND)return 19;
  if(RegGetValueA(parent,"source\\missing","missing",RRF_RT_ANY,nullptr,nullptr,&missingSize)!=ERROR_FILE_NOT_FOUND)return 28;
  if(RegDeleteKeyW(parent,L"source\\missing")!=ERROR_FILE_NOT_FOUND)return 20;
  if(RegDeleteKeyA(parent,"source\\missing")!=ERROR_FILE_NOT_FOUND)return 29;
  if(RegDeleteTreeW(parent,L"source\\missing")!=ERROR_FILE_NOT_FOUND)return 21;
  if(RegDeleteTreeA(parent,"source\\missing")!=ERROR_FILE_NOT_FOUND)return 30;
  RegCloseKey(parent);
  WCHAR cwd[32768];DWORD cwdLength=GetCurrentDirectoryW(_countof(cwd),cwd);
  if(!cwdLength||cwdLength>=_countof(cwd))return 22;
  HANDLE other=CreateFileW(cwd,FILE_READ_ATTRIBUTES,FILE_SHARE_READ|FILE_SHARE_WRITE|FILE_SHARE_DELETE,nullptr,OPEN_EXISTING,FILE_FLAG_BACKUP_SEMANTICS,nullptr);
  if(other==INVALID_HANDLE_VALUE)return 31;CloseHandle(other);
  std::wstring directory=std::wstring(cwd)+L"\\source-data";
  std::wstring sample=directory+L"\\sample.dat";
  HANDLE file=CreateFileW(sample.c_str(),GENERIC_READ,FILE_SHARE_READ|FILE_SHARE_WRITE|FILE_SHARE_DELETE,nullptr,OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,nullptr);
  if(file==INVALID_HANDLE_VALUE)return 23;CloseHandle(file);
  for(const wchar_t* name:{L"ys_prefs.json",L"ys_mix_prefs.json",L"sys_config.ini"}){
   std::wstring path=directory+L"\\"+name;HANDLE f=CreateFileW(path.c_str(),GENERIC_READ,FILE_SHARE_READ|FILE_SHARE_WRITE|FILE_SHARE_DELETE,nullptr,OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,nullptr);
   if(f!=INVALID_HANDLE_VALUE)CloseHandle(f);
  }
  HANDLE dir=CreateFileW(directory.c_str(),FILE_READ_ATTRIBUTES,FILE_SHARE_READ|FILE_SHARE_WRITE|FILE_SHARE_DELETE,nullptr,OPEN_EXISTING,FILE_FLAG_BACKUP_SEMANTICS,nullptr);
  if(dir==INVALID_HANDLE_VALUE)return 24;
  using OpenFn=NTSTATUS(NTAPI*)(PHANDLE,ACCESS_MASK,POBJECT_ATTRIBUTES,PIO_STATUS_BLOCK,ULONG,ULONG);
  using CreateFn=NTSTATUS(NTAPI*)(PHANDLE,ACCESS_MASK,POBJECT_ATTRIBUTES,PIO_STATUS_BLOCK,PLARGE_INTEGER,ULONG,ULONG,ULONG,ULONG,PVOID,ULONG);
  HMODULE nt=GetModuleHandleW(L"ntdll.dll");auto open=reinterpret_cast<OpenFn>(GetProcAddress(nt,"NtOpenFile"));auto create=reinterpret_cast<CreateFn>(GetProcAddress(nt,"NtCreateFile"));
  if(!open||!create)return 25;
  WCHAR sampleName[]=L"sample.dat";UNICODE_STRING us{};us.Buffer=sampleName;us.Length=static_cast<USHORT>(wcslen(sampleName)*sizeof(WCHAR));us.MaximumLength=us.Length+sizeof(WCHAR);
  OBJECT_ATTRIBUTES oa{};oa.Length=sizeof oa;oa.RootDirectory=dir;oa.ObjectName=&us;oa.Attributes=OBJ_CASE_INSENSITIVE;
  IO_STATUS_BLOCK io{};HANDLE nativeFile=nullptr;
  NTSTATUS status=open(&nativeFile,FILE_READ_DATA|SYNCHRONIZE,&oa,&io,FILE_SHARE_READ|FILE_SHARE_WRITE|FILE_SHARE_DELETE,0x20);
  if(status<0)return 26;CloseHandle(nativeFile);nativeFile=nullptr;
  status=create(&nativeFile,FILE_READ_DATA|SYNCHRONIZE,&oa,&io,nullptr,0,FILE_SHARE_READ|FILE_SHARE_WRITE|FILE_SHARE_DELETE,1,0x20,nullptr,0);
  if(status<0)return 27;CloseHandle(nativeFile);CloseHandle(dir);
  WCHAR childExe[32768];DWORD childLength=GetModuleFileNameW(nullptr,childExe,_countof(childExe));if(!childLength||childLength>=_countof(childExe))return 35;
  STARTUPINFOW si{};si.cb=sizeof si;PROCESS_INFORMATION pi{};
  if(!CreateProcessW(childExe,nullptr,nullptr,nullptr,FALSE,CREATE_NO_WINDOW,nullptr,nullptr,&si,&pi))return 36;
  if(WaitForSingleObject(pi.hProcess,10000)!=WAIT_OBJECT_0)return 37;DWORD childCode=1;if(!GetExitCodeProcess(pi.hProcess,&childCode)||childCode)return 38;CloseHandle(pi.hThread);CloseHandle(pi.hProcess);
  WCHAR missingCmd[]=L"Z:\\no-such-dir\\chrome.exe --user-data-dir=secret-value --profile-directory=secret-profile";
  SetLastError(0);if(CreateProcessW(nullptr,missingCmd,nullptr,nullptr,FALSE,0,nullptr,nullptr,&si,&pi))return 39;DWORD missingError=GetLastError();if(missingError!=ERROR_PATH_NOT_FOUND&&missingError!=ERROR_FILE_NOT_FOUND)return 39;
  STARTUPINFOA sia{};sia.cb=sizeof sia;CHAR missingCmdA[]="Z:\\no-such-dir\\msedge.exe --user-data-dir=secret-value";
  SetLastError(0);if(CreateProcessA(nullptr,missingCmdA,nullptr,nullptr,FALSE,0,nullptr,nullptr,&sia,&pi))return 40;missingError=GetLastError();if(missingError!=ERROR_PATH_NOT_FOUND&&missingError!=ERROR_FILE_NOT_FOUND)return 40;
  WCHAR missingUser[]=L"Z:\\no-such-dir\\zf_cef.exe --profile-directory=secret-profile";
  SetLastError(0);if(CreateProcessAsUserW(nullptr,nullptr,missingUser,nullptr,nullptr,FALSE,0,nullptr,nullptr,&si,&pi))return 41;
  SHELLEXECUTEINFOW shell{};shell.cbSize=sizeof shell;shell.fMask=SEE_MASK_FLAG_NO_UI|SEE_MASK_NOCLOSEPROCESS;shell.lpFile=L"Z:\\no-such-dir\\nonexistent-test.exe";shell.nShow=SW_HIDE;
  if(ShellExecuteExW(&shell))return 42;
  PWSTR folder=nullptr;if(FAILED(SHGetKnownFolderPath(FOLDERID_LocalAppDataLow,0,nullptr,&folder)))return 16;
  CoTaskMemFree(folder);RegCloseKey(relative);RegCloseKey(second);RegCloseKey(source);
  std::puts("synthetic pass-through operations passed");return 0;
 }
 if(argc!=1)return 2;
 struct Case{const wchar_t* n;bool shared;} cases[]={{L"allowHDR",true},{L"allowHDR_h0",true},{L"allowHDR_h1234567890",true},{L"allowHDR_h12345678901",false},{L"allowHDR_h",false},{L"allowHDR_h1x",false},{L"allowhdr",false},{L"UserPwd",false},{L"Unknown",false},{L"",false},{nullptr,false}};
 for(const auto& c:cases)if(IsSharedPref(c.n)!=c.shared)return 1;
 for(const wchar_t* name:kSharedPrefs){
  std::wstring base(name);
  if(!IsSharedPref(base.c_str())||!IsSharedPref((base+L"_h1234567890").c_str())||
     IsSharedPref((base+L"_h12345678901").c_str())||IsSharedPref((base+L"_h").c_str()))return 1;
 }
 static_assert(sizeof(AdapterConfigV1)==9104,"payload layout");
 std::puts("policy classifier passed; no isolation tested");return 0;
}
