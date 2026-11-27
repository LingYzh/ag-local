"""Finite proof checker for each accepted VehicleBall role transaction."""

from v5_server.business import h09_vehicle_ball_projector as mode


def validate_transition(transaction, proof, event_result=None):
    from v5_server.business.h09_polyhedron_receipts import _same
    mode.validate_intent(transaction)
    if (type(proof) is not dict or not _same(proof.get("transaction"), transaction)
            or type(proof.get("before_projector")) is not mode.Projector
            or type(proof.get("after_projector")) is not mode.Projector
            or type(proof.get("values")) is not dict):
        raise ValueError("vehicle-ball-proof-transition-invalid")
    values = proof["values"]
    required = (
        "vehicle_ball_before_own", "vehicle_ball_before_balances", "vehicle_ball_before_sources",
        "vehicle_ball_after_own", "vehicle_ball_after_balances", "vehicle_ball_after_sources",
    )
    if any(type(values.get(name)) is not dict for name in required):
        raise ValueError("vehicle-ball-proof-economic-context-missing")
    own_before = values["vehicle_ball_before_own"]
    balances_before = values["vehicle_ball_before_balances"]
    sources_before = values["vehicle_ball_before_sources"]
    trial, own_after, balances_after, sources_after = proof["before_projector"].preview(
        transaction, own_before, values, balances_before, sources_before)
    if (not _same(trial.__dict__, proof["after_projector"].__dict__)
            or not _same(own_after, values["vehicle_ball_after_own"])
            or not _same(balances_after, values["vehicle_ball_after_balances"])
            or not _same(sources_after, values["vehicle_ball_after_sources"])
            or (event_result is not None
                and not _same(event_result, trial._effects["reward_list"]))):
        raise ValueError("vehicle-ball-proof-transition-mismatch")
    return proof["after_projector"]


__all__ = ["validate_transition"]
