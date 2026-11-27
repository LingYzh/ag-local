"""Settle a recorded battle and start the next preparation phase in one transition."""

from copy import deepcopy

from . import h09_autochess_preparation as preparation
from . import h09_autochess_progress as progress
from . import h09_autochess_shop as shop


def finish(provider, pending, now):
    transition = progress.settle(provider, pending, now)
    run = deepcopy(transition.run)
    run.pop("prepare_snapshot", None)
    if run["state"] == 1:
        effects = run.setdefault("prop_effects", {})
        run["shop_level"] = min(4, run["round"])
        run["gold"] = (
            10
            + effects.get("restart_money_bonus", 0)
            + effects.pop("next_round_gold", 0)
        )
        run["free_refresh"] = 0
        run = shop._restock(preparation.start_round(run))
    return progress.Settlement(
        run, transition.provider, transition.first, transition.items
    )
