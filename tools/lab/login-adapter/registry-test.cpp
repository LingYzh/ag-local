#include "registry_view.h"
#include <windows.h>
#include <cstdio>
#include <string>
#include <vector>
#include <set>
#include <thread>
#include <atomic>

static void check(bool ok,const char* what){if(!ok){std::fprintf(stderr,"FAIL %s (%lu)\n",what,GetLastError());ExitProcess(1);}}
static void ok(RegistryResult r,const char* what){if(!r.handled||r.status!=ERROR_SUCCESS){std::fprintf(stderr,"FAIL %s handled=%d status=%ld\n",what,r.handled,r.status);ExitProcess(1);}}
static void eq(RegistryResult r,LSTATUS wanted,const char* what){if(!r.handled||r.status!=wanted){std::fprintf(stderr,"FAIL %s handled=%d status=%ld wanted=%ld\n",what,r.handled,r.status,wanted);ExitProcess(1);}}
static void put(HKEY h,LPCWSTR name,LPCWSTR value){check(RegSetValueExW(h,name,0,REG_SZ,reinterpret_cast<const BYTE*>(value),static_cast<DWORD>((wcslen(value)+1)*sizeof(WCHAR)))==0,"seed");}
static std::wstring read(HKEY h,LPCWSTR name){WCHAR data[128];DWORD n=sizeof data,t=0;check(RegQueryValueExW(h,name,nullptr,&t,reinterpret_cast<BYTE*>(data),&n)==0&&t==REG_SZ,"read");return data;}
int wmain(int argc,wchar_t** argv){
 check(argc==2,"guid required");std::wstring id=argv[1];check(id.size()==36,"guid size");for(size_t i=0;i<id.size();i++){wchar_t c=id[i];if(i==8||i==13||i==18||i==23)check(c==L'-',"guid separator");else check((c>=L'0'&&c<=L'9')||(c>=L'a'&&c<=L'f')||(c>=L'A'&&c<=L'F'),"guid hex");}
 std::wstring parent=L"Software\\AGLocalAdapterTests\\"+id,source=parent+L"\\source",priv=parent+L"\\private";
 HKEY src=nullptr,pr=nullptr;check(RegCreateKeyExW(HKEY_CURRENT_USER,source.c_str(),0,nullptr,0,KEY_ALL_ACCESS,nullptr,&src,nullptr)==0,"source create");check(RegCreateKeyExW(HKEY_CURRENT_USER,priv.c_str(),0,nullptr,0,KEY_ALL_ACCESS,nullptr,&pr,nullptr)==0,"private create");
 HKEY sourceChild=nullptr;check(RegCreateKeyExW(src,L"source-child",0,nullptr,0,KEY_ALL_ACCESS,nullptr,&sourceChild,nullptr)==0,"source child create");put(sourceChild,L"UserPwd",L"source-child-sentinel");RegCloseKey(sourceChild);
 put(src,L"UserPwd",L"source-password-sentinel");put(src,L"UserID_h123",L"source-id-sentinel");put(src,L"allowHDR",L"shared-original");put(src,L"source-only",L"never-visible");
 RegistryRealApi a{RegOpenKeyExW,RegCreateKeyExW,RegCloseKey,RegQueryValueExW,RegQueryValueExA,RegSetValueExW,RegSetValueExA,RegDeleteValueW,RegDeleteValueA,RegGetValueW,RegGetValueA,RegEnumValueW,RegEnumValueA,RegEnumKeyExW,RegEnumKeyExA,RegQueryInfoKeyW,RegQueryInfoKeyA,RegDeleteTreeW,RegDeleteTreeA,RegDeleteKeyW,RegDeleteKeyA};
 // A new Windows profile has no official key. Do not create it merely to
 // persist ordinary preferences; both shared and private values stay private.
 {
  std::wstring missing=parent+L"\\absent-source",backing=parent+L"\\absent-private";HKEY storage=nullptr,opened=nullptr,readonly=nullptr,unexpected=nullptr;
  check(RegCreateKeyExW(HKEY_CURRENT_USER,backing.c_str(),0,nullptr,0,KEY_ALL_ACCESS,nullptr,&storage,nullptr)==0,"absent private create");
  RegistryView absent;check(absent.Init(missing,backing,a)==0,"absent source init");
  ok(absent.OpenW(HKEY_CURRENT_USER,missing.c_str(),0,KEY_ALL_ACCESS,&opened),"absent source virtual open");
  ok(absent.OpenA(HKEY_CURRENT_USER,std::string(missing.begin(),missing.end()).c_str(),0,KEY_READ,&readonly),"absent source readonly open");
  const char value[]="local-preference";ok(absent.SetA(opened,"allowHDR",0,REG_SZ,reinterpret_cast<const BYTE*>(value),sizeof value),"absent source shared private set");
  eq(absent.SetA(readonly,"allowHDR",0,REG_SZ,reinterpret_cast<const BYTE*>(value),sizeof value),ERROR_ACCESS_DENIED,"absent source readonly shared denied");
  char data[128];DWORD size=sizeof data;ok(absent.GetA(HKEY_CURRENT_USER,std::string(missing.begin(),missing.end()).c_str(),"allowHDR",RRF_RT_REG_SZ,nullptr,data,&size),"absent source parent get");check(std::string(data)==value,"absent source get value");
  ok(absent.SetW(opened,L"UserID",0,REG_SZ,reinterpret_cast<const BYTE*>(L"local-id"),sizeof(L"local-id")),"absent source identity private");
  std::set<std::wstring> names;for(DWORD i=0;;i++){WCHAR name[128];DWORD n=_countof(name);auto r=absent.EnumValueW(opened,i,name,&n,nullptr,nullptr,nullptr,nullptr);if(r.status==ERROR_NO_MORE_ITEMS)break;ok(r,"absent source enum");names.insert(name);}
  check(names==std::set<std::wstring>{L"allowHDR",L"UserID"},"absent source all private entries visible");
  DWORD count=0;ok(absent.InfoA(opened,nullptr,nullptr,nullptr,nullptr,nullptr,nullptr,&count,nullptr,nullptr,nullptr,nullptr),"absent source info");check(count==2,"absent source value count");
  ok(absent.DeleteValueA(opened,"allowHDR"),"absent source shared delete");ok(absent.DeleteTreeW(opened,nullptr),"absent source tree clear");
  check(RegOpenKeyExW(HKEY_CURRENT_USER,missing.c_str(),0,KEY_READ,&unexpected)==ERROR_FILE_NOT_FOUND,"absent source never created");
  ok(absent.Close(opened),"absent source close");ok(absent.Close(readonly),"absent readonly close");RegCloseKey(storage);
 }
 RegistryView view;check(view.Init(source,priv,a)==0,"init");HKEY first=nullptr,second=nullptr,parentHandle=nullptr,ro=nullptr;
 check(RegOpenKeyExW(HKEY_CURRENT_USER,parent.c_str(),0,KEY_READ,&parentHandle)==0,"parent open");
 ok(view.OpenW(parentHandle,L"source",0,KEY_ALL_ACCESS,&first),"relative open");ok(view.OpenW(HKEY_CURRENT_USER,source.c_str(),0,KEY_ALL_ACCESS,&second),"independent open");
 HKEY noFallback=nullptr;eq(view.OpenW(first,L"source-child",0,KEY_READ,&noFallback),ERROR_FILE_NOT_FOUND,"no source child fallback");
 ok(view.OpenW(HKEY_CURRENT_USER,source.c_str(),0,KEY_READ,&ro),"readonly open");
 const char privateValue[]="private-password";ok(view.SetA(first,"UserPwd",0,REG_SZ,reinterpret_cast<const BYTE*>(privateValue),sizeof privateValue),"set login");
 eq(view.SetA(ro,"UserPwd",0,REG_SZ,reinterpret_cast<const BYTE*>(privateValue),sizeof privateValue),ERROR_ACCESS_DENIED,"readonly private set");
 eq(view.SetA(ro,"allowHDR",0,REG_SZ,reinterpret_cast<const BYTE*>(privateValue),sizeof privateValue),ERROR_ACCESS_DENIED,"readonly shared set");
 char buf[128];DWORD size=sizeof buf,type=0;ok(view.QueryA(second,"UserPwd",nullptr,&type,reinterpret_cast<BYTE*>(buf),&size),"query login A");check(std::string(buf)==privateValue,"private value");
 size=1;eq(view.QueryA(second,"UserPwd",nullptr,&type,reinterpret_cast<BYTE*>(buf),&size),ERROR_MORE_DATA,"short buffer");check(size==sizeof privateValue,"required size");
 size=0;ok(view.QueryA(second,"UserPwd",nullptr,&type,nullptr,&size),"size query");check(size==sizeof privateValue,"size result");
 size=sizeof buf;eq(view.QueryA(second,"UserID_h123",nullptr,&type,reinterpret_cast<BYTE*>(buf),&size),ERROR_FILE_NOT_FOUND,"no source login fallback");
 WCHAR idValue[]=L"local-id";ok(view.SetW(first,L"UserID_h123",0,REG_SZ,reinterpret_cast<BYTE*>(idValue),sizeof idValue),"set hashed identity");
 WCHAR tinyW[1];size=sizeof tinyW;eq(view.QueryW(second,L"UserID_h123",nullptr,&type,reinterpret_cast<BYTE*>(tinyW),&size),ERROR_MORE_DATA,"short buffer W");check(size==sizeof idValue,"required size W");size=0;ok(view.QueryW(second,L"UserID_h123",nullptr,&type,nullptr,&size),"size query W");check(size==sizeof idValue,"size result W");
 size=sizeof buf;eq(view.QueryA(first,"source-only",nullptr,&type,reinterpret_cast<BYTE*>(buf),&size),ERROR_FILE_NOT_FOUND,"unknown private");
 const char unknown[]="private-unknown";ok(view.SetA(first,"unknown-dynamic",0,REG_SZ,reinterpret_cast<const BYTE*>(unknown),sizeof unknown),"set unknown");
 const char pref[]="shared-changed";ok(view.SetA(first,"allowHDR",0,REG_SZ,reinterpret_cast<const BYTE*>(pref),sizeof pref),"set shared");check(read(src,L"allowHDR")==L"shared-changed","shared source changed");
 size=sizeof buf;ok(view.GetA(second,nullptr,"allowHDR",RRF_RT_REG_SZ,&type,buf,&size),"get shared");check(std::string(buf)==pref,"shared get");
 size=sizeof buf;eq(view.GetA(second,nullptr,"allowHDR",RRF_RT_REG_SZ|RRF_ZEROONFAILURE,&type,buf,&size),ERROR_NOT_SUPPORTED,"zero-on-failure explicitly rejected");
 HKEY unsupported=nullptr;eq(view.OpenW(HKEY_CURRENT_USER,source.c_str(),0,KEY_READ|KEY_WOW64_32KEY,&unsupported),ERROR_NOT_SUPPORTED,"32-bit view explicitly rejected");
 size=sizeof buf;eq(view.GetA(parentHandle,"source","source-only",RRF_RT_ANY,&type,buf,&size),ERROR_FILE_NOT_FOUND,"parent get private only");
 size=sizeof buf;ok(view.GetA(parentHandle,"source","allowHDR",RRF_RT_REG_SZ,&type,buf,&size),"parent get shared");check(std::string(buf)==pref,"parent shared data");
 std::set<std::wstring> names;for(DWORD i=0;;i++){WCHAR n[128];DWORD z=_countof(n);auto r=view.EnumValueW(first,i,n,&z,nullptr,nullptr,nullptr,nullptr);if(r.handled&&r.status==ERROR_NO_MORE_ITEMS)break;ok(r,"enum values W");names.insert(n);}
 check(names==std::set<std::wstring>{L"UserPwd",L"UserID_h123",L"allowHDR",L"unknown-dynamic"},"merged value names");
 DWORD count=0,maxName=0,maxData=0;ok(view.InfoW(first,nullptr,nullptr,nullptr,nullptr,nullptr,nullptr,&count,&maxName,&maxData,nullptr,nullptr),"info W");check(count==names.size()&&maxName>=wcslen(L"unknown-dynamic")&&maxData>0,"info count");
 count=maxName=maxData=0;ok(view.InfoA(first,nullptr,nullptr,nullptr,nullptr,nullptr,nullptr,&count,&maxName,&maxData,nullptr,nullptr),"info A");check(count==names.size()&&maxData>0,"info A count");
 std::set<std::string> namesA;for(DWORD i=0;;i++){char n[128];DWORD z=_countof(n);auto r=view.EnumValueA(first,i,n,&z,nullptr,nullptr,nullptr,nullptr);if(r.handled&&r.status==ERROR_NO_MORE_ITEMS)break;ok(r,"enum values A");namesA.insert(n);}check(namesA.size()==names.size()&&!namesA.count("source-only"),"enum A filtered");
 char tiny[1];DWORD tinyLen=1;eq(view.EnumValueA(first,0,tiny,&tinyLen,nullptr,nullptr,nullptr,nullptr),ERROR_MORE_DATA,"enum short buffer");
 std::atomic<bool> concurrent{true};std::vector<std::thread> workers;for(int i=0;i<4;i++)workers.emplace_back([&]{for(int j=0;j<50;j++){char v[128];DWORD z=sizeof v;auto r=view.QueryA(first,"allowHDR",nullptr,nullptr,reinterpret_cast<BYTE*>(v),&z);if(!r.handled||r.status!=ERROR_SUCCESS||std::string(v)!=pref)concurrent=false;}});for(auto& w:workers)w.join();check(concurrent,"concurrent shared queries");
 HKEY child=nullptr;ok(view.CreateA(first,"child",0,nullptr,0,KEY_ALL_ACCESS,nullptr,&child,nullptr),"create child A");ok(view.SetW(child,L"UserPwd",0,REG_SZ,reinterpret_cast<const BYTE*>(idValue),sizeof idValue),"child set");ok(view.Close(child),"close child");ok(view.OpenA(first,"child",0,KEY_READ,&child),"open child A");size=sizeof buf;ok(view.QueryA(child,"UserPwd",nullptr,&type,reinterpret_cast<BYTE*>(buf),&size),"child private query");ok(view.Close(child),"close child A");
 char childName[128];DWORD childLength=_countof(childName);ok(view.EnumKeyA(first,0,childName,&childLength,nullptr,nullptr,nullptr,nullptr),"enum child A");check(std::string(childName)=="child","child enum A");
 ok(view.DeleteValueA(first,"UserPwd"),"delete login");ok(view.DeleteValueW(first,L"UserID_h123"),"delete hashed login");size=sizeof tinyW;eq(view.QueryW(first,L"UserID_h123",nullptr,&type,reinterpret_cast<BYTE*>(tinyW),&size),ERROR_FILE_NOT_FOUND,"missing W");check(read(src,L"UserPwd")==L"source-password-sentinel"&&read(src,L"UserID_h123")==L"source-id-sentinel","source untouched");
 eq(view.DeleteKeyW(parentHandle,L"source"),ERROR_ACCESS_DENIED,"deny root delete");eq(view.DeleteTreeW(parentHandle,L"source"),ERROR_ACCESS_DENIED,"readonly parent cleanup denied");ok(view.DeleteTreeW(first,nullptr),"delete private tree");check(read(src,L"UserPwd")==L"source-password-sentinel"&&read(src,L"allowHDR")==L"shared-changed","cleanup source untouched");
 ok(view.SetA(first,"unknown-dynamic",0,REG_SZ,reinterpret_cast<const BYTE*>(unknown),sizeof unknown),"reseed private");HKEY writeParent=nullptr;check(RegOpenKeyExW(HKEY_CURRENT_USER,parent.c_str(),0,KEY_ALL_ACCESS,&writeParent)==0,"writable parent");ok(view.DeleteTreeA(writeParent,"source"),"parent relative private cleanup");size=sizeof buf;eq(view.QueryA(first,"unknown-dynamic",nullptr,nullptr,reinterpret_cast<BYTE*>(buf),&size),ERROR_FILE_NOT_FOUND,"parent cleanup deleted private");check(read(src,L"UserPwd")==L"source-password-sentinel"&&read(src,L"allowHDR")==L"shared-changed","parent cleanup source untouched");RegCloseKey(writeParent);
 ok(view.Close(first),"close first");ok(view.Close(second),"close second");ok(view.Close(ro),"close ro");
 for(int i=0;i<100;i++){HKEY again=nullptr;ok(view.OpenW(HKEY_CURRENT_USER,source.c_str(),0,KEY_READ,&again),"reopen");ok(view.Close(again),"close reopened");}
 HKEY nativeClosed=nullptr;ok(view.OpenW(HKEY_CURRENT_USER,source.c_str(),0,KEY_READ,&nativeClosed),"native-close open");using NtCloseFn=LONG(NTAPI*)(HANDLE);auto ntClose=reinterpret_cast<NtCloseFn>(GetProcAddress(GetModuleHandleW(L"ntdll.dll"),"NtClose"));check(ntClose&&ntClose(nativeClosed)>=0,"native-close");view.ForgetClosedHandle(nativeClosed);HKEY unrelated=nullptr;check(RegOpenKeyExW(HKEY_CURRENT_USER,L"Software",0,KEY_READ,&unrelated)==0,"unrelated open");DWORD ignored=0;check(!view.QueryW(unrelated,L"x",nullptr,nullptr,nullptr,&ignored).handled,"unrelated handle not captured");RegCloseKey(unrelated);
 check(!view.Close(parentHandle).handled,"unknown handle");check(RegOpenKeyExW(src,L"source-child",0,KEY_READ,&sourceChild)==0&&read(sourceChild,L"UserPwd")==L"source-child-sentinel","source child untouched");RegCloseKey(sourceChild);RegCloseKey(parentHandle);RegCloseKey(pr);RegCloseKey(src);
 std::puts("registry view synthetic passed");return 0;
}
