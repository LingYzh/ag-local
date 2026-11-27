"""Pure H06 gateway and authentication session processing for local trials.

This module owns no sockets or listeners. It implements only the current
10038/10039 and 10042/10043 contract and records 10200 as a boundary. The
observed success result and sequence prefix are local hypotheses, not proof
that the client accepts these responses or that the header indices echo.
"""
from __future__ import annotations

import secrets
import threading
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from typing import Callable, Literal

from v5_server.network.codec import Codec, CodecError
from v5_server.network.framing import ClientFrame, ServerFrame


SCHEMA_SHA256 = "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0"
SERVER_TIME_VERIFY_ANCHOR = 316800
CS_10038 = "p10_pb.cs_10038"
SC_10039 = "p10_pb.sc_10039"
CS_10042 = "p10_pb.cs_10042"
SC_10043 = "p10_pb.sc_10043"
CS_10200 = "p10_pb.cs_10200"
CLIENT_VERSION = "307"
# The pinned native hotfix remains paired with the frozen resource version 321.
ALLOWED_CLIENT_VERSIONS = frozenset({CLIENT_VERSION, "308"})
RESOURCE_VERSION = "321"
MAX_TICKET_TTL_SECONDS = 60
MAX_RESUME_SERVER_INDEX = 0xFFFF
_UINT32_MAX = (1 << 32) - 1
_UINT64_MAX = (1 << 64) - 1

ConnectionKind = Literal["gateway", "game"]
SessionMode = Literal["gateway", "authentication"]
Clock = Callable[[], int]
TokenFactory = Callable[[], str]


class SessionError(ValueError):
    """A local, non-wire error code. No protocol error response is guessed."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _nonempty_text(value: object) -> bool:
    if type(value) is not str or not value or not value.strip():
        return False
    try:
        value.encode("utf-8", errors="strict")
    except UnicodeError:
        return False
    return True


def _is_uint(value: object, bits: int) -> bool:
    return type(value) is int and 0 <= value < (1 << bits)


def _unix_utc_seconds() -> int:
    return int(datetime.now(timezone.utc).timestamp())


@dataclass(frozen=True, repr=False)
class SessionConfig:
    """Explicit local-only identity and endpoint values supplied by startup binding."""

    account: str = field(repr=False)
    gateway_password: str = field(repr=False)
    channel_id: int
    app_id: str
    platform_type: int
    server_id: int
    game_ip: str
    game_port: int
    user_id: int
    register_timestamp: int | None = None
    uid_sign: str | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if not _nonempty_text(self.account):
            raise SessionError("invalid-local-account-config")
        if not _nonempty_text(self.gateway_password):
            raise SessionError("invalid-local-gateway-credential-config")
        if not _nonempty_text(self.app_id):
            raise SessionError("invalid-local-app-config")
        if not _is_uint(self.channel_id, 32):
            raise SessionError("invalid-local-channel-config")
        if not _is_uint(self.platform_type, 32):
            raise SessionError("invalid-local-platform-config")
        if not _is_uint(self.server_id, 32):
            raise SessionError("invalid-local-server-config")
        if self.game_ip != "127.0.0.1":
            raise SessionError("game-endpoint-must-be-loopback")
        if type(self.game_port) is not int or not 1 <= self.game_port <= 65535:
            raise SessionError("invalid-local-game-port-config")
        if not _is_uint(self.user_id, 64):
            raise SessionError("invalid-local-user-id-config")
        if self.register_timestamp is not None and not _is_uint(self.register_timestamp, 32):
            raise SessionError("invalid-local-register-timestamp-config")
        if self.uid_sign is not None and not _nonempty_text(self.uid_sign):
            raise SessionError("invalid-local-uid-sign-config")


@dataclass(frozen=True, repr=False)
class _Ticket:
    gstoken: str = field(repr=False)
    account: str = field(repr=False)
    channel_id: int
    server_id: int
    user_id: int
    timestamp: int
    expires_at: int
    resume_server_index: int = 0
    resume_generation: int = 0
    resume_bound: bool = False


@dataclass(frozen=True)
class SessionEvent:
    """Safe event metadata; it intentionally contains no identity or token."""

    phase: str
    command: int | None
    code: str


class SessionBroker:
    """Share explicitly configured local tickets across gateway and game connections."""

    def __init__(
        self,
        codec: Codec,
        config: SessionConfig,
        *,
        clock: Clock | None = None,
        token_factory: TokenFactory | None = None,
        ticket_ttl_seconds: int = MAX_TICKET_TTL_SECONDS,
    ) -> None:
        if not isinstance(codec, Codec) or codec.schema_sha256 != SCHEMA_SHA256:
            raise SessionError("unsupported-session-schema")
        required_messages = {CS_10038, SC_10039, CS_10042, SC_10043, CS_10200}
        if not required_messages.issubset(codec.messages):
            raise SessionError("session-schema-incomplete")
        if not isinstance(config, SessionConfig):
            raise SessionError("explicit-local-session-config-required")
        if type(ticket_ttl_seconds) is not int or not 1 <= ticket_ttl_seconds <= MAX_TICKET_TTL_SECONDS:
            raise SessionError("ticket-ttl-must-be-between-1-and-60-seconds")
        self._codec = codec
        self._config = config
        self._clock = _unix_utc_seconds if clock is None else clock
        self._token_factory = (
            (lambda: secrets.token_urlsafe(32)) if token_factory is None else token_factory
        )
        self._ticket_ttl_seconds = ticket_ttl_seconds
        self._tickets: dict[str, _Ticket] = {}
        self._ticket_lock = threading.Lock()
        self._resume_generation = 0

    @property
    def resume_generation(self) -> int:
        with self._ticket_lock:
            return self._resume_generation

    def new_connection(self, kind: ConnectionKind, mode: SessionMode) -> Connection:
        """Create a gateway or game handler; kind is explicit, never guessed from a frame."""
        if kind not in ("gateway", "game") or mode not in ("gateway", "authentication"):
            raise SessionError("invalid-connection-kind-or-mode")
        if mode == "authentication" and (
            self._config.register_timestamp is None or self._config.uid_sign is None
        ):
            raise SessionError("authentication-identity-fields-required")
        return Connection(self, kind=kind, mode=mode)

    def _now(self) -> int:
        try:
            value = self._clock()
        except Exception:
            raise SessionError("session-clock-failed") from None
        if not _is_uint(value, 32):
            raise SessionError("session-clock-out-of-range")
        return value

    def _prepare_ticket(self) -> _Ticket:
        now = self._now()
        try:
            gstoken = self._token_factory()
        except Exception:
            raise SessionError("local-ticket-generation-failed") from None
        if not _nonempty_text(gstoken):
            raise SessionError("local-ticket-generation-failed")
        config = self._config
        return _Ticket(
            gstoken=gstoken,
            account=config.account,
            channel_id=config.channel_id,
            server_id=config.server_id,
            user_id=config.user_id,
            timestamp=now,
            expires_at=now + self._ticket_ttl_seconds,
        )

    def _register_ticket(self, ticket: _Ticket) -> None:
        now = self._now()
        with self._ticket_lock:
            expired = [token for token, item in self._tickets.items() if now >= item.expires_at]
            for token in expired:
                del self._tickets[token]
            if now >= ticket.expires_at:
                raise SessionError("local-ticket-expired-before-issue")
            if ticket.gstoken in self._tickets:
                raise SessionError("local-ticket-generation-collision")
            ticket = replace(ticket, resume_generation=self._resume_generation)
            self._tickets[ticket.gstoken] = ticket

    def _bind_ticket_resume_server_index(self, gstoken: str, server_index: int) -> int:
        """Bind a newly issued ticket to one bounded, current-session cursor."""
        if type(server_index) is not int or not 0 <= server_index <= MAX_RESUME_SERVER_INDEX:
            raise SessionError("invalid-ticket-resume-server-index")
        now = self._now()
        with self._ticket_lock:
            ticket = self._tickets.get(gstoken) if _nonempty_text(gstoken) else None
            if ticket is None:
                raise SessionError("ticket-unavailable")
            if now >= ticket.expires_at:
                raise SessionError("ticket-expired")
            if ticket.resume_bound:
                raise SessionError("ticket-resume-server-index-already-bound")
            if self._resume_generation >= _UINT32_MAX:
                raise SessionError("ticket-resume-generation-exhausted")
            self._resume_generation += 1
            ticket = replace(
                ticket,
                resume_server_index=server_index,
                resume_generation=self._resume_generation,
                resume_bound=True,
            )
            self._tickets[gstoken] = ticket
            return self._resume_generation

    def _lookup_ticket(self, gstoken: str) -> _Ticket:
        if not _nonempty_text(gstoken):
            raise SessionError("ticket-unavailable")
        now = self._now()
        with self._ticket_lock:
            ticket = self._tickets.get(gstoken)
            if ticket is None:
                raise SessionError("ticket-unavailable")
            if now >= ticket.expires_at:
                raise SessionError("ticket-expired")
            if ticket.resume_bound and ticket.resume_generation != self._resume_generation:
                raise SessionError("ticket-resume-stale")
            return ticket

    def _consume_ticket(self, expected: _Ticket) -> None:
        now = self._now()
        with self._ticket_lock:
            current = self._tickets.get(expected.gstoken)
            if current is None or current != expected:
                raise SessionError("ticket-unavailable")
            if now >= current.expires_at:
                raise SessionError("ticket-expired")
            if current.resume_bound and current.resume_generation != self._resume_generation:
                raise SessionError("ticket-resume-stale")
            del self._tickets[expected.gstoken]

    def _validate_game_request(self, values: dict) -> _Ticket:
        config = self._config
        if values["account"] != config.account:
            raise SessionError("ticket-account-mismatch")
        if values["channel_id"] != config.channel_id:
            raise SessionError("ticket-channel-mismatch")
        if values["server_id"] != config.server_id:
            raise SessionError("ticket-server-mismatch")
        if values["user_id"] != config.user_id:
            raise SessionError("ticket-user-mismatch")
        if values["type"] != 0:
            raise SessionError("unsupported-auth-type")
        if "client_vs" not in values or values["client_vs"] not in ALLOWED_CLIENT_VERSIONS:
            raise SessionError("auth-client-version-mismatch")
        if "resource_vs" not in values or values["resource_vs"] != RESOURCE_VERSION:
            raise SessionError("auth-resource-version-mismatch")
        if "platform_type" in values and values["platform_type"] != config.platform_type:
            raise SessionError("ticket-platform-mismatch")
        if "app_id" in values and values["app_id"] != config.app_id:
            raise SessionError("ticket-app-mismatch")
        ticket = self._lookup_ticket(values["gstoken"])
        if values["account"] != ticket.account:
            raise SessionError("ticket-account-mismatch")
        if values["channel_id"] != ticket.channel_id:
            raise SessionError("ticket-channel-mismatch")
        if values["server_id"] != ticket.server_id:
            raise SessionError("ticket-server-mismatch")
        if values["user_id"] != ticket.user_id:
            raise SessionError("ticket-user-mismatch")
        if values["gstoken"] != ticket.gstoken:
            raise SessionError("ticket-token-mismatch")
        if values["timestamp"] != ticket.timestamp:
            raise SessionError("ticket-timestamp-mismatch")
        return ticket


class Connection:
    """Pure one-connection request handler with an explicit kind and response mode."""

    def __init__(self, broker: SessionBroker, *, kind: ConnectionKind, mode: SessionMode):
        if not isinstance(broker, SessionBroker):
            raise SessionError("session-broker-required")
        if kind not in ("gateway", "game") or mode not in ("gateway", "authentication"):
            raise SessionError("invalid-connection-kind-or-mode")
        self._broker = broker
        self.kind = kind
        self.mode = mode
        self._state = "open"
        self._resume_server_index = 0
        self._events: list[SessionEvent] = []
        self._lock = threading.Lock()

    @property
    def state(self) -> str:
        return self._state

    @property
    def events(self) -> tuple[SessionEvent, ...]:
        return tuple(self._events)

    def handle(self, frame: ClientFrame) -> ServerFrame | None:
        with self._lock:
            command = frame.command if isinstance(frame, ClientFrame) and type(frame.command) is int else None
            try:
                if self._state in ("complete", "failed"):
                    raise SessionError("connection-closed")
                allow_resume_server_index = (
                    self.kind == "game" and self.mode == "authentication" and
                    ((self._state == "open" and command == 10042) or
                     (self._state == "authenticated" and command == 10200))
                )
                self._validate_client_header(
                    frame, allow_resume_server_index=allow_resume_server_index
                )
                if self.kind == "gateway":
                    return self._handle_gateway(frame)
                return self._handle_game(frame)
            except SessionError as error:
                phase = self._phase()
                self._state = "failed"
                self._record_event(phase, command, error.code)
                raise

    def _phase(self) -> str:
        if self.kind == "gateway":
            return "gateway"
        if self.mode == "gateway":
            return "game_observation"
        if self._state == "authenticated":
            return "initialization_boundary"
        return "authentication"

    def _record_event(self, phase: str, command: int | None, code: str) -> None:
        self._events.append(SessionEvent(phase=phase, command=command, code=code))

    @staticmethod
    def _validate_client_header(
        frame: ClientFrame, *, allow_resume_server_index: bool = False
    ) -> None:
        if not isinstance(frame, ClientFrame):
            raise SessionError("client-frame-required")
        if type(frame.command) is not int or not 1 <= frame.command <= 0xFFFFFFFF:
            raise SessionError("invalid-client-command")
        if type(frame.marker) is not int or frame.marker != 8:
            raise SessionError("unsupported-client-prefix")
        if type(frame.index) is not int or frame.index != 0:
            raise SessionError("unsupported-client-prefix")
        if (type(frame.server_index) is not int or
                (allow_resume_server_index and
                 not 0 <= frame.server_index <= MAX_RESUME_SERVER_INDEX) or
                (not allow_resume_server_index and frame.server_index != 0)):
            raise SessionError("unsupported-client-prefix")
        if type(frame.body) is not bytes:
            raise SessionError("invalid-client-body")

    def _decode(self, message_name: str, body: bytes) -> dict:
        try:
            return self._broker._codec.decode(message_name, body)
        except CodecError:
            raise SessionError("protobuf-decode-failed") from None

    def _encode(self, message_name: str, values: dict) -> bytes:
        fields = self._broker._codec.messages[message_name]
        required = {item.name for item in fields if item.label == "required"}
        if not required.issubset(values):
            raise SessionError("required-response-field-unset")
        try:
            return self._broker._codec.encode(message_name, values)
        except CodecError:
            raise SessionError("protobuf-encode-failed") from None

    @staticmethod
    def _server_frame(command: int, body: bytes, *, server_index: int = 0) -> ServerFrame:
        # The default is the observed initial prefix; a bound resume ticket may echo
        # its checked client cursor in the response's server_index field.
        return ServerFrame(
            command=command, index=0, server_index=server_index, body=body, compress=0
        )

    def _handle_gateway(self, frame: ClientFrame) -> ServerFrame:
        if self._state != "open" or frame.command != 10038:
            raise SessionError("unexpected-gateway-frame")
        values = self._decode(CS_10038, frame.body)
        config = self._broker._config
        if values["account"] != config.account:
            raise SessionError("gateway-account-mismatch")
        if values["token"] != config.gateway_password:
            raise SessionError("gateway-credential-mismatch")
        if values["channel_id"] != config.channel_id:
            raise SessionError("gateway-channel-mismatch")
        if values["app_id"] != config.app_id:
            raise SessionError("gateway-app-mismatch")
        if "platform_type" in values and values["platform_type"] != config.platform_type:
            raise SessionError("gateway-platform-mismatch")

        ticket = self._broker._prepare_ticket()
        # result=0 is inferred from ordinary current traffic and the current isSuccess comparison.
        response_values = {
            "result": 0,
            "server_id": ticket.server_id,
            "ip": config.game_ip,
            "port": config.game_port,
            "user_id": ticket.user_id,
            "gstoken": ticket.gstoken,
            "timestamp": ticket.timestamp,
        }
        body = self._encode(SC_10039, response_values)
        self._broker._register_ticket(ticket)
        self._state = "complete"
        self._record_event("gateway", 10038, "gateway_ticket_issued")
        return self._server_frame(10039, body)

    def _handle_game(self, frame: ClientFrame) -> ServerFrame | None:
        if self._state == "authenticated":
            if frame.command != 10200:
                raise SessionError("unexpected-game-frame-after-auth")
            if frame.server_index != self._resume_server_index:
                raise SessionError("invalid-resume-server-index")
            values = self._decode(CS_10200, frame.body)
            if values:
                raise SessionError("unsupported-10200-payload")
            self._state = "complete"
            self._record_event("initialization_boundary", 10200, "boundary_10200")
            return None
        if self._state != "open" or frame.command != 10042:
            raise SessionError("unexpected-game-frame")

        values = self._decode(CS_10042, frame.body)
        ticket = self._broker._validate_game_request(values)
        if frame.server_index != ticket.resume_server_index:
            raise SessionError("ticket-resume-server-index-mismatch")
        if self.mode == "gateway":
            self._state = "complete"
            self._record_event("game_observation", 10042, "observed_10042")
            return None

        timestamp = self._broker._now()
        if timestamp >= ticket.expires_at:
            raise SessionError("ticket-expired")
        config = self._broker._config
        response_values = {
            "result": 0,
            "register_timestamp": config.register_timestamp,
            "timestamp": timestamp,
            "verify_timestamp": SERVER_TIME_VERIFY_ANCHOR,
            "uid_sign": config.uid_sign,
        }
        body = self._encode(SC_10043, response_values)
        self._broker._consume_ticket(ticket)
        self._state = "authenticated"
        self._resume_server_index = ticket.resume_server_index
        self._record_event("authentication", 10042, "local_auth_accepted")
        return self._server_frame(
            10043, body, server_index=ticket.resume_server_index
        )
