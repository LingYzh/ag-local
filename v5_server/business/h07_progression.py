"""Bound, seed-backed progression catalog and narrow local RPC handlers."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import math
import re
from typing import Mapping

from v5_server.business.h07_account_snapshot import (
    CURRENT_BUNDLE_SHA256,
    InitializationError,
)
from v5_server.network.codec import CodecError
from v5_server.network.framing import ClientFrame


MAX_CATALOG_BYTES = 256 * 1024
_UINT32_MAX = 0xFFFFFFFF
_HASH_RE = re.compile(r"[0-9a-f]{64}\Z", re.ASCII)
_ROOT_KEYS = {
    "format_version", "tuple", "schema_sha256", "session_config_sha256",
    "seed_sha256", "bundle_sha256", "source_sha256", "normal_stories",
    "trust_heroes", "moods", "relations",
}
_TUPLE = {"version": "5.3.1", "app": 307, "resource": 321}


def _pairs_no_duplicates(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate-json-key")
        result[key] = value
    return result


def _reject_constant(_value):
    raise ValueError("non-finite-json-number")


def _parse_float(value):
    parsed = float(value)
    if not math.isfinite(parsed):
        raise ValueError("non-finite-json-number")
    return parsed


def _hash(value):
    return type(value) is str and _HASH_RE.fullmatch(value) is not None


def _uint(value):
    return type(value) is int and 1 <= value <= _UINT32_MAX


def _sorted_unique(values, *, maximum=4096):
    return (
        type(values) is list and 0 < len(values) <= maximum
        and all(_uint(item) for item in values)
        and values == sorted(set(values))
    )


def _seed_values(seed_records, command):
    rows = [row["values"] for row in seed_records if row.get("command") == command]
    return rows[0] if len(rows) == 1 else None


def _hero_index(seed_records):
    own = _seed_values(seed_records, 14009)
    if type(own) is not dict or type(own.get("hero_info_list")) is not list:
        raise InitializationError("progression-seed-heroes-invalid")
    result = {}
    for row in own["hero_info_list"]:
        base = row.get("hero_base_info") if type(row) is dict else None
        hero_id = base.get("id") if type(base) is dict else None
        trust = row.get("trust") if type(row) is dict else None
        if not _uint(hero_id) or hero_id in result or type(trust) is not dict:
            raise InitializationError("progression-seed-heroes-invalid")
        result[hero_id] = row
    return own, result


class ProgressionCatalog:
    """Strictly validates immutable allowlists against the bound seed and schema."""

    def __init__(
        self,
        raw: bytes,
        expected_sha256: str,
        codec,
        seed_records,
        seed_sha256: str,
        session_config_sha256: str,
        schema_sha256: str,
    ) -> None:
        if type(raw) is not bytes or not raw or len(raw) > MAX_CATALOG_BYTES:
            raise InitializationError("progression-catalog-size-invalid")
        actual_sha = hashlib.sha256(raw).hexdigest()
        if not _hash(expected_sha256) or actual_sha != expected_sha256:
            raise InitializationError("progression-catalog-hash-invalid")
        for value in (seed_sha256, session_config_sha256, schema_sha256):
            if not _hash(value):
                raise InitializationError("progression-catalog-binding-invalid")
        try:
            value = json.loads(
                raw.decode("utf-8"), object_pairs_hook=_pairs_no_duplicates,
                parse_constant=_reject_constant, parse_float=_parse_float,
            )
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError):
            raise InitializationError("progression-catalog-json-invalid") from None
        if type(value) is not dict or set(value) != _ROOT_KEYS:
            raise InitializationError("progression-catalog-schema-invalid")
        tuple_value = value["tuple"]
        if (type(value["format_version"]) is not int or value["format_version"] not in (1, 2) or
                type(tuple_value) is not dict or set(tuple_value) != set(_TUPLE) or
                type(tuple_value.get("version")) is not str or
                type(tuple_value.get("app")) is not int or
                type(tuple_value.get("resource")) is not int or tuple_value != _TUPLE or
                any(not _hash(value[key]) for key in
                    ("schema_sha256", "session_config_sha256", "seed_sha256", "bundle_sha256")) or
                value["schema_sha256"] != schema_sha256 or
                value["session_config_sha256"] != session_config_sha256 or
                value["seed_sha256"] != seed_sha256 or
                value["bundle_sha256"] != CURRENT_BUNDLE_SHA256):
            raise InitializationError("progression-catalog-binding-invalid")
        sources = value["source_sha256"]
        if (type(sources) is not dict or not sources or len(sources) > 256 or
                any(type(name) is not str or not name or not name.isascii() or
                    "/" in name or "\\" in name or name in {".", ".."} or
                    not _hash(digest) for name, digest in sources.items())):
            raise InitializationError("progression-catalog-source-hashes-invalid")
        if codec is None or getattr(codec, "schema_sha256", schema_sha256) != schema_sha256:
            raise InitializationError("progression-catalog-codec-invalid")

        own, heroes = _hero_index(seed_records)
        archives = own.get("archives", [])
        if type(archives) is not list:
            raise InitializationError("progression-seed-archives-invalid")
        archive_index = {}
        for archive in archives:
            archive_id = archive.get("archive_id") if type(archive) is dict else None
            exp = archive.get("exp") if type(archive) is dict else None
            if not _uint(archive_id) or archive_id in archive_index or type(exp) is not int or exp < 0:
                raise InitializationError("progression-seed-archives-invalid")
            archive_index[archive_id] = archive

        stories = value["normal_stories"]
        if type(stories) is not list or len(stories) > 4096 or (value["format_version"] == 1 and not stories):
            raise InitializationError("progression-stories-invalid")
        from v5_server.business.h07_account_snapshot import configured_fresh_policy
        public_fresh = (value['format_version'] == 2
                        and configured_fresh_policy({
                            'initialization_policy_sha256': sources.get('local-policy')
                        }) is not None)
        if public_fresh:
            from v5_server.business.h07_role_stories import STORY_RULES
            from v5_server.business.h07_archive_texts import ARCHIVE_HERO_IDS
        story_index = {}
        prior_id = 0
        for story in stories:
            if (type(story) is not dict or set(story) !=
                    {"story_id", "archive_id", "minimum_exp", "picture_ids"}):
                raise InitializationError("progression-story-entry-invalid")
            story_id, archive_id, minimum_exp = (
                story["story_id"], story["archive_id"], story["minimum_exp"]
            )
            if (not _uint(story_id) or story_id <= prior_id or not _uint(archive_id) or
                    (archive_id not in archive_index and not public_fresh) or type(minimum_exp) is not int or
                    not 0 <= minimum_exp <= _UINT32_MAX or
                    type(story["picture_ids"]) is not list or len(story["picture_ids"]) > 256 or
                    (story["picture_ids"] and not _sorted_unique(story["picture_ids"], maximum=256))):
                raise InitializationError("progression-story-entry-invalid")
            if public_fresh:
                source = STORY_RULES.get(story_id)
                if (archive_id not in ARCHIVE_HERO_IDS or source is None
                        or source != (archive_id, minimum_exp, tuple(story['picture_ids']))):
                    raise InitializationError('progression-story-public-rule-mismatch')
            prior_id = story_id
            story_index[story_id] = deepcopy(story)

        trust_rows = value["trust_heroes"]
        if type(trust_rows) is not list or len(trust_rows) > 4096:
            raise InitializationError("progression-trust-heroes-invalid")
        trust_index = {}
        prior_id = 0
        for row in trust_rows:
            if type(row) is not dict or set(row) != {"hero_id", "archive_id", "minimum_exp"}:
                raise InitializationError("progression-trust-entry-invalid")
            hero_id, archive_id, minimum_exp = row["hero_id"], row["archive_id"], row["minimum_exp"]
            if (not _uint(hero_id) or hero_id <= prior_id or hero_id not in heroes or
                    not _uint(archive_id) or archive_id not in archive_index or
                    type(minimum_exp) is not int or not 0 <= minimum_exp <= _UINT32_MAX):
                raise InitializationError("progression-trust-entry-invalid")
            prior_id = hero_id
            trust_index[hero_id] = deepcopy(row)

        moods = value["moods"]
        if (type(moods) is not list or moods != [1, 2, 3] or
                any(type(item) is not int for item in moods)):
            raise InitializationError("progression-moods-invalid")

        relation_rows = value["relations"]
        if type(relation_rows) is not list or len(relation_rows) > 4096:
            raise InitializationError("progression-relations-invalid")
        relation_index = {}
        prior_id = 0
        for relation in relation_rows:
            if (type(relation) is not dict or set(relation) !=
                    {"node_id", "hero_id", "tier", "groups"}):
                raise InitializationError("progression-relation-entry-invalid")
            node_id, hero_id, tier = relation["node_id"], relation["hero_id"], relation["tier"]
            groups = relation["groups"]
            if (not _uint(node_id) or node_id <= prior_id or not _uint(hero_id) or
                    hero_id not in heroes or not _uint(tier) or
                    type(groups) is not list or len(groups) > 256 or
                    (groups and not _sorted_unique(groups, maximum=256))):
                raise InitializationError("progression-relation-entry-invalid")
            prior_id = node_id
            relation_index[node_id] = deepcopy(relation)

        self.sha256 = actual_sha
        self.raw = raw
        self._codec = codec
        self._seed_records = seed_records
        self._archive_index = archive_index
        self._hero_index = heroes
        self._story_index = story_index
        self._trust_index = trust_index
        self._moods = tuple(moods)
        self._relation_index = relation_index
        self._value = value

    @property
    def allowed_stories(self):
        return set(self._story_index) | set(getattr(self, "_chapter_story_stages", {}))

    def enable_role_story_rules(self, own=None):
        """Extend only v7 with the source-bound current-client story tables."""
        from v5_server.business.h07_role_stories import STORY_RULES, SUPER_STORY_PICTURES
        from v5_server.business.h07_archive_texts import ARCHIVE_HERO_IDS
        if own is not None:
            self._archive_index = {row["archive_id"]: deepcopy(row)
                                   for row in own.get("archives", [])}
        owned = {hero_id for hero_id, hero in self._hero_index.items() if hero.get("unlock") == 1}
        for story_id, (archive_id, minimum_exp, pictures) in STORY_RULES.items():
            if archive_id not in self._archive_index or not owned.intersection(ARCHIVE_HERO_IDS[archive_id]):
                continue
            entry = {"story_id": story_id, "archive_id": archive_id,
                     "minimum_exp": minimum_exp, "picture_ids": list(pictures)}
            old = self._story_index.get(story_id)
            if old is not None and old != entry:
                raise InitializationError("role-story-catalog-conflict")
            self._story_index[story_id] = entry
        for story_id, (archive_id, index, pictures) in SUPER_STORY_PICTURES.items():
            if archive_id in self._archive_index and owned.intersection(ARCHIVE_HERO_IDS[archive_id]):
                self._story_index[story_id] = {
                    "story_id": story_id, "archive_id": archive_id,
                    "minimum_exp": 0, "picture_ids": list(pictures), "super_index": index,
                }
        self._role_story_rules_enabled = True
        # This is a chapter cutscene, not an affection/archive story. The
        # sampled 1030001 entry completes it via 12002 before UDP is ready.
        # Its completion adds only 12001 history, never 52001/CG rewards.
        from v5_server.business.h08_story_rules import MAINLINE_STORY_IDS
        self._chapter_story_stages = {103000101: 1030001, **MAINLINE_STORY_IDS}

    @property
    def allowed_trust_heroes(self):
        return set(self._trust_index)

    @property
    def allowed_trust_moods(self):
        return set(self._moods)

    @property
    def allowed_relation_groups(self):
        return {
            node_id: set(row["groups"])
            for node_id, row in self._relation_index.items()
        }

    def story(self, story_id: int):
        value = self._story_index.get(story_id)
        return None if value is None else deepcopy(value)

    def trust_hero(self, hero_id: int):
        value = self._trust_index.get(hero_id)
        return None if value is None else deepcopy(value)

    def relation(self, node_id: int):
        value = self._relation_index.get(node_id)
        return None if value is None else deepcopy(value)

    def effective_trust(self, hero_id: int, settings: Mapping):
        hero = self._hero_index.get(hero_id)
        if hero is None:
            return None
        trust = deepcopy(hero["trust"])
        saved = settings.get("trust_unlocks", {}).get(str(hero_id))
        if type(saved) is int and trust.get("level", 0) > 0:
            raise InitializationError("progression-trust-overlay-seed-conflict")
        if type(saved) is int and trust.get("level", 0) == 0:
            trust["level"] = max(1, trust.get("level", 0))
            trust["exp"] = 0
            trust["mood"] = saved
        relation = trust.setdefault("relation", {})
        tiers = relation.setdefault("tier_list", [])
        if type(tiers) is not list:
            tiers = []
            relation["tier_list"] = tiers
        for node_id, group_indexes in settings.get("relation_unlocks", {}).items():
            row = self._relation_index.get(int(node_id)) if str(node_id).isdecimal() else None
            if row is None or row["hero_id"] != hero_id:
                continue
            tier = row["tier"]
            record = next((item for item in tiers if type(item) is dict and item.get("tier") == tier), None)
            if record is None:
                record = {"tier": tier, "upgrade_complete_list": []}
                tiers.append(record)
            complete = record.setdefault("upgrade_complete_list", [])
            if type(complete) is not list:
                continue
            for group in group_indexes:
                if group not in complete:
                    complete.append(group)
            complete.sort()
        tiers.sort(key=lambda item: item.get("tier", 0) if type(item) is dict else 0)
        return trust

    def apply_overlays(self, values: Mapping[int, dict], settings: Mapping) -> None:
        """Apply persisted progress to a fresh provider-value copy in place."""
        own = values.get(14009)
        if type(own) is not dict:
            return
        heroes_by_id = {
            hero["hero_base_info"]["id"]: hero
            for hero in own.get("hero_info_list", [])
            if type(hero) is dict and type(hero.get("hero_base_info")) is dict
        }
        for hero_id, hero in heroes_by_id.items():
            trust = self.effective_trust(hero_id, settings)
            if trust is not None:
                hero["trust"] = trust
        archives = {row.get("archive_id"): row for row in own.get("archives", []) if type(row) is dict}
        video_ids_by_archive = {}
        completed = set(settings.get("story_completions", []))
        for story_id in completed:
            story = self._story_index.get(story_id)
            if story is not None and "super_index" not in story:
                video_ids_by_archive.setdefault(story["archive_id"], set()).add(story_id)
        for archive_id, story_ids in video_ids_by_archive.items():
            archive = archives.get(archive_id)
            if archive is not None:
                archive["video_list"] = sorted(set(archive.get("video_list", [])) | set(story_ids))

        story_list = values.get(12001, {}).get("story_list")
        if type(story_list) is list:
            story_list[:] = sorted(set(story_list) | completed)
        plot_info = values.get(52001, {}).get("plot_info")
        if type(plot_info) is list:
            by_id = {row.get("id"): row for row in plot_info if type(row) is dict}
            for story_id in sorted(completed - set(getattr(self, "_chapter_story_stages", {}))):
                row = by_id.get(story_id)
                if row is None:
                    plot_info.append({"id": story_id, "is_view": 1})
                else:
                    row["is_view"] = 1

        picture_ids = {
            picture_id
            for story_id in completed
            for picture_id in self._story_index.get(story_id, {}).get("picture_ids", [])
        }
        inbetweenings = values.get(52001, {}).get("inbetweening_info")
        if type(inbetweenings) is list:
            by_id = {row.get("id"): row for row in inbetweenings if type(row) is dict}
            for picture_id in sorted(picture_ids):
                row = by_id.get(picture_id)
                if row is None:
                    inbetweenings.append({"id": picture_id, "is_receive": 0, "is_view": 0})


def _seed_archive(catalog: ProgressionCatalog, archive_id: int):
    return catalog._archive_index.get(archive_id)


def _effective_story_archive(connection, catalog, archive_id, settings):
    effective = getattr(connection._plan, "_effective_archive", None)
    if getattr(connection._plan, "_role_transactions_enabled", False) and callable(effective):
        return effective(archive_id, settings)
    return _seed_archive(catalog, archive_id)


def _story_allowed(connection, catalog, story, settings):
    archive = _effective_story_archive(connection, catalog, story["archive_id"], settings)
    if archive is None or archive["exp"] < story["minimum_exp"]:
        return False
    if not getattr(catalog, "_role_story_rules_enabled", False):
        return True
    completed = set(settings.get("story_completions", [])) | _seed_completed_story_ids(connection)
    if story["story_id"] in completed:
        return True
    if "super_index" in story:
        from v5_server.business.h07_role_archive_rules import super_story_eligible
        values = connection._plan._provider_values(connection._plan._now())
        own = next(value for item, value in zip(connection._plan._items, values, strict=True) if item[0] == 14009)
        return super_story_eligible(own, story["story_id"])
    ordered = sorted(
        row["story_id"] for row in catalog._story_index.values()
        if row["archive_id"] == story["archive_id"] and "super_index" not in row
    )
    return all(prior in completed for prior in ordered[:ordered.index(story["story_id"])])


def _seed_completed_story_ids(connection) -> set[int]:
    seed = connection._plan._seed["records"]
    completed = set()
    for record in seed:
        values = record.get("values", {})
        if record.get("command") == 12001:
            completed.update(item for item in values.get("story_list", []) if type(item) is int)
        elif record.get("command") == 14009:
            for archive in values.get("archives", []):
                completed.update(item for item in archive.get("video_list", []) if type(item) is int)
        elif record.get("command") == 52001:
            completed.update(
                row.get("id") for row in values.get("plot_info", [])
                if type(row) is dict and row.get("is_view") == 1 and type(row.get("id")) is int
            )
    return completed


def _story_notifications(connection, catalog: ProgressionCatalog, story_ids: list[int]):
    if not story_ids:
        return []
    seed_values = _seed_values(connection._plan._seed["records"], 52001) or {}
    existing_plots = {
        row.get("id") for row in seed_values.get("plot_info", [])
        if type(row) is dict and row.get("is_view") == 1 and type(row.get("id")) is int
    }
    new_plots = sorted(set(story_ids) - existing_plots)
    existing_pictures = {
        row.get("id") for row in seed_values.get("inbetweening_info", [])
        if type(row) is dict and type(row.get("id")) is int
    }
    new_pictures = sorted({
        picture_id for story_id in story_ids
        for picture_id in catalog._story_index[story_id]["picture_ids"]
    } - existing_pictures)
    result = []
    if new_plots:
        result.append((52027, "p52_pb.sc_52027", {
            "plot_info": [{"id": story_id, "is_view": 1} for story_id in new_plots]
        }))
    if new_pictures:
        result.append((52011, "p52_pb.sc_52011", {
            "inbetweening_info": [
                {"id": picture_id, "is_receive": 0, "is_view": 0}
                for picture_id in new_pictures
            ]
        }))
    return result


def _complete_chapter_cutscene(connection, frame, settings, story_id, stage_id):
    """Record the sampled cutscene without fabricating a battle completion.

    Admission follows the issued battle ticket, not the client-supplied story
    number alone. UDP-ready is intentionally not required: the scene plays
    during loading. Repeated reads are read-only. The original prologue
    completion also keeps its existing reconnect behavior.
    """
    completed = (set(settings.get("story_completions", []))
                 | _seed_completed_story_ids(connection))
    from v5_server.business.h08_story_rules import (
        CHAPTER_NINE_TEN_MAINLINE_STAGES, CHAPTER_SEVEN_EIGHT_MAINLINE_STAGES, POST_STORY_IDS,
    )
    post_scene = story_id in POST_STORY_IDS
    if post_scene or (story_id in completed and (
            stage_id in CHAPTER_SEVEN_EIGHT_MAINLINE_STAGES or stage_id in CHAPTER_NINE_TEN_MAINLINE_STAGES)):
        from v5_server.business.h08_seizure_battle import _projection
        values = _projection(connection._plan, settings, connection._plan._now())
        rows = values.get(24009, {}).get('user_chapter_list', [])
        cleared = any(type(row) is dict and row.get('id') == stage_id
                      and type(row.get('clear_times')) is int and row['clear_times'] > 0 for row in rows)
        if post_scene and not cleared:
            return connection._encode_owned_rpc_reply(frame, 12003, 'p12_pb.sc_12003',
                'chapter_post_story_locked', response_values={'result': 2})
        if cleared:
            return connection._encode_owned_rpc_reply(
                frame, 12003, 'p12_pb.sc_12003',
                'chapter_post_story_completed' if post_scene else 'chapter_cleared_scene_replay',
                setting=None if story_id in completed else ('story_completions', ([story_id],)),
                response_values={'result': 0},
            )
    # Preserve prologue reconnect behavior. New pre-scenes require the exact
    # ticket until their stage is cleared; afterward a recorded scene replays
    # read-only against that stage's own clear record.
    if story_id not in completed or story_id != 103000101:
        sessions = getattr(connection._plan, "_battle_sessions", None)
        session = sessions.current() if sessions is not None else None
        from v5_server.business.h08_chapter19_map import TRIAL_STAGES, OWNED_STAGES
        from v5_server.business.h08_chapter_v2_map import TRIAL_STAGES as V2_TRIAL_STAGES, OWNED_STAGES as V2_OWNED_STAGES
        from v5_server.business.h08_prologue_rules import STAGES as FIXED_BATTLES
        is_battle = (stage_id in FIXED_BATTLES or stage_id in TRIAL_STAGES or stage_id in OWNED_STAGES
                     or stage_id in V2_TRIAL_STAGES or stage_id in V2_OWNED_STAGES)
        expected_mode = 'prologue' if is_battle else 'story'
        if (session is None or session.owner is not connection
                or session.mode != expected_mode
                or session.stage_id != stage_id
                or session.settled or session.report is not None):
            return connection._encode_owned_rpc_reply(
                frame, 12003, "p12_pb.sc_12003", "chapter_cutscene_not_active",
                response_values={"result": 2},
            )
    return connection._encode_owned_rpc_reply(
        frame, 12003, "p12_pb.sc_12003", "chapter_cutscene_completed",
        response_values={"result": 0},
        setting=None if story_id in completed else ("story_completions", ([story_id],)),
    )


def handle_progression_rpc(connection, frame: ClientFrame):
    """Handle the four explicitly allowlisted local progression RPCs."""
    if not isinstance(frame, ClientFrame) or type(frame.command) is not int:
        return None
    catalog = getattr(connection._plan, "_progression_catalog", None)
    if catalog is None:
        return None
    routes = {
        12002: ("p12_pb.cs_12002", "progression-story-request-invalid", {"story_id"}),
        14104: ("p14_pb.cs_14104", "progression-archive-request-invalid", {"archive_id", "video_list"}),
        73020: ("p73_pb.cs_73020", "progression-trust-request-invalid", {"hero_id"}),
        73016: ("p73_pb.cs_73016", "progression-relation-request-invalid", {"id", "group_index"}),
    }
    route = routes.get(frame.command)
    if route is None:
        return None
    if getattr(connection._plan, "_settings_store", None) is None:
        connection._reject(frame.command, "progression-settings-store-required")
    message, error_code, fields = route
    request = connection._decode_owned_rpc(frame, message, error_code, fields)
    settings = connection._plan._settings_store.snapshot()
    if frame.command == 12002:
        story_id = request.get("story_id")
        chapter_stage = (getattr(catalog, "_chapter_story_stages", {}).get(story_id)
                         if type(story_id) is int else None)
        if chapter_stage is not None:
            return _complete_chapter_cutscene(connection, frame, settings, story_id, chapter_stage)
        story = catalog.story(story_id) if type(story_id) is int else None
        if story is None or not _story_allowed(connection, catalog, story, settings):
            connection._reject(frame.command, "progression-story-not-supported")
        was_done = (
            story_id in set(settings.get("story_completions", []))
            | _seed_completed_story_ids(connection)
        )
        notifications = _story_notifications(connection, catalog, [] if was_done else [story_id])
        return connection._encode_owned_rpc_reply(
            frame, 12003, "p12_pb.sc_12003", "local_story_completed",
            setting=None if was_done else ("story_completions", ([story_id],)),
            notifications=notifications,
        )
    if frame.command == 14104:
        archive_id, video_list = request.get("archive_id"), request.get("video_list")
        if (type(archive_id) is not int or archive_id not in catalog._archive_index or
                type(video_list) is not list or not video_list or len(video_list) > 256 or
                any(type(item) is not int for item in video_list) or len(video_list) != len(set(video_list))):
            connection._reject(frame.command, "progression-archive-read-invalid")
        allowed = {
            story_id for story_id, story in catalog._story_index.items()
            if story["archive_id"] == archive_id and "super_index" not in story and
            _story_allowed(connection, catalog, story, settings)
        }
        if not set(video_list).issubset(allowed):
            connection._reject(frame.command, "progression-archive-read-not-supported")
        prior = set(settings.get("story_completions", [])) | _seed_completed_story_ids(connection)
        fresh = sorted(set(video_list) - prior)
        notifications = _story_notifications(connection, catalog, fresh)
        return connection._encode_owned_rpc_reply(
            frame, 14105, "p14_pb.sc_14105", "local_archive_story_read",
            setting=None if not fresh else ("story_completions", (fresh,)),
            notifications=notifications,
        )
    if frame.command == 73020:
        hero_id = request.get("hero_id")
        gate = catalog.trust_hero(hero_id) if type(hero_id) is int else None
        archive = _seed_archive(catalog, gate["archive_id"]) if gate is not None else None
        if (gate is None or hero_id not in connection._owned_hero_ids() or archive is None or
                archive["exp"] < gate["minimum_exp"]):
            connection._reject(frame.command, "progression-trust-not-supported")
        effective = getattr(connection._plan, "_effective_trust", catalog.effective_trust)
        trust = effective(hero_id, settings)
        mood = trust["mood"]
        if trust["level"] == 0:
            factory = getattr(connection._plan, "_trust_mood_factory", None)
            if not callable(factory):
                connection._reject(frame.command, "progression-trust-mood-unavailable")
            mood = factory(tuple(sorted(catalog.allowed_trust_moods)))
            if type(mood) is not int or mood not in catalog.allowed_trust_moods:
                connection._reject(frame.command, "progression-trust-mood-invalid")
            return connection._encode_owned_rpc_reply(
                frame, 73021, "p73_pb.sc_73021", "local_trust_unlocked",
                response_values={"result": 0, "mood": mood},
                setting=("trust_unlock", (hero_id, mood)),
            )
        if type(mood) is not int or mood not in catalog.allowed_trust_moods:
            connection._reject(frame.command, "progression-trust-mood-invalid")
        return connection._encode_owned_rpc_reply(
            frame, 73021, "p73_pb.sc_73021", "local_trust_unlocked",
            response_values={"result": 0, "mood": mood},
        )
    node_id, group_index = request.get("id"), request.get("group_index")
    relation = catalog.relation(node_id) if type(node_id) is int else None
    if (relation is None or type(group_index) is not int or
            group_index not in relation["groups"] or
            relation["hero_id"] not in connection._owned_hero_ids()):
        connection._reject(frame.command, "progression-relation-not-supported")
    effective = getattr(connection._plan, "_effective_trust", catalog.effective_trust)
    trust = effective(relation["hero_id"], settings)
    if trust["level"] < relation["tier"]:
        connection._reject(frame.command, "progression-relation-tier-locked")
    current = settings.get("relation_unlocks", {}).get(str(node_id), [])
    if group_index in current:
        return connection._encode_owned_rpc_reply(
            frame, 73017, "p73_pb.sc_73017", "local_relation_unlocked",
        )
    return connection._encode_owned_rpc_reply(
        frame, 73017, "p73_pb.sc_73017", "local_relation_unlocked",
        setting=("relation_unlock", (node_id, group_index)),
    )


__all__ = ["ProgressionCatalog", "handle_progression_rpc", "MAX_CATALOG_BYTES"]
