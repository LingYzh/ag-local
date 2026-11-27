from contextlib import contextmanager
from contextvars import ContextVar
from random import Random

_rng = ContextVar("summer_board_rng")
rng = _rng.get


def require(condition, message):
    if not condition:
        raise ValueError(message)


@contextmanager
def random_stream(seed):
    token = _rng.set(Random(seed))
    try:
        yield
    finally:
        _rng.reset(token)
