from .h09_summer_board_support import require
from .h09_summer_board_data import CONFIG as CFG

LEVELS = {int(k): v for k, v in CFG["levels"].items()}
ATTRIBUTES = {int(k): v for k, v in CFG["attributes"].items()}


def _uint(value):
    return type(value) is int and 0 <= value <= 0xFFFFFFFF


def _position(value):
    return isinstance(value, dict) and all(
        type(value.get(k)) is int and -0x80000000 <= value[k] <= 0x7FFFFFFF
        for k in ("x", "z")
    )


def _validate_map(value):
    require(isinstance(value, dict) and _uint(value.get("turn")), "棋盘地图记录损坏")
    require(
        all(
            isinstance(value.get(k), list)
            for k in ("hero", "floor", "object", "ban_dir", "task")
        ),
        "棋盘地图列表损坏",
    )
    ids = []
    for h in value["hero"]:
        require(
            isinstance(h, dict)
            and _uint(h.get("id"))
            and _uint(h.get("type"))
            and _position(h.get("pos")),
            "棋盘单位记录损坏",
        )
        require(
            type(h.get("direction")) is int
            and 0 <= h["direction"] <= 5
            and _uint(h.get("use_item")),
            "棋盘单位朝向或道具损坏",
        )
        require(
            all(
                isinstance(h.get(k), list)
                for k in ("attribute", "item", "buff", "tmp_item")
            )
            and isinstance(h.get("chance"), dict),
            "棋盘单位状态损坏",
        )
        require(all(_uint(i) for i in h["item"] + h["tmp_item"]), "棋盘道具记录损坏")
        chance = h["chance"]
        require(
            _uint(chance.get("chance_id"))
            and type(chance.get("is_unlock")) is int
            and chance["is_unlock"] in (0, 1)
            and all(
                isinstance(chance.get(k), list)
                and all(
                    type(i) is int and -0x80000000 <= i <= 0x7FFFFFFF for i in chance[k]
                )
                for k in ("item_list", "choose_list")
            ),
            "棋盘机会记录损坏",
        )
        for buff in h["buff"]:
            require(
                isinstance(buff, dict)
                and str(buff.get("id")) in CFG["buffs"]
                and _uint(buff.get("duration"))
                and isinstance(buff.get("buff_effect"), list),
                "棋盘Buff记录损坏",
            )
            require(
                all(
                    isinstance(e, dict) and _uint(e.get("id")) and _uint(e.get("num"))
                    for e in buff["buff_effect"]
                ),
                "棋盘Buff效果损坏",
            )
        seen = []
        for a in h["attribute"]:
            require(
                isinstance(a, dict)
                and type(a.get("id")) is int
                and a["id"] in ATTRIBUTES
                and type(a.get("value")) is int
                and -0x80000000 <= a["value"] <= 0x7FFFFFFF,
                "棋盘属性记录损坏",
            )
            seen.append(a["id"])
        require(len(seen) == len(set(seen)), "棋盘属性重复")
        ids.append(h["id"])
    require(ids.count(0) == 1 and len(ids) == len(set(ids)), "棋盘玩家或NPC编号损坏")
    for task in value["task"]:
        require(
            isinstance(task, dict)
            and str(task.get("id")) in CFG["tasks"]
            and _uint(task.get("progress")),
            "棋盘任务记录损坏",
        )
    require(len({t["id"] for t in value["task"]}) == len(value["task"]), "棋盘任务重复")


def unlocked(state, chapter):
    cid = LEVELS[chapter]["unlock_condition"]
    return not cid or all(
        i in state["completed"] for i in CFG["conditions"][str(cid)]["params"]
    )


def player(board):
    return next(h for h in board["hero"] if h["id"] == 0)


def attribute(hero, key):
    value = next(
        (a["value"] for a in hero["attribute"] if a["id"] == key),
        ATTRIBUTES[key]["default"],
    )
    # Native GetAttribute clamps its read to min; the stored value stays raw.
    return max(ATTRIBUTES[key]["min"], value)


def set_attribute(hero, key, value):
    value = max(0, value)
    require(value <= 0x7FFFFFFF, "棋盘属性超出范围")
    hero["attribute"] = [a for a in hero["attribute"] if a["id"] != key] + [
        dict(id=key, value=value)
    ]


def new_map(chapter):
    c = LEVELS[chapter]
    hero = dict(
        id=0,
        type=0,
        pos=dict(x=c["init_pos"][0], z=c["init_pos"][1]),
        direction=c["init_dir"],
        attribute=[dict(id=i, value=a["default"]) for i, a in ATTRIBUTES.items()],
        item=[],
        buff=[],
        use_item=0,
        chance=dict(chance_id=0, is_unlock=0, item_list=[], choose_list=[]),
        tmp_item=[],
    )
    return dict(turn=0, hero=[hero], floor=[], object=[], ban_dir=[], task=[])


def _event_packet(pool, rows, *, timing=1, params=None):
    return dict(
        event=dict(
            trigger_type=timing,
            trigger_type_param=params or [],
            event_pool_id=pool,
            trigger_player_a=0,
            trigger_player_b=-1,
            event_list=[
                dict(event=[dict(type=1, integer=v) for v in row], params=[])
                for row in rows
            ],
        )
    )


def bootstrap(chapter, board):
    """Apply native initial effects to durable state, queue client effects once.

    Send the pre-effect map with FIRST_MAP=0. The Lua first-enter callback then
    applies these events locally; reconnects receive the post-effect snapshot.
    """
    c = LEVELS[chapter]
    hero = player(board)
    packets = []

    def apply_pool(pool, *, timing=1, params=None):
        rows = CFG["events"][str(pool)]["player_params"]
        out = []
        children = []
        for row in rows:
            kind, *args = row
            if kind == 20002:
                require(
                    args[0] == 1 and args[1] in ATTRIBUTES, "未知棋盘初始化属性对象"
                )
                set_attribute(hero, args[1], attribute(hero, args[1]) + args[2])
                out.append(row)
            elif kind == 10012:
                require(str(args[0]) in CFG["tasks"], "未知棋盘初始化任务")
                if not any(t["id"] == args[0] for t in board["task"]):
                    board["task"].append(dict(id=args[0], progress=0))
                out.append(row)
            elif kind == 10002:
                npc_type, x, z, direction = args
                ref = max(h["id"] for h in board["hero"]) + 1
                board["hero"].append(
                    dict(
                        id=ref,
                        type=npc_type,
                        pos=dict(x=x, z=z),
                        direction=direction,
                        attribute=[
                            dict(id=i, value=v)
                            for i, v in CFG["npcs"][str(npc_type)][
                                "init_attribute_list"
                            ]
                        ],
                        item=[],
                        buff=[],
                        use_item=0,
                        chance=dict(
                            chance_id=0, is_unlock=0, item_list=[], choose_list=[]
                        ),
                        tmp_item=[],
                    )
                )
                out.append(row)
                # FIRST_ENTER_MAP's10002 reads params[1] as the assigned NPC ID.
                continue
            elif kind == 20005:
                require(
                    args[0] == 1 and str(args[1]) in CFG["buffs"], "未知棋盘初始化Buff"
                )
                buff = args[1]
                hero["buff"].append(dict(id=buff, duration=0, buff_effect=[]))
                out.append(row)
                event = CFG["buffs"][str(buff)]["add_event"]
                if event:
                    children.append((event, buff))
            elif kind in (10001, 10015):
                out.append(row)  # Story and camera, no server-side reward/progress.
            else:
                raise ValueError("Unsupported native bootstrap event " + str(kind))
        packet = _event_packet(pool, out, timing=timing, params=params)
        npc_ids = iter(h["id"] for h in board["hero"] if h["id"] != 0)
        for source, target in zip(out, packet["event"]["event_list"]):
            if source[0] == 10002:
                target["params"] = [next(npc_ids)]
        packets.append(packet)
        for event, buff in children:
            apply_pool(event, timing=16, params=[buff])

    apply_pool(c["eventpool_id"])
    set_attribute(hero, 6, 1)
    _validate_map(board)
    return packets
