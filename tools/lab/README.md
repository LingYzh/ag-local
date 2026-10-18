# Offline client snapshot helper

## Manual local game service

The current approved H07 service can be started from `D:\ag-local\Start-Local-Service.bat` or `tools/lab/start-local-service.ps1`. Keep the terminal open; `status` verifies the current instance, `stop` shuts it down normally. Each session lasts up to one hour and automatically installs a fresh client binding while preserving the existing save. The client still uses `start-client-initialization-login.ps1 -Mode InitializationLogin`.

See [user steps and binding behavior](../../docs/refactor/manual-local-service.md). `-Mode Check` validates the startup package and free ports without starting a service; full runtime validation runs before actual listeners open. A private, source-bound data profile is prepared by root after validation. The launcher refuses drift instead of running an unreviewed QA script.

## SDK route observation

`run_sdk_route_probe.py` owns the SDK-only loopback probe through private stdio
and a pinned phase manifest. It accepts `status` and `shutdown` on stdin, and
requests verified shutdown on bounded TTL expiry. It does not launch clients,
forward traffic, tunnel TLS, or return SDK success. `--self-test` verifies actual
startup admission, health identity, a fixed CONNECT returning 502, and graceful
shutdown with the listener closed. Use a new absolute output directory each run.

The parent and isolated child of `start-client-observation.ps1 -Mode RouteObserve`
require a live identity-bound plan at the fixed lab data path
`D:\ag-local-lab\data\5.3.1-307-321\sdk-route-probe.json`. Prepare that plan from
the live controller's verified instance and manifest hash; stale plans fail.
This mode reuses only the recorded anonymous startup profile and applies proxy
variables to the client process environment. It changes no system proxy, hosts,
certificate, or firewall. The user enters the lab password locally. Expect a
connection error even if the client uses the probe: CONNECT receives 502 by
design. Only a matching service event proves route use; SDK acceptance remains
false. Detailed boundaries are in `docs/refactor/h05-sdk-entry-contract.md`.

After exact certificate approval and verified lab-user import, the controller's
`--mode tls-base` requires absolute certificate PEM, private-key PEM and base
response paths plus their DER certificate / response SHA-256 bindings. Its output
must be within the reviewed private identity directory, so temporary captured key
files inherit that private ACL. No key files enter shared client data or Git.
`--self-test` uses process-local certificate trust; it does not change a store.

The prepared `BaseObserve` mode uses `sdk-base-probe.json`, not the previous 502
route plan. It verifies the actual certificate store under the lab token before
client launch, locks the preceding anonymous startup records and the live
SDK-only manifest, and verifies four critical inputs in original and clone plus
the three clone executables. TLS accepts only the fixed host/SNI and one exact
base GET; other stages remain disabled. See
`docs/refactor/h05-https-trust-experiment.md` for fingerprints and precise revocation.

client_snapshot.py inventories a client tree with per-file SHA-256 hashes, makes
an ordinary offline copy into a new destination, verifies every copied file, and
checks that the source tree stayed stable across the copy window. It never starts
the launcher, game client, or local service and it does not download resources.

The scan follows regular directories only. Reparse points, traversal errors,
special file types, hardlinks, unsafe Windows destination names, and configured
file, byte, or directory limit overruns make the snapshot incomplete and stop
the copy. The destination must be new. Each destination file is created with
exclusive ordinary file creation; hardlinks and junctions are not used.

## H04 clone invocation

Run from Windows PowerShell with the pinned H02 interpreter:

~~~powershell
$python = 'D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe'
& $python -I -B 'D:\ag-local\tools\lab\client_snapshot.py' clone --source 'D:\AetherGazerStarter\AetherGazer' --destination 'D:\ag-local-lab\clients\5.3.1-307-321' --report-dir 'D:\ag-local\desktop\qa\clone-preflight\h04-20261011-b' --expected-files 70800 --expected-bytes 61012486046 --max-files 80000 --max-bytes 70000000000 --max-directories 10000 --reserve-bytes 5368709120 --data-dir 'D:\ag-local-lab\data\5.3.1-307-321' --logs-dir 'D:\ag-local-lab\logs\5.3.1-307-321' --saves-dir 'D:\ag-local-lab\saves\5.3.1-307-321' --baseline-json 'D:\ag-local\desktop\qa\clone-preflight\clone-preflight.json' --baseline-sha256 '93655d8f6af77a609484b9bc60b7ba1eeb4eaab82c3f5e5362f9642e5e68cb5d'
~~~

The report directory must not already exist. The tool records progress as JSON
lines in progress.jsonl, writes full before, destination, and after manifests
as JSONL, and saves its final result in clone-report.json. A successful status
means the regular file paths, sizes, and hashes match and the source remained
stable during the copy. The sibling data, logs, and saves directories are
created empty for later isolated work.

The first run is preserved at
`D:\ag-local\desktop\qa\clone-preflight\h04-20261011`. It stopped during the
initial source snapshot before copying or creating the client destination. The
retry uses a new report directory ending in `-b`; do not overwrite the first
report or manifest.

On Windows, path `lstat` and opened-file `fstat` can report different creation
times and executable mode bits for the same file. Cross-provider comparisons
ignore `ctime` and mask only execute bits; file identity, logical size, write
time, attributes, link count, file type, and read/write mode remain checked.
The helper compares `ctime` across reads from the same open handle. Directory
size is recorded but excluded from directory stability comparisons because the
Windows provider can vary it independently of entry membership. Each directory
also records a sorted immediate-entry name count and SHA-256, then re-enumerates
its names after the scan; directory type, mode, identity, attributes, and
write/creation times remain checked.

The report deliberately leaves external profile, configuration, cache, and
account-state isolation unassessed. The empty saves directory is not an account
migration. A verified directory copy alone does not establish that the client
can be run safely or that G0 has passed. NTFS ACLs and alternate data streams
are outside this regular-file content digest contract.

## Missing resource register

The clone command can build the hash-deduplicated missing-resource register from
the locked preflight report. It verifies that report's SHA-256 and reconciles
the current resource index with the recorded counts before writing the register.
Each absent hash keeps startup, SDK, and hall relevance unknown. The register
does not infer optionality from a file extension or catalog path. If a controlled
stage first references a resource or reports a related load error, stop at that
stage, record the evidence, and resolve the dependency before continuing. There
is no automatic download and no empty-file placeholder.

## User-operated official SDK sample

After the third isolated BaseObserve stalled at the SDK version callback, the
user chose a normal official startup log sample. `start-official-sdk-sample.ps1`
defaults to Preview and does not launch a client. Capture runs under the normal
AnnaC profile, pins the executable and four critical inputs, rejects proxy
environment variables, and gives the original client a new private `-logFile`.
Its directory permits only that user, SYSTEM and Administrators. Existing
official SDK state may restore the normal account automatically; no state is
copied into AGLocalLab. The tool does not click, log in, stop processes, alter
network rules or change trust. Raw logs remain local. `Capture -PrepareOnly`
checks inputs and prepares the private directory without launching a client.
See [the sampling scope](../../docs/refactor/h05-official-sdk-sampling.md).

## Current-version SDK startup trial

`extract_sdk_update_sample.py` verifies one current official version-response /
native-callback pair and retains the response only under the protected local QA
identity. It exports shapes and hashes; login/account response values are excluded.

`run_sdk_startup_probe.py` binds two distinct TLS identities, current base and
version responses, and the existing 307/321 resource index before opening one
loopback SDK listener. Its self-test trusts PEMs inside Python only, verifies both
exact response hashes, then checks private shutdown, exit 0, empty stderr and
exclusive-bind port release. Gateway/authentication/hall remain disabled.

`client-startup-certificate-trust.ps1` prepares the additional open.ys4fun.com
leaf trust. Apply requires separate user approval; the earlier base-host approval
does not cover it. `start-client-startup-observation.ps1` rejects a missing plan or
ownership record before asking for lab credentials. Both trust verifications,
actual lab profile, prior anonymous run, source/index pins and firewall rules are
checked before starting the client. No official profile is copied.

See [the exact scope and revocation](../../docs/refactor/h05-sdk-startup-experiment.md).

## Read-only isolated SDK profile inventory

The selected next route is one locally generated identity with SDK state
initialization and automatic recovery. The first required evidence is the
isolated profile cache format; no identity/cache writer has been implemented.

`inspect-client-sdk-profile.ps1` defaults to Preview. Inspect prompts for the
AGLocalLab Windows password in the actual console and starts a fixed Windows
PowerShell 5.1 helper under that account. It verifies the actual SID, profile
mapping, loaded hive and Local/LocalLow Known Folders before bounded reads.
Only game/SDK candidate locations are examined. Values and content hashes are
omitted; file and registry names remain private local metadata. The helper
neither writes SDK state nor starts or terminates the client. Keep it closed.

```powershell
& 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -NoProfile -EP Bypass -File 'D:\ag-local\tools\lab\inspect-client-sdk-profile.ps1' -Mode Inspect
```

Return the printed `sdk-profile-UUID` run directory after the command finishes.
No administrator terminal is required. See [the route and current validation](../../docs/refactor/h05-local-token-bootstrap.md).

## Synthetic test invocation

~~~powershell
$python = 'D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe'
& $python -I -B -m unittest discover -s 'D:\ag-local\tests\lab' -p 'test_*.py'
~~~
