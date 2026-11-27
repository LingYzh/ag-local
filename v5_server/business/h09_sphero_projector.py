"""Replay Sphero story, training and boss battle facts from authenticated tickets."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json

from . import h09_sphero_data as data

PROVIDER_COMMAND = 83016
REPLAY_KEY = (PROVIDER_COMMAND, "sphero-battle-v1")
KIND = "sphero_battle_v1"
SCHEDULE_KIND = "sphero_schedule_v1"
SCHEDULE_EDIT_KIND = "sphero_schedule_edit_v2"
CLAIM_KIND = "sphero_schedule_claim_v1"
ENTRUST_KIND = "sphero_entrust_v1"
LEISURE_KIND = "sphero_leisure_v1"
STORY_READ_KIND = "sphero_story_read_v1"
TRANSACTION_KINDS = frozenset({KIND, SCHEDULE_KIND, SCHEDULE_EDIT_KIND, CLAIM_KIND,
                               ENTRUST_KIND, LEISURE_KIND, STORY_READ_KIND})
DEPENDENCY_PROVIDER_COMMANDS = (15009, 17009, 28001)
EXTRA_PROVIDER_COMMANDS = (13009,)
TRANSIENT_PROVIDER_UPDATES = True
RPC_SPECS = {
    83003: (SCHEDULE_EDIT_KIND, "p83_pb.cs_83003", "p83_pb.sc_83004",
            {"activity_id", "schedule_info_list"}, {"schedule_info_list"}),
    83005: (CLAIM_KIND, "p83_pb.cs_83005", "p83_pb.sc_83006",
            {"activity_id"}, set()),
    83007: (ENTRUST_KIND, "p83_pb.cs_83007", "p83_pb.sc_83008",
            {"activity_id"}, set()),
    83009: (ENTRUST_KIND, "p83_pb.cs_83009", "p83_pb.sc_83010",
            {"index", "entrust_id", "activity_id"}, set()),
    83011: (ENTRUST_KIND, "p83_pb.cs_83011", "p83_pb.sc_83012",
            {"index", "activity_id"}, set()),
    83013: (ENTRUST_KIND, "p83_pb.cs_83013", "p83_pb.sc_83014",
            {"index_list", "activity_id"}, {"index_list"}),
    83018: (ENTRUST_KIND, "p83_pb.cs_83018", "p83_pb.sc_83019",
            {"use_cnt", "index", "activity_id"}, set()),
    83022: (LEISURE_KIND, "p83_pb.cs_83022", "p83_pb.sc_83023",
            {"stage_id", "grade_id", "hero_id", "result"}, set()),
    83024: (LEISURE_KIND, "p83_pb.cs_83024", "p83_pb.sc_83025",
            {"stage_id", "result", "auto_completed", "useseconds"}, set()),
    83040: (ENTRUST_KIND, "p83_pb.cs_83040", "p83_pb.sc_83041",
            {"activity_id"}, set()),
    83126: (STORY_READ_KIND, "p83_pb.cs_83126", "p83_pb.sc_83127",
            {"activity_id", "story_id"}, set()),
}
NO_TASK_EFFECT = True
TASK_TRANSACTION_KINDS = frozenset({KIND})
RENDER_LAST = True
RULES_DOCUMENT = {"data": data.RULES_SHA256, "kind": KIND,
                  "activity_id": data.ACTIVITY_ID, "stages": data.STAGES, "schedule_edit": SCHEDULE_EDIT_KIND,
                  "drops": data.DROPS, "tasks": data.TASKS}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True,
    separators=(",", ":"), ensure_ascii=True).encode("ascii")).hexdigest()


def _fail(code):
    raise ValueError("sphero-" + code)


def allowed_targets(values):
    return {kind: {data.ACTIVITY_ID} for kind in TRANSACTION_KINDS}


def validate_transaction(tx):
    if (type(tx) is dict and tx.get('kind') in (SCHEDULE_KIND, SCHEDULE_EDIT_KIND, CLAIM_KIND)
            and set(tx) == {"kind", "target_id", "items", "timestamp", "request"}
            and tx['target_id'] == data.ACTIVITY_ID and tx['items'] == []
            and type(tx['timestamp']) is int and 0 < tx['timestamp'] <= 0xFFFFFFFF
            and type(tx['request']) is dict):
        request = tx['request']
        if tx['kind'] in (SCHEDULE_KIND, SCHEDULE_EDIT_KIND):
            if (set(request) != {'command', 'activity_id', 'schedule_info_list', 'logical_day'}
                    or request.get('command') != 83003
                    or request.get('activity_id') != data.ACTIVITY_ID
                    or type(request.get('schedule_info_list')) is not list
                    or type(request.get('logical_day')) is not str):
                _fail('schedule-intent-invalid')
            return
        if (set(request) == {'command', 'activity_id', 'logical_day'} and request.get('command') == 83005
                and request.get('activity_id') == data.ACTIVITY_ID and type(request.get('logical_day')) is str):
            return
        _fail('schedule-claim-intent-invalid')
    if (type(tx) is dict and tx.get('kind') in
            (ENTRUST_KIND, LEISURE_KIND, STORY_READ_KIND)
            and set(tx) == {"kind", "target_id", "items", "timestamp", "request"}
            and tx['target_id'] == data.ACTIVITY_ID and tx['items'] == []
            and type(tx['timestamp']) is int and 0 < tx['timestamp'] <= 0xFFFFFFFF
            and type(tx['request']) is dict):
        request = tx['request']
        command = request.get('command')
        field_sets = {
            83007: {'command','activity_id','logical_day'},
            83009: {'command','activity_id','logical_day','index','entrust_id'},
            83011: {'command','activity_id','logical_day','index'},
            83013: {'command','activity_id','logical_day','index_list'},
            83018: {'command','activity_id','logical_day','index','use_cnt'},
            83040: {'command','activity_id','logical_day'},
            83022: {'command','logical_day','stage_id','grade_id','hero_id','result'},
            83024: {'command','logical_day','stage_id','result','auto_completed','useseconds'},
            83126: {'command','activity_id','logical_day','story_id'},
        }
        owner = {83007: ENTRUST_KIND, 83009: ENTRUST_KIND, 83011: ENTRUST_KIND,
                 83013: ENTRUST_KIND, 83018: ENTRUST_KIND, 83040: ENTRUST_KIND,
                 83022: LEISURE_KIND, 83024: LEISURE_KIND, 83126: STORY_READ_KIND}
        if (owner.get(command) != tx['kind'] or set(request) != field_sets.get(command)
                or (command not in (83022,83024)
                    and request.get('activity_id') != data.ACTIVITY_ID)
                or type(request.get('logical_day')) is not str
                or len(request['logical_day']) != 10):
            _fail('activity-intent-invalid')
        for name in ('index','entrust_id','use_cnt','stage_id','grade_id','hero_id','result',
                     'auto_completed','useseconds','story_id'):
            if name in request and type(request[name]) is not int:
                _fail('activity-intent-invalid')
        if command == 83013 and (type(request['index_list']) is not list
                or any(type(index) is not int for index in request['index_list'])):
            _fail('activity-intent-invalid')
        return
    if (type(tx) is not dict or set(tx) != {"kind", "target_id", "items", "timestamp", "request"}
            or tx["kind"] != KIND or tx["target_id"] != data.ACTIVITY_ID
            or tx["items"] != [] or type(tx["timestamp"]) is not int
            or not 1 <= tx["timestamp"] <= 0xFFFFFFFF):
        _fail("intent-invalid")
    request = tx["request"]
    expected = {"battle_id", "stage_id", "outcome", "elapsed_ms", "logical_day"}
    if type(request) is dict and ("pool_id" in request or "equipment_uids" in request):
        expected |= {"pool_id", "equipment_uids"}
    if (type(request) is not dict or set(request) != expected
            or type(request["battle_id"]) is not int or not 1 <= request["battle_id"] < 1 << 52
            or type(request["stage_id"]) is not int or request["stage_id"] not in data.STAGES
            or type(request["outcome"]) is not int or request["outcome"] not in (1, 2, 3)
            or type(request["elapsed_ms"]) is not int or not 0 <= request["elapsed_ms"] <= 600000
            or type(request["logical_day"]) is not str or len(request["logical_day"]) != 10
            or ("pool_id" in request and (type(request["pool_id"]) is not int
                or request["pool_id"] not in data.BOSS_POOL
                or type(request.get("equipment_uids")) is not list
                or len(request["equipment_uids"]) != 1))
            or ("equipment_uids" in request and (type(request["equipment_uids"]) is not list
                or len(request["equipment_uids"]) != (1 if "pool_id" in request else 0)))):
        _fail("request-invalid")


validate_intent = validate_transaction


def _next_prerequisite(stage):
    return next((prior for prior, row in data.STAGES.items()
                 if isinstance(row.get("next_unlock_id_list"), list)
                 and stage in row["next_unlock_id_list"]), None)


def entry_allowed(state, stage):
    rule = data.STAGES.get(stage)
    if rule is None:
        return False
    kind = rule["sub_type"]
    prior = _next_prerequisite(stage)
    story = state.get("story", state.get("_story", ()))
    training_passed = state.get("training_passed", state.get("_training_passed", ()))
    if kind == 1:
        active_schedule = any(not row['is_finish'] and
            data.SCHEDULES[row['schedule_id']]['server_type'] == 1
            for row in state.get('schedules', state.get('_schedules', ())))
        return (prior is None or prior in story) and (stage in story or active_schedule)
    if kind in (2, 3, 4):
        return set(data.STORY_IDS) <= set(story) and (prior is None or prior in training_passed)
    return kind == 5 and set(data.STORY_IDS) <= set(story)


class Projector:
    PROVIDER_COMMAND = PROVIDER_COMMAND
    REPLAY_KEY = REPLAY_KEY
    RENDER_LAST = True

    def __init__(self, values):
        if type(values) is not dict:
            _fail('source-values-invalid')
        own = values.get(PROVIDER_COMMAND)
        schedule = values.get(83017)
        if own is not None and (type(own) is not dict or own.get('activity_id') != data.ACTIVITY_ID):
            _fail('source-provider-invalid')
        if schedule is not None and (type(schedule) is not dict or schedule.get('activity_id') != data.ACTIVITY_ID):
            _fail('source-schedule-invalid')
        own = own or {}
        schedule = schedule or {}
        self._story = self._source_ids(own.get('passed_chapter_level_list', []), data.STORY_IDS,
                                       'source-story-invalid')
        self._training_passed = []
        self._training = {"2": 0, "3": 0, "4": 0}
        seen_types = set()
        train_rows = own.get('train_list', [])
        if type(train_rows) is not list:
            _fail('source-training-invalid')
        for row in train_rows:
            if (type(row) is not dict or set(row) - {'type', 'value', 'passed_level'}
                    or type(row.get('type')) is not int or row['type'] not in (2, 3, 4)
                    or row['type'] in seen_types or type(row.get('value')) is not int
                    or not 0 <= row['value'] <= 3000):
                _fail('source-training-invalid')
            seen_types.add(row['type'])
            self._training[str(row['type'])] = row['value']
            passed = self._source_ids(row.get('passed_level', []), data.STAGES,
                                      'source-training-invalid')
            if any(data.STAGES[stage]['sub_type'] != row['type'] for stage in passed):
                _fail('source-training-invalid')
            self._training_passed.extend(stage for stage in passed if stage not in self._training_passed)
        self._boss_scores = {}
        self._day = self._source_logical_day(values)
        self._rewarded = self._source_uint(own.get('challenge_times', 0), 'source-challenge-invalid')
        self._boss_fights = 0
        self._boss_today = []
        self._pool_draws = []
        self._provider_updates = {}
        self._schedules = self._source_schedules(schedule.get('schedule_list', []))
        self._entrust_pool = self._source_ids(own.get('entrust_id_list', []), data.ENTRUSTS,
                                              'source-entrust-pool-invalid', unique=False)
        self._entrust_refresh = self._source_uint(own.get('entrust_refresh_times', 0),
                                                  'source-entrust-refresh-invalid')
        self._entrusts = self._source_entrusts(own.get('begin_entrust_list', []))
        self._entrust_completed = 0
        self._bbq_day = ""
        self._bbq_coins = 0
        self._bbq_tickets = 0
        self._bbq_count = 0
        self._puzzle_cleared = []
        self._puzzle_times = {}
        self._story_reads = []
        self._schedule_claimed = False
        self._last_rewards = []
        self._last_notifications = []
        self._provider_updates = {}
        self._last_stage = 0
        self._last_changed = False
        self._response = {"result": 0}

    @staticmethod
    def _source_uint(value, error):
        if type(value) is not int or not 0 <= value <= 0xFFFFFFFF:
            _fail(error)
        return value

    @classmethod
    def _source_ids(cls, values, allowed, error, *, unique=True):
        if type(values) is not list or any(type(value) is not int or value not in allowed
                                           for value in values) or (unique and len(values) != len(set(values))):
            _fail(error)
        return list(values)

    @classmethod
    def _source_schedules(cls, values):
        if type(values) is not list:
            _fail('source-schedule-invalid')
        rows, indexes = [], set()
        for row in values:
            if (type(row) is not dict or set(row) != {'index', 'schedule_id', 'is_finish'}
                    or type(row.get('index')) is not int or not 1 <= row['index'] <= 4
                    or row['index'] in indexes or type(row.get('schedule_id')) is not int
                    or row['schedule_id'] not in data.SCHEDULES or type(row.get('is_finish')) is not bool):
                _fail('source-schedule-invalid')
            indexes.add(row['index'])
            rows.append(deepcopy(row))
        return rows

    @classmethod
    def _source_entrusts(cls, values):
        if type(values) is not list:
            _fail('source-entrust-invalid')
        rows, indexes = [], set()
        for row in values:
            if (type(row) is not dict or set(row) != {'index', 'entrust_id', 'start_time'}
                    or type(row.get('index')) is not int or row['index'] < 1
                    or row['index'] in indexes or type(row.get('entrust_id')) is not int
                    or row['entrust_id'] not in data.ENTRUSTS
                    or type(row.get('start_time')) is not int or not 0 <= row['start_time'] <= 0xFFFFFFFF):
                _fail('source-entrust-invalid')
            indexes.add(row['index'])
            rows.append(deepcopy(row))
        return rows

    @staticmethod
    def _source_logical_day(values):
        clock = values.get(10201)
        timestamp = clock.get('timestamp') if type(clock) is dict else None
        if type(timestamp) is not int or not 1 <= timestamp <= 0xFFFFFFFF:
            return ''
        local = datetime.fromtimestamp(timestamp, timezone(timedelta(hours=8)))
        return (local - timedelta(hours=5)).date().isoformat()

    def discard_provider_updates(self):
        self._provider_updates = {}

    def apply(self, transaction, own, values, balances, sources):
        from .h08_item_grants import wallet_provider

        validate_transaction(transaction)
        request = transaction["request"]
        self._last_rewards = []
        self._last_notifications = []
        self._last_stage = request.get("stage_id", 0)
        self._last_changed = False
        self._response = {"result": 0}
        day = request.get("logical_day", transaction['timestamp'] and self._day or '')
        if self._day != day:
            self._day = day
            self._rewarded = 0
            self._boss_fights = 0
            self._boss_today = []
            self._schedule_claimed = False
            self._schedules = []
            self._entrust_pool = []
            self._entrust_refresh = 0
            self._bbq_day = day
            self._bbq_coins = 0
            self._bbq_tickets = 0
        if transaction['kind'] in (SCHEDULE_KIND, SCHEDULE_EDIT_KIND):
            entries = request['schedule_info_list']
            candidate = {row['index']: row for row in self._schedules}
            earned = balances.get(53100, 0)
            max_slots = 3 + sum(earned >= data.CONTRACT['conditions'][str(condition)]['params'][1]
                                for _task, condition in data.SETTINGS['activity_hero_challenge_task_line_num'])
            for row in entries:
                if row['index'] > max_slots:
                    _fail('schedule-slot-locked')
                prior = candidate.get(row['index'])
                if prior is not None and prior['is_finish']:
                    _fail('schedule-finished-slot-immutable')
                if not schedule_allowed(self.__dict__, row['schedule_id']):
                    _fail('schedule-prerequisite-invalid')
                candidate[row['index']] = dict(index=row['index'],
                    schedule_id=row['schedule_id'], is_finish=False)
            selected = [candidate[index] for index in sorted(candidate)]
            self._last_changed = self._schedules != selected
            self._schedules = selected
            self._response = {"result": 0}
            return []
        if transaction['kind'] == CLAIM_KIND:
            points = schedule_points(self._schedules)
            if self._schedule_claimed or points < data.SETTINGS['activity_hero_challenge_schedule_award_point_limit'][0]:
                _fail('schedule-award-unavailable')
            rewards = [row[:2] for row in data.CONTRACT['activity']['daily_award']]
            updates = {}
            for item, amount in rewards:
                provider = wallet_provider(item)
                balance = balances.get(item, 0)
                if (provider != 17009 or sources.get(item, provider) != provider
                        or type(balance) is not int or not 0 <= balance <= 0xFFFFFFFF):
                    _fail('schedule-award-wallet-invalid')
                updates[item] = updates.get(item, balance) + amount
            balances.update(updates)
            sources.update(dict.fromkeys(updates, 17009))
            self._last_rewards = [{'id': item, 'num': amount} for item, amount in rewards]
            self._schedule_claimed = True
            self._last_changed = True
            self._response = {'result': 0, 'reward_list': deepcopy(self._last_rewards)}
            return deepcopy(self._last_rewards)
        if transaction['kind'] in (ENTRUST_KIND, LEISURE_KIND, STORY_READ_KIND):
            return _apply_activity(self, transaction, own, values, balances, sources)
        stage = request["stage_id"]
        stage_type = data.STAGES[stage]["sub_type"]
        if request["outcome"] != 1 or not entry_allowed(self.__dict__, stage):
            return []

        first = False
        eligible = False
        if stage_type == 1:
            first = stage not in self._story
            if first:
                self._story = sorted([*self._story, stage])
        elif stage_type in (2, 3, 4):
            group = str(stage_type)
            first = stage not in self._training_passed
            if first:
                self._training_passed = sorted([*self._training_passed, stage])
            eligible = self._rewarded < data.SETTINGS["activity_hero_challenge_max_num"][0]
            if eligible:
                current = self._training[group]
                gained = training_gain(stage, current)
                self._training[group] = min(3000, current + gained)
        else:
            eligible = self._rewarded < data.SETTINGS["activity_hero_challenge_max_num"][0]
            full_score = (data.SETTINGS["activity_hero_challenge_boss_basescore"][0]
                          + data.SETTINGS["activity_hero_challenge_boss_timescore"][1])
            key = str(stage)
            self._boss_scores[key] = max(self._boss_scores.get(key, 0), full_score)
            self._boss_fights += 1
            self._boss_today = sorted(set([*self._boss_today, stage]))
            pool_id = request.get("pool_id")
            equip_uids = request.get("equipment_uids", [])
            if pool_id is not None:
                if (type(pool_id) is not int or pool_id not in data.BOSS_POOL
                        or type(equip_uids) is not list or len(equip_uids) != 1
                        or self._pool_draws.count(pool_id) >= data.BOSS_POOL[pool_id]["total"]):
                    _fail("boss-pool-intent-invalid")
                self._pool_draws.append(pool_id)
                item_id, amount = data.BOSS_POOL[pool_id]["reward"]
                self._last_rewards.append({"id": item_id, "num": amount})

        drop = data.DROPS[data.STAGES[stage]["drop_lib_id"]]
        rows = drop.get("base_drop") if stage_type == 1 and first else (
            drop.get("weight_drop") if eligible else None)
        if type(rows) is list:
            for item, amount, chance in rows:
                if chance == 100:
                    self._last_rewards.append({"id": item, "num": amount})
        if eligible and stage_type != 1:
            self._rewarded += 1

        schedule_type = stage_type if stage_type in (1, 2, 3, 4, 5) else None
        if first or stage_type != 1:
            for row in self._schedules:
                if (schedule_type is not None
                        and data.SCHEDULES[row['schedule_id']]['server_type'] == schedule_type
                        and not row['is_finish']):
                    row['is_finish'] = True
                    break

        updates = {}
        from .h08_item_grants import ITEM_RULES
        for row in self._last_rewards:
            item, amount = row["id"], row["num"]
            if ITEM_RULES.get(item, {}).get("type") == 7:
                continue
            provider = wallet_provider(item)
            balance = balances.get(item, 0)
            if (provider not in (15009, 17009) or sources.get(item, provider) != provider
                    or type(balance) is not int or not 0 <= balance <= 0xFFFFFFFF):
                _fail("reward-wallet-invalid")
            updated = updates.get(item, balance) + amount
            if updated > 0xFFFFFFFF:
                _fail("reward-wallet-overflow")
            updates[item] = updated
        balances.update(updates)
        sources.update(dict.fromkeys(updates, 17009))
        equipment_rewards = [row for row in self._last_rewards
                             if ITEM_RULES.get(row["id"], {}).get("type") == 7]
        if equipment_rewards:
            from .h08_item_grants import grant_rewards
            granted = grant_rewards(own, values, equipment_rewards,
                transaction["timestamp"], equipment_uids=request["equipment_uids"])
            if granted.own is not own:
                own.clear()
                own.update(granted.own)
            self._provider_updates = granted.provider_updates
            self._last_notifications.extend(granted.notifications)
        self._last_changed = first or stage_type == 5 or eligible
        return deepcopy(self._last_rewards)

    def private_response_dto(self):
        return {"effects": {"items": deepcopy(self._last_rewards)},
                "changed": self._last_changed,
                "notifications": deepcopy(self._last_notifications),
                "response": deepcopy(self._response),
                "state": {"passed_stage_ids": list(self._story),
                          "training_passed_ids": list(self._training_passed),
                          "training_list": [{"type": int(group), "value": value,
                              "passed_level": [stage for stage in self._training_passed
                                               if data.STAGES[stage]["sub_type"] == int(group)]}
                              for group, value in sorted(self._training.items())],
                          "boss_score_list": [{"stage_id": int(stage), "score": score}
                                              for stage, score in sorted(self._boss_scores.items())],
                          "challenge_times": self._rewarded,
                          "boss_fight_count": self._boss_fights,
                          "boss_stage_id_list": list(self._boss_today),
                          "schedule_list": deepcopy(self._schedules),
                          "begin_entrust_list": _wire_entrusts(self._entrusts),
                          "entrust_id_list": list(self._entrust_pool),
                          "entrust_refresh_times": self._entrust_refresh,
                          "entrust_completed": self._entrust_completed,
                          "barbecue_count": self._bbq_count,
                          "puzzle_stage_completed_list": list(self._puzzle_cleared),
                          "puzzle_time_list": deepcopy(self._puzzle_times),
                          "story_read_ids": list(self._story_reads),
                          "barbecue_reward_record": self._bbq_coins,
                          "barbecue_ticket_record": self._bbq_tickets,
                          "schedule_points": schedule_points(self._schedules),
                          "schedule_claimed": self._schedule_claimed}}

    def render_into(self, values):
        values[PROVIDER_COMMAND] = self._provider_state()
        values[83017] = {"activity_id": data.ACTIVITY_ID,
                         "schedule_list": deepcopy(self._schedules)}
        return values

    def replay_into(self, values):
        values[PROVIDER_COMMAND] = self._provider_state()
        values[83017] = {"activity_id": data.ACTIVITY_ID,
                         "schedule_list": self._schedules}
        return values

    def _provider_state(self):
        return {"activity_id": data.ACTIVITY_ID,
                "begin_entrust_list": _wire_entrusts(self._entrusts),
                "entrust_id_list": list(self._entrust_pool), "entrust_refresh_times": self._entrust_refresh,
                "passed_chapter_level_list": list(self._story),
                "train_list": [{"type": int(group), "value": value,
                    "passed_level": [stage for stage in self._training_passed
                                     if data.STAGES[stage]['sub_type'] == int(group)]}
                    for group, value in sorted(self._training.items())],
                "challenge_times": self._rewarded}

    def make_transaction(self, command, request, now):
        if command == 83003:
            if (request.get('activity_id') != data.ACTIVITY_ID
                    or type(request.get('schedule_info_list')) is not list
                    or not 0 < len(request['schedule_info_list']) <= data.SETTINGS['activity_hero_challenge_schedule_limit'][0]):
                return None
            entries = request['schedule_info_list']
            if any(type(row) is not dict or set(row) != {'index', 'schedule_id', 'is_finish'}
                    or type(row.get('index')) is not int or not 1 <= row['index'] <= 4
                    or type(row.get('schedule_id')) is not int or row['schedule_id'] not in data.SCHEDULES
                    or row.get('is_finish') is not False for row in entries):
                return None
            if len({row['index'] for row in entries}) != len(entries):
                return None
            event = {'command': command, 'activity_id': data.ACTIVITY_ID,
                     'schedule_info_list': deepcopy(entries)}
            kind = SCHEDULE_EDIT_KIND
        elif command == 83005:
            if request.get('activity_id') != data.ACTIVITY_ID:
                return None
            event = {'command': command, 'activity_id': data.ACTIVITY_ID}
            kind = CLAIM_KIND
        elif command in RPC_SPECS:
            kind = RPC_SPECS[command][0]
            fields = RPC_SPECS[command][3]
            if any(name not in request for name in fields):
                return None
            event = {'command': command}
            for name in fields:
                event[name] = deepcopy(request[name])
            if command not in (83022, 83024):
                if request.get('activity_id') != data.ACTIVITY_ID:
                    return None
        else:
            return None
        return {'kind': kind, 'target_id': data.ACTIVITY_ID, 'items': [],
                'timestamp': now, 'request': event}

    def response_for_transition(self, command, request, transaction, dto):
        return deepcopy(self._response)

    def validate_response(self, command, request, response):
        return type(response) is dict and response.get('result') == 0


def schedule_points(rows):
    return sum(data.SCHEDULES[row['schedule_id']]['score'] for row in rows if row['is_finish'])


def schedule_allowed(state, schedule_id):
    row = data.SCHEDULES.get(schedule_id)
    if row is None:
        return False
    from . import h09_sphero_leisure_data as leisure
    prior = state.get('_story', state.get('story', ()))
    puzzle = state.get('_puzzle_cleared', state.get('puzzle_cleared', ()))
    condition_done = {112001: set(data.STORY_IDS) <= set(prior),
                      112011: set(map(int, leisure.PUZZLES)) <= set(puzzle)}
    if any(condition_done.get(condition, False) for condition in row.get('remove_condition', [])):
        return False
    if any(not condition_done.get(condition, False) for condition in row.get('pre_condition', [])):
        return False
    return True


def _wire_entrusts(entries):
    return [{key: row[key] for key in ('index', 'entrust_id', 'start_time')}
            for row in sorted(entries, key=lambda entry: entry['index'])]


def _spend_items(items, balances, sources):
    from .h08_item_grants import wallet_provider
    totals = {}
    for item, amount in items:
        if type(item) is not int or type(amount) is not int or amount <= 0:
            _fail('cost-row-invalid')
        totals[item] = totals.get(item, 0) + amount
    for item, amount in totals.items():
        provider = wallet_provider(item)
        balance = balances.get(item, 0)
        if (provider not in (15009, 17009) or sources.get(item, provider) != provider
                or type(balance) is not int or balance < amount):
            _fail('cost-balance-unavailable')
    for item, amount in totals.items():
        balances[item] -= amount
        sources[item] = wallet_provider(item)


def _due_entrust(entry):
    return entry['start_time'] + data.ENTRUSTS[entry['entrust_id']]['time'] * 60


def _promote_entrusts(entries, now):
    for _ in range(6):
        waiting = sorted((entry for entry in entries if entry['start_time'] == 0),
                         key=lambda entry: entry['index'])
        if not waiting:
            break
        occupied = {entry['index']: entry for entry in entries if entry['index'] <= 3}
        free = next((index for index in range(1, 4) if index not in occupied), None)
        finished = min((entry for entry in occupied.values()
                        if entry['start_time'] and _due_entrust(entry) <= now),
                       key=_due_entrust, default=None)
        if free is None and finished is None:
            break
        first = waiting[0]
        position = free if free is not None else finished['index']
        start = now if free is not None else _due_entrust(finished)
        last = max(entry['index'] for entry in waiting)
        for entry in waiting[1:]:
            entry['index'] -= 1
        if free is None:
            finished['index'] = last
        first.update(index=position, start_time=max(start, first['accepted_at']))


def _finish_schedule(projector, server_type):
    for entry in sorted(projector._schedules, key=lambda row: row['index']):
        if (data.SCHEDULES[entry['schedule_id']]['server_type'] == server_type
                and not entry['is_finish']):
            entry['is_finish'] = True
            return deepcopy(entry)
    return None


def _apply_activity(projector, transaction, own, values, balances, sources):
    from hashlib import sha256
    from . import h09_sphero_leisure_data as leisure
    request = transaction['request']
    command = request['command']
    now = transaction['timestamp']
    projector._last_changed = False
    projector._last_rewards = []
    projector._last_notifications = []
    projector._response = {'result': 0}
    if command == 83007:
        if projector._entrust_refresh >= data.SETTINGS['activity_hero_challenge_task_refresh_num'][0]:
            _fail('entrust-refresh-limit')
        if projector._entrust_refresh >= data.SETTINGS['activity_hero_challenge_task_free_refresh_num'][0]:
            _spend_items(data.CONTRACT['activity']['refresh_cost'], balances, sources)
        choice_pool = tuple(sorted(data.ENTRUSTS))
        seed = sha256((request['logical_day'] + ':' + str(projector._entrust_refresh)
                       + ':' + str(data.ACTIVITY_ID)).encode('ascii')).digest()
        projector._entrust_pool = [choice_pool[int.from_bytes(seed[i:i+8], 'big') % len(choice_pool)]
                                   for i in range(0, 40, 8)]
        projector._entrust_refresh += 1
        projector._response = {'result': 0, 'entrust_id_list': list(projector._entrust_pool)}
        projector._last_changed = True
    elif command == 83009:
        index, entrust_id = request['index'], request['entrust_id']
        earned = balances.get(53100, 0)
        max_slots = 3 + sum(earned >= data.CONTRACT['conditions'][str(condition)]['params'][1]
                            for _line, condition in data.SETTINGS['activity_hero_challenge_task_line_num'])
        if (not 1 <= index <= max_slots or entrust_id not in data.ENTRUSTS
                or entrust_id not in projector._entrust_pool
                or any(row['index'] == index for row in projector._entrusts)):
            _fail('entrust-dispatch-unavailable')
        _spend_items(data.ENTRUSTS[entrust_id]['cost'], balances, sources)
        projector._entrust_pool.remove(entrust_id)
        projector._entrusts.append({'index': index, 'entrust_id': entrust_id,
            'start_time': now if index <= 3 else 0, 'accepted_at': now})
        _promote_entrusts(projector._entrusts, now)
        changed = _finish_schedule(projector, 8)
        projector._response = {'result': 0,
            'begin_entrust_list': _wire_entrusts(projector._entrusts)}
        projector._last_changed = True
    elif command in (83011, 83018):
        index = request['index']
        entry = next((row for row in projector._entrusts if row['index'] == index), None)
        if entry is None:
            _fail('entrust-position-missing')
        if command == 83011:
            projector._entrusts.remove(entry)
            _promote_entrusts(projector._entrusts, now)
        else:
            count = request['use_cnt']
            remaining = _due_entrust(entry) - now
            seconds = data.SETTINGS['activity_hero_challenge_certificate_time'][0] * 60
            if (count <= 0 or entry['start_time'] == 0 or remaining <= 0
                    or count > (remaining + seconds - 1) // seconds):
                _fail('entrust-acceleration-invalid')
            _spend_items([(data.CONTRACT['activity']['certificate_cost_id'], count)], balances, sources)
            entry['start_time'] = max(1, entry['start_time'] - count * seconds)
        projector._response = {'result': 0,
            'begin_entrust_list': _wire_entrusts(projector._entrusts)}
        projector._last_changed = True
    elif command == 83013:
        indices = request['index_list']
        if not indices or len(indices) != len(set(indices)):
            _fail('entrust-claim-index-invalid')
        selected = [next((row for row in projector._entrusts if row['index'] == index), None)
                    for index in indices]
        if any(row is None or row['start_time'] == 0 or _due_entrust(row) > now for row in selected):
            _fail('entrust-not-finished')
        rewards = [reward for row in selected
                   for reward in data.ENTRUSTS[row['entrust_id']]['reward_list']]
        projector._entrusts = [row for row in projector._entrusts if row['index'] not in indices]
        projector._entrust_completed += len(indices)
        projector._last_rewards.extend({'id': item, 'num': amount} for item, amount in rewards)
        _promote_entrusts(projector._entrusts, now)
        changed = _finish_schedule(projector, 8)
        projector._response = {'result': 0,
            'reward_list': deepcopy(projector._last_rewards),
            'begin_entrust_list': _wire_entrusts(projector._entrusts)}
        projector._last_changed = True
    elif command == 83040:
        _promote_entrusts(projector._entrusts, now)
        projector._response = {'result': 0,
            'begin_entrust_list': _wire_entrusts(projector._entrusts)}
        projector._last_changed = True
    elif command == 83022:
        stage, grade, hero, result = (request['stage_id'], request['grade_id'],
                                      request['hero_id'], request['result'])
        bbq = leisure.BARBECUE.get(str(stage))
        if (bbq is None or not 1 <= grade <= 5 or hero != data.CONTRACT['activity']['hero_id']
                or result not in (1, 2, 3)):
            _fail('barbecue-request-invalid')
        if result == 1:
            for field, counter, limit_key in (
                    ('reward_list_coin', '_bbq_coins', 'activity_hero_challenge_barbecue_coin_limit'),
                    ('reward_list_ticket', '_bbq_tickets', 'activity_hero_challenge_barbecue_ticket_limit')):
                reward = bbq[field][grade - 1]
                if reward:
                    item, amount = reward
                    amount = min(amount, data.SETTINGS[limit_key][0] - getattr(projector, counter))
                    if amount > 0:
                        projector._last_rewards.append({'id': item, 'num': amount})
                        setattr(projector, counter, getattr(projector, counter) + amount)
            projector._bbq_count += 1
            changed = _finish_schedule(projector, 7)
            projector._last_changed = True
        projector._response.update({'reward_list': deepcopy(projector._last_rewards),
            'reward_recode': projector._bbq_coins, 'ticket_recode': projector._bbq_tickets})
    elif command == 83024:
        stage, result = request['stage_id'], request['result']
        puzzle = leisure.PUZZLES.get(str(stage))
        auto, seconds = request['auto_completed'], request['useseconds']
        if puzzle is None or result not in (1, 2, 3) or auto not in (0, 1) or seconds < 0:
            _fail('puzzle-request-invalid')
        finished = set(projector._puzzle_cleared)
        if puzzle['pre_stage'] and puzzle['pre_stage'] not in finished:
            _fail('puzzle-prerequisite-invalid')
        if result == 1:
            first = stage not in finished
            if first:
                if not any(not row['is_finish'] and
                        data.SCHEDULES[row['schedule_id']]['server_type'] == 6
                        for row in projector._schedules):
                    _fail('puzzle-schedule-unavailable')
                if auto:
                    _spend_items([(53100, data.SETTINGS['activity_hero_challenge_color_cost'][0])],
                                 balances, sources)
                projector._last_rewards.extend({'id': item, 'num': amount}
                    for item, amount in puzzle['reward'])
                finished.add(stage)
                projector._puzzle_cleared = sorted(finished)
                changed = _finish_schedule(projector, 6)
            key = str(stage)
            prior = projector._puzzle_times.get(key)
            projector._puzzle_times[key] = seconds if prior is None else min(seconds, prior)
            projector._last_changed = first or prior != projector._puzzle_times[key]
        projector._response.update({'stage_id': stage,
            'reward_list': deepcopy(projector._last_rewards),
            'finished_list': list(projector._puzzle_cleared)})
    elif command == 83126:
        story_id = request['story_id']
        if story_id <= 0:
            _fail('story-read-invalid')
        first = story_id not in projector._story_reads
        projector._story_reads = sorted(set([*projector._story_reads, story_id]))
        projector._last_changed = first
    if projector._last_rewards:
        from .h08_item_grants import wallet_provider
        totals = {}
        for row in projector._last_rewards:
            item, amount = row['id'], row['num']
            provider = wallet_provider(item)
            balance = balances.get(item, 0)
            if (provider not in (15009, 17009) or sources.get(item, provider) != provider
                    or type(balance) is not int or balance + totals.get(item, 0) + amount > 0xFFFFFFFF):
                _fail('activity-reward-wallet-invalid:' + str((item, provider, sources.get(item), type(balance).__name__)))
            totals[item] = totals.get(item, 0) + amount
        for item, amount in totals.items():
            balances[item] = balance + amount
            sources[item] = wallet_provider(item)
    return deepcopy(projector._last_rewards)


def make_transaction(command, request, now):
    return Projector({}).make_transaction(command, request, now)


def make_transaction_for_plan(command, request, now, plan, settings):
    transaction = make_transaction(command, request, now)
    if transaction is not None:
        transaction['request']['logical_day'] = plan._logical_daily_sign_day(now).isoformat()
        if command == 54032:
            _bind_boss_equipment_reward(transaction, plan, settings, now)
    return transaction


def _bind_boss_equipment_reward(transaction, plan, settings, now):
    request = transaction["request"]
    stage = request["stage_id"]
    if request["outcome"] != 1 or data.STAGES[stage]["sub_type"] != 5:
        return
    state = getattr(getattr(plan, "_sqlite_runtime", None), "role_state", {})
    projectors = state.get("gear_projectors", {}) if type(state) is dict else {}
    current = projectors.get(REPLAY_KEY) if type(projectors) is dict else None
    if type(current) is not Projector:
        return
    current_day = plan._logical_daily_sign_day(now).isoformat()
    reward_count = current._rewarded if current._day == current_day else 0
    if reward_count >= data.SETTINGS["activity_hero_challenge_max_num"][0]:
        return
    remaining = [pool_id for pool_id, row in sorted(data.BOSS_POOL.items())
                 for _ in range(row["total"] - current._pool_draws.count(pool_id))]
    if not remaining:
        return
    # Legacy Sphero policy sampled remaining copies uniformly. Derive the draw
    # from the server-issued battle id so replay and cold recovery pick the same copy.
    seed = sha256((str(request["battle_id"]) + ":" + str(data.ACTIVITY_ID)).encode("ascii")).digest()
    pool_id = remaining[int.from_bytes(seed[:8], "big") % len(remaining)]
    from .h07_gear_rpc import next_instance_ids
    equipment_uids = next_instance_ids(plan, settings, 1, namespace="equip")
    request["pool_id"] = pool_id
    request["equipment_uids"] = equipment_uids




def response_for_transition(command, request, transaction, dto):
    response = dto.get('response') if type(dto) is dict else None
    return deepcopy(response) if type(response) is dict else {'result': 2}


def validate_response(command, request, response):
    if type(response) is not dict or response.get('result') != 0:
        return False
    if command == 83005:
        return type(response.get('reward_list')) is list
    return True


def training_gain(stage, value):
    group = data.STAGES[stage]["sub_type"]
    order = sorted(i for i, row in data.STAGES.items() if row["sub_type"] == group).index(stage) + 1
    levels = data.SETTINGS["activity_hero_challenge_train_num_" + str(order)]
    return next((amount for threshold, amount in levels if value <= threshold), levels[-1][1])
