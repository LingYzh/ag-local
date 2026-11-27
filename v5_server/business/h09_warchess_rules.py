"""Frozen p49 data and explicit local compatibility policy."""
from hashlib import sha256
import json
from types import MappingProxyType
from v5_server.business import h09_warchess_data_rules as source
from v5_server.business import h09_warchess_data_maps_a as map_a
from v5_server.business import h09_warchess_data_maps_b as map_b
from v5_server.business import h09_warchess_hex_rules as native_hex

SOURCE_SHA256='903cfd1a28a11c7ca962561238ee93be078adaaa5f918773b2699e2de647420f'
if any(module.SOURCE_SHA256 != SOURCE_SHA256 for module in (source,map_a,map_b)):
    raise RuntimeError('warchess-source-pin')
DATA=source.DATA
MAPS={**map_a.DATA,**map_b.DATA}
DIRECTIONS=((1,1),(0,1),(-1,0),(-1,-1),(0,-1),(1,0))
SPAWN={4040100:(7,5),4040101:(17,1),4040102:(3,2),4040103:(3,2),4040104:(9,3),
       4040106:(10,3),4040107:(10,3),4040108:(4,2),4040200:(7,7),4040201:(3,2),
       4040202:(5,4),4040203:(7,6),4040204:(3,3),4040301:(2,2),4040302:(14,2),
       4040303:(16,1),4040304:(15,3),4040305:(15,3),4040401:(5,4),4040402:(7,8),
       4040403:(10,2),4040404:(10,2),4040405:(4,2),4040406:(4,2),4040407:(2,2),
       4040408:(1,1),4040501:(3,5),4040502:(8,12),4040503:(14,8),4040504:(10,8),
       4040505:(13,10),4040601:(3,9),4040602:(6,1),4040603:(4,2),4040604:(2,3),
       4040605:(5,2),104040201:(3,2),104040202:(5,4),104040203:(7,6),104040204:(3,3)}
RULES_DOCUMENT={'version':1,'source_sha256':SOURCE_SHA256,
    'spawn_source':'frozen APC account_db.WARCHESS_SPAWN_POINTS',
    'spawn_source_sha256':'d722a54d142113fc2cdfb4d94b0b1d4ab18c9e56285c268a0ada9a07975b6809',
    'movement':'six directions; validate complete requested path before applying any tile action',
    'fog':'local full visibility from frozen APC; not an official visibility proof',
    'choices':'configured rarity weights; uniform within rarity without replacement, sampled only while building new intent',
    'identity':'every intent binds canonical UUID4 save and uint64 run; monotonic run/node/attempt counters never wrap; battle bid is positive integer below 2**52',
    'permanent_chests':'external receipt identity chapter,event,x,z,tag; legacy explicit zero and indexed counts are provably unclaimed, exact configured total is already claimed, absent or partial unindexed counts are unknown',
    'battle':'type15, battle_times1, exact save/run/chapter/token/attempt/bid/owned heroes; only an actual validated per-hero report creates or updates HP',
    'unsupported':'global 5,6,7,9,10; ship, cannon, secondary currents, event10207 multi-team, event10801',
    'scope':'first-map route tested; fixed 40-map data, only supported prerequisite/global/event forms are admitted; other map data does not imply playable'}
# Policy10's immutable seed uses only zeroed level/chest/opening providers.
# Preserve its exact original policy identity separately from runtime semantics.
SEED_RULES_SHA256=sha256(json.dumps(RULES_DOCUMENT,sort_keys=True,separators=(',',':')).encode()).hexdigest()
if SEED_RULES_SHA256 != 'c957aae203246085559c1afaebccc62e6767a51c106adf77d550cdde65a79e87':
    raise RuntimeError('warchess-seed-policy-pin')
RULES_DOCUMENT={**RULES_DOCUMENT, 'version':5,
    'unsupported':'global5 outside the audited type-3 AREA events; global7/9 and global6 outside chapter 4040303; ship,cannon,secondary currents,multi-team and actions outside their admitted maps [10207,11003,11004,11005,11006,12003,13001,13002,13003,13004,13006,13007,13009,13010,15001,16001,16002,16003,16004,16005,16006];10801 is a tile type, not a referenced event ID;15001 has no located native callback mapping',
    'global_implemented':{
        '10':'CHECK: ChessGlobalCheckModel P0-P5 + WarChessData.GetGridIsChanged P84; requires explicit executing_coord matching any configured coord and every configured coord having nonzero tag in overlay (status/rotation/tag0/fallback invalid); one-shot removal in map.event_list before _queue; evaluated on _move non-duplicate step, _interact finish, _battle_result victory when pending is None; start=True has no executing_coord; cold render skips CHECK'},
    'global_asset_sha256':{
        'ChessMain':'316b73b66fb909fdd62350fdc91805a0328dd7551cc96656d6739aca32cf1221',
        'ChessGlobalEventManager':'4349f365e88d8fbdf8d2e73b0b5017fce61f6e052e8ed471d4180b77fae8c193',
        'ChessGlobalCheckModel':'0ff5f33941fa343fa7db0d588f56db2b12a5d5a854c454f4ea5772cb98ecba95',
        'WarChessData':'b764e6177b3c2177a360591ddeaa938d66f92520d21dde90a35e88c26da77b9a'},
    'seed_rules_sha256':SEED_RULES_SHA256,
    'native_hex_rules_sha256':native_hex.RULES_SHA256,
    'native_event_callbacks':{
        'asset_sha256':'7d170f15af76820c4b86bfe5367ff1eeea76552d0a2ffdac657a99d2cda06aae',
        'event_schema_sha256':'71180363edd8b079f74bf38d9b6a1a67fcbc7d96c11c24bb9b12306a3a094ba2',
        '10310':'prototype119: current executing x,z with one extend index; WithOutLook changes presentation only; persist same grid transform as10301',
        '10311':'prototype120: explicit x,z,extend index updates bridge and WarChessData.ChangeGridLua; persist same grid transform as10302',
        '10405':'prototype121: StopMove then DoNextEvent; stop remaining movement, continue the acknowledged event queue; no reward or completion inference',
        '12001':'prototype97: ClearGlobalEventByType(6); clear active cfg.type==6 rows from map.event_list only; no ExecutePhase/Dispose or completion inference',
        '12002':'prototype98: ClearGlobalEventByType(7); clear active cfg.type==7 rows from map.event_list only; no ExecutePhase/Dispose or completion inference',
        '13005':'prototype108: StopMove then DoNextEvent; identical to 10405: run.stop=True and continue current queue',
        '15002':'prototype117: ClearGlobalEventByType(uint32 type); clear active matching cfg.type rows from map.event_list only; no ExecutePhase/Dispose or completion inference',
        '16007':'prototype144: PlayGridAnimation(x,z,uint32 anim,DoNextEvent); pure client presentation on valid map tile; no server persistent state change, continue queue'},
    'hex_policy':'fixed native141 rows replace only tile lookup; original APC source/maps remain inert and unchanged; all other unsupported action/global gates and permanent chest identities remain unchanged'}
PAINTING_TIMERS = frozenset((10230601, 10230602, 10230603))
RULES_DOCUMENT["local_spawn"] = {"4040501": [3, 5],
                                "reason": "enter west of the first one-way seal gate; retain active run positions"}
MULTI_BATTLES = {}
for chapter, native in MAPS.items():
    for location, tile in native["tiles"].items():
        pool = tile["paramList"]
        for row in DATA["pools"][str(pool[0])]["event_group"] if pool else ():
            if row[0] == 10207:
                count, stages, labels = row[1:]
                if not (count == len(stages) == len(labels) and 2 <= count <= 3):
                    raise ValueError("invalid multi-battle configuration")
                x, z = map(int, location.split(","))
                MULTI_BATTLES[int(chapter), x, z] = tuple(stages)
RULES_DOCUMENT["multi_battles"] = [
    (location, stages) for location, stages in sorted(MULTI_BATTLES.items())
]
SEAL_EVENTS = frozenset(event["id"] for event in DATA["globals"].values()
                        if 4040501 <= event["map_id"] <= 4040505 and event["type"] == 9)
DYNAMIC_EVENTS = PAINTING_TIMERS | SEAL_EVENTS
AREA_MAPS = frozenset((4040401, 4040408))

def _area_points(event):
    params = event.get("params")
    if (type(params) is not list or len(params) != 1 or type(params[0]) is not list
            or len(params[0]) < 3 or type(params[0][0]) is not int or params[0][0] != 3
            or (len(params[0]) - 1) % 2):
        raise RuntimeError("warchess-area-config")
    values = params[0][1:]
    if any(type(value) is not int or not 0 <= value <= 0x7fffffff for value in values):
        raise RuntimeError("warchess-area-config")
    points = tuple(zip(values[::2], values[1::2]))
    native = MAPS[str(event["map_id"])]
    if (len(set(points)) != len(points) or
            any(x >= native["width"] or z >= native["height"] or f"{x},{z}" not in native["tiles"]
                for x, z in points)):
        raise RuntimeError("warchess-area-config")
    return points

AREA_POINTS = MappingProxyType({
    event["id"]: _area_points(event)
    for event in DATA["globals"].values()
    if event["map_id"] in AREA_MAPS and event["type"] == 5 and event["sub_type"] == 501
})
AREA_EVENTS = frozenset(AREA_POINTS)
if AREA_EVENTS != frozenset((10410501, 10410502, 10410503, 10480501)):
    raise RuntimeError("warchess-area-scope")
RULES_DOCUMENT["global_implemented"]["5"] = (
    "AREA: only exact type=5/sub_type=501 events in AREA_MAPS; PhraseArea proto29 type-3 rows "
    "enumerate explicit x/z pairs, TwoDToOneD proto15 maps x,z to 1000*z+x; match an executed walk "
    "coordinate only, remove the event from map.event_list before its configured queue, and set StopMove "
    "after the triggering coordinate; active event_list is the one-shot cold-replay source"
)
RULES_DOCUMENT["area_events"] = {
    "maps": sorted(AREA_MAPS),
    "events": sorted(AREA_EVENTS),
    "points": {str(event_id): [list(point) for point in AREA_POINTS[event_id]] for event_id in sorted(AREA_EVENTS)},
    "native": "ChessGlobalAreaModel P1-P3; ChessTools.PhraseArea proto29; TwoDToOneD proto15; static client traces only",
    "queues": "10103 and 10701/10702/10703 are presentation/no-op actions already admitted by the reducer",
}
RULES_DOCUMENT["seal_puzzles"] = {
    "events": sorted(SEAL_EVENTS),
    "tiles": "hex radius from global params, tile pool secondary action 15001",
    "walk": "start at 12003; visit each marked tile once, reset on a wrong step",
    "persist": "event progress counts remaining tiles; grid overlays retain visited states",
}
RULES_DOCUMENT["painting_countdown"] = {
    "chapter": 4040303,
    "events": sorted(PAINTING_TIMERS),
    "start": "12003 activates the painting timer at its configured step count",
    "walk": "one decrement per traversed hex; the first walk below zero runs the configured return queue",
}
RULES_SHA256=sha256(json.dumps(RULES_DOCUMENT,sort_keys=True,separators=(',',':')).encode()).hexdigest()
