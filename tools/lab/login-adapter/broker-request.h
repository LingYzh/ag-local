#pragma once
#include "adapter.h"

// Native little-endian Windows x64 ABI; all WCHAR arrays must be NUL-terminated.
struct BrokerRequestV1 {
    DWORD size;
    DWORD version;
    BYTE exeSha256[32];
    BYTE adapterSha256[32];
    WCHAR clientExe[1024];
    WCHAR adapterDll[1024];
    WCHAR workingDir[1024];
    WCHAR runDir[1024];
    WCHAR instanceId[128];
    WCHAR manifestSha256[65];
    AdapterConfigV1 adapter;
};
static_assert(sizeof(AdapterConfigV1) == 9104, "AdapterConfigV1 layout changed");
static_assert(sizeof(BrokerRequestV1) == 17756, "BrokerRequestV1 layout changed");
