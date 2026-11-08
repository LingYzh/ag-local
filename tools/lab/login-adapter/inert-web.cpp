#define WIN32_LEAN_AND_MEAN
#include <windows.h>
// Inert load marker for the injected probe. Never ships with the application.
BOOL WINAPI DllMain(HINSTANCE,DWORD reason,LPVOID){
 if(reason==DLL_PROCESS_ATTACH){HANDLE file=CreateFileW(L"web-library-executed.txt",GENERIC_WRITE,FILE_SHARE_READ,nullptr,CREATE_NEW,0,nullptr);if(file!=INVALID_HANDLE_VALUE){DWORD n;WriteFile(file,"inert",5,&n,nullptr);CloseHandle(file);}}
 return TRUE;
}
