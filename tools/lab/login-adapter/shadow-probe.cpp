#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <winternl.h>
#include <shlobj.h>
#include <shellapi.h>
#include <knownfolders.h>
#include <sddl.h>
#include <string>
#include <set>
#include <vector>
#include <cstdio>

static int fail(int n,const char* what){std::fprintf(stderr,"shadow probe %d: %s error=%lu\n",n,what,GetLastError());return n;}
#define CHECK(x,n) if(!(x))return fail(n,#x)
using NtOpenKeyFn=LONG(NTAPI*)(PHANDLE,ACCESS_MASK,POBJECT_ATTRIBUTES);
using NtOpenFileFn=LONG(NTAPI*)(PHANDLE,ACCESS_MASK,POBJECT_ATTRIBUTES,PIO_STATUS_BLOCK,ULONG,ULONG);
using NtSetFileFn=LONG(NTAPI*)(HANDLE,PIO_STATUS_BLOCK,PVOID,ULONG,FILE_INFORMATION_CLASS);
using NtCloseFn=LONG(NTAPI*)(HANDLE);
struct NameInfo{ULONG flags;HANDLE root;ULONG size;WCHAR name[1];};
int wmain(int argc,wchar_t** argv){
 CHECK(argc==2,1);std::wstring source=argv[1],prefix=L"Software\\AGLocalAdapterTests\\";CHECK(source.size()==prefix.size()+43&&source.compare(0,prefix.size(),prefix)==0&&source.substr(source.size()-7)==L"\\source",2);
 for(size_t i=0;i<36;i++){WCHAR c=source[prefix.size()+i];if(i==8||i==13||i==18||i==23){CHECK(c==L'-',3);}else{CHECK((c>=L'0'&&c<=L'9')||(c>=L'a'&&c<=L'f')||(c>=L'A'&&c<=L'F'),3);}}
 std::wstring parent=source.substr(0,source.size()-7);HKEY parentKey=nullptr,first=nullptr,second=nullptr,readOnly=nullptr;
 CHECK(RegOpenKeyExW(HKEY_CURRENT_USER,parent.c_str(),0,KEY_READ,&parentKey)==ERROR_SUCCESS,4);
 CHECK(RegOpenKeyExW(parentKey,L"source",0,KEY_ALL_ACCESS,&first)==ERROR_SUCCESS,5);
 CHECK(RegOpenKeyExW(HKEY_CURRENT_USER,source.c_str(),0,KEY_ALL_ACCESS,&second)==ERROR_SUCCESS,6);
 CHECK(RegOpenKeyExW(HKEY_CURRENT_USER,source.c_str(),0,KEY_READ,&readOnly)==ERROR_SUCCESS,7);
 CHECK(RegDeleteTreeW(HKEY_CURRENT_USER,parent.c_str())==ERROR_ACCESS_DENIED,51);
 CHECK(RegDeleteKeyW(HKEY_CURRENT_USER,parent.c_str())==ERROR_ACCESS_DENIED,52);
 std::string parentA(parent.begin(),parent.end()),sourceA(source.begin(),source.end());
 CHECK(RegDeleteTreeA(HKEY_CURRENT_USER,parentA.c_str())==ERROR_ACCESS_DENIED,53);
 CHECK(RegDeleteKeyExW(HKEY_CURRENT_USER,source.c_str(),0,0)==ERROR_ACCESS_DENIED,54);
 CHECK(RegDeleteKeyExA(HKEY_CURRENT_USER,parentA.c_str(),0,0)==ERROR_ACCESS_DENIED,55);
 CHECK(RegDeleteKeyTransactedW(HKEY_CURRENT_USER,source.c_str(),0,0,nullptr,nullptr)==ERROR_ACCESS_DENIED,56);
 CHECK(RegDeleteKeyTransactedA(HKEY_CURRENT_USER,parentA.c_str(),0,0,nullptr,nullptr)==ERROR_ACCESS_DENIED,57);
 DWORD t=0,n=0;CHECK(RegQueryValueExW(first,L"UserPwd",nullptr,&t,nullptr,&n)==ERROR_FILE_NOT_FOUND,8);
 CHECK(RegQueryValueExW(first,L"UserID_h123",nullptr,&t,nullptr,&n)==ERROR_FILE_NOT_FOUND,9);
 const char pass[]="private-only-test";CHECK(RegSetValueExA(first,"UserPwd",0,REG_SZ,reinterpret_cast<const BYTE*>(pass),sizeof pass)==0,10);
 const WCHAR localId[]=L"private-id";CHECK(RegSetValueExW(first,L"UserID_h123",0,REG_SZ,reinterpret_cast<const BYTE*>(localId),sizeof localId)==0,68);WCHAR idBuffer[32];n=sizeof idBuffer;CHECK(RegQueryValueExW(second,L"UserID_h123",nullptr,&t,reinterpret_cast<BYTE*>(idBuffer),&n)==0&&!wcscmp(idBuffer,localId),69);CHECK(RegDeleteValueW(first,L"UserID_h123")==0,70);n=sizeof idBuffer;CHECK(RegQueryValueExW(second,L"UserID_h123",nullptr,&t,reinterpret_cast<BYTE*>(idBuffer),&n)==ERROR_FILE_NOT_FOUND,71);
 CHECK(RegSetValueExA(readOnly,"UserPwd",0,REG_SZ,reinterpret_cast<const BYTE*>(pass),sizeof pass)==ERROR_ACCESS_DENIED,11);
 char buffer[128];n=1;CHECK(RegQueryValueExA(second,"UserPwd",nullptr,&t,reinterpret_cast<BYTE*>(buffer),&n)==ERROR_MORE_DATA&&n==sizeof pass,12);
 n=sizeof buffer;CHECK(RegGetValueA(parentKey,"source","UserPwd",RRF_RT_REG_SZ,&t,buffer,&n)==0&&std::string(buffer)==pass,13);
 WCHAR widePass[128];n=sizeof widePass;CHECK(RegGetValueW(parentKey,L"source",L"UserPwd",RRF_RT_REG_SZ,&t,widePass,&n)==0&&std::wstring(widePass)==L"private-only-test",58);
 DWORD shared=77;CHECK(RegSetValueExW(first,L"allowHDR",0,REG_DWORD,reinterpret_cast<BYTE*>(&shared),sizeof shared)==0,14);
 CHECK(RegSetValueExW(readOnly,L"allowHDR",0,REG_DWORD,reinterpret_cast<BYTE*>(&shared),sizeof shared)==ERROR_ACCESS_DENIED,15);
 const wchar_t unknown[]=L"private-unknown";CHECK(RegSetValueExW(first,L"unclassified-test",0,REG_SZ,reinterpret_cast<const BYTE*>(unknown),sizeof unknown)==0,16);
 std::set<std::wstring> names;for(DWORD i=0;;i++){WCHAR name[256];DWORD count=_countof(name);LSTATUS s=RegEnumValueW(first,i,name,&count,nullptr,nullptr,nullptr,nullptr);if(s==ERROR_NO_MORE_ITEMS)break;CHECK(s==0,17);names.insert(name);}
 CHECK(names.count(L"UserPwd")&&names.count(L"allowHDR")&&names.count(L"unclassified-test")&&!names.count(L"UserID_h123")&&!names.count(L"source-only"),18);
 DWORD values=0;CHECK(RegQueryInfoKeyW(first,nullptr,nullptr,nullptr,nullptr,nullptr,nullptr,&values,nullptr,nullptr,nullptr,nullptr)==0&&values==names.size(),19);
 HKEY child=nullptr;CHECK(RegCreateKeyExA(first,"child",0,nullptr,0,KEY_ALL_ACCESS,nullptr,&child,nullptr)==0,20);CHECK(RegSetValueExW(child,L"UserPwd",0,REG_SZ,reinterpret_cast<const BYTE*>(unknown),sizeof unknown)==0,21);CHECK(RegCloseKey(child)==0,22);
 CHECK(RegDeleteKeyW(parentKey,L"source")==ERROR_ACCESS_DENIED,23);CHECK(RegDeleteTreeW(first,nullptr)==0,24);
 n=sizeof buffer;CHECK(RegQueryValueExA(second,"UserPwd",nullptr,&t,reinterpret_cast<BYTE*>(buffer),&n)==ERROR_FILE_NOT_FOUND,25);
 n=sizeof shared;CHECK(RegQueryValueExW(second,L"allowHDR",nullptr,&t,reinterpret_cast<BYTE*>(&shared),&n)==0&&shared==77,26);
 HMODULE nt=GetModuleHandleW(L"ntdll.dll");auto ntOpenKey=reinterpret_cast<NtOpenKeyFn>(GetProcAddress(nt,"NtOpenKey"));auto ntOpenFile=reinterpret_cast<NtOpenFileFn>(GetProcAddress(nt,"NtOpenFile"));auto ntSetFile=reinterpret_cast<NtSetFileFn>(GetProcAddress(nt,"NtSetInformationFile"));auto ntClose=reinterpret_cast<NtCloseFn>(GetProcAddress(nt,"NtClose"));CHECK(ntOpenKey&&ntOpenFile&&ntSetFile&&ntClose,27);
 HANDLE token=nullptr;CHECK(OpenProcessToken(GetCurrentProcess(),TOKEN_QUERY,&token),28);DWORD bytes=0;GetTokenInformation(token,TokenUser,nullptr,0,&bytes);std::vector<BYTE> tokenInfo(bytes);CHECK(GetTokenInformation(token,TokenUser,tokenInfo.data(),bytes,&bytes),29);CloseHandle(token);LPWSTR sid=nullptr;CHECK(ConvertSidToStringSidW(reinterpret_cast<TOKEN_USER*>(tokenInfo.data())->User.Sid,&sid),30);
 std::wstring nativeKey=L"\\Registry\\User\\";nativeKey+=sid;nativeKey+=L"\\"+source;LocalFree(sid);UNICODE_STRING keyName{};keyName.Buffer=&nativeKey[0];keyName.Length=static_cast<USHORT>(nativeKey.size()*2);keyName.MaximumLength=keyName.Length;OBJECT_ATTRIBUTES keyAttr{};keyAttr.Length=sizeof keyAttr;keyAttr.ObjectName=&keyName;keyAttr.Attributes=OBJ_CASE_INSENSITIVE;HANDLE rawKey=nullptr;CHECK(ntOpenKey(&rawKey,KEY_ALL_ACCESS,&keyAttr)>=0,31);n=sizeof buffer;CHECK(RegQueryValueExA(static_cast<HKEY>(rawKey),"UserPwd",nullptr,&t,reinterpret_cast<BYTE*>(buffer),&n)==ERROR_ACCESS_DENIED,32);CHECK(RegSetValueExA(static_cast<HKEY>(rawKey),"UserPwd",0,REG_SZ,reinterpret_cast<const BYTE*>(pass),sizeof pass)==ERROR_ACCESS_DENIED,72);CHECK(RegDeleteValueA(static_cast<HKEY>(rawKey),"UserPwd")==ERROR_ACCESS_DENIED,73);CHECK(ntClose(rawKey)>=0,33);
 CHECK(ntClose(readOnly)>=0,74);readOnly=nullptr;CHECK(RegOpenKeyExW(HKEY_CURRENT_USER,source.c_str(),0,KEY_READ,&readOnly)==0,75);n=sizeof shared;CHECK(RegQueryValueExW(readOnly,L"allowHDR",nullptr,&t,reinterpret_cast<BYTE*>(&shared),&n)==0&&shared==77,76);
 PWSTR low=nullptr;CHECK(SUCCEEDED(SHGetKnownFolderPath(FOLDERID_LocalAppDataLow,0,nullptr,&low))&&low,34);WCHAR cwd[32768];CHECK(GetCurrentDirectoryW(_countof(cwd),cwd)>0,35);std::wstring expected=std::wstring(cwd)+L"\\private-low";CHECK(!_wcsicmp(low,expected.c_str()),36);CoTaskMemFree(low);low=nullptr;CHECK(FAILED(SHGetKnownFolderPath(FOLDERID_LocalAppDataLow,KF_FLAG_DEFAULT_PATH,nullptr,&low))&&!low,37);
 CHECK(FAILED(SHGetKnownFolderPath(FOLDERID_LocalAppDataLow,KF_FLAG_CREATE,nullptr,&low))&&!low,77);
 PWSTR systemPath=nullptr;CHECK(SUCCEEDED(SHGetKnownFolderPath(FOLDERID_System,0,nullptr,&systemPath))&&systemPath,38);CoTaskMemFree(systemPath);
 std::wstring sourceFile=std::wstring(cwd)+L"\\source-data\\sample.dat";HANDLE file=CreateFileW(sourceFile.c_str(),GENERIC_READ,FILE_SHARE_READ,nullptr,OPEN_EXISTING,0,nullptr);CHECK(file==INVALID_HANDLE_VALUE&&GetLastError()==ERROR_ACCESS_DENIED,39);
 CHECK(!DeleteFileW(sourceFile.c_str())&&GetLastError()==ERROR_ACCESS_DENIED,40);
 std::wstring privateFile=expected+L"\\shadow-probe.dat";file=CreateFileW(privateFile.c_str(),GENERIC_READ|GENERIC_WRITE|DELETE,FILE_SHARE_READ|FILE_SHARE_WRITE|FILE_SHARE_DELETE,nullptr,CREATE_ALWAYS,FILE_ATTRIBUTE_NORMAL,nullptr);CHECK(file!=INVALID_HANDLE_VALUE,41);DWORD wrote=0;CHECK(WriteFile(file,pass,sizeof pass,&wrote,nullptr)&&wrote==sizeof pass,42);CHECK(SetFilePointer(file,0,nullptr,FILE_BEGIN)==0,59);char fileData[sizeof pass];DWORD got=0;CHECK(ReadFile(file,fileData,sizeof fileData,&got,nullptr)&&got==sizeof pass&&!memcmp(fileData,pass,sizeof pass),60);
 std::wstring target=L"\\??\\"+sourceFile;size_t length=offsetof(NameInfo,name)+target.size()*sizeof(WCHAR);std::vector<BYTE> storage(length);auto* rename=reinterpret_cast<NameInfo*>(storage.data());rename->flags=0;rename->root=nullptr;rename->size=static_cast<ULONG>(target.size()*2);memcpy(rename->name,target.data(),rename->size);IO_STATUS_BLOCK io{};
 CHECK(ntSetFile(file,&io,rename,static_cast<ULONG>(length),static_cast<FILE_INFORMATION_CLASS>(10))==static_cast<LONG>(0xC0000022L),43);
 CHECK(ntSetFile(file,&io,rename,static_cast<ULONG>(length),static_cast<FILE_INFORMATION_CLASS>(11))==static_cast<LONG>(0xC0000022L),44);
 HANDLE root=CreateFileW(cwd,FILE_READ_ATTRIBUTES,FILE_SHARE_READ|FILE_SHARE_WRITE|FILE_SHARE_DELETE,nullptr,OPEN_EXISTING,FILE_FLAG_BACKUP_SEMANTICS,nullptr);CHECK(root!=INVALID_HANDLE_VALUE,45);WCHAR relativeName[]=L"source-data\\sample.dat";UNICODE_STRING relative{};relative.Buffer=relativeName;relative.Length=static_cast<USHORT>(wcslen(relativeName)*2);relative.MaximumLength=relative.Length;OBJECT_ATTRIBUTES oa{};oa.Length=sizeof oa;oa.RootDirectory=root;oa.ObjectName=&relative;oa.Attributes=OBJ_CASE_INSENSITIVE;HANDLE denied=nullptr;CHECK(ntOpenFile(&denied,GENERIC_READ,&oa,&io,FILE_SHARE_READ,0)==static_cast<LONG>(0xC0000022L),46);CHECK(ntOpenFile(&denied,GENERIC_READ,&oa,&io,FILE_SHARE_READ,0x2000)==static_cast<LONG>(0xC0000022L),61);
 length=offsetof(NameInfo,name)+relative.Length;storage.resize(length);rename=reinterpret_cast<NameInfo*>(storage.data());rename->flags=0;rename->root=root;rename->size=relative.Length;memcpy(rename->name,relative.Buffer,relative.Length);CHECK(ntSetFile(file,&io,rename,static_cast<ULONG>(length),static_cast<FILE_INFORMATION_CLASS>(10))==static_cast<LONG>(0xC0000022L),62);
 WCHAR dotName[]=L"source-data\\..\\source-data\\sample.dat";relative.Buffer=dotName;relative.Length=static_cast<USHORT>(wcslen(dotName)*2);relative.MaximumLength=relative.Length;CHECK(ntOpenFile(&denied,GENERIC_READ,&oa,&io,FILE_SHARE_READ,0)==static_cast<LONG>(0xC0000022L),78);CloseHandle(file);CloseHandle(root);
 HANDLE pipe=CreateFileW(L"\\\\.\\pipe\\AGLocal-shadow-never-existing-9f3c",GENERIC_READ,0,nullptr,OPEN_EXISTING,0,nullptr);CHECK(pipe==INVALID_HANDLE_VALUE&&GetLastError()!=ERROR_ACCESS_DENIED,63);
 STARTUPINFOW si{};si.cb=sizeof si;PROCESS_INFORMATION pi{};WCHAR command[]=L"chrome.exe --user-data-dir=secret";CHECK(!CreateProcessW(nullptr,command,nullptr,nullptr,FALSE,0,nullptr,nullptr,&si,&pi)&&GetLastError()==ERROR_ACCESS_DENIED,47);
 CHECK(reinterpret_cast<INT_PTR>(ShellExecuteW(nullptr,L"open",L"https://example.invalid/?secret=private",nullptr,nullptr,SW_HIDE))==SE_ERR_ACCESSDENIED&&GetLastError()==ERROR_ACCESS_DENIED,48);
 SHELLEXECUTEINFOA shell{};shell.cbSize=sizeof shell;shell.fMask=SEE_MASK_FLAG_NO_UI;shell.lpFile="chrome.exe";CHECK(!ShellExecuteExA(&shell)&&GetLastError()==ERROR_ACCESS_DENIED,49);
 CHECK(reinterpret_cast<INT_PTR>(ShellExecuteA(nullptr,"open","https://example.invalid/?secret=private",nullptr,nullptr,SW_HIDE))==SE_ERR_ACCESSDENIED&&GetLastError()==ERROR_ACCESS_DENIED,64);
 SHELLEXECUTEINFOW shellW{};shellW.cbSize=sizeof shellW;shellW.fMask=SEE_MASK_FLAG_NO_UI;shellW.lpFile=L"chrome.exe";CHECK(!ShellExecuteExW(&shellW)&&GetLastError()==ERROR_ACCESS_DENIED,65);
 STARTUPINFOA sia{};sia.cb=sizeof sia;char commandA[]="chrome.exe --profile-directory=secret";CHECK(!CreateProcessA(nullptr,commandA,nullptr,nullptr,FALSE,0,nullptr,nullptr,&sia,&pi)&&GetLastError()==ERROR_ACCESS_DENIED,66);
 WCHAR commandUser[]=L"chrome.exe";CHECK(!CreateProcessAsUserW(nullptr,nullptr,commandUser,nullptr,nullptr,FALSE,0,nullptr,nullptr,&si,&pi)&&GetLastError()==ERROR_ACCESS_DENIED,67);
 std::wstring webProbe=std::wstring(cwd)+L"\\web-probe\\zf_cef.dll";
 if(GetFileAttributesW(webProbe.c_str())!=INVALID_FILE_ATTRIBUTES){
  CHECK(!LoadLibraryW(webProbe.c_str())&&GetLastError()==ERROR_MOD_NOT_FOUND,68);
  CHECK(!LoadLibraryExW(webProbe.c_str(),nullptr,0)&&GetLastError()==ERROR_MOD_NOT_FOUND,69);
  CHECK(GetFileAttributesW(L"web-library-executed.txt")==INVALID_FILE_ATTRIBUTES,70);
 }
 CHECK(RegCloseKey(first)==0&&RegCloseKey(second)==0&&RegCloseKey(readOnly)==0&&RegCloseKey(parentKey)==0,50);return 0;
}
