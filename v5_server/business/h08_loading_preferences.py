"""Owned loading illustrations persisted through the real 52021 initialization."""
from copy import deepcopy
from hashlib import sha256
import json

PROVIDER_COMMAND = 52021
DEPENDENCY_PROVIDER_COMMANDS = (52001,)
REPLAY_KEY = "h08_loading_preferences"
TRANSACTION_KINDS = frozenset({"loading_set_save", "loading_set_change"})
RPC_SPECS = {
    52016: ("loading_set_save", "p52_pb.cs_52016", "p52_pb.sc_52017",
            {"all_id_list"}, {"all_id_list"}),
    52018: ("loading_set_change", "p52_pb.cs_52018", "p52_pb.sc_52019",
            {"type", "id"}, set()),
}
NO_TASK_EFFECT = True
NOTIFY_PROVIDER = False
NOTIFY_HERO = False
RESULT_ONLY_RESPONSE = True
MAX_PICTURES = 50
PICTURE_IDS = (
    1000101, 1000201, 1000401, 1010601, 1010701, 1020101, 1020301, 1020501, 1020701, 1030901,
    1040301, 1040401, 1050301, 1050401, 1050501, 1051201, 1060101, 1060102, 1060103, 1060104,
    1060105, 1060401, 1061101, 1070101, 1070301, 1070501, 1071001, 1080101, 1080601, 1080602,
    1080701, 1081001, 1081101, 1090501, 1090801, 1130201, 1130401, 1130701, 1130801, 1131501,
    1131601, 1131701, 1131702, 1131901, 1131902, 1140101, 1140102, 1140103, 1140901, 1141101,
    1141102, 1141301, 1141302, 1141401, 1141501, 1141502, 1141503, 1141601, 1141701, 1141901,
    1160201, 1160202, 1160301, 1160801, 1160901, 1160902, 1161001, 1161101, 1161201, 1161501,
    1161601, 1161701, 1161901, 1162101, 1162901, 1162902, 1163101, 1163102, 1163901, 1163902,
    1164201, 1164301, 1200101, 1200102, 1200201, 1200202, 1200401, 1200402, 1200901, 1201101,
    1201102, 1201401, 1204101, 1204201, 1204301, 1204302, 1204401, 1204501, 1210401, 1214101,
    1214301, 1214401, 1214601, 1214801, 1215101, 1215201, 1215301, 1215401, 1215402, 1215501,
    1215502, 1215503, 1215504, 1215506, 1215601, 1220101, 1220301, 1220401, 1220501, 1220502,
    1220503, 1221001, 1221101, 1221201, 1221301, 1221302, 1221401, 1221402, 1224401, 1224801,
    1224901, 1225101, 1225201, 1225202, 1225401, 1225402, 1230101, 1230102, 1230103, 1230104,
    1230301, 1230501, 1230801, 1231201, 1234401, 1234601, 1234603, 1234801, 1235101, 1235201,
    1235301, 1235302, 1235303, 1235401, 2101101, 2101102, 2101103, 2101104, 2101105, 2101106,
    2101901, 2101906, 2102041, 2102042, 2102241, 2102242, 2102261, 2102262, 2102401, 2102601,
    2102701, 2102702, 2102801, 2102802, 2102803, 2102804, 2103301, 2103361, 2103362, 2103441,
    2103442, 2103701, 2103801, 2103901, 2103902, 2103961, 2103962, 2104101, 2104102, 2104201,
    2104741, 2104742, 2104801, 2104802, 2104803, 2104901, 2104961, 2104962, 2105001, 2105002,
    2105061, 2105062, 2105501, 2105801, 2105802, 2105911, 2106141, 2106142, 2106601, 2106602,
    2106603, 2106701, 2106801, 2107001, 2107441, 2107442, 2107501, 2107502, 2107561, 2107562,
    2108001, 2108101, 2108102, 2108103, 2108104, 2108105, 2108401, 2108402, 2108409, 2108410,
    2108481, 2108541, 2108542, 2109301, 2109401, 2109402, 2109403, 2109501, 2109502, 2109503,
    2109561, 2109562, 2109601, 2109704, 2109901, 2109902, 3010201, 3010202, 3010601, 3010602,
    3020101, 3020102, 3030401, 3030501, 3041201, 3041202, 3170101, 3170301, 3170501, 3170701,
    3171201, 3171401, 3171402, 3171501, 3171701, 3171801, 3172201, 3172202, 3172501, 3172701,
    3172901, 3173101, 3173201, 3180301, 3180401, 3180501, 3180601, 3180602, 3181001, 3181002,
    3181201, 3181301, 3181501, 3181901, 3181902, 3182201, 3182202, 3182301, 3182401, 3182501,
    3182601, 3182701, 3182801, 3182802, 3190001, 3190901, 3192701, 3193401, 3194601, 3195001,
    3196501, 3197601, 3197701, 3198001, 3198501, 3198801, 3199301, 3199601, 3199701, 3200401,
    3200601, 3201301, 3201401, 3201701, 3201801, 3202301, 3202701, 3203002, 3203101, 3203102,
    3203103, 3210101, 3210102, 3210601, 3210801, 3210802, 3211001, 3211601, 3212201, 3212301,
    3212302, 3212303, 3212501, 3212901, 3212902, 3213301, 3213302, 3213601, 3213701, 3213901,
    3213902, 3213903, 3213904, 3213905, 3213906, 3213907, 3213908, 3213909, 3213910, 3213911,
    3213912, 3213913, 3213914, 3213915, 3213916, 3230401, 3230402, 3231001, 3232201, 3235501,
    3240201, 3240501, 3240701, 3241601, 3241701, 3245101, 3245301, 3245302, 3245303, 3245304,
    3245701, 3251301, 3255201, 3256001, 30110101, 30111012, 30111013, 30111014, 30111015, 30111016,
    30111017, 30111018, 30111019, 30210101, 30210401, 30210601, 30211301, 30211401, 30211601, 30211602,
    30211701, 30212201, 30301101, 30305301, 30308101, 30310101, 30311201, 30312201, 30314201, 30317101,
    30319101, 30322101, 30322102, 30422101, 30423101, 30424101, 30426101, 30429101, 30501101, 30502101,
    30503101, 30503201, 30504101, 30505201, 30507201, 30508101, 30509101, 30510201, 30511101, 30513101,
    30515101, 30515201, 30520101, 30520102, 30521201, 30523201, 30525101, 30528101, 30529101, 30530101,
    30610101, 30640101, 30640102, 30640201, 30670101, 30670102, 30701101, 30702201, 30704101, 30706201,
    30708101, 30712101, 30712201, 30713201, 30801101, 30801102, 30804101, 30806101, 30807101, 30901101,
    30904201, 30908101, 30910101, 31001101, 31007101, 31008101, 31009101, 31011101, 31012201, 31013101,
    31014101, 31014201, 31020201, 31022101, 31024101, 31025101, 31025201, 31026101, 31042111, 31042113,
    31101101, 31102101, 31102102, 31111101, 31112101, 31123101, 31123102, 31124101, 31133101, 31202101,
    31203101, 31203102, 31204201, 31206101, 31208101, 31209201, 31210201, 31211201, 31212101, 31212201,
    31212202, 31301101, 31303101, 31303102, 31304201, 31306101, 31307101, 31308201, 31310201, 31311201,
    31314101, 31315201, 31447201, 31447202, 31601101, 31604101, 31606101, 31610101, 31611101, 31611102,
    31613201, 31614201, 31616201, 31616202, 31619101, 31620201, 31623201, 31623202, 31701101, 31702101,
    31706101, 31711101, 31713101, 31716101, 31716201, 31717101, 31723101, 31724101, 31724102, 31810101,
    31810102, 31811101, 31901101, 31904101, 31905201, 31907101, 31909201, 32017101, 32017102, 32019201,
    32042201, 32042202, 32101101, 32106101, 32110101, 32110102, 32110201, 32110202, 32204201, 32209101,
    32301101, 32301102, 32304101, 32310101, 32310102, 32317201, 32320101, 32320102, 32401101, 32401102,
    32401103, 32408101, 32408102, 32408103, 32411101, 32411102, 32411103, 32412101, 32412102, 32502101,
    32513201, 32515101, 32515102, 32606101, 32609101, 32610101, 32611101, 32611102, 32611103, 40000001,
    40000002, 40000003, 40000004, 40000005, 40000006, 40000007, 40000008, 40000009, 40000010, 40000011,
    40000012, 40000013, 40000014, 40000015, 40000016, 40000017, 40000018, 40000019, 40000020, 40000021,
    40000022, 40000023, 50000001, 50000002, 50000003, 50000004, 50000005, 50000006, 50000007, 50000008,
    50000009, 50000010, 50000011, 50000012, 50000013, 50000014, 50000015, 50000016, 50000017, 50000018,
    50000019, 50000020, 50000021, 50000022, 50000023, 50000024, 50000025, 50000026, 50000027, 50000028,
    50000029, 50000030, 50000031, 50000032, 50000033, 50000034, 50000035, 50000036, 50000037, 50000038,
    50000039, 50000040, 50000041, 50000042, 50000043, 50000044, 50000045, 50000046, 50000047, 50000048,
    50000049, 50000050, 50000051, 50000052, 50000053, 50000054, 50000055, 60000001, 60000002, 60000003,
    60000004, 60000005, 60000006, 60000007, 60000008, 60000009, 60000010, 60000011, 60000012, 60000013,
    60000014, 60000015, 60000016, 60000017, 60000018, 60000019, 60000020, 60000021, 60000022, 60000023,
    60000024, 60000025, 60000026, 60000027, 60000028, 60000029, 60000030, 60000031, 60000032, 60000033,
    60000034, 60000035, 60000036, 60000037, 60000038, 60000039, 60000040, 60000041, 60000042, 60000043,
    60000044, 60000045, 60000046, 60000047, 60000048, 60000049, 60000050, 60000051, 60000052, 60000053,
    60000054, 60000055, 60000056, 60000057, 60000058, 60000059, 60000060, 60000061, 60000062, 60000063,
    60000064, 60000065, 60000066, 60000067, 60000068, 60000069, 60000070, 60000071, 60000072, 60000073,
    60000074, 60000075, 60000076, 60000077, 60000078, 60000079, 60000080, 60000081, 60000082, 60000083,
    60000084, 60000085, 60000086, 60000087, 60000088, 60000089, 60000090, 60000091, 60000092, 60000093,
    60000094, 60000095, 60000096, 60000097, 60000098, 60000099, 60000100, 60000101, 60000102, 60000103,
    60000104, 60000105, 60000106, 60000107, 60000108, 60000109, 60000110, 60000111, 60000112, 60000113,
    60000114, 60000115, 60000116, 60000117, 60000118, 60000119, 60000120, 60000121, 60000122, 60000123,
    60000124, 60000125, 60000126, 60000127, 60000128, 60000129, 60000130, 60000131, 60000132, 60000133,
    60000134, 60000135, 60000136, 60000137, 60000138, 60000139, 60000140, 60000141, 60000142, 60000143,
    60000144, 60000145, 60000146, 60000147, 60000148, 60000149, 60000150, 60000151, 60000152, 60000153,
    60000154, 60000155, 60000156, 60000157, 60000158, 60000159, 60000160, 60000161, 60000162, 60000163,
    60000164, 60000165, 60000166, 60000167, 60000168, 60000169, 60000170, 60000171, 60000172, 60000173,
    60000174, 60000175, 60000176, 60000177, 60000178, 60000179, 60000180, 60000181, 60000182, 60000183,
    60000184, 60000185, 60000186, 60000187, 60000188, 60000189, 60000190, 60000191, 60000192, 60000193,
    60000194, 60000195, 60000196, 60000197, 60000198, 60000199, 60000200, 60000201, 60000202, 60000203,
    60000204, 60000205, 60000206, 60000207, 60000208, 60000209, 60000210, 60000211, 60000212, 60000213,
    60000214, 60000215, 60000216, 60000217, 60000218, 60000219, 60000220, 60000221, 60000222, 60000223,
    60000224, 60000225, 60000226, 60000227, 60000228, 60000229, 60000230, 60000231, 60000232, 60000233,
    60000234, 60000235, 60000236, 60000237, 60000238, 60000239, 60000240, 60000241, 60000242, 60000243,
    60000244,
)
SOURCE_SHA256 = {
    "CollectPictureCfg.lua": "51eb94ff7ef6f52f24c8979fa39e5357fb683f089718f517be2a4dd1335306e3",
    "GameSetting.lua": "42cad091ec23059971a2450fd9cac870c83ba4bbc6bc9fac65c087d91ec3ed81",
    "IlluIllustrationDetailPopView.lua": "972413c7a7b600a3a8b11fb6a328b633fc934035aaf607d1e4502bd34b7d4c5b",
    "IllustratedAction.lua": "5739e6608f7ca46bc0b8c5d5a4a071544cd6d9d3ced4fabcb62ea9868dd28474",
    "IllustratedData.lua": "ba20f7e5b662c3c28388aa2e98a08bc6eb295498e4e1b3258b17f243ee4aa81a"
}
RULES_DOCUMENT = {
    "provider": PROVIDER_COMMAND, "max_pictures": MAX_PICTURES,
    "picture_ids": PICTURE_IDS, "sources": SOURCE_SHA256,
    "ownership": "52001.inbetweening_info contains the configured illustration ID",
    "initialization": "IllustratedAction binds 52021.id_list to IllustratedData.SaveLoadingSet",
    "save": "replace the complete ordered unique owned list; empty clears; equal is no-op",
    "change": "true appends an unselected owned ID; false removes a selected owned ID",
    "repeat_change": "reject duplicate add or absent remove to avoid client duplicate/table.remove(nil)",
    "effects": "52021.id_list only; no wallet, task, hero or extra provider push",
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True,
    separators=(",", ":"), ensure_ascii=True).encode("ascii")).hexdigest()
_IDS = frozenset(PICTURE_IDS)
_UINT32_MAX = 0xFFFFFFFF


def _uint(value):
    return type(value) is int and 1 <= value <= _UINT32_MAX


def _ids(value):
    if (type(value) is not list or len(value) > MAX_PICTURES
            or any(not _uint(ident) or ident not in _IDS for ident in value)
            or len(value) != len(set(value))):
        raise ValueError("loading-set-list-invalid")
    return list(value)


def _provider(value):
    if type(value) is not dict:
        raise ValueError("loading-set-provider-missing")
    _ids(value.get("id_list", []))
    return deepcopy(value)


def _owned(values):
    provider = values.get(52001) if type(values) is dict else None
    rows = provider.get("inbetweening_info", []) if type(provider) is dict else None
    if type(rows) is not list or len(rows) > 4096:
        raise ValueError("loading-set-ownership-missing")
    owned = set()
    for row in rows:
        ident = row.get("id") if type(row) is dict else None
        if (not _uint(ident) or ident in owned
                or type(row.get("is_receive")) is not int or row["is_receive"] not in (0, 1)
                or type(row.get("is_view", 0)) is not int or row.get("is_view", 0) not in (0, 1)):
            raise ValueError("loading-set-ownership-invalid")
        owned.add(ident)
    return owned


def _request(command, request):
    if type(command) is not int or type(request) is not dict:
        return None
    if command == 52016 and set(request) == {"all_id_list"}:
        try:
            return {"all_id_list": _ids(request["all_id_list"])}
        except ValueError:
            return None
    if (command == 52018 and set(request) == {"type", "id"}
            and type(request["type"]) is bool and _uint(request["id"])
            and request["id"] in _IDS):
        return dict(request)
    return None


def make_transaction(command, request, now):
    normalized = _request(command, request)
    if normalized is None or not _uint(now):
        return None
    return {"kind": RPC_SPECS[command][0],
            "target_id": 52016 if command == 52016 else normalized["id"],
            "items": [], "timestamp": now, "request": normalized}


def validate_intent(transaction):
    if (type(transaction) is not dict or set(transaction) != {
            "kind", "target_id", "items", "timestamp", "request"}
            or transaction.get("kind") not in TRANSACTION_KINDS
            or type(transaction.get("items")) is not list or transaction["items"]
            or not _uint(transaction.get("timestamp"))):
        raise ValueError("loading-set-intent-invalid")
    command = 52016 if transaction["kind"] == "loading_set_save" else 52018
    normalized = _request(command, transaction.get("request"))
    if (normalized is None or normalized != transaction["request"]
            or type(transaction.get("target_id")) is not int
            or transaction["target_id"] != (52016 if command == 52016 else normalized["id"])):
        raise ValueError("loading-set-request-invalid")


validate_transaction = validate_intent


def allowed_targets(values):
    result = {kind: set() for kind in TRANSACTION_KINDS}
    if type(values) is not dict:
        return result
    try:
        _provider(values.get(PROVIDER_COMMAND))
        _owned(values)
    except ValueError:
        return result
    result["loading_set_save"].add(52016)
    result["loading_set_change"].update(_IDS)
    return result


class Projector:
    PROVIDER_COMMAND = PROVIDER_COMMAND

    def __init__(self, values):
        provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
        self._provider = deepcopy(provider) if type(provider) is dict else None
        self._touched = False

    def preview(self, transaction, own, values, *, shared=False):
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            raise ValueError("loading-set-projection-invalid")
        provider = _provider(self._provider if self._provider is not None
                             else values.get(PROVIDER_COMMAND))
        selected = provider.get("id_list", [])
        owned = _owned(values)
        if not set(selected) <= owned:
            raise ValueError("loading-set-existing-not-owned")
        request = transaction["request"]
        if transaction["kind"] == "loading_set_save":
            proposed = list(request["all_id_list"])
            if not set(proposed) <= owned:
                raise ValueError("loading-set-not-owned")
        else:
            ident, enabled = request["id"], request["type"]
            if ident not in owned:
                raise ValueError("loading-set-not-owned")
            if (ident in selected) == enabled:
                raise ValueError("loading-set-change-already-applied")
            proposed = [*selected, ident] if enabled else [p for p in selected if p != ident]
            _ids(proposed)
        trial = deepcopy(self)
        if proposed != selected:
            provider["id_list"] = proposed
            trial._touched = True
        trial._provider = provider
        return trial, own if shared else deepcopy(own), {}, {}

    def apply(self, transaction, own, values, balances, sources):
        trial, _own, _costs, _refunds = self.preview(transaction, own, values, shared=True)
        self._provider, self._touched = trial._provider, trial._touched
        return []

    def render_into(self, values):
        if self._touched:
            provider = deepcopy(values.get(PROVIDER_COMMAND, {}))
            provider["id_list"] = list(self._provider["id_list"])
            values[PROVIDER_COMMAND] = provider
        return values

    render_into_shared = render_into
