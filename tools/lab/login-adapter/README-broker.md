# Native client broker

For a qualified process-network release, supply both `-LabAdmissionFile` and
`-NetworkAdmissionFile`. The latter pins the adapter and offline network proof;
its policy/hash are recorded in build metadata. The broker checks the matching
trace header before publishing a guarded started receipt. The default build
still does not admit current-user game launches. The deployment importer emits
manifest v2 only after validating the network evidence and selected client files.

build-broker.ps1 creates a new artifact directory. The executable accepts one
bounded BrokerRequestV1 file. DLL and synthetic executable hashes are compiled
in; the supported game image is pinned too. Runtime paths are UTF-16, with
explicit ASCII build and ACP injected-DLL-path restrictions in this prototype.

The broker checks actual SID and canonical, non-reparse inputs, locks images,
creates its ready event and Job, launches suspended, copies the Detours payload
and resumes. Failure cleanup uses only the held process it just created.
Normal exit waits for the game and empty Job. Receipts bind nonce, service
instance/manifest, PID, creation time and image hashes. Client standard handles
go to NUL so SDK diagnostics cannot enter the JSON lifecycle pipe.

By default real games require AGLocalLab. -LabAdmissionFile requires matching
adapter SHA plus real Lab hall/cold/cleanup and source-preservation evidence,
rechecking all declared input digests. Only that build permits current-user
mode 2. The production manager selects it only through deployment v2 and a
profile v3 adapter manifest with matching asset digests.

Mode 2 also accepts the production state pair
`data/client-state/<installation UUID>/LocalLow` and
`Software\AGLocal\Instances\<same UUID>\PlayerPrefs`. A named mutex binds
the actual SID and private-state UUID for the full owned Job lifetime. The
original SDK namespace may be absent; it is validated without creating it.

prepare_request.py generates observer, shadow or admitted current-user requests.
State reuse requires paired normal-exit evidence and matching SID/service/state.
The legacy helper reuses the approved cached credential reader; the current-user
runner never calls it. mix-fault-proxy.py is a loopback-only test fixture.

See docs/refactor/login-adapter-native-verification-20261107.md for evidence and
remaining scope. QA paths and private evidence must not become distribution
dependencies.

`tools/deploy/import_current_user_instance.py` defaults to a read-only plan.
It imports only the qualified broker and adapter into the application snapshot;
the synthetic probes, raw Lab admission inputs and QA helpers are not runtime
dependencies. The production engine is `tools/lab/current_user_client.py`.
