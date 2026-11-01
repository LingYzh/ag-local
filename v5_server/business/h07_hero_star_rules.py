"""Pinned HeroStarCfg costs and transitions from the frozen client."""
from hashlib import sha256
import json

STAR_CFG_SHA256 = "51ec8e40630121432713f16817e45c0b1b8c7436ba7c0340d86577e48f38b228"
TEMPLATE_CFG_SHA256 = "3fe97efee84dfaf593e842be626133a35fe9cca4633eb91802ed88d34e9e9c6c"

# Each row is current stage -> (next stage, fragments, gold). 600 is terminal.
STAR_RULES = {}
for star, piece, final_piece in ((1, 2, 4), (2, 3, 6), (3, 5, 10),
                                (4, 10, 50), (5, 20, 100)):
    for phase in range(5):
        stage = star * 100 + phase
        STAR_RULES[stage] = ((stage + 1 if phase < 4 else (star + 1) * 100),
                             piece if phase < 4 else final_piece,
                             star * (100 if phase < 4 else 1000))
del star, piece, final_piece, phase, stage

RULES_SHA256 = sha256(json.dumps({
    "source_config": [STAR_CFG_SHA256, TEMPLATE_CFG_SHA256],
    "transitions": STAR_RULES,
    "piece_source": "14009.piece_list",
    "gold_source": 15009,
    "unlocked_only": True,
    "terminal": 600,
}, sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()
