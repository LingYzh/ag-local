"""Bounded pure decoding for observed battle result reports.

This module does not read transport state, open sockets, or award rewards.
Seizure reports discard raw statistics and expose only the observed wave index;
fixed prologue reports retain their bounded, validated statistics for the
separate prologue settlement path.
"""
from __future__ import annotations

from dataclasses import dataclass, field


MAX_BATTLE_REPORT_BYTES = 64 * 1024
MAX_PACKED_STATS = 256
MAX_PROTO_FIELDS = 4096
UINT32_MAX = 0xFFFF_FFFF
UINT64_MAX = 0xFFFF_FFFF_FFFF_FFFF
MAX_FIELD_NUMBER = (1 << 29) - 1
_RESERVED_FIELD_RANGE = range(19_000, 20_000)
_SEIZURE_STAGE_ID = 3_070_120
_WAVE_STAT_ID = 42
_SUPPORTED_SCORE_RATES = frozenset(((1, 1), (6, 5)))


class BattleReportError(ValueError):
    """Malformed, unsupported, or out-of-scope battle report data."""


def _encode_varint(value: int) -> bytes:
    output = bytearray()
    while value >= 0x80:
        output.append((value & 0x7F) | 0x80)
        value >>= 7
    output.append(value)
    return bytes(output)


def _read_varint(data: bytes, offset: int) -> tuple[int, int]:
    value = 0
    start = offset
    for index in range(10):
        if offset >= len(data):
            raise BattleReportError("truncated varint")
        byte = data[offset]
        offset += 1
        if index == 9 and byte > 1:
            raise BattleReportError("varint exceeds uint64")
        value |= (byte & 0x7F) << (index * 7)
        if byte < 0x80:
            if data[start:offset] != _encode_varint(value):
                raise BattleReportError("noncanonical varint")
            return value, offset
    raise BattleReportError("unterminated varint")


def _read_key(data: bytes, offset: int) -> tuple[int, int, int]:
    key, offset = _read_varint(data, offset)
    number, wire_type = key >> 3, key & 0x07
    if (number == 0 or number > MAX_FIELD_NUMBER or
            number in _RESERVED_FIELD_RANGE):
        raise BattleReportError("invalid protobuf field number")
    if wire_type > 5:
        raise BattleReportError("invalid protobuf wire type")
    return number, wire_type, offset


def _read_length_delimited(data: bytes, offset: int) -> tuple[bytes, int]:
    size, offset = _read_varint(data, offset)
    end = offset + size
    if end > len(data):
        raise BattleReportError("truncated length-delimited field")
    return data[offset:end], end


def _skip_value(data: bytes, offset: int, number: int, wire_type: int,
                *, depth: int = 0) -> int:
    """Skip one unknown protobuf value, validating its full bounded encoding."""
    if wire_type == 0:
        _, offset = _read_varint(data, offset)
        return offset
    if wire_type == 1:
        end = offset + 8
        if end > len(data):
            raise BattleReportError("truncated fixed64 field")
        return end
    if wire_type == 2:
        _, offset = _read_length_delimited(data, offset)
        return offset
    if wire_type == 3:
        if depth >= 16:
            raise BattleReportError("protobuf group nesting limit exceeded")
        while offset < len(data):
            child_number, child_wire, offset = _read_key(data, offset)
            if child_wire == 4:
                if child_number != number:
                    raise BattleReportError("mismatched protobuf end group")
                return offset
            offset = _skip_value(data, offset, child_number, child_wire,
                                 depth=depth + 1)
        raise BattleReportError("unterminated protobuf group")
    if wire_type == 4:
        raise BattleReportError("unexpected protobuf end group")
    if wire_type == 5:
        end = offset + 4
        if end > len(data):
            raise BattleReportError("truncated fixed32 field")
        return end
    raise BattleReportError("invalid protobuf wire type")


def _read_u32(data: bytes, offset: int) -> tuple[int, int]:
    value, offset = _read_varint(data, offset)
    if value > UINT32_MAX:
        raise BattleReportError("uint32 field is out of range")
    return value, offset


def _read_packed_u32(data: bytes) -> tuple[int, ...]:
    values: list[int] = []
    offset = 0
    while offset < len(data):
        if len(values) >= MAX_PACKED_STATS:
            raise BattleReportError("packed statistic count exceeds limit")
        value, offset = _read_u32(data, offset)
        values.append(value)
    if not values:
        raise BattleReportError("packed statistic array must not be empty")
    return tuple(values)


def _parse_nested_stats(data: bytes, *, allow_no_stats: bool = False
                        ) -> tuple[int, tuple[int, ...], tuple[int, ...]]:
    elapsed_ms: int | None = None
    stat_ids: tuple[int, ...] | None = None
    stat_values: tuple[int, ...] | None = None
    seen: set[int] = set()
    offset = 0
    field_count = 0
    while offset < len(data):
        field_count += 1
        if field_count > MAX_PROTO_FIELDS:
            raise BattleReportError("nested protobuf field count exceeds limit")
        number, wire_type, offset = _read_key(data, offset)
        if number in (2, 14, 15):
            if number in seen:
                raise BattleReportError("duplicate known nested field")
            seen.add(number)
            expected_wire = 0 if number == 2 else 2
            if wire_type != expected_wire:
                raise BattleReportError("known nested field has wrong wire type")
            if number == 2:
                elapsed_ms, offset = _read_u32(data, offset)
            else:
                packed, offset = _read_length_delimited(data, offset)
                values = _read_packed_u32(packed)
                if number == 14:
                    stat_ids = values
                else:
                    stat_values = values
        else:
            offset = _skip_value(data, offset, number, wire_type)

    if elapsed_ms is None:
        raise BattleReportError("required nested field is absent")
    if allow_no_stats and stat_ids is None and stat_values is None:
        return elapsed_ms, (), ()
    if stat_ids is None or stat_values is None:
        raise BattleReportError("required nested field is absent")
    if len(stat_ids) != len(stat_values):
        raise BattleReportError("packed statistic arrays have different lengths")
    if len(set(stat_ids)) != len(stat_ids):
        raise BattleReportError("statistic IDs must be unique")
    return elapsed_ms, stat_ids, stat_values


def _parse_seizure_stats(data: bytes, *, require_wave: bool) -> tuple[int, int]:
    elapsed_ms, stat_ids, stat_values = _parse_nested_stats(data, allow_no_stats=not require_wave)
    if _WAVE_STAT_ID in stat_ids:
        return elapsed_ms, stat_values[stat_ids.index(_WAVE_STAT_ID)]
    if require_wave:
        raise BattleReportError("required seizure wave statistic is absent")
    return elapsed_ms, 0


def _parse_nested_prologue(
    data: bytes,
    *,
    preserve_resurrection: bool = False,
    preserve_falls: bool = False,
    preserve_hits: bool = False,
) -> tuple[int, int, tuple[int, ...], tuple[int, ...], int | None, int | None, int | None]:
    """Parse shared statistics and the fixed-stage fields enabled by caller."""
    elapsed_ms, stat_ids, stat_values = _parse_nested_stats(data)
    dead_count = 0
    seen_dead_count = False
    resurrect_times = None
    falls = None
    hits = None
    offset = 0
    field_count = 0
    while offset < len(data):
        field_count += 1
        if field_count > MAX_PROTO_FIELDS:
            raise BattleReportError("nested protobuf field count exceeds limit")
        number, wire_type, offset = _read_key(data, offset)
        if number == 4 and preserve_hits:
            if wire_type != 0 or hits is not None:
                raise BattleReportError("invalid prologue hit-count field")
            hits, offset = _read_u32(data, offset)
        elif number == 6 and preserve_falls:
            if wire_type != 0 or falls is not None:
                raise BattleReportError("invalid prologue fall-count field")
            falls, offset = _read_u32(data, offset)
        elif number == 3 or (number == 9 and preserve_resurrection):
            if number == 3 and seen_dead_count:
                raise BattleReportError("duplicate prologue dead-count field")
            if number == 9 and resurrect_times is not None:
                raise BattleReportError("duplicate prologue resurrection field")
            if wire_type != 0:
                field_name = "dead-count" if number == 3 else "resurrection"
                raise BattleReportError(f"prologue {field_name} field has wrong wire type")
            value, offset = _read_u32(data, offset)
            if number == 3:
                dead_count = value
                seen_dead_count = True
            else:
                resurrect_times = value
        else:
            offset = _skip_value(data, offset, number, wire_type)
    return elapsed_ms, dead_count, stat_ids, stat_values, resurrect_times, falls, hits


@dataclass(frozen=True, slots=True)
class BattleReport:
    """Minimal immutable result projection; raw statistic arrays are discarded."""

    battle_id: int
    player_id: int
    outcome: int
    elapsed_ms: int
    seizure_wave_index: int

    def __post_init__(self) -> None:
        for name in ("battle_id", "player_id"):
            value = getattr(self, name)
            if type(value) is not int or not 0 <= value <= UINT64_MAX:
                raise BattleReportError(f"{name} must be uint64")
        if type(self.outcome) is not int or self.outcome not in (1, 2, 3):
            raise BattleReportError("invalid seizure outcome")
        for name in ("elapsed_ms", "seizure_wave_index"):
            value = getattr(self, name)
            if type(value) is not int or not 0 <= value <= UINT32_MAX:
                raise BattleReportError(f"{name} must be uint32")


@dataclass(frozen=True, slots=True)
class PrologueReport:
    """Fixed-trial result projection with bounded, validated packed statistics."""

    battle_id: int
    player_id: int
    outcome: int
    elapsed_ms: int
    stat_ids: tuple[int, ...]
    stat_values: tuple[int, ...]
    dead_count: int = 0
    fall_down_num: int | None = field(default=None, kw_only=True)
    hit_count: int | None = field(default=None, kw_only=True)

    def __post_init__(self) -> None:
        for name in ("battle_id", "player_id"):
            value = getattr(self, name)
            if type(value) is not int or not 0 <= value <= UINT64_MAX:
                raise BattleReportError(f"{name} must be uint64")
        if type(self.outcome) is not int or self.outcome not in (1, 3):
            raise BattleReportError("outcome must be 1 or 3")
        if type(self.elapsed_ms) is not int or not 0 <= self.elapsed_ms <= UINT32_MAX:
            raise BattleReportError("elapsed_ms must be uint32")
        if type(self.dead_count) is not int or not 0 <= self.dead_count <= UINT32_MAX:
            raise BattleReportError("dead_count must be uint32")
        if self.fall_down_num is not None and (type(self.fall_down_num) is not int
                                               or not 0 <= self.fall_down_num <= UINT32_MAX):
            raise BattleReportError("fall_down_num must be uint32")
        if self.hit_count is not None and (type(self.hit_count) is not int or not 0 <= self.hit_count <= UINT32_MAX):
            raise BattleReportError("hit_count must be uint32")
        if type(self.stat_ids) is not tuple or type(self.stat_values) is not tuple:
            raise BattleReportError("prologue statistics must be immutable tuples")
        if not 1 <= len(self.stat_ids) <= MAX_PACKED_STATS:
            raise BattleReportError("packed statistic count exceeds limit")
        if len(self.stat_ids) != len(self.stat_values):
            raise BattleReportError("packed statistic arrays have different lengths")
        for value in self.stat_ids + self.stat_values:
            if type(value) is not int or not 0 <= value <= UINT32_MAX:
                raise BattleReportError("packed statistic value must be uint32")
        if len(set(self.stat_ids)) != len(self.stat_ids):
            raise BattleReportError("statistic IDs must be unique")


@dataclass(frozen=True, slots=True)
class PrologueReportWithResurrection(PrologueReport):
    """A prologue result with a validated or stage-normalized field-9 count."""
    resurrect_times: int = 0

    def __post_init__(self) -> None:
        PrologueReport.__post_init__(self)
        if type(self.resurrect_times) is not int or not 0 <= self.resurrect_times <= UINT32_MAX:
            raise BattleReportError("prologue resurrection count must be uint32")


@dataclass(frozen=True, slots=True)
class ModeReport(PrologueReport):
    """New persistent modes may consume APC's bounded field-10 HP contract.

    This field mapping comes from the frozen APC parser, not a locally
    captured native battle. Absent characters remain unknown, including zero
    HP only when a character row actually supplies a valid positive maximum.
    """
    characters: tuple[tuple[int, int, int], ...] | None = None
    enemy_dead_num: int | None = None
    resurrect_times: int = 0
    total_hitted_num: int | None = None

    def __post_init__(self):
        PrologueReport.__post_init__(self)
        if (self.total_hitted_num is not None and
                (type(self.total_hitted_num) is not int or not 0 <= self.total_hitted_num <= UINT32_MAX)):
            raise BattleReportError('mode hit count')
        if type(self.resurrect_times) is not int or not 0 <= self.resurrect_times <= UINT32_MAX:
            raise BattleReportError('mode resurrection count')
        if (self.enemy_dead_num is not None and
                (type(self.enemy_dead_num) is not int or not 0 <= self.enemy_dead_num <= UINT32_MAX)):
            raise BattleReportError('mode enemy count')
        if self.characters is None:
            return
        if type(self.characters) is not tuple or not 1 <= len(self.characters) <= 32:
            raise BattleReportError('mode character count')
        seen = set()
        for row in self.characters:
            if (type(row) is not tuple or len(row) != 3 or any(type(v) is not int for v in row)
                    or not 0 < row[0] <= 0x7fffffff or row[0] in seen
                    or not -0x8000000000000000 <= row[1] <= row[2] <= 0x7fffffffffffffff or row[2] <= 0):
                raise BattleReportError('mode character HP')
            seen.add(row[0])


def _parse_mode_details(nested):
    """APC fields4/9/10/11; absent hit/HP/kill evidence remains unknown."""
    offset = count = 0
    characters = []
    character_slots = 0
    enemy_dead_num = None
    resurrect_times = None
    total_hitted_num = None
    while offset < len(nested):
        count += 1
        if count > MAX_PROTO_FIELDS:
            raise BattleReportError('mode field count')
        number, wire, offset = _read_key(nested, offset)
        if number == 4:
            if wire != 0 or total_hitted_num is not None:
                raise BattleReportError('mode hit count field')
            total_hitted_num, offset = _read_u32(nested, offset)
            continue
        if number == 9:
            if wire != 0 or resurrect_times is not None:
                raise BattleReportError('mode resurrection count field')
            resurrect_times, offset = _read_u32(nested, offset)
            continue
        if number == 11:
            if wire != 0 or enemy_dead_num is not None:
                raise BattleReportError('mode enemy count field')
            enemy_dead_num, offset = _read_u32(nested, offset)
            continue
        if number != 10:
            offset = _skip_value(nested, offset, number, wire)
            continue
        character_slots += 1
        if wire != 2 or character_slots > 32:
            raise BattleReportError('mode character field')
        raw, offset = _read_length_delimited(nested, offset)
        if not raw:
            continue
        fields = {}; pos = inner_count = 0
        while pos < len(raw):
            inner_count += 1
            if inner_count > MAX_PROTO_FIELDS:
                raise BattleReportError('mode character field count')
            field, kind, pos = _read_key(raw, pos)
            if field in (1, 2, 3):
                if kind != 0 or field in fields:
                    raise BattleReportError('mode character scalar')
                fields[field], pos = _read_varint(raw, pos)
            else:
                pos = _skip_value(raw, pos, field, kind)
        hp, maximum = fields.get(2, 0), fields.get(3, 0)
        if hp >= 1 << 63:
            hp -= 1 << 64
        if maximum >= 1 << 63:
            maximum -= 1 << 64
        characters.append((fields.get(1, 0), hp, maximum))
    if character_slots and not characters:
        raise BattleReportError('mode character count')
    return (tuple(characters) if characters else None), enemy_dead_num, resurrect_times or 0, total_hitted_num


def _parse_report_envelope(body: bytes, *, allow_defeat: bool = False) -> tuple[int, int, int, bytes]:
    """Parse shared opcode-132 top-level fields with the common hard bounds."""
    if type(body) is not bytes:
        raise BattleReportError("battle report body must be bytes")
    if len(body) > MAX_BATTLE_REPORT_BYTES:
        raise BattleReportError("battle report body exceeds 64 KiB")

    values: dict[int, int | bytes] = {}
    offset = 0
    field_count = 0
    while offset < len(body):
        field_count += 1
        if field_count > MAX_PROTO_FIELDS:
            raise BattleReportError("top-level protobuf field count exceeds limit")
        number, wire_type, offset = _read_key(body, offset)
        if number in (1, 2, 3, 4):
            if number in values:
                raise BattleReportError("duplicate known top-level field")
            expected_wire = 2 if number == 4 else 0
            if wire_type != expected_wire:
                raise BattleReportError("known top-level field has wrong wire type")
            if number == 4:
                values[number], offset = _read_length_delimited(body, offset)
            else:
                values[number], offset = _read_varint(body, offset)
        else:
            offset = _skip_value(body, offset, number, wire_type)

    if any(number not in values for number in (1, 2, 3, 4)):
        raise BattleReportError("required top-level field is absent")
    battle_id = values[1]
    player_id = values[2]
    outcome = values[3]
    nested = values[4]
    assert type(battle_id) is int and type(player_id) is int
    assert type(outcome) is int and type(nested) is bytes
    if outcome not in (1, 3) and not (allow_defeat and outcome == 2):
        raise BattleReportError("unsupported battle outcome")
    return battle_id, player_id, outcome, nested


def parse_battle_report(body: bytes) -> BattleReport:
    """Parse the observed seizure opcode-132 protobuf body."""
    battle_id, player_id, outcome, nested = _parse_report_envelope(body, allow_defeat=True)
    # An early defeat or exit can precede the first wave statistic.
    elapsed_ms, wave_index = _parse_seizure_stats(nested, require_wave=outcome == 1)
    return BattleReport(battle_id, player_id, outcome, elapsed_ms, wave_index)


def parse_prologue_report(body: bytes, *, preserve_resurrection: bool = False,
                          preserve_falls: bool = False, preserve_hits: bool = False) -> PrologueReport:
    """Parse the optional ordinary battle counters used by this stage."""
    battle_id, player_id, outcome, nested = _parse_report_envelope(body)
    elapsed_ms, dead_count, stat_ids, stat_values, resurrect_times, falls, hits = _parse_nested_prologue(
        nested, preserve_resurrection=preserve_resurrection, preserve_falls=preserve_falls, preserve_hits=preserve_hits,
    )
    report_type = PrologueReport if resurrect_times is None else PrologueReportWithResurrection
    arguments = (battle_id, player_id, outcome, elapsed_ms, stat_ids, stat_values, dead_count)
    if resurrect_times is not None:
        arguments += (resurrect_times,)
    return report_type(*arguments, fall_down_num=(falls or 0) if preserve_falls else None,
                       hit_count=(hits or 0) if preserve_hits else None)


def parse_mode_report(body: bytes) -> ModeReport:
    """Parse only the explicitly opted-in p49/p88/p18 character contract."""
    battle_id, player_id, outcome, nested = _parse_report_envelope(body)
    elapsed_ms, dead_count, stat_ids, stat_values, _, _, _ = _parse_nested_prologue(
        nested, preserve_resurrection=True,
    )
    characters, enemy_dead_num, resurrect_times, total_hitted_num = _parse_mode_details(nested)
    return ModeReport(battle_id, player_id, outcome, elapsed_ms, stat_ids, stat_values,
                      dead_count, characters, enemy_dead_num, resurrect_times, total_hitted_num)


def calculate_seizure_score(report: BattleReport, *, stage_id: int,
                            rate_numerator: int, rate_denominator: int) -> int:
    """Calculate the observed seizure score as 300 * wave index * explicit rate."""
    if not isinstance(report, BattleReport):
        raise BattleReportError("report must be a BattleReport")
    if type(stage_id) is not int or stage_id != _SEIZURE_STAGE_ID:
        raise BattleReportError("score calculation is limited to seizure stage 3070120")
    if (type(rate_numerator) is not int or type(rate_denominator) is not int or
            (rate_numerator, rate_denominator) not in _SUPPORTED_SCORE_RATES):
        raise BattleReportError("unsupported explicit score rate")
    base_score = 300 * report.seizure_wave_index
    scaled_score, remainder = divmod(base_score * rate_numerator, rate_denominator)
    if remainder:
        raise BattleReportError("score rate does not produce an integral result")
    if scaled_score > UINT32_MAX:
        raise BattleReportError("calculated score exceeds uint32")
    return scaled_score


__all__ = (
    "BattleReport",
    "BattleReportError",
    "MAX_BATTLE_REPORT_BYTES",
    "MAX_PACKED_STATS",
    "PrologueReport",
    "PrologueReportWithResurrection",
    "calculate_seizure_score",
    "parse_battle_report",
    "parse_prologue_report",
)
