"""Opponent lineup used by the phase-one preview and round battle."""
from .h09_autochess_enemy_data import TEAMS, UNITS
from .h09_autochess_progress import STAGES, AutoChessError, expected_enemy


def enemy_records(team):
    if team not in TEAMS:
        raise AutoChessError('autochess-enemy-team-absent')
    slots = []
    for pos, (cid, exp, extra_atk, extra_hp, attachments) in enumerate(TEAMS[team],1):
        unit = UNITS[cid]
        level = sum(exp >= n for n in unit['exp'])
        skills = list(unit['level_buffs'][level]) if level < len(unit['level_buffs']) else []
        attack, hp = unit['body']
        for entry in attachments:
            if not isinstance(entry,list) or len(entry) != 2:
                continue
            bid, params = entry
            if bid != 1:
                skills.append(bid)
            elif isinstance(params,list) and len(params) >= 2:
                attack += params[0]
                hp += params[1]
        uid = 200000 + pos
        attrs = [max(0,attack+extra_atk), max(1,hp+extra_hp), exp]
        slots.append(dict(unique_id=uid, chess_id=cid, index=pos,
            chess_attr_list=[dict(key=k,value=v) for k,v in enumerate(attrs,1)],
            buff_list=[dict(unique_id=uid*100+i, buff_id=b, owner_type=1, source_type=1,
                            source_uid=uid, source_cfg_id=cid) for i,b in enumerate(skills,1)]))
    return slots


def preview(stage, round_number, run=None):
    if stage not in STAGES or type(round_number) is not int or round_number < 1:
        raise AutoChessError('autochess-enemy-preview-invalid')
    wins = run['win_count'] if run and run['stage_id'] == stage else 0
    team = expected_enemy(dict(stage_id=stage, round=round_number, win_count=wins))
    return {'result':0, 'enemy_auto_chess_board':{
        'base_info_list':[dict(key=1,value=STAGES[stage]['defeat_num']),dict(key=4,value=round_number),
                          dict(key=5,value=stage)],
        'chess_list':enemy_records(team)}}
