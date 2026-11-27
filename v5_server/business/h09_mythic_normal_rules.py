"""Frozen normal mythic stage conditions and rewards (static data only)."""
SOURCE_STARS_SHA256 = '28f72cbf97196bc9300addcc0943472dba4421dca5ef5dba1bb0749d35a7535e'
SOURCE_REWARDS_SHA256 = '001fc0b0589a4158afcab29bbef9a7caa279c2166f6d04510e2ee330b15d5290'
STARS = {3026001: [[15, 1, 60001], [8], [4, 180]],
 3026002: [[15, 1, 60001], [8], [4, 180]],
 3026003: [[15, 1, 60001], [8], [4, 180]],
 3026004: [[15, 1, 60001], [8], [4, 180]],
 3026005: [[15, 1, 60001], [8], [4, 180]],
 3026006: [[15, 1, 60001], [8], [4, 180]],
 3026007: [[15, 1, 60001], [8], [4, 180]],
 3026008: [[15, 1, 60001], [8], [4, 180]],
 3026009: [[15, 1, 60001], [8], [4, 180]],
 3026010: [[15, 1, 60001], [8], [4, 180]],
 3026011: [[15, 1, 60001], [8], [4, 180]],
 3026012: [[15, 1, 60001], [8], [4, 180]],
 3026013: [[15, 1, 60001], [8], [4, 180]]}
REWARDS = {1: [{'id': 25, 'num': 135}, {'id': 40701, 'num': 4}],
 2: [{'id': 25, 'num': 195}, {'id': 40701, 'num': 5}],
 3: [{'id': 25, 'num': 255}, {'id': 40701, 'num': 6}],
 4: [{'id': 25, 'num': 315}, {'id': 40701, 'num': 7}],
 5: [{'id': 25, 'num': 375}, {'id': 40701, 'num': 8}],
 6: [{'id': 25, 'num': 435}, {'id': 40701, 'num': 9}],
 7: [{'id': 25, 'num': 495}, {'id': 40701, 'num': 10}],
 8: [{'id': 25, 'num': 555}, {'id': 40701, 'num': 11}],
 9: [{'id': 25, 'num': 615}, {'id': 40701, 'num': 12}],
 10: [{'id': 25, 'num': 675}, {'id': 40701, 'num': 13}],
 11: [{'id': 25, 'num': 735}, {'id': 40701, 'num': 14}],
 12: [{'id': 25, 'num': 795}, {'id': 40701, 'num': 15}],
 13: [{'id': 25, 'num': 855}, {'id': 40701, 'num': 16}]}


def partition(stage):
    if type(stage) is not int:
        raise ValueError('mythic-normal-stage-invalid')
    if 3026001 <= stage <= 3026013:
        return stage - 3026000, stage - 3026000, True
    if 3027001 <= stage <= 3027039:
        offset = stage - 3027001
        difficulty = offset // 3 + 1
        return difficulty, difficulty * 100 + offset % 3 + 1, False
    raise ValueError('mythic-normal-stage-invalid')


def evaluate(stage, report):
    """Only validated matching packed report fields can satisfy collection stars."""
    _difficulty, _partition, main = partition(stage)
    if not main:
        return [], []
    if type(report.stat_ids) is not tuple or type(report.stat_values) is not tuple:
        raise ValueError('mythic-normal-report-invalid')
    items = dict(zip(report.stat_ids, report.stat_values, strict=True))
    achieved = [int(items.get(60001, 0) >= 1), int(report.outcome == 1),
                int(report.outcome == 1 and report.elapsed_ms <= 180000)]
    rows = [dict(star_id=i + 1, now_progress=progress, need_progress=1, is_achieve=achieved[i])
            for i, progress in enumerate((items.get(60001, 0), achieved[1], achieved[2]))]
    return achieved, rows
