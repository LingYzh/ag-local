"""Serve the bounded local H06 authentication trial over the shared voice stage."""
from __future__ import annotations

from v5_server.business import h06_local_login as _login
from v5_server.business import h06_local_voice_login as _voice


MODE = "tls-local-authentication"
ENTRY = "v5_server.business.h06_local_authentication"

ARTIFACT_ROLES = _voice.ARTIFACT_ROLES
HANDLERS = _voice.HANDLERS
DISABLED_PHASES = list(_voice.DISABLED_PHASES)

STAGE_CONTRACT = _login.StageContract(
    mode=MODE,
    entry=ENTRY,
    artifact_roles=ARTIFACT_ROLES,
    sdk_handlers=HANDLERS,
    session_mode=MODE,
    broker_mode="authentication",
    authentication_handlers=(10042, 10200),
)


def prepare(context):
    """Bind the exact authentication manifest and the already accepted voice resources."""
    return _login.prepare_common(
        context,
        contract=STAGE_CONTRACT,
        stage_resources=_voice._stage_resources,
    )


def run(context):
    """Run the explicit 10042/10043 and 10200 authentication trial."""
    return _login.run_prepared(
        context,
        prepare_fn=prepare,
        broker_mode="authentication",
    )
