"""Validate the exact accepted no-wallet pinball transition before commit."""
from v5_server.business import h09_pinball_projector as mode


def validate_transition(transaction, proof, event_result):
    from v5_server.business.h09_polyhedron_receipts import _same
    mode.validate_intent(transaction)
    if (type(proof) is not dict or not _same(proof.get('transaction'), transaction)
            or type(proof.get('before_projector')) is not mode.Projector
            or type(proof.get('after_projector')) is not mode.Projector
            or type(proof.get('values')) is not dict):
        raise ValueError('pinball-proof-transition-invalid')
    values = proof['values']
    names = ('pinball_before_own', 'pinball_before_balances', 'pinball_before_sources')
    if any(type(values.get(name)) is not dict for name in names):
        raise ValueError('pinball-proof-economic-context-missing')
    own, balances, sources = (values[name] for name in names)
    expected, next_balances, next_sources = proof['before_projector'].preview(
        transaction, own, values, balances, sources)
    if (not _same(expected.__dict__, proof['after_projector'].__dict__)
            or not _same(balances, next_balances) or not _same(sources, next_sources)
            or event_result != [] or expected._effects.get('items') != []):
        raise ValueError('pinball-proof-transition-mismatch')
    return expected
