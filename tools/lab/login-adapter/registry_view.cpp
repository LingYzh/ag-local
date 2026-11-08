#include "registry_view.h"
#include "policy.generated.h"
#include <sddl.h>
#include <winternl.h>
#include <unordered_map>
#include <mutex>
#include <vector>
#include <algorithm>

// The host must set its thread-local hook bypass around every call into this
// module: an original Win32 trampoline can itself call another hooked API.
namespace {
using NtQueryKeyFn=LONG(NTAPI*)(HANDLE,int,PVOID,ULONG,PULONG);
using NtQueryObjectFn=LONG(NTAPI*)(HANDLE,int,PVOID,ULONG,PULONG);
struct ObjBasic {ULONG Attributes;ACCESS_MASK GrantedAccess;ULONG rest[12];};
struct Ctx {std::wstring path;REGSAM requested;ACCESS_MASK granted;bool root;};
RegistryResult yes(LSTATUS s){return {true,s};} RegistryResult no(){return {false,ERROR_SUCCESS};}
bool inside(const std::wstring& p,const std::wstring& root){return p.size()>=root.size()&&!_wcsnicmp(p.c_str(),root.c_str(),root.size())&&(p.size()==root.size()||p[root.size()]==L'\\');}
bool validPath(const std::wstring& p){return !p.empty()&&p.front()!=L'\\'&&p.back()!=L'\\'&&p.find(L"\\\\")==std::wstring::npos&&p.find(L'/')==std::wstring::npos;}
bool widen(LPCSTR s,std::wstring& out){if(!s){out.clear();return true;}int n=MultiByteToWideChar(CP_ACP,0,s,-1,nullptr,0);if(!n)return false;std::vector<WCHAR> b(n);if(!MultiByteToWideChar(CP_ACP,0,s,-1,b.data(),n))return false;out=b.data();return true;}
bool shared(LPCSTR s){std::wstring v;return widen(s,v)&&IsSharedPref(v.c_str());}
bool shared(LPCWSTR s){return IsSharedPref(s);}
std::wstring sidPath(){HANDLE t=nullptr;if(!OpenProcessToken(GetCurrentProcess(),TOKEN_QUERY,&t))return {};DWORD n=0;GetTokenInformation(t,TokenUser,nullptr,0,&n);std::vector<BYTE> b(n);LPWSTR s=nullptr;bool ok=n&&GetTokenInformation(t,TokenUser,b.data(),n,&n)&&ConvertSidToStringSidW(reinterpret_cast<TOKEN_USER*>(b.data())->User.Sid,&s);std::wstring p;if(ok){p=L"\\REGISTRY\\USER\\";p+=s;}if(s)LocalFree(s);CloseHandle(t);return p;}
}
struct RegistryView::Impl {
 RegistryRealApi a{};std::wstring source,priv,userNt,sourceNt,privateNt;NtQueryKeyFn query=nullptr;NtQueryObjectFn object=nullptr;std::recursive_mutex mutex;std::unordered_map<HKEY,Ctx> handles;bool ready=false,sourcePresent=false;
 bool keyPath(HKEY h,std::wstring& out){if(h==HKEY_CURRENT_USER){out=userNt;return true;}BYTE b[32768];ULONG got=0;if(!h||query(h,3,b,sizeof b,&got)<0)return false;struct N{ULONG len;WCHAR str[1];};auto* v=reinterpret_cast<N*>(b);if((v->len&1)||v->len>sizeof b-sizeof(ULONG))return false;out.assign(v->str,v->len/2);return true;}
 bool granted(HKEY h,ACCESS_MASK& mask){ObjBasic b{};ULONG n=0;if(object(h,0,&b,sizeof b,&n)<0)return false;mask=b.GrantedAccess;return true;}
 Ctx* context(HKEY h){auto it=handles.find(h);if(it==handles.end())return nullptr;std::wstring p;ACCESS_MASK g=0;if(!keyPath(h,p)||_wcsicmp(p.c_str(),it->second.path.c_str())||!granted(h,g)||g!=it->second.granted){handles.erase(it);return nullptr;}return &it->second;}
 bool locate(HKEY h,LPCWSTR sub,std::wstring& suffix){std::wstring p;if(auto* c=context(h)){p=sourceNt;if(!c->root)p+=c->path.substr(privateNt.size());}else if(!keyPath(h,p))return false;if(sub&&*sub){if(p.back()!=L'\\')p+=L'\\';p+=sub;}if(!inside(p,sourceNt))return false;suffix=p.substr(sourceNt.size());return true;}
 LSTATUS map(HKEY h,LPCWSTR sub,DWORD reserved,REGSAM sam,PHKEY out,bool create,LPWSTR cls,DWORD options,LPSECURITY_ATTRIBUTES sa,LPDWORD disposition){
  // The 32-bit redirected registry view and registry links need separate
  // namespace resolution; reject them until explicitly implemented.
  if((sam&MAXIMUM_ALLOWED)||(sam&KEY_WOW64_32KEY)||(create&&(options&~REG_OPTION_VOLATILE))||(!create&&reserved))return ERROR_NOT_SUPPORTED;
  std::wstring suffix;if(!locate(h,sub,suffix))return ERROR_INVALID_FUNCTION;
  std::wstring dest=priv+suffix;HKEY result=nullptr;LSTATUS s=create?a.createW(HKEY_CURRENT_USER,dest.c_str(),reserved,cls,options,sam,sa,&result,disposition):a.openW(HKEY_CURRENT_USER,dest.c_str(),reserved,sam,&result);
  if(s!=ERROR_SUCCESS)return s;ACCESS_MASK g=0;std::wstring p;if(!granted(result,g)||!keyPath(result,p)){a.close(result);return ERROR_INVALID_HANDLE;}
  handles[result]={p,sam,g,suffix.empty()};*out=result;return ERROR_SUCCESS;
 }
 LSTATUS sourceOpen(Ctx& c,REGSAM permission,HKEY* out){if(!(c.granted&permission))return ERROR_ACCESS_DENIED;return a.openW(HKEY_CURRENT_USER,source.c_str(),0,permission|(c.requested&(KEY_WOW64_32KEY|KEY_WOW64_64KEY)),out);}
 template<class F> LSTATUS withSource(Ctx& c,REGSAM permission,F f){HKEY h=nullptr;LSTATUS s=sourceOpen(c,permission,&h);if(s!=ERROR_SUCCESS)return s;s=f(h);a.close(h);return s;}
 struct Entry {bool source;DWORD index;};
 LSTATUS entries(HKEY h,Ctx& c,std::vector<Entry>& list){
  if(!(c.granted&KEY_QUERY_VALUE))return ERROR_ACCESS_DENIED;
  auto add=[&](HKEY key,bool src)->LSTATUS{for(DWORD i=0;;++i){WCHAR name[16384];DWORD n=_countof(name);LSTATUS s=a.enumW(key,i,name,&n,nullptr,nullptr,nullptr,nullptr);if(s==ERROR_NO_MORE_ITEMS)return ERROR_SUCCESS;if(s!=ERROR_SUCCESS)return s;bool sh=IsSharedPref(name);if(!c.root||!sourcePresent||sh==src)list.push_back({src,i});}};
  LSTATUS s=add(h,false);if(s!=ERROR_SUCCESS||!c.root)return s;
  return sourcePresent?withSource(c,KEY_QUERY_VALUE,[&](HKEY src){return add(src,true);}):ERROR_SUCCESS;
 }
};
RegistryView::RegistryView():impl(new Impl){} RegistryView::~RegistryView()=default;
LSTATUS RegistryView::Init(const std::wstring& s,const std::wstring& p,const RegistryRealApi& a){auto& x=*impl;std::lock_guard<std::recursive_mutex> l(x.mutex);if(x.ready||!validPath(s)||!validPath(p)||inside(s,p)||inside(p,s))return ERROR_INVALID_PARAMETER;
 if(!a.openW||!a.createW||!a.close||!a.queryW||!a.queryA||!a.setW||!a.setA||!a.deleteW||!a.deleteA||!a.getW||!a.getA||!a.enumW||!a.enumA||!a.enumKeyW||!a.enumKeyA||!a.infoW||!a.infoA||!a.deleteTreeW||!a.deleteTreeA||!a.deleteKeyW||!a.deleteKeyA)return ERROR_INVALID_PARAMETER;
 HMODULE nt=GetModuleHandleW(L"ntdll.dll");x.query=reinterpret_cast<NtQueryKeyFn>(GetProcAddress(nt,"NtQueryKey"));x.object=reinterpret_cast<NtQueryObjectFn>(GetProcAddress(nt,"NtQueryObject"));x.userNt=sidPath();if(!x.query||!x.object||x.userNt.empty())return ERROR_INVALID_FUNCTION;
 // An untouched Windows profile need not have an official game key. Keep its
 // ordinary preferences private for this run instead of creating that key.
 HKEY sourceKey=nullptr;LSTATUS sourceStatus=a.openW(HKEY_CURRENT_USER,s.c_str(),0,KEY_QUERY_VALUE,&sourceKey);
 if(sourceStatus==ERROR_SUCCESS){x.sourcePresent=true;a.close(sourceKey);}
 else if(sourceStatus!=ERROR_FILE_NOT_FOUND&&sourceStatus!=ERROR_PATH_NOT_FOUND)return sourceStatus;
 x.source=s;x.priv=p;x.sourceNt=x.userNt+L"\\"+s;x.privateNt=x.userNt+L"\\"+p;x.a=a;x.ready=true;return ERROR_SUCCESS;}
RegistryResult RegistryView::OpenW(HKEY h,LPCWSTR sub,DWORD o,REGSAM sam,PHKEY out){auto& x=*impl;std::lock_guard<std::recursive_mutex> l(x.mutex);std::wstring suffix;if(!x.ready||!x.locate(h,sub,suffix))return no();if(!out)return yes(ERROR_INVALID_PARAMETER);return yes(x.map(h,sub,o,sam,out,false,nullptr,0,nullptr,nullptr));}
RegistryResult RegistryView::OpenA(HKEY h,LPCSTR sub,DWORD o,REGSAM sam,PHKEY out){std::wstring s;if(!widen(sub,s))return yes(ERROR_NO_UNICODE_TRANSLATION);return OpenW(h,sub?s.c_str():nullptr,o,sam,out);}
RegistryResult RegistryView::CreateW(HKEY h,LPCWSTR sub,DWORD r,LPWSTR cls,DWORD o,REGSAM sam,LPSECURITY_ATTRIBUTES sa,PHKEY out,LPDWORD d){auto& x=*impl;std::lock_guard<std::recursive_mutex> l(x.mutex);std::wstring suffix;if(!x.ready||!x.locate(h,sub,suffix))return no();if(!out)return yes(ERROR_INVALID_PARAMETER);return yes(x.map(h,sub,r,sam,out,true,cls,o,sa,d));}
RegistryResult RegistryView::CreateA(HKEY h,LPCSTR sub,DWORD r,LPSTR cls,DWORD o,REGSAM sam,LPSECURITY_ATTRIBUTES sa,PHKEY out,LPDWORD d){std::wstring s,c;if(!widen(sub,s)||!widen(cls,c))return yes(ERROR_NO_UNICODE_TRANSLATION);return CreateW(h,sub?s.c_str():nullptr,r,cls?&c[0]:nullptr,o,sam,sa,out,d);}
#define CTX auto& x=*impl;std::lock_guard<std::recursive_mutex> l(x.mutex);auto* c=x.context(h);if(!c)return no()
#define ROUTE(perm,expression) if(c->root&&shared(n)&&x.sourcePresent)return yes(x.withSource(*c,perm,[&](HKEY source){return (expression);}));
RegistryResult RegistryView::QueryW(HKEY h,LPCWSTR n,LPDWORD r,LPDWORD t,LPBYTE d,LPDWORD z){CTX;ROUTE(KEY_QUERY_VALUE,x.a.queryW(source,n,r,t,d,z));return yes(x.a.queryW(h,n,r,t,d,z));}
RegistryResult RegistryView::QueryA(HKEY h,LPCSTR n,LPDWORD r,LPDWORD t,LPBYTE d,LPDWORD z){CTX;ROUTE(KEY_QUERY_VALUE,x.a.queryA(source,n,r,t,d,z));return yes(x.a.queryA(h,n,r,t,d,z));}
RegistryResult RegistryView::SetW(HKEY h,LPCWSTR n,DWORD r,DWORD t,const BYTE* d,DWORD z){CTX;ROUTE(KEY_SET_VALUE,x.a.setW(source,n,r,t,d,z));return yes(x.a.setW(h,n,r,t,d,z));}
RegistryResult RegistryView::SetA(HKEY h,LPCSTR n,DWORD r,DWORD t,const BYTE* d,DWORD z){CTX;ROUTE(KEY_SET_VALUE,x.a.setA(source,n,r,t,d,z));return yes(x.a.setA(h,n,r,t,d,z));}
RegistryResult RegistryView::DeleteValueW(HKEY h,LPCWSTR n){CTX;ROUTE(KEY_SET_VALUE,x.a.deleteW(source,n));return yes(x.a.deleteW(h,n));}
RegistryResult RegistryView::DeleteValueA(HKEY h,LPCSTR n){CTX;ROUTE(KEY_SET_VALUE,x.a.deleteA(source,n));return yes(x.a.deleteA(h,n));}
RegistryResult RegistryView::GetW(HKEY h,LPCWSTR sub,LPCWSTR n,DWORD f,LPDWORD t,PVOID d,LPDWORD z){auto& x=*impl;std::lock_guard<std::recursive_mutex> l(x.mutex);auto* c=x.context(h);
 if(c&&(f&(RRF_SUBKEY_WOW6432KEY|RRF_ZEROONFAILURE)))return yes(ERROR_NOT_SUPPORTED);
 if(c){if((!sub||!*sub)&&c->root&&shared(n)&&x.sourcePresent)return yes(x.withSource(*c,KEY_QUERY_VALUE,[&](HKEY source){return x.a.getW(source,sub,n,f,t,d,z);}));return yes(x.a.getW(h,sub,n,f,t,d,z));}
 std::wstring suffix;if(!x.ready||!x.locate(h,sub,suffix))return no();if(f&(RRF_SUBKEY_WOW6432KEY|RRF_ZEROONFAILURE))return yes(ERROR_NOT_SUPPORTED);
 HKEY mapped=nullptr;LSTATUS s=x.map(h,sub,0,KEY_QUERY_VALUE|((f&RRF_SUBKEY_WOW6464KEY)?KEY_WOW64_64KEY:0),&mapped,false,nullptr,0,nullptr,nullptr);if(s!=ERROR_SUCCESS)return yes(s);
 auto* mappedContext=x.context(mapped);if(!mappedContext){x.a.close(mapped);return yes(ERROR_INVALID_HANDLE);}
 if(mappedContext->root&&shared(n)&&x.sourcePresent)s=x.withSource(*mappedContext,KEY_QUERY_VALUE,[&](HKEY source){return x.a.getW(source,nullptr,n,f,t,d,z);});else s=x.a.getW(mapped,nullptr,n,f,t,d,z);
 x.a.close(mapped);x.handles.erase(mapped);return yes(s);}
RegistryResult RegistryView::GetA(HKEY h,LPCSTR sub,LPCSTR n,DWORD f,LPDWORD t,PVOID d,LPDWORD z){auto& x=*impl;std::lock_guard<std::recursive_mutex> l(x.mutex);auto* c=x.context(h);
 if(c&&(f&(RRF_SUBKEY_WOW6432KEY|RRF_ZEROONFAILURE)))return yes(ERROR_NOT_SUPPORTED);
 if(c){if((!sub||!*sub)&&c->root&&shared(n)&&x.sourcePresent)return yes(x.withSource(*c,KEY_QUERY_VALUE,[&](HKEY source){return x.a.getA(source,sub,n,f,t,d,z);}));return yes(x.a.getA(h,sub,n,f,t,d,z));}
 std::wstring wide;if(!widen(sub,wide))return yes(ERROR_NO_UNICODE_TRANSLATION);std::wstring suffix;if(!x.ready||!x.locate(h,sub?wide.c_str():nullptr,suffix))return no();if(f&(RRF_SUBKEY_WOW6432KEY|RRF_ZEROONFAILURE))return yes(ERROR_NOT_SUPPORTED);
 HKEY mapped=nullptr;LSTATUS s=x.map(h,sub?wide.c_str():nullptr,0,KEY_QUERY_VALUE|((f&RRF_SUBKEY_WOW6464KEY)?KEY_WOW64_64KEY:0),&mapped,false,nullptr,0,nullptr,nullptr);if(s!=ERROR_SUCCESS)return yes(s);
 auto* mappedContext=x.context(mapped);if(!mappedContext){x.a.close(mapped);return yes(ERROR_INVALID_HANDLE);}
 if(mappedContext->root&&shared(n)&&x.sourcePresent)s=x.withSource(*mappedContext,KEY_QUERY_VALUE,[&](HKEY source){return x.a.getA(source,nullptr,n,f,t,d,z);});else s=x.a.getA(mapped,nullptr,n,f,t,d,z);
 x.a.close(mapped);x.handles.erase(mapped);return yes(s);}
#undef ROUTE
RegistryResult RegistryView::EnumValueW(HKEY h,DWORD i,LPWSTR n,LPDWORD z,LPDWORD r,LPDWORD t,LPBYTE d,LPDWORD bytes){CTX;std::vector<Impl::Entry> list;LSTATUS s=x.entries(h,*c,list);if(s!=ERROR_SUCCESS)return yes(s);if(i>=list.size())return yes(ERROR_NO_MORE_ITEMS);auto e=list[i];if(e.source)return yes(x.withSource(*c,KEY_QUERY_VALUE,[&](HKEY source){return x.a.enumW(source,e.index,n,z,r,t,d,bytes);}));return yes(x.a.enumW(h,e.index,n,z,r,t,d,bytes));}
RegistryResult RegistryView::EnumValueA(HKEY h,DWORD i,LPSTR n,LPDWORD z,LPDWORD r,LPDWORD t,LPBYTE d,LPDWORD bytes){CTX;std::vector<Impl::Entry> list;LSTATUS s=x.entries(h,*c,list);if(s!=ERROR_SUCCESS)return yes(s);if(i>=list.size())return yes(ERROR_NO_MORE_ITEMS);auto e=list[i];if(e.source)return yes(x.withSource(*c,KEY_QUERY_VALUE,[&](HKEY source){return x.a.enumA(source,e.index,n,z,r,t,d,bytes);}));return yes(x.a.enumA(h,e.index,n,z,r,t,d,bytes));}
RegistryResult RegistryView::EnumKeyW(HKEY h,DWORD i,LPWSTR n,LPDWORD z,LPDWORD r,LPWSTR cls,LPDWORD cs,PFILETIME ft){CTX;return yes(x.a.enumKeyW(h,i,n,z,r,cls,cs,ft));}
RegistryResult RegistryView::EnumKeyA(HKEY h,DWORD i,LPSTR n,LPDWORD z,LPDWORD r,LPSTR cls,LPDWORD cs,PFILETIME ft){CTX;return yes(x.a.enumKeyA(h,i,n,z,r,cls,cs,ft));}
RegistryResult RegistryView::InfoW(HKEY h,LPWSTR cls,LPDWORD cl,LPDWORD r,LPDWORD sub,LPDWORD maxSub,LPDWORD maxClass,LPDWORD values,LPDWORD maxName,LPDWORD maxData,LPDWORD sec,PFILETIME time){CTX;
 DWORD count=0,mn=0,md=0;LSTATUS s=x.a.infoW(h,cls,cl,r,sub,maxSub,maxClass,&count,&mn,&md,sec,time);if(s!=ERROR_SUCCESS)return yes(s);
 std::vector<Impl::Entry> entries;s=x.entries(h,*c,entries);if(s!=ERROR_SUCCESS)return yes(s);mn=md=0;
 for(auto e:entries){WCHAR name[16384];DWORD length=_countof(name),data=0;auto get=[&](HKEY k){return x.a.enumW(k,e.index,name,&length,nullptr,nullptr,nullptr,&data);};s=e.source?x.withSource(*c,KEY_QUERY_VALUE,get):get(h);if(s!=ERROR_SUCCESS)return yes(s);mn=(std::max)(mn,length);md=(std::max)(md,data);}
 if(values)*values=static_cast<DWORD>(entries.size());if(maxName)*maxName=mn;if(maxData)*maxData=md;return yes(ERROR_SUCCESS);}
RegistryResult RegistryView::InfoA(HKEY h,LPSTR cls,LPDWORD cl,LPDWORD r,LPDWORD sub,LPDWORD maxSub,LPDWORD maxClass,LPDWORD values,LPDWORD maxName,LPDWORD maxData,LPDWORD sec,PFILETIME time){CTX;
 DWORD count=0,mn=0,md=0;LSTATUS s=x.a.infoA(h,cls,cl,r,sub,maxSub,maxClass,&count,&mn,&md,sec,time);if(s!=ERROR_SUCCESS)return yes(s);
 std::vector<Impl::Entry> entries;s=x.entries(h,*c,entries);if(s!=ERROR_SUCCESS)return yes(s);mn=md=0;
 for(auto e:entries){CHAR name[32768];DWORD length=_countof(name),data=0;auto get=[&](HKEY k){return x.a.enumA(k,e.index,name,&length,nullptr,nullptr,nullptr,&data);};s=e.source?x.withSource(*c,KEY_QUERY_VALUE,get):get(h);if(s!=ERROR_SUCCESS)return yes(s);mn=(std::max)(mn,length);md=(std::max)(md,data);}
 if(values)*values=static_cast<DWORD>(entries.size());if(maxName)*maxName=mn;if(maxData)*maxData=md;return yes(ERROR_SUCCESS);}
RegistryResult RegistryView::DeleteTreeW(HKEY h,LPCWSTR sub){auto& x=*impl;std::lock_guard<std::recursive_mutex> l(x.mutex);if(auto* c=x.context(h))return yes(x.a.deleteTreeW(h,sub));std::wstring suffix;if(!x.ready||!x.locate(h,sub,suffix))return no();ACCESS_MASK granted=0;if(h!=HKEY_CURRENT_USER&&(!x.granted(h,granted)||(granted&(DELETE|KEY_ENUMERATE_SUB_KEYS|KEY_QUERY_VALUE|KEY_SET_VALUE))!=(DELETE|KEY_ENUMERATE_SUB_KEYS|KEY_QUERY_VALUE|KEY_SET_VALUE)))return yes(ERROR_ACCESS_DENIED);HKEY priv=nullptr;LSTATUS s=x.a.openW(HKEY_CURRENT_USER,x.priv.c_str(),0,KEY_READ|KEY_WRITE|DELETE,&priv);if(s!=ERROR_SUCCESS)return yes(s);s=x.a.deleteTreeW(priv,suffix.empty()?nullptr:suffix.c_str()+1);x.a.close(priv);return yes(s);}
RegistryResult RegistryView::DeleteTreeA(HKEY h,LPCSTR sub){auto& x=*impl;std::lock_guard<std::recursive_mutex> l(x.mutex);if(x.context(h))return yes(x.a.deleteTreeA(h,sub));std::wstring w;if(!widen(sub,w))return yes(ERROR_NO_UNICODE_TRANSLATION);return DeleteTreeW(h,sub?w.c_str():nullptr);}
RegistryResult RegistryView::DeleteKeyW(HKEY h,LPCWSTR sub){auto& x=*impl;std::lock_guard<std::recursive_mutex> l(x.mutex);auto* c=x.context(h);if(c){if(!sub||!*sub)return yes(ERROR_ACCESS_DENIED);return yes(x.a.deleteKeyW(h,sub));}std::wstring suffix;if(!x.ready||!x.locate(h,sub,suffix))return no();if(suffix.empty())return yes(ERROR_ACCESS_DENIED);ACCESS_MASK granted=0;if(h!=HKEY_CURRENT_USER&&(!x.granted(h,granted)||!(granted&DELETE)))return yes(ERROR_ACCESS_DENIED);HKEY priv=nullptr;LSTATUS s=x.a.openW(HKEY_CURRENT_USER,x.priv.c_str(),0,DELETE|KEY_ENUMERATE_SUB_KEYS,&priv);if(s!=ERROR_SUCCESS)return yes(s);s=x.a.deleteKeyW(priv,suffix.c_str()+1);x.a.close(priv);return yes(s);}
RegistryResult RegistryView::DeleteKeyA(HKEY h,LPCSTR sub){auto& x=*impl;std::lock_guard<std::recursive_mutex> l(x.mutex);if(auto* c=x.context(h)){if(!sub||!*sub)return yes(ERROR_ACCESS_DENIED);return yes(x.a.deleteKeyA(h,sub));}std::wstring w;if(!widen(sub,w))return yes(ERROR_NO_UNICODE_TRANSLATION);return DeleteKeyW(h,sub?w.c_str():nullptr);}
RegistryResult RegistryView::Close(HKEY h){auto& x=*impl;std::lock_guard<std::recursive_mutex> l(x.mutex);if(!x.context(h))return no();LSTATUS s=x.a.close(h);if(s==ERROR_SUCCESS)x.handles.erase(h);return yes(s);}
void RegistryView::ForgetClosedHandle(HKEY h){auto& x=*impl;std::lock_guard<std::recursive_mutex> l(x.mutex);x.handles.erase(h);}
#undef CTX
