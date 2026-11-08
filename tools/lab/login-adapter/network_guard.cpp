#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <ws2tcpip.h>
#include <mswsock.h>
#include <windows.h>
#include <detours.h>
#include "network_guard.h"

namespace {
LoggerFn logEvent = nullptr;
auto realConnect = connect;
auto realWSAConnect = WSAConnect;
auto realSendTo = sendto;
auto realWSASendTo = WSASendTo;
auto realSend = send;
auto realWSASend = WSASend;
auto realSendMsg = WSASendMsg;
auto realIoctl = WSAIoctl;
auto realByNameA = WSAConnectByNameA;
auto realByNameW = WSAConnectByNameW;
auto realByList = WSAConnectByList;
PVOID volatile connectExProvider = nullptr;
PVOID volatile sendMsgProvider = nullptr;

void report(const char* op, long result) {
    int error = WSAGetLastError();
    if (logEvent) logEvent(op, result);
    WSASetLastError(error);
}
bool loopback(const sockaddr* address, int length) {
    if (!address || length < static_cast<int>(sizeof(ADDRESS_FAMILY))) return false;
    __try {
        if (address->sa_family == AF_INET && length >= sizeof(sockaddr_in))
            return reinterpret_cast<const unsigned char*>(&reinterpret_cast<const sockaddr_in*>(address)->sin_addr)[0] == 127;
        if (address->sa_family == AF_INET6 && length >= sizeof(sockaddr_in6)) {
            const auto* b = reinterpret_cast<const unsigned char*>(&reinterpret_cast<const sockaddr_in6*>(address)->sin6_addr);
            bool zeros = true; for (int i = 0; i < 10; ++i) zeros &= b[i] == 0;
            if (!zeros) return false;
            if (b[10] == 0 && b[11] == 0) {
                for (int i = 12; i < 15; ++i) if (b[i] != 0) return false;
                return b[15] == 1;
            }
            return b[10] == 0xff && b[11] == 0xff && b[12] == 127;
        }
    } __except(EXCEPTION_EXECUTE_HANDLER) { return false; }
    return false;
}
bool peer(SOCKET s) {
    sockaddr_storage address{}; int length = sizeof(address);
    return getpeername(s, reinterpret_cast<sockaddr*>(&address), &length) == 0 && loopback(reinterpret_cast<sockaddr*>(&address), length);
}
bool destination(SOCKET s, const sockaddr* address, int length) {
    return address ? loopback(address, length) : peer(s);
}
int denied(const char* op) { report(op, WSAEACCES); WSASetLastError(WSAEACCES); return SOCKET_ERROR; }
BOOL deniedBool(const char* op) { denied(op); return FALSE; }
int WSAAPI hookConnect(SOCKET s,const sockaddr* a,int n) { if(!loopback(a,n)) return denied("net_connect_denied"); return realConnect(s,a,n); }
int WSAAPI hookWSAConnect(SOCKET s,const sockaddr* a,int n,LPWSABUF c,LPWSABUF d,LPQOS q,LPQOS g) { if(!loopback(a,n)) return denied("net_wsaconnect_denied"); return realWSAConnect(s,a,n,c,d,q,g); }
int WSAAPI hookSendTo(SOCKET s,const char* b,int n,int f,const sockaddr* a,int al) { if(!destination(s,a,al)) return denied("net_sendto_denied"); return realSendTo(s,b,n,f,a,al); }
int WSAAPI hookWSASendTo(SOCKET s,LPWSABUF b,DWORD n,LPDWORD sent,DWORD f,const sockaddr* a,int al,LPWSAOVERLAPPED o,LPWSAOVERLAPPED_COMPLETION_ROUTINE c) { if(!destination(s,a,al)) return denied("net_wsasendto_denied"); return realWSASendTo(s,b,n,sent,f,a,al,o,c); }
int WSAAPI hookSend(SOCKET s,const char* b,int n,int f) { if(!peer(s)) return denied("net_send_denied"); return realSend(s,b,n,f); }
int WSAAPI hookWSASend(SOCKET s,LPWSABUF b,DWORD n,LPDWORD sent,DWORD f,LPWSAOVERLAPPED o,LPWSAOVERLAPPED_COMPLETION_ROUTINE c) { if(!peer(s)) return denied("net_wsasend_denied"); return realWSASend(s,b,n,sent,f,o,c); }
bool messageAllowed(SOCKET s, LPWSAMSG m) {
    if (!m) return false;
    __try { return destination(s,m->name,m->namelen); }
    __except(EXCEPTION_EXECUTE_HANDLER) { return false; }
}
int WSAAPI hookSendMsg(SOCKET s,LPWSAMSG m,DWORD f,LPDWORD sent,LPWSAOVERLAPPED o,LPWSAOVERLAPPED_COMPLETION_ROUTINE c) {
    if(!messageAllowed(s,m)) return denied("net_sendmsg_denied");
    return realSendMsg(s,m,f,sent,o,c);
}
int PASCAL guardedSendMsg(SOCKET s,LPWSAMSG m,DWORD f,LPDWORD sent,LPWSAOVERLAPPED o,LPWSAOVERLAPPED_COMPLETION_ROUTINE c) {
    if(!messageAllowed(s,m)) return denied("net_sendmsg_denied");
    auto fn=reinterpret_cast<LPFN_WSASENDMSG>(InterlockedCompareExchangePointer(&sendMsgProvider,nullptr,nullptr));
    if(!fn) return denied("net_extension_denied");
    return fn(s,m,f,sent,o,c);
}
BOOL PASCAL guardedConnectEx(SOCKET s,const sockaddr* a,int n,PVOID b,DWORD z,LPDWORD sent,LPOVERLAPPED o) {
    if(!loopback(a,n)) return deniedBool("net_connectex_denied");
    auto fn=reinterpret_cast<LPFN_CONNECTEX>(InterlockedCompareExchangePointer(&connectExProvider,nullptr,nullptr));
    if(!fn) return deniedBool("net_extension_denied");
    return fn(s,a,n,b,z,sent,o);
}
BOOL WSAAPI hookByNameA(SOCKET,LPSTR,LPSTR,LPDWORD,LPSOCKADDR,LPDWORD,LPSOCKADDR,const timeval*,LPWSAOVERLAPPED) { return deniedBool("net_byname_denied"); }
BOOL WSAAPI hookByNameW(SOCKET,LPWSTR,LPWSTR,LPDWORD,LPSOCKADDR,LPDWORD,LPSOCKADDR,const timeval*,LPWSAOVERLAPPED) { return deniedBool("net_byname_denied"); }
BOOL WSAAPI hookByList(SOCKET,PSOCKET_ADDRESS_LIST,LPDWORD,LPSOCKADDR,LPDWORD,LPSOCKADDR,const timeval*,LPWSAOVERLAPPED) { return deniedBool("net_bylist_denied"); }
int WSAAPI hookIoctl(SOCKET s,DWORD code,LPVOID in,DWORD inLen,LPVOID out,DWORD outLen,LPDWORD bytes,LPWSAOVERLAPPED overlap,LPWSAOVERLAPPED_COMPLETION_ROUTINE completion) {
    if(code != SIO_GET_EXTENSION_FUNCTION_POINTER && code != SIO_GET_MULTIPLE_EXTENSION_FUNCTION_POINTER)
        return realIoctl(s,code,in,inLen,out,outLen,bytes,overlap,completion);
    if(overlap || completion || code == SIO_GET_MULTIPLE_EXTENSION_FUNCTION_POINTER)
        return denied("net_extension_denied");
    if(!in || inLen < sizeof(GUID) || !out || outLen < sizeof(PVOID) || !bytes) { WSASetLastError(WSAEFAULT); return SOCKET_ERROR; }
    GUID id{}; __try { id=*static_cast<GUID*>(in); } __except(EXCEPTION_EXECUTE_HANDLER) { WSASetLastError(WSAEFAULT); return SOCKET_ERROR; }
    const GUID connectId=WSAID_CONNECTEX, msgId=WSAID_WSASENDMSG, rioId=WSAID_MULTIPLE_RIO;
    if(IsEqualGUID(id,rioId)) return denied("net_extension_denied");
    bool isConnect=!!IsEqualGUID(id,connectId), isMsg=!!IsEqualGUID(id,msgId);
    if(!isConnect && !isMsg) return realIoctl(s,code,in,inLen,out,outLen,bytes,overlap,completion);
    PVOID original=nullptr; DWORD count=0;
    int r=realIoctl(s,code,in,inLen,&original,sizeof(original),&count,nullptr,nullptr);
    if(r==SOCKET_ERROR) return r;
    if(count!=sizeof(original)||!original) return denied("net_extension_denied");
    PVOID volatile* slot=isConnect?&connectExProvider:&sendMsgProvider;
    PVOID previous=InterlockedCompareExchangePointer(slot,original,nullptr);
    if(previous && previous!=original) return denied("net_extension_provider_denied");
    __try { *static_cast<PVOID*>(out)=isConnect?reinterpret_cast<PVOID>(guardedConnectEx):reinterpret_cast<PVOID>(guardedSendMsg); *bytes=sizeof(PVOID); }
    __except(EXCEPTION_EXECUTE_HANDLER) { WSASetLastError(WSAEFAULT); return SOCKET_ERROR; }
    return 0;
}
}

bool AttachNetworkGuards(LoggerFn logger) {
    logEvent=logger;
#define ATTACH(real, hook) if(DetourAttach(&(PVOID&)real, hook)!=NO_ERROR) return false
    ATTACH(realConnect,hookConnect); ATTACH(realWSAConnect,hookWSAConnect);
    ATTACH(realSendTo,hookSendTo); ATTACH(realWSASendTo,hookWSASendTo);
    ATTACH(realSend,hookSend); ATTACH(realWSASend,hookWSASend); ATTACH(realSendMsg,hookSendMsg);
    ATTACH(realByNameA,hookByNameA); ATTACH(realByNameW,hookByNameW); ATTACH(realByList,hookByList);
    ATTACH(realIoctl,hookIoctl);
#undef ATTACH
    return true;
}
