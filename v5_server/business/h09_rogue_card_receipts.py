"""Validate RogueCard mode, task and response owners before SQLite commit."""
from v5_server.business import h09_rogue_card_projector as mode
from v5_server.business import h09_rogue_card_rules as rules
from v5_server.business import h09_rogue_card_task_rules as task_rules


def validate_transition(transaction, proof, event_result):
    from v5_server.business.h09_polyhedron_receipts import _same

    mode.validate_intent(transaction)
    if (type(proof) is not dict or not _same(proof.get('transaction'), transaction)
            or type(proof.get('before_projector')) is not mode.Projector
            or type(proof.get('after_projector')) is not mode.Projector
            or type(proof.get('values')) is not dict):
        raise ValueError('rogue-card-proof-transition-invalid')

    values = proof['values']
    provider = values.get(rules.PROVIDER_COMMAND)
    fresh = values.get(0)
    context = values.get(rules.CONTEXT_KEY)
    if (type(context) is not dict or set(context) != {'version', 'save_id'}
            or context.get('version') != 1
            or context.get('save_id') != transaction['request']['intent']['save_id']
            or (type(provider) is not dict
                and not (type(fresh) is dict and fresh.get('fresh_policy_version') == 10))):
        raise ValueError('rogue-card-proof-context-invalid')
    before = proof['before_projector']
    after = proof['after_projector']
    expected, balances, sources = before.preview(transaction, {}, values, {}, {})
    if (not _same(expected.__dict__, after.__dict__)
            or balances != {} or sources != {} or event_result != []
            or expected._effects.get('items', []) != []):
        raise ValueError('rogue-card-proof-transition-mismatch')

    before_rows = values.get('rogue_card_before_tasks')
    after_rows = values.get('rogue_card_after_tasks')
    role_rows = values.get('rogue_card_final_role_task_owner')
    published_rows = values.get('rogue_card_final_published_task_owner')
    projected_rows = values.get('rogue_card_after_published_tasks')
    if any(type(rows) is not list for rows in
           (before_rows, after_rows, role_rows, published_rows, projected_rows)):
        raise ValueError('rogue-card-task-proof-missing')
    if not (role_rows == published_rows == after_rows == projected_rows):
        raise ValueError('rogue-card-task-owner-mismatch')
    try:
        before_map = {row['id']: row for row in before_rows}
        after_map = {row['id']: row for row in after_rows}
        if (len(before_map) != len(before_rows) or len(after_map) != len(after_rows)
                or list(before_map) != sorted(before_map) or list(after_map) != sorted(after_map)
                or not set(before_map).issubset(task_rules.TASK_IDS)
                or not set(after_map).issubset(task_rules.TASK_IDS)
                or set(before_map) != set(after_map)):
            raise ValueError('rogue-card-task-row-shape-invalid')
        expected_rows = task_rules.project_rows(before_rows, after, transaction['timestamp'])
        if expected_rows != after_rows:
            raise ValueError('rogue-card-task-progress-mismatch')
        for task_id, old_row in before_map.items():
            new_row = after_map[task_id]
            if (new_row.get('id') != task_id or old_row.get('id') != task_id
                    or old_row.get('complete_flag') not in (0, 1)
                    or new_row.get('complete_flag') != old_row.get('complete_flag')
                    or new_row.get('expired_timestamp') != old_row.get('expired_timestamp')
                    or new_row.get('progress', 0) < old_row.get('progress', 0)
                    or new_row.get('progress', 0) > task_rules.TASKS[task_id]['need']):
                raise ValueError('rogue-card-task-progress-invalid')
    except (KeyError, TypeError):
        raise ValueError('rogue-card-task-proof-invalid') from None
    return expected


__all__ = ['validate_transition']
