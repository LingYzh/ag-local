# Native login-state adapter

The qualified current-user deployment now reuses the original installation.
Its manifest v2 binds `process-loopback-v1`: guarded modes 2/4/5 install the
Winsock loopback guard in the same Detours transaction, before readiness.
Observe modes do not install it. SDK browser/child paths remain refused.
See [production verification](../../../docs/refactor/official-directory-launch-20261107.md).

Targeted adaptation for the trusted, hash-pinned x64 client; no on-disk client
patching and no claim of a general malicious-process sandbox.

Modes 1/3 observe the real Lab client / synthetic probe. Modes 4/5 use private
LocalLow and registry views for Lab / synthetic validation. Mode 2 uses the same
guards for a current-user experiment; the default broker rejects it. Opening
that mode requires an explicit build with verified real Lab evidence.

The fixed UTF-16 payload is in adapter.h. The ready event reports installation
only; the broker separately binds token, images, nonce and held lifecycle.
The private view returns real private HKEYs. Login, unknown and subkey values
stay private; only generated ordinary-preference allowlist values use source.
Host TLS bypass and successful NtClose tracking handle API re-entry and reuse.
Open/create/query/set/get/enum/info/delete/close A/W calls and ancestor cleanup
are covered, with unsupported options explicitly rejected.

The observed LocalLow flags=0 entry redirects to private storage. NT file guards
block direct source SDK opens, rename/link/delete and unresolved filesystem
paths. Unsupported ShellExecute and CreateProcess paths are denied. Other
Known Folders and non-filesystem device paths retain their original behavior.
Known SDK web libraries (`zf_cef`, `ZFProxyWeb`, `libcef`) are rejected at
LdrLoadDll before their entry points can run. A missing original registry key
keeps ordinary preferences private for that process instead of creating a
source key as a fallback.

Bounded JSONL records operation classes, module offsets and results, never
registry values, SDK payloads, URLs or command lines. A truncated trace is not
complete evidence. build-adapter.ps1 requires explicit Python and an already
verified Detours v4.0.1 cache; generate-policy.py --check rejects policy drift.
shadow-probe must be injected before entry; a classifier run is not injection
or real gameplay verification. registry-test.ps1 separately exercises HKEYs.

See docs/refactor/login-adapter-native-verification-20261107.md for real Lab
hall/cold/Logout/ClearData evidence. 8.3/volume GUID/reparse/hardlink aliases and
arbitrary native registry calls are not comprehensively virtualized. Current
user, manager and clean-device acceptance remain separate checks.
