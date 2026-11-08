#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <ws2tcpip.h>
#include <mswsock.h>
#include <windows.h>
#include <detours.h>
#include <cstdio>
#include <cwchar>
#include <cwctype>
#include <string>

#define CHECK(x,n) do { if(!(x)){std::fprintf(stderr,"network probe %d error=%d\n",n,WSAGetLastError());return n;} } while(0)
static int client(int port, const wchar_t* ip, bool guarded) {
 WSADATA data{};CHECK(WSAStartup(MAKEWORD(2,2),&data)==0,1);
 sockaddr_in loop{};loop.sin_family=AF_INET;loop.sin_port=htons(static_cast<u_short>(port));loop.sin_addr.s_addr=htonl(0x7f000001);
 sockaddr_in outside=loop;CHECK(InetPtonW(AF_INET,ip,&outside.sin_addr)==1,2);
 const char payload[]="x"; WSABUF b{1,const_cast<char*>(payload)};DWORD sent=0;
 SOCKET s=socket(AF_INET,SOCK_STREAM,IPPROTO_TCP);CHECK(s!=INVALID_SOCKET,3);
 CHECK(connect(s,reinterpret_cast<sockaddr*>(&loop),sizeof(loop))==0,4);
 CHECK(send(s,payload,1,0)==1,5);CHECK(WSASend(s,&b,1,&sent,0,nullptr,nullptr)==0&&sent==1,6);closesocket(s);
 s=socket(AF_INET,SOCK_STREAM,IPPROTO_TCP);CHECK(s!=INVALID_SOCKET,51);sockaddr_in loop2=loop;loop2.sin_addr.s_addr=htonl(0x7f000002);CHECK(connect(s,reinterpret_cast<sockaddr*>(&loop2),sizeof(loop2))==0,52);closesocket(s);
 for(int i=0;i<2;i++){
  s=socket(AF_INET,SOCK_STREAM,IPPROTO_TCP);CHECK(s!=INVALID_SOCKET,7);
  int r=i?WSAConnect(s,reinterpret_cast<sockaddr*>(&outside),sizeof(outside),nullptr,nullptr,nullptr,nullptr):connect(s,reinterpret_cast<sockaddr*>(&outside),sizeof(outside));
  CHECK(guarded?(r==SOCKET_ERROR&&WSAGetLastError()==WSAEACCES):r==0,8);closesocket(s);
 }
 s=socket(AF_INET,SOCK_DGRAM,IPPROTO_UDP);CHECK(s!=INVALID_SOCKET,9);
 u_long nonblocking=1;CHECK(ioctlsocket(s,FIONBIO,&nonblocking)==0,10);
 DWORD ioctlBytes=0;CHECK(WSAIoctl(s,FIONBIO,&nonblocking,sizeof(nonblocking),nullptr,0,&ioctlBytes,nullptr,nullptr)==0,45);
 CHECK(sendto(s,payload,1,0,reinterpret_cast<sockaddr*>(&loop),sizeof(loop))==1,11);
 int r=sendto(s,payload,1,0,reinterpret_cast<sockaddr*>(&outside),sizeof(outside));CHECK(guarded?(r==SOCKET_ERROR&&WSAGetLastError()==WSAEACCES):r==1,12);
 sent=0;CHECK(WSASendTo(s,&b,1,&sent,0,reinterpret_cast<sockaddr*>(&loop),sizeof(loop),nullptr,nullptr)==0&&sent==1,13);
 r=WSASendTo(s,&b,1,&sent,0,reinterpret_cast<sockaddr*>(&outside),sizeof(outside),nullptr,nullptr);CHECK(guarded?(r==SOCKET_ERROR&&WSAGetLastError()==WSAEACCES):r==0,14);
 GUID msgId=WSAID_WSASENDMSG;LPFN_WSASENDMSG sendmsg=nullptr;DWORD count=0;
 CHECK(WSAIoctl(s,SIO_GET_EXTENSION_FUNCTION_POINTER,&msgId,sizeof(msgId),&sendmsg,sizeof(sendmsg),&count,nullptr,nullptr)==0&&sendmsg,15);
 WSAMSG msg{};msg.name=reinterpret_cast<sockaddr*>(&loop);msg.namelen=sizeof(loop);msg.lpBuffers=&b;msg.dwBufferCount=1;
 CHECK(sendmsg(s,&msg,0,&sent,nullptr,nullptr)==0,16);
 msg.name=reinterpret_cast<sockaddr*>(&outside);r=sendmsg(s,&msg,0,&sent,nullptr,nullptr);CHECK(guarded?(r==SOCKET_ERROR&&WSAGetLastError()==WSAEACCES):r==0,17);
 msg.name=reinterpret_cast<sockaddr*>(&loop);CHECK(WSASendMsg(s,&msg,0,&sent,nullptr,nullptr)==0,33);
 msg.name=reinterpret_cast<sockaddr*>(&outside);r=WSASendMsg(s,&msg,0,&sent,nullptr,nullptr);CHECK(guarded?(r==SOCKET_ERROR&&WSAGetLastError()==WSAEACCES):r==0,34);
 if(guarded){WSAOVERLAPPED ov{};LPFN_WSASENDMSG leaked=nullptr; r=WSAIoctl(s,SIO_GET_EXTENSION_FUNCTION_POINTER,&msgId,sizeof(msgId),&leaked,sizeof(leaked),&count,&ov,nullptr);CHECK(r==SOCKET_ERROR&&WSAGetLastError()==WSAEACCES&&!leaked,18);
  GUID rio=WSAID_MULTIPLE_RIO;char buf[1024]{};r=WSAIoctl(s,SIO_GET_MULTIPLE_EXTENSION_FUNCTION_POINTER,&rio,sizeof(rio),buf,sizeof(buf),&count,nullptr,nullptr);CHECK(r==SOCKET_ERROR&&WSAGetLastError()==WSAEACCES,19);
  CHECK(!WSAConnectByNameW(s,const_cast<LPWSTR>(L"localhost"),const_cast<LPWSTR>(L"1"),nullptr,nullptr,nullptr,nullptr,nullptr,nullptr)&&WSAGetLastError()==WSAEACCES,20);
  CHECK(!WSAConnectByNameA(s,const_cast<LPSTR>("localhost"),const_cast<LPSTR>("1"),nullptr,nullptr,nullptr,nullptr,nullptr,nullptr)&&WSAGetLastError()==WSAEACCES,35);
  CHECK(!WSAConnectByList(s,nullptr,nullptr,nullptr,nullptr,nullptr,nullptr,nullptr)&&WSAGetLastError()==WSAEACCES,36);
  CHECK(send(s,payload,1,0)==SOCKET_ERROR&&WSAGetLastError()==WSAEACCES,37);
  CHECK(WSASend(s,&b,1,&sent,0,nullptr,nullptr)==SOCKET_ERROR&&WSAGetLastError()==WSAEACCES,46);
  CHECK(sendto(s,payload,1,0,nullptr,0)==SOCKET_ERROR&&WSAGetLastError()==WSAEACCES,38);
 }
 CHECK(connect(s,reinterpret_cast<sockaddr*>(&loop),sizeof(loop))==0,39);
 CHECK(send(s,payload,1,0)==1,40);
 CHECK(WSASend(s,&b,1,&sent,0,nullptr,nullptr)==0,41);
 CHECK(sendto(s,payload,1,0,nullptr,0)==1,42);
 CHECK(WSASendTo(s,&b,1,&sent,0,nullptr,0,nullptr,nullptr)==0,43);
 msg.name=nullptr;msg.namelen=0;CHECK(sendmsg(s,&msg,0,&sent,nullptr,nullptr)==0,44);
 closesocket(s);
 s=WSASocketW(AF_INET,SOCK_STREAM,IPPROTO_TCP,nullptr,0,WSA_FLAG_OVERLAPPED);CHECK(s!=INVALID_SOCKET,21);
 sockaddr_in any{};any.sin_family=AF_INET;CHECK(bind(s,reinterpret_cast<sockaddr*>(&any),sizeof(any))==0,22);
 GUID connectId=WSAID_CONNECTEX;LPFN_CONNECTEX connectex=nullptr;count=0;
 CHECK(WSAIoctl(s,SIO_GET_EXTENSION_FUNCTION_POINTER,&connectId,sizeof(connectId),&connectex,sizeof(connectex),&count,nullptr,nullptr)==0&&connectex,23);
 WSAOVERLAPPED ov{};ov.hEvent=WSACreateEvent();CHECK(ov.hEvent!=WSA_INVALID_EVENT,24);
 if(guarded)CHECK(!connectex(s,reinterpret_cast<sockaddr*>(&outside),sizeof(outside),nullptr,0,&sent,&ov)&&WSAGetLastError()==WSAEACCES,25);
 BOOL ok=connectex(s,reinterpret_cast<sockaddr*>(&loop),sizeof(loop),nullptr,0,&sent,&ov);CHECK(ok||WSAGetLastError()==WSA_IO_PENDING,26);
 DWORD flags=0;CHECK(WSAGetOverlappedResult(s,&ov,&sent,TRUE,&flags),27);WSACloseEvent(ov.hEvent);closesocket(s);
 s=socket(AF_INET6,SOCK_STREAM,IPPROTO_TCP);CHECK(s!=INVALID_SOCKET,28);sockaddr_in6 v6{};v6.sin6_family=AF_INET6;v6.sin6_port=loop.sin_port;v6.sin6_addr=in6addr_loopback;
 CHECK(connect(s,reinterpret_cast<sockaddr*>(&v6),sizeof(v6))==0,29);closesocket(s);
 s=socket(AF_INET6,SOCK_STREAM,IPPROTO_TCP);CHECK(s!=INVALID_SOCKET,30);DWORD v6only=0;CHECK(setsockopt(s,IPPROTO_IPV6,IPV6_V6ONLY,reinterpret_cast<char*>(&v6only),sizeof(v6only))==0,32);v6.sin6_addr={};v6.sin6_addr.u.Byte[10]=0xff;v6.sin6_addr.u.Byte[11]=0xff;v6.sin6_addr.u.Byte[12]=127;v6.sin6_addr.u.Byte[15]=1;
 CHECK(connect(s,reinterpret_cast<sockaddr*>(&v6),sizeof(v6))==0,31);closesocket(s);
 if(guarded){
  s=socket(AF_INET6,SOCK_STREAM,IPPROTO_TCP);CHECK(s!=INVALID_SOCKET,47);v6.sin6_addr={};v6.sin6_addr.u.Byte[15]=2;
  CHECK(connect(s,reinterpret_cast<sockaddr*>(&v6),sizeof(v6))==SOCKET_ERROR&&WSAGetLastError()==WSAEACCES,48);closesocket(s);
  s=socket(AF_INET6,SOCK_STREAM,IPPROTO_TCP);CHECK(s!=INVALID_SOCKET,49);v6.sin6_addr={};v6.sin6_addr.u.Byte[10]=0xff;v6.sin6_addr.u.Byte[11]=0xff;memcpy(&v6.sin6_addr.u.Byte[12],&outside.sin_addr,4);
  CHECK(connect(s,reinterpret_cast<sockaddr*>(&v6),sizeof(v6))==SOCKET_ERROR&&WSAGetLastError()==WSAEACCES,50);closesocket(s);
  s=socket(AF_INET,SOCK_STREAM,IPPROTO_TCP);CHECK(s!=INVALID_SOCKET,53);sockaddr unsupported{};unsupported.sa_family=AF_UNSPEC;
  CHECK(connect(s,&unsupported,sizeof(unsupported))==SOCKET_ERROR&&WSAGetLastError()==WSAEACCES,54);closesocket(s);
 }
 WSACleanup();return 0;
}
static bool testSource(const wchar_t* value){
 const wchar_t* prefix=L"Software\\AGLocalAdapterTests\\";size_t n=wcslen(prefix);
 if(wcslen(value)!=n+43||wcsncmp(value,prefix,n)||wcscmp(value+n+36,L"\\source"))return false;
 for(size_t i=0;i<36;i++){wchar_t c=value[n+i];if(i==8||i==13||i==18||i==23){if(c!=L'-')return false;}else if(!((c>=L'0'&&c<=L'9')||(c>=L'a'&&c<=L'f')||(c>=L'A'&&c<=L'F')))return false;}
 return true;
}
static bool localIPv4(const wchar_t* address){
 unsigned parts[4]{};const wchar_t* p=address;
 for(int i=0;i<4;i++){
  unsigned digits=0;while(*p>=L'0'&&*p<=L'9'){parts[i]=parts[i]*10+(*p++-L'0');if(++digits>3||parts[i]>255)return false;}
  if(!digits||(i<3&&*p++!=L'.'))return false;
 }
 return !*p&&parts[0]!=0&&parts[0]!=127&&parts[0]<224;
}
int wmain(int argc,wchar_t** argv){
 if(argc==2&&testSource(argv[1])){
  wchar_t portText[16]{},ip[64]{};DWORD pn=GetEnvironmentVariableW(L"AGLOCAL_NETWORK_TEST_PORT",portText,_countof(portText));DWORD in=GetEnvironmentVariableW(L"AGLOCAL_NETWORK_TEST_IP",ip,_countof(ip));
  if(!pn||pn>=_countof(portText)||!in||in>=_countof(ip))return 94;
  unsigned port=0;for(DWORD i=0;i<pn;i++){if(portText[i]<L'0'||portText[i]>L'9')return 95;port=port*10+(portText[i]-L'0');if(port>65535)return 95;}
  if(!port||!localIPv4(ip))return 96;
  return client(static_cast<int>(port),ip,true);
 }
 if(argc==5&&!wcscmp(argv[1],L"--client"))return client(_wtoi(argv[2]),argv[3],_wtoi(argv[4])!=0);
 if(argc!=5||wcscmp(argv[1],L"--launch"))return 90;
 wchar_t self[MAX_PATH];if(!GetModuleFileNameW(nullptr,self,MAX_PATH))return 91;
 bool guarded=wcscmp(argv[2],L"-")!=0;std::wstring cmd=L"\""+std::wstring(self)+L"\" --client "+argv[3]+L" "+argv[4]+(guarded?L" 1":L" 0");
 STARTUPINFOW si{};si.cb=sizeof(si);PROCESS_INFORMATION pi{};BOOL ok;
 if(guarded){int n=WideCharToMultiByte(CP_ACP,0,argv[2],-1,nullptr,0,nullptr,nullptr);std::string dll(n,'\0');WideCharToMultiByte(CP_ACP,0,argv[2],-1,&dll[0],n,nullptr,nullptr);ok=DetourCreateProcessWithDllExW(self,&cmd[0],nullptr,nullptr,FALSE,0,nullptr,nullptr,&si,&pi,dll.c_str(),nullptr);}
 else ok=CreateProcessW(self,&cmd[0],nullptr,nullptr,FALSE,0,nullptr,nullptr,&si,&pi);
 if(!ok)return 92;WaitForSingleObject(pi.hProcess,INFINITE);DWORD exitCode=93;GetExitCodeProcess(pi.hProcess,&exitCode);CloseHandle(pi.hThread);CloseHandle(pi.hProcess);return static_cast<int>(exitCode);
}
