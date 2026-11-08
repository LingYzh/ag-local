#pragma once
#include <windows.h>

// Broker and adapter must use the same layout, architecture and version.
// The ready event is a notification, not an authentication primitive.
static const GUID kAdapterPayloadGuid =
    {0xd900fb15, 0x9c60, 0x4f3a, {0xa0, 0xa3, 0x79, 0xe5, 0x6c, 0x5e, 0x9a, 0xd4}};
// Mode 2 installs the same scoped guards as Lab shadow; broker admission is separate.
enum : DWORD { kAdapterVersion = 1, kModeTrace = 1, kModeIsolate = 2, kModeSyntheticTrace = 3, kModeLabShadow = 4, kModeSyntheticShadow = 5 };
struct AdapterConfigV1 {
    DWORD size, version, mode, reserved;
    BYTE nonce[16];
    WCHAR expectedSid[184];
    WCHAR sourceGameDir[1024];
    WCHAR privateLowBase[1024];
    WCHAR sourceReg[512];
    WCHAR privateReg[512];
    WCHAR tracePath[1024];
    WCHAR readyEvent[256];
};
