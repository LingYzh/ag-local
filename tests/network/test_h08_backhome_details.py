from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import hashlib
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_account_snapshot import InitializationError
from v5_server.business.h08_backhome_details import (
    BackhomeDetailsCatalog,
    handle_backhome_query_rpc,
)
from v5_server.network.codec import Codec, CodecError
from v5_server.network.framing import ClientFrame, ServerFrame


ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
SESSION_SHA256 = "a" * 64
SEED_SHA256 = "b" * 64
CAPTURE_SHA256 = "c" * 64
DECODED_SHA256 = "d" * 64


def _minimum_message(codec, message, depth=0):
    if depth > 32:
        raise AssertionError("unexpected recursive schema")
    result = {}
    for field in codec.messages[message]:
        if field.label != "required":
            continue
        if field.ref is not None:
            result[field.name] = _minimum_message(codec, field.ref, depth + 1)
        elif field.type == "string":
            result[field.name] = ""
        elif field.type == "bytes":
            result[field.name] = b""
        elif field.type == "bool":
            result[field.name] = False
        elif field.type in {"float", "double"}:
            result[field.name] = 0.0
        else:
            result[field.name] = 0
    return result


def _distinct_required_scalar(codec, message, value):
    row = _minimum_message(codec, message)
    for field in codec.messages[message]:
        if field.label == "required" and field.ref is None and field.type in {
                "uint32", "uint64", "int32", "int64"}:
            row[field.name] = value
            return row
    return row


def _home(codec, *, local=True):
    values = _minimum_message(codec, "p58_pb.sc_58001")
    canteen = _minimum_message(codec, "p58_pb.canteen_concise_net_rec")
    canteen["id"] = 4
    canteen["accruing_earnings"] = 701 if local else 11
    canteen["entrust"] = [_distinct_required_scalar(codec, "p58_pb.entrust_net_rec", 3)] if local else []
    canteen["careers"] = [_distinct_required_scalar(codec, "p58_pb.career_net_rec", 4)] if local else []
    canteen["signature_dish"] = [
        _distinct_required_scalar(codec, "p58_pb.signature_dish_net_rec", 5)
    ] if local else []
    values["canteens"] = [canteen]

    dorms = []
    for index, dorm_id in enumerate(range(5, 11), 1):
        dorm = _minimum_message(codec, "p58_pb.dorm_concise_net_rec")
        dorm.update({
            "id": dorm_id,
            "pos_id": 100 + index if local else index,
            "archives_id": [9000 + index] if local else [],
            "exp": 200 + index if local else index,
            "liked_num": 30 + index if local else 0,
        })
        dorms.append(dorm)
    values["dorm"] = dorms

    values["ingredients"] = [{"id": 600, "num": 7}] if local else [{"id": 500, "num": 1}]
    values["furnitures"] = [
        {"furniture_id": 900001, "num": 1 if local else 0, "give_num": 0},
        {"furniture_id": 900002, "num": 2 if local else 0, "give_num": 0},
    ] if local else [{"furniture_id": 900001, "num": 1, "give_num": 0}]
    values["exhibition_id"] = 222 if local else 111
    return values


def _detail(codec):
    values = _minimum_message(codec, "p58_pb.sc_58003")
    values["result"] = 0
    canteen = _minimum_message(codec, "p58_pb.canteen_net_rec")
    canteen.update({
        "id": 4,
        "accruing_earnings": 11,
        "entrust": [],
        "careers": [],
        "signature_dish": [],
    })
    values["canteens"] = [canteen]
    values["ingredients"] = [{"id": 500, "num": 91}]
    values["food"] = [{"id": 88, "proficiency": 4, "num": 3}]
    dorms = []
    for index, dorm_id in enumerate(range(5, 11), 1):
        dorm = _minimum_message(codec, "p58_pb.dorm_net_rec")
        dorm["id"] = dorm_id
        dorm["pos_id"] = index
        dorm["archives_id"] = []
        dorm["liked_num"] = 0
        dorm["give_furnitures"] = []
        dorm["exp"] = index
        dorm["layout"]["temp_id"] = 700 + index
        dorm["layout"]["furniture_pos_list"] = [{
            "type": 1,
            "furniture_pos": [{
                "furniture_id": 900001,
                "x": index,
                "y": 2,
                "rotation": 0,
            }],
            "default_suit_id": 0,
        }]
        dorms.append(dorm)
    values["dorms"] = dorms
    values["furnitures"] = [
        {"furniture_id": 900001, "num": 1, "give_num": 0},
        {"furniture_id": 900002, "num": 1, "give_num": 0},
        {"furniture_id": 900003, "num": 1, "give_num": 0},
    ]
    template = _minimum_message(codec, "p58_pb.template_net_rec")
    template.update({"id": 71, "type": 1, "name": "Captured template", "pos": 0})
    values["template"] = [template]
    values["exhibition_id"] = 111
    return values


def _record(values):
    return {"command": 58001, "message": "p58_pb.sc_58001", "values": deepcopy(values)}


def _catalog(codec, *, document=None, seed_records=None, current_home=None):
    seed_home = _home(codec) if current_home is None else current_home
    document = {
        "format_version": 1,
        "tuple": {"version": "5.3.1", "app": 307, "resource": 321},
        "seed_sha256": SEED_SHA256,
        "session_config_sha256": SESSION_SHA256,
        "schema_sha256": SCHEMA_SHA256,
        "capture_sha256": CAPTURE_SHA256,
        "decoded_sha256": DECODED_SHA256,
        "details": _detail(codec),
    } if document is None else deepcopy(document)
    records = [_record(seed_home)] if seed_records is None else deepcopy(seed_records)
    return BackhomeDetailsCatalog(
        document, codec=codec, seed_records=records,
        seed_sha256=SEED_SHA256,
        session_config_sha256=SESSION_SHA256,
        schema_sha256=SCHEMA_SHA256,
    )


class _Plan:
    def __init__(self, codec, seed_home, current_home, catalog):
        self._codec = codec
        self._seed = {"records": [_record(seed_home)]}
        self._navigation_catalog = SimpleNamespace(backhome_details=catalog)
        self.current_home = deepcopy(current_home)
        self.now_calls = 0
        self.provider_calls = 0
        self.settings_writes = 0
        self.ledger_writes = 0
        self.inventory_writes = 0

    def _now(self):
        self.now_calls += 1
        return 123456

    def _provider_values(self, now):
        self.provider_calls += 1
        if now != 123456:
            raise AssertionError("unexpected query clock")
        return (deepcopy(self.current_home),)


class _Connection:
    def __init__(self, codec, plan):
        self._plan = plan
        self._codec = codec
        self._last_request_index = 0
        self._next_server_index = 1
        self.events = []

    def _decode_owned_rpc(self, frame, message, code, fields, *, repeated_fields=None,
                          optional_fields=None):
        decoded = self._codec.decode(message, frame.body)
        optional = set() if optional_fields is None else set(optional_fields)
        if set(decoded) - set(fields) or set(fields) - set(decoded) - optional:
            raise ValueError(code)
        if frame.index <= self._last_request_index:
            raise ValueError("invalid-index")
        self._last_request_index = frame.index
        return decoded

    def _encode_owned_rpc_reply(self, frame, response_command, response_message, event_code,
                                *, setting=None, response_values=None, notifications=None):
        if setting is not None or notifications:
            raise AssertionError("back-home read-only RPC attempted a write or push")
        body = self._codec.encode(
            response_message,
            {"result": 0} if response_values is None else response_values,
        )
        response = ServerFrame(response_command, self._next_server_index, frame.index, body, 0)
        self._next_server_index += 1
        self.events.append(event_code)
        return (response,)

    def _reject(self, command, code):
        raise ValueError(code)


class H08BackhomeDetailsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = SCHEMA_PATH.read_bytes()
        if hashlib.sha256(raw).hexdigest() != SCHEMA_SHA256:
            raise RuntimeError("schema hash mismatch")
        cls.codec = Codec(raw, SCHEMA_SHA256)

    def setUp(self):
        self.seed_home = _home(self.codec)
        self.current_home = _home(self.codec)
        self.base = _detail(self.codec)
        document = {
            "format_version": 1,
            "tuple": {"version": "5.3.1", "app": 307, "resource": 321},
            "seed_sha256": SEED_SHA256,
            "session_config_sha256": SESSION_SHA256,
            "schema_sha256": SCHEMA_SHA256,
            "capture_sha256": CAPTURE_SHA256,
            "decoded_sha256": DECODED_SHA256,
            "details": deepcopy(self.base),
        }
        self.catalog = _catalog(
            self.codec, document=document, seed_records=[_record(self.seed_home)],
        )

    def test_existing_capture_keeps_original_rooms_with_accepted_new_room(self):
        current = _home(self.codec)
        current['dorm'].append({'id': 11, 'pos_id': 201, 'archives_id': [],
                                'exp': 0, 'liked_num': 0, 'give_furnitures': []})
        with self.assertRaises(ValueError):
            self.catalog.render(current)
        details = _detail(self.codec)
        details['dorms'].append({'id': 11, 'pos_id': 201, 'archives_id': [], 'exp': 0,
            'liked_num': 0, 'give_furnitures': [], 'layout': {'temp_id': 0, 'furniture_pos_list': []}})
        rendered = self.catalog.render(current, accepted_details=details)
        self.assertEqual({row['id'] for row in rendered['dorms']}, set(range(5, 12)))
        self.assertEqual(next(row for row in rendered['dorms'] if row['id'] == 5)['layout']['temp_id'], 701)
        self.assertEqual(next(row for row in rendered['dorms'] if row['id'] == 11)['layout']['temp_id'], 0)

    def test_renders_one_canteen_and_six_dorms_over_current_provider(self):
        output = self.catalog.render(self.current_home)
        self.assertEqual(len(output["canteens"]), 1)
        self.assertEqual(len(output["dorms"]), 6)
        source_canteen = self.current_home["canteens"][0]
        rendered_canteen = output["canteens"][0]
        for field in ("id", "entrust", "careers", "signature_dish", "accruing_earnings"):
            self.assertEqual(rendered_canteen[field], source_canteen[field])
        self.assertEqual(rendered_canteen["business"], self.base["canteens"][0]["business"])
        self.assertEqual(rendered_canteen["attractive"], self.base["canteens"][0]["attractive"])

        concise_by_id = {row["id"]: row for row in self.current_home["dorm"]}
        base_by_id = {row["id"]: row for row in self.base["dorms"]}
        rendered_by_id = {row["id"]: row for row in output["dorms"]}
        for dorm_id in range(5, 11):
            for field in ("id", "pos_id", "archives_id", "exp", "liked_num"):
                self.assertEqual(rendered_by_id[dorm_id][field],
                                 concise_by_id[dorm_id].get(field, []))
            self.assertEqual(rendered_by_id[dorm_id]["layout"], base_by_id[dorm_id]["layout"])
        self.assertEqual(output["ingredients"], self.current_home["ingredients"])
        self.assertEqual(output["furnitures"], self.current_home["furnitures"])
        self.assertNotIn(900003, {row["furniture_id"] for row in output["furnitures"]})
        self.assertEqual(output["exhibition_id"], self.current_home["exhibition_id"])
        self.assertEqual(output["food"], self.base["food"])
        self.assertEqual(output["template"], self.base["template"])

    def test_render_is_copy_only_and_returns_no_aliases(self):
        current_before = deepcopy(self.current_home)
        base_before = deepcopy(self.base)
        first = self.catalog.render(self.current_home)
        first["dorms"][0]["layout"]["furniture_pos_list"][0]["furniture_pos"].clear()
        first["canteens"][0]["entrust"].clear()
        first["furnitures"].clear()
        self.assertEqual(self.current_home, current_before)
        self.assertEqual(self.base, base_before)
        second = self.catalog.render(self.current_home)
        self.assertEqual(len(second["dorms"][0]["layout"]["furniture_pos_list"][0]["furniture_pos"]), 1)
        self.assertEqual(len(second["canteens"][0]["entrust"]), 1)
        self.assertEqual(len(second["furnitures"]), 2)

    def test_rejects_missing_seed_join_duplicate_ids_and_duplicate_home(self):
        seed_home = deepcopy(self.seed_home)
        seed_home["dorm"] = seed_home["dorm"][1:]
        with self.assertRaisesRegex(ValueError, "seed-room-set-mismatch"):
            _catalog(self.codec, seed_records=[_record(seed_home)])

        partial_detail = {
            "format_version": 1,
            "tuple": {"version": "5.3.1", "app": 307, "resource": 321},
            "seed_sha256": SEED_SHA256,
            "session_config_sha256": SESSION_SHA256,
            "schema_sha256": SCHEMA_SHA256,
            "capture_sha256": CAPTURE_SHA256,
            "decoded_sha256": DECODED_SHA256,
            "details": deepcopy(self.base),
        }
        partial_detail["details"]["dorms"] = partial_detail["details"]["dorms"][:-1]
        with self.assertRaisesRegex(ValueError, "seed-room-set-mismatch"):
            _catalog(self.codec, document=partial_detail)

        document = {
            "format_version": 1, "tuple": {"version": "5.3.1", "app": 307, "resource": 321},
            "seed_sha256": SEED_SHA256, "session_config_sha256": SESSION_SHA256,
            "schema_sha256": SCHEMA_SHA256, "capture_sha256": CAPTURE_SHA256,
            "decoded_sha256": DECODED_SHA256, "details": deepcopy(self.base),
        }
        document["details"]["dorms"].append(deepcopy(document["details"]["dorms"][0]))
        with self.assertRaisesRegex(ValueError, "row-id-invalid"):
            _catalog(self.codec, document=document)

        with self.assertRaisesRegex(ValueError, "seed-home-not-unique"):
            _catalog(self.codec, seed_records=[
                _record(self.seed_home), _record(self.seed_home),
            ])

    def test_rejects_unknown_current_room_and_placed_unowned_furniture(self):
        current = deepcopy(self.current_home)
        current["dorm"] = current["dorm"][:-1]
        with self.assertRaisesRegex(ValueError, "current-dorm-join"):
            self.catalog.render(current)

        current = deepcopy(self.current_home)
        current["furnitures"] = [
            row for row in current["furnitures"] if row["furniture_id"] != 900001
        ]
        with self.assertRaisesRegex(ValueError, "layout-furniture-not-in-current"):
            self.catalog.render(current)

        document = {
            "format_version": 1, "tuple": {"version": "5.3.1", "app": 307, "resource": 321},
            "seed_sha256": SEED_SHA256, "session_config_sha256": SESSION_SHA256,
            "schema_sha256": SCHEMA_SHA256, "capture_sha256": CAPTURE_SHA256,
            "decoded_sha256": DECODED_SHA256, "details": deepcopy(self.base),
        }
        document["details"]["dorms"][0]["layout"]["furniture_pos_list"][0][
            "furniture_pos"
        ][0]["furniture_id"] = 999999
        with self.assertRaisesRegex(ValueError, "layout-furniture-not-in-seed"):
            _catalog(self.codec, document=document)

    def test_rejects_malformed_or_misbinding_document(self):
        document = {
            "format_version": 1, "tuple": {"version": "5.3.1", "app": 307, "resource": 321},
            "seed_sha256": SEED_SHA256, "session_config_sha256": SESSION_SHA256,
            "schema_sha256": SCHEMA_SHA256, "capture_sha256": CAPTURE_SHA256,
            "decoded_sha256": DECODED_SHA256, "details": deepcopy(self.base),
        }
        malicious = deepcopy(document)
        malicious["account_id"] = 123
        with self.assertRaisesRegex(ValueError, "document-shape"):
            _catalog(self.codec, document=malicious)

        mismatched = deepcopy(document)
        mismatched["seed_sha256"] = "e" * 64
        with self.assertRaisesRegex(ValueError, "document-binding"):
            _catalog(self.codec, document=mismatched)

        wrong_tuple = deepcopy(document)
        wrong_tuple["tuple"]["resource"] = 322
        with self.assertRaisesRegex(ValueError, "tuple-invalid"):
            _catalog(self.codec, document=wrong_tuple)

        unknown_wire_field = deepcopy(document)
        unknown_wire_field["details"]["uid"] = 123
        with self.assertRaisesRegex(ValueError, "protobuf-invalid"):
            _catalog(self.codec, document=unknown_wire_field)

    def _rpc(self, command, values, catalog=True, projected_home=None):
        current = deepcopy(self.current_home if projected_home is None else projected_home)
        plan = _Plan(
            self.codec, self.seed_home, current,
            self.catalog if catalog else None,
        )
        connection = _Connection(self.codec, plan)
        message = "p58_pb.cs_%d" % command
        frame = ClientFrame(command, 1, 0, self.codec.encode(message, values), 8)
        return plan, connection, frame, handle_backhome_query_rpc(connection, frame)

    def test_58002_uses_one_projected_provider_and_has_no_side_effects(self):
        projected = _home(self.codec)
        projected["ingredients"] = [{"id": 601, "num": 8}]
        projected["furnitures"][0]["num"] = 5
        projected["exhibition_id"] = 333
        plan, _connection, _frame, replies = self._rpc(
            58002, {"nothing": 1}, projected_home=projected,
        )
        response = replies[0]
        self.assertEqual(response.command, 58003)
        values = self.codec.decode("p58_pb.sc_58003", response.body)
        self.assertEqual(values["result"], 0)
        self.assertEqual(values["ingredients"], projected["ingredients"])
        self.assertEqual(values["furnitures"], projected["furnitures"])
        self.assertEqual(values["exhibition_id"], 333)
        self.assertEqual(plan.now_calls, 1)
        self.assertEqual(plan.provider_calls, 1)
        self.assertEqual(plan.settings_writes, 0)
        self.assertEqual(plan.ledger_writes, 0)
        self.assertEqual(plan.inventory_writes, 0)

    def test_58058_success_and_missing_catalog_are_read_only(self):
        plan, _connection, _frame, replies = self._rpc(58058, {}, catalog=True)
        values = self.codec.decode("p58_pb.sc_58059", replies[0].body)
        self.assertEqual(values, {"result": 0, "is_have_gift": False})
        self.assertEqual(plan.provider_calls, 0)
        self.assertEqual(plan.ledger_writes, 0)
        self.assertEqual(plan.inventory_writes, 0)

        plan, _connection, _frame, replies = self._rpc(58058, {}, catalog=False)
        values = self.codec.decode("p58_pb.sc_58059", replies[0].body)
        self.assertEqual(values, {"result": 2, "is_have_gift": False})
        self.assertEqual(plan.provider_calls, 0)

    def test_58054_uses_current_owned_room_count_without_writes(self):
        projected = deepcopy(self.current_home)
        projected["dorm"][0]["liked_num"] = 876
        original = deepcopy(projected)
        plan, connection, _frame, replies = self._rpc(
            58054, {"architecture_id": projected["dorm"][0]["id"]},
            projected_home=projected,
        )
        self.assertEqual([frame.command for frame in replies], [58055])
        self.assertEqual(self.codec.decode("p58_pb.sc_58055", replies[0].body),
                         {"result": 0, "liked_num": 876, "be_visited_num": 0})
        self.assertEqual(projected, original)
        self.assertEqual(plan.current_home, original)
        self.assertEqual((plan.provider_calls, plan.settings_writes, plan.ledger_writes,
                          plan.inventory_writes), (1, 0, 0, 0))
        self.assertEqual(connection._last_request_index, 1)

    def test_58054_missing_room_catalog_and_invalid_counts_refuse(self):
        room_id = self.current_home["dorm"][0]["id"]
        cases = [(999999, True, self.current_home), (room_id, False, self.current_home)]
        for bad_count in (None, -1, 0x100000000, True):
            current = deepcopy(self.current_home)
            if bad_count is None:
                current["dorm"][0].pop("liked_num")
            else:
                current["dorm"][0]["liked_num"] = bad_count
            cases.append((room_id, True, current))
        duplicate = deepcopy(self.current_home)
        duplicate["dorm"].append(deepcopy(duplicate["dorm"][0]))
        cases.append((room_id, True, duplicate))
        for room, catalog, current in cases:
            with self.subTest(room=room, catalog=catalog, dorm=current["dorm"]):
                plan, connection, _frame, replies = self._rpc(
                    58054, {"architecture_id": room}, catalog=catalog, projected_home=current)
                self.assertEqual(self.codec.decode("p58_pb.sc_58055", replies[0].body),
                                 {"result": 2, "liked_num": 0, "be_visited_num": 0})
                self.assertEqual((plan.settings_writes, plan.ledger_writes, plan.inventory_writes),
                                 (0, 0, 0))
                self.assertEqual(connection._last_request_index, 1)

    def test_58054_bad_wire_and_replayed_index_are_strict(self):
        plan = _Plan(self.codec, self.seed_home, self.current_home, self.catalog)
        connection = _Connection(self.codec, plan)
        with self.assertRaises((ValueError, CodecError)):
            handle_backhome_query_rpc(connection, ClientFrame(58054, 1, 0, b"\x80", 8))
        frame = ClientFrame(58054, 1, 0, self.codec.encode(
            "p58_pb.cs_58054", {"architecture_id": self.current_home["dorm"][0]["id"]}), 8)
        handle_backhome_query_rpc(connection, frame)
        with self.assertRaisesRegex(ValueError, "invalid-index"):
            handle_backhome_query_rpc(connection, frame)

    def test_58054_provider_initialization_error_remains_strict(self):
        with patch.object(_Plan, "_provider_values", side_effect=InitializationError("store-invalid")):
            with self.assertRaisesRegex(InitializationError, "store-invalid"):
                self._rpc(58054, {"architecture_id": self.current_home["dorm"][0]["id"]})

    def test_58002_missing_catalog_or_unsupported_nothing_returns_result_two(self):
        plan, _connection, _frame, replies = self._rpc(58002, {"nothing": 1}, catalog=False)
        self.assertEqual(self.codec.decode("p58_pb.sc_58003", replies[0].body), {"result": 2})
        self.assertEqual(plan.provider_calls, 0)

        plan, _connection, _frame, replies = self._rpc(58002, {"nothing": 0}, catalog=True)
        self.assertEqual(self.codec.decode("p58_pb.sc_58003", replies[0].body), {"result": 2})
        self.assertEqual(plan.provider_calls, 0)


if __name__ == "__main__":
    unittest.main()

