#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <detours.h>
#include "network_guard.h"
BOOL WINAPI DllMain(HINSTANCE,DWORD reason,LPVOID){
 if(reason==DLL_PROCESS_ATTACH){
  if(DetourIsHelperProcess())return TRUE;
  DetourRestoreAfterWith();
  if(DetourTransactionBegin()!=NO_ERROR||DetourUpdateThread(GetCurrentThread())!=NO_ERROR)return FALSE;
  if(!AttachNetworkGuards(nullptr)){DetourTransactionAbort();return FALSE;}
  return DetourTransactionCommit()==NO_ERROR;
 }
 return TRUE;
}
