#pragma once
#include <windows.h>
#include <memory>
#include <string>

// A hook must call the real API when handled is false. All pointers below must
// be unhooked trampolines; this module never calls detoured entry points.
struct RegistryResult { bool handled; LSTATUS status; };
struct RegistryRealApi {
 decltype(&RegOpenKeyExW) openW; decltype(&RegCreateKeyExW) createW;
 decltype(&RegCloseKey) close;
 decltype(&RegQueryValueExW) queryW; decltype(&RegQueryValueExA) queryA;
 decltype(&RegSetValueExW) setW; decltype(&RegSetValueExA) setA;
 decltype(&RegDeleteValueW) deleteW; decltype(&RegDeleteValueA) deleteA;
 decltype(&RegGetValueW) getW; decltype(&RegGetValueA) getA;
 decltype(&RegEnumValueW) enumW; decltype(&RegEnumValueA) enumA;
 decltype(&RegEnumKeyExW) enumKeyW; decltype(&RegEnumKeyExA) enumKeyA;
 decltype(&RegQueryInfoKeyW) infoW; decltype(&RegQueryInfoKeyA) infoA;
 decltype(&RegDeleteTreeW) deleteTreeW; decltype(&RegDeleteTreeA) deleteTreeA;
 decltype(&RegDeleteKeyW) deleteKeyW; decltype(&RegDeleteKeyA) deleteKeyA;
};
class RegistryView {
public:
 RegistryView(); ~RegistryView();
 RegistryView(const RegistryView&)=delete; RegistryView& operator=(const RegistryView&)=delete;
 // Paths are nonempty HKCU-relative and disjoint. A missing source root is
 // never created: shared preferences stay private for that process lifetime.
 // Initialization opens no source value.
 LSTATUS Init(const std::wstring& source,const std::wstring& privateRoot,const RegistryRealApi& api);
 RegistryResult OpenW(HKEY,LPCWSTR,DWORD,REGSAM,PHKEY);
 RegistryResult OpenA(HKEY,LPCSTR,DWORD,REGSAM,PHKEY);
 RegistryResult CreateW(HKEY,LPCWSTR,DWORD,LPWSTR,DWORD,REGSAM,LPSECURITY_ATTRIBUTES,PHKEY,LPDWORD);
 RegistryResult CreateA(HKEY,LPCSTR,DWORD,LPSTR,DWORD,REGSAM,LPSECURITY_ATTRIBUTES,PHKEY,LPDWORD);
 RegistryResult QueryW(HKEY,LPCWSTR,LPDWORD,LPDWORD,LPBYTE,LPDWORD);
 RegistryResult QueryA(HKEY,LPCSTR,LPDWORD,LPDWORD,LPBYTE,LPDWORD);
 RegistryResult SetW(HKEY,LPCWSTR,DWORD,DWORD,const BYTE*,DWORD);
 RegistryResult SetA(HKEY,LPCSTR,DWORD,DWORD,const BYTE*,DWORD);
 RegistryResult DeleteValueW(HKEY,LPCWSTR); RegistryResult DeleteValueA(HKEY,LPCSTR);
 RegistryResult GetW(HKEY,LPCWSTR,LPCWSTR,DWORD,LPDWORD,PVOID,LPDWORD);
 RegistryResult GetA(HKEY,LPCSTR,LPCSTR,DWORD,LPDWORD,PVOID,LPDWORD);
 RegistryResult EnumValueW(HKEY,DWORD,LPWSTR,LPDWORD,LPDWORD,LPDWORD,LPBYTE,LPDWORD);
 RegistryResult EnumValueA(HKEY,DWORD,LPSTR,LPDWORD,LPDWORD,LPDWORD,LPBYTE,LPDWORD);
 RegistryResult EnumKeyW(HKEY,DWORD,LPWSTR,LPDWORD,LPDWORD,LPWSTR,LPDWORD,PFILETIME);
 RegistryResult EnumKeyA(HKEY,DWORD,LPSTR,LPDWORD,LPDWORD,LPSTR,LPDWORD,PFILETIME);
 RegistryResult InfoW(HKEY,LPWSTR,LPDWORD,LPDWORD,LPDWORD,LPDWORD,LPDWORD,LPDWORD,LPDWORD,LPDWORD,LPDWORD,PFILETIME);
 RegistryResult InfoA(HKEY,LPSTR,LPDWORD,LPDWORD,LPDWORD,LPDWORD,LPDWORD,LPDWORD,LPDWORD,LPDWORD,LPDWORD,PFILETIME);
 RegistryResult DeleteTreeW(HKEY,LPCWSTR); RegistryResult DeleteTreeA(HKEY,LPCSTR);
 RegistryResult DeleteKeyW(HKEY,LPCWSTR); RegistryResult DeleteKeyA(HKEY,LPCSTR);
 RegistryResult Close(HKEY);
 // Host calls this only after an NtClose of this handle succeeds.
 void ForgetClosedHandle(HKEY);
private: struct Impl; std::unique_ptr<Impl> impl;
};
