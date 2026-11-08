# Synthetic login adapter mechanism probe

This is a bounded, cooperative, current-user synthetic experiment. It is not game-ready. Do not load the DLL into a game, SDK, launcher, or other real application. The launcher starts only the colocated `probe.exe`; its name alone is not a cryptographic executable identity binding.

Requirements: Windows, Windows PowerShell 5.1, Visual Studio 2022 Community at the path in `run.ps1` with the x64 C++ toolchain, and an existing absolute ASCII QA root. No administrator elevation is needed. From a normal console:

```powershell
& 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -NoProfile -EP Bypass -File 'D:\ag-local\tools\lab\login-adapter-probe\run.ps1' -RunRoot 'D:\ag-local\qa\h08-lightweight-login-20261107'
```

By default the script downloads the Microsoft Detours archive. For an existing archive, append `-DetoursZip 'D:\path\detours.zip'`. Both routes verify SHA-256 before extraction. The script creates a new `adapter-probe-<GUID>` directory under RunRoot containing the archive, extracted source, build output, binaries, and `result.json`. It retains synthetic registry keys and files for inspection; it never cleans them up. Each run creates a fresh GUID. Each process is awaited for at most 30 seconds using its own process handle; on timeout or wait failure the launcher terminates that same held process handle, records the outcome, and fails the run. No process name or transient PID is used for termination.

Detours source: https://github.com/microsoft/Detours/archive/e4bfd6b03e50de46b47abfbd1e46b384f0c5f833.zip
Commit: `e4bfd6b03e50de46b47abfbd1e46b384f0c5f833` (v4.0.1). Archive SHA-256: `FEF0B17C5C3C9356FB8BA7366A3B196149DAADD131FB6A92ABEDA1CB4D3B9B85`. License: MIT, included in the extracted `LICENSE.md`. No third-party source or binary is stored in this source directory.

The launcher creates GUID-scoped `HKCU\Software\CodexSyntheticLoginAdapter` test keys and launches the synthetic probe with Detours before program entry. The DLL restores the import table and installs hooks as a transaction. It redirects `FOLDERID_LocalAppDataLow` for flags 0 and a null token to the QA directory; non-target folder IDs are forwarded. Other flags or tokens for LocalLow are deliberately rejected, not fully implemented. Registry calls are redirected only for `UserPwd` and `UserID` on the exact synthetic HKEY exported by the DLL; other values and handles pass through. The cooperative probe tests ANSI and Unicode set/query/delete, size queries, short-buffer and missing-value errors, source sentinels and a shared value. Invalid GUID, relative folder and oversized key configurations must fail before the entry marker is created.

This does not cover registry enumeration or deletion of entire keys, ordinary independently opened handles, additional private values, child-process propagation, direct file paths, all Known Folder flags/tokens, production security or process identity binding. DLL initialization and hook behavior have not been validated against the real game or SDK. Results are mechanism evidence only.
