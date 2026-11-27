"""Locally issued, owner-bound battle/story sessions; no save writes."""
from __future__ import annotations

from dataclasses import dataclass
import secrets
import time

from v5_server.network.battle_report import (
    BattleReport, PrologueReport, PrologueReportWithResurrection, ModeReport,
)
from v5_server.business.h08_prologue_rules import STAGES as PROLOGUE_STAGES
from v5_server.business.h08_resource_battle_rules import SUPPORTED_STAGE_IDS as RESOURCE_STAGES
from v5_server.business.h08_equip_battle_rules import SUPPORTED_STAGE_IDS as EQUIP_STAGES
from v5_server.business.h08_weekly_mode_rules import ALL_BOSS_RULES as WEEKLY_BOSS_RULES
from v5_server.business.h08_weekly_mode_rules import BLACK_ZONE_RULES


STAGE_ID = 3070120
MAX_SESSION_SECONDS = 600
MAX_STORY_SESSION_SECONDS = 3600
BLACK_ZONE_STAGES = frozenset(stage for rule in BLACK_ZONE_RULES.values()
                              for group in rule["stage_groups"] for stage in group)


class BattleSessionError(ValueError):
    pass


@dataclass
class BattleSession:
    battle_id: int
    player_id: int
    owner: object
    started_at: float
    stage_id: int = STAGE_ID
    peer: object = None
    ready_at: float | None = None
    report: BattleReport | PrologueReport | ModeReport | None = None
    settled: bool = False
    response: tuple | None = None
    hero_ids: tuple[int, ...] = ()
    mode: str = "seizure"
    battle_times: int = 1
    selection_snapshot: object = None
    wire_dest: int | None = None


class BattleSessions:
    """One active battle for the single local account, with a bounded lifetime.

    UDP can only attach after TCP has issued a battle. Replayed results cannot
    replace an accepted report. The caller commits the save before mark_settled.
    The callback checks the authenticated game connection's current lease.
    """

    def __init__(self, owner_valid, *, clock=time.monotonic, id_factory=None):
        self._owner_valid = owner_valid
        self._clock = clock
        self._id_factory = id_factory or (lambda: secrets.randbelow((1 << 52) - 1) + 1)
        self._session: BattleSession | None = None

    def current(self) -> BattleSession | None:
        session = self._session
        if session is not None and (
            not self._owner_valid(session.owner)
            or self._clock() - session.started_at > (
                MAX_STORY_SESSION_SECONDS if session.mode in ('story', 'skuld_story', 'summer_pub_story') else MAX_SESSION_SECONDS)
        ):
            self._session = None
            return None
        return session

    def issue(self, owner, player_id: int, *, stage_id: int = STAGE_ID,
              mode: str = "seizure", selection_snapshot=None,
              wire_dest: int | None = None) -> BattleSession:
        if not self._owner_valid(owner) or type(player_id) is not int or not 1 <= player_id < 1 << 64:
            raise BattleSessionError("battle-owner-invalid")
        previous = self.current()
        if type(stage_id) is not int or not 1 <= stage_id <= 0xFFFFFFFF:
            raise BattleSessionError("battle-stage-invalid")
        valid_mode_stage = (
            mode == "seizure" and 3070101 <= stage_id <= 3070126
            or mode == "prologue" and stage_id in PROLOGUE_STAGES
            or mode == "resource" and stage_id in RESOURCE_STAGES | EQUIP_STAGES
            or mode == "hero_trial" and stage_id == 4031170
            or mode == "story"
        )
        if mode == "black_zone":
            valid_mode_stage = stage_id in BLACK_ZONE_STAGES
        elif mode == 'mythic_normal':
            valid_mode_stage = 3026001 <= stage_id <= 3026013 or 3027001 <= stage_id <= 3027039
        elif mode == "dream_reconstruction":
            valid_mode_stage = stage_id in {row["stage_id"] for row in WEEKLY_BOSS_RULES.values()}
        elif mode == 'dream_normal':
            from v5_server.business.h09_dream_normal_data import STAGE_IDS
            valid_mode_stage = stage_id in STAGE_IDS
        elif mode == 'warchess':
            from v5_server.business.h09_warchess_battle import STAGES
            valid_mode_stage = stage_id in STAGES
        elif mode == 'polyhedron':
            from v5_server.business.h09_polyhedron_battle import STAGES
            valid_mode_stage = stage_id in STAGES
        elif mode == 'pinball':
            from v5_server.business.h09_pinball_battle_rules import STAGES
            valid_mode_stage = stage_id in STAGES
        elif mode == 'rogueteam':
            from v5_server.business.h09_rogueteam_battle import STAGES
            valid_mode_stage = stage_id in STAGES
        elif mode == 'ash_shoot':
            from v5_server.business.h09_ash_data import REAL_STAGE_IDS
            valid_mode_stage = stage_id in REAL_STAGE_IDS
        elif mode == 'osiris':
            from .h09_osiris_battle import STAGES
            valid_mode_stage = stage_id in STAGES
        elif mode == 'hodur':
            from .h09_hodur_battle import STAGES
            valid_mode_stage = stage_id in STAGES
        elif mode == 'tower':
            from .h09_tower_battle import STAGES
            valid_mode_stage = stage_id in STAGES
        elif mode == 'teaching':
            from .h09_teaching_battle import STAGES
            valid_mode_stage = stage_id in STAGES
        elif mode == 'core_normal':
            from .h09_core_verification_data import NORMAL_BATTLE_STAGE_IDS
            valid_mode_stage = stage_id in NORMAL_BATTLE_STAGE_IDS
        elif mode == 'core_challenge':
            from .h09_core_challenge_scope import get_stage_identities
            valid_mode_stage = stage_id in {identity[1] for identity in get_stage_identities()}
        elif mode == 'sphero':
            from .h09_sphero_data import STAGE_IDS
            valid_mode_stage = stage_id in STAGE_IDS
        elif mode == 'pt_scroll':
            from .h09_pt_scroll_rules import STAGE_IDS
            valid_mode_stage = stage_id in STAGE_IDS
        elif mode == 'quanzhou':
            from .h09_quanzhou_data import SEA_BY_RESOURCE_STAGE, SAND_BATTLES
            valid_mode_stage = stage_id in SEA_BY_RESOURCE_STAGE or stage_id in SAND_BATTLES
        elif mode == 'summer_board':
            from .h09_summer_board_battle import STAGES
            valid_mode_stage = stage_id in STAGES
        elif mode in ('summer_pub', 'summer_pub_story'):
            from .h09_summer_pub import REAL_LEVELS, BATTLES
            valid_mode_stage = stage_id in REAL_LEVELS and (BATTLES[stage_id]['tag'] == 2) == (mode == 'summer_pub_story')
        elif mode in ('skuld', 'skuld_story'):
            from .h09_skuld_data import DIRECT_BATTLE_IDS, NATIVE_BATTLES
            valid_mode_stage = (stage_id in DIRECT_BATTLE_IDS and
                (NATIVE_BATTLES[stage_id]['tag'] == 2) == (mode == 'skuld_story'))
        if mode not in ("seizure", "prologue", "resource", "story", "pt_scroll",
                        "black_zone", "dream_reconstruction", "dream_normal", "mythic_normal", "hero_trial", 'warchess', 'polyhedron', 'pinball', 'rogueteam', 'ash_shoot', 'skuld', 'skuld_story', 'summer_pub_story', 'summer_pub', 'summer_board', 'quanzhou', 'osiris', 'hodur', 'tower', 'teaching', 'core_normal', 'core_challenge', 'sphero') or not valid_mode_stage:
            raise BattleSessionError("battle-stage-invalid")
        if mode in ("black_zone", "dream_reconstruction", "dream_normal", "mythic_normal", 'warchess', 'polyhedron', 'pinball', 'rogueteam', 'ash_shoot', 'skuld', 'skuld_story', 'summer_pub_story', 'summer_pub', 'summer_board', 'osiris', 'hodur', 'tower', 'teaching', 'core_normal', 'core_challenge', 'sphero', 'pt_scroll') and selection_snapshot is None:
            raise BattleSessionError("battle-selection-required")
        if (wire_dest is not None and
                (type(wire_dest) is not int or not 0 <= wire_dest <= 0xFFFFFFFF)):
            raise BattleSessionError("battle-wire-dest-invalid")
        if previous is not None and previous.report is not None and not previous.settled:
            raise BattleSessionError("battle-already-active")
        battle_id = self._id_factory()
        if (type(battle_id) is not int or not 1 <= battle_id < 1 << 52
                or previous is not None and battle_id == previous.battle_id):
            raise BattleSessionError("battle-id-invalid")
        session = BattleSession(
            battle_id, player_id, owner, self._clock(), stage_id=stage_id, mode=mode,
            selection_snapshot=selection_snapshot,
            wire_dest=stage_id if wire_dest is None else wire_dest,
        )
        self._session = session
        return session

    def cancel(self, session):
        if self._session is session and session.ready_at is None:
            self._session = None

    def invalidate(self, session):
        """Drop exactly one mode lease after its persisted pending state is revoked."""
        if self._session is session:
            self._session = None
            return True
        return False

    def owned(self, owner, battle_id) -> BattleSession:
        session = self.current()
        if session is None or session.owner is not owner or session.battle_id != battle_id:
            raise BattleSessionError("battle-session-mismatch")
        return session

    def ready(self, peer, player_id, battle_id) -> bool:
        session = self.current()
        if (session is None or session.mode not in (
                "seizure", "prologue", "resource", "pt_scroll", "black_zone", "dream_reconstruction", "dream_normal", "mythic_normal", "hero_trial", 'warchess', 'polyhedron', 'pinball', 'rogueteam', 'ash_shoot', 'skuld', 'summer_pub', 'summer_board', 'quanzhou', 'osiris', 'hodur', 'tower', 'teaching', 'core_normal', 'core_challenge', 'sphero')
                or session.settled or session.player_id != player_id
                or session.battle_id != battle_id):
            raise BattleSessionError("battle-ready-mismatch")
        if session.peer is not None:
            if session.peer != peer:
                raise BattleSessionError("battle-peer-mismatch")
            return False
        session.peer = peer
        session.ready_at = self._clock()
        return True

    def accept_report(self, peer, report: BattleReport | PrologueReport) -> BattleSession:
        session = self.current()
        expected_report = {
            "seizure": BattleReport,
            "prologue": PrologueReport,
            "resource": PrologueReport,
            "black_zone": PrologueReport,
            "mythic_normal": PrologueReport,
            "dream_reconstruction": PrologueReport,
            'dream_normal': PrologueReport,
            "hero_trial": PrologueReport,
            'warchess': ModeReport,
            'polyhedron': ModeReport,
            'pinball': ModeReport,
            'rogueteam': ModeReport,
            'ash_shoot': ModeReport,
            'skuld': ModeReport, 'summer_pub': ModeReport, 'summer_board': ModeReport, 'quanzhou': ModeReport,
            'osiris': ModeReport,
            'hodur': ModeReport,
            'tower': ModeReport,
            'teaching': ModeReport,
            'core_normal': ModeReport,
            'core_challenge': ModeReport,
            'sphero': ModeReport,
            'pt_scroll': ModeReport,
        }.get(session.mode if session is not None else None)
        actual_type_matches = (
            type(report) in (PrologueReport, PrologueReportWithResurrection)
            if expected_report is PrologueReport else type(report) is expected_report
        )
        if (session is None or expected_report is None or session.ready_at is None
                or session.peer != peer or not actual_type_matches
                or report.battle_id != session.battle_id
                or report.player_id != session.player_id):
            raise BattleSessionError("battle-result-mismatch")
        if session.report is not None:
            if session.report != report:
                raise BattleSessionError("battle-result-conflict")
            return session
        # Bound by the issued session lifetime; this is not the simulation timer.
        minimum_elapsed = 0 if session.mode == 'osiris' else 1
        if (not minimum_elapsed <= report.elapsed_ms <= MAX_SESSION_SECONDS * 1000
                or isinstance(report, BattleReport) and report.outcome == 1
                and report.seizure_wave_index < 1):
            raise BattleSessionError("battle-result-range")
        session.report = report
        return session

    def mark_settled(self, session, response: tuple):
        # Called synchronously after the durable commit. Do not re-run the
        # wall clock/lease admission gate here: expiry during a slow disk
        # commit must not turn persisted success into an error response.
        if (self._session is not session or session.settled
                or session.mode not in ('story', 'skuld_story', 'summer_pub_story') and session.report is None):
            raise BattleSessionError("battle-settlement-order")
        session.response = response
        session.settled = True

    def close(self):
        self._session = None
