# RogueTeam threshold mechanism exhaustion contract (2026-11-14)

## Local behavior

The threshold mechanism domain is exactly `{1200001, 1200002, 1200003, 1200004}`. Each threshold window draws candidates without replacement from the currently unowned part of that domain, with a candidate count of `min(3, unowned_count)`. Therefore a run with four or three unowned mechanisms renders three choices, two unowned mechanisms renders two, and one unowned mechanism renders one. Every candidate must be a distinct exact integer mechanism ID and must not already appear in the active run's `other_items`.

`prepare_threshold_mechanism` accepts only the exact candidate count for the current state. It does not draw candidates itself. The caller supplies the candidate order; the persisted `new_flags` are computed from the supplied permanent collection (`0` when the mechanism is already in that collection, otherwise `1`). Candidate availability is based only on local run ownership, so a mechanism in the permanent collection can still be offered if the run does not own it.

When all four mechanisms are owned, crossing one threshold does not create a mechanism pending head. `_finish_or_queue_threshold` accepts `mechanism_choices=None` or an exact empty list for this exhausted case, then calls `_finish_room_basic(..., resolve_threshold=True)` once. That path consumes one threshold from `attrs[1]`, adds the actual effective gain to `mech_total`, finishes the room once, runs the existing room-finish effects and preserves the ordinary floor-end notification. It does not add a mechanism, issue another grant, or modify any owned mechanism's layers, duration, or refresh state. Non-empty, scalar, boolean, tuple, or other malformed choice values remain rejected. While any mechanism is unowned, an empty choice list is still invalid and a strict pending window is required.

The exhausted completion forwards `finish_intent`, `collection`, `prior_owned`, and `out_delta` to the existing room finisher. This preserves its deterministic periodic effects, permanent-collection reporting, prior-ownership boundary, and caller-visible reward delta. Non-exhausted threshold windows keep their previous behavior: room completion waits until the mechanism is claimed, and `finish_intent` is rejected at window preparation.

## Restore and renderer validation

The mechanism branch of `initialization_notifications` verifies that the pending payload has exactly `candidates`, `new_flags`, and `step_gain`; the candidate count equals `min(3, current_unowned_count)` and is nonzero; every candidate is a distinct exact integer ID from the unowned domain; every flag is an exact integer `0` or `1`; and `step_gain` is an exact integer from 10 through 15. Queues, unknown payload keys, booleans, and other scalar substitutions fail closed. The renderer cannot re-derive permanent-collection flags because that collection is caller-owned and is not persisted in the run state; preparation is the boundary that computes them.

## Verification scope

`tests/network/test_h09_rogueteam_mechanism_exhaustion.py` uses explicit pure run-state fixtures for the one-, two-, and three-candidate windows. It also exercises the real final mechanism claim, then uses a clearly marked room fixture with all four mechanisms owned and the existing 1310022 periodic counter one step before its trigger. The tests check no extra mechanism grant, one threshold consumption, room completion, the periodic treasure upgrade, floor-end notification, Codec preflight, forged-payload rejection, and cold JSON snapshot equality. No service or native game is started for this state-only contract.
