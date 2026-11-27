"""SQL-only p49 adapter. All writes remain in the existing role CAS."""
from copy import deepcopy
import json
from v5_server.business import h09_warchess as chess

_REJECTIONS=frozenset({'warchess-request','warchess-no-active-run','warchess-active-chapter',
    'warchess-legacy-active-requires-explicit-quit','warchess-chapter-unknown',
    'warchess-chapter-predecessor','warchess-story-prerequisite','warchess-story-prerequisite-unsupported',
    'warchess-path','warchess-path-invalid','warchess-path-changed','warchess-outside-map','warchess-position',
    'warchess-pending','warchess-interaction','warchess-remote','warchess-wrong-pending',
    'warchess-pending-selection-required','warchess-choice-unissued','warchess-purify-invalid',
    'warchess-revive-invalid','warchess-secondary-interaction-unsupported','warchess-choice-unsolicited',
    'warchess-tile-not-interactive','warchess-legacy-chest-eligibility-unknown',
    'warchess-battle-entry','warchess-battle-defeated-hero','warchess-battle-result-identity',
    'warchess-battle-report','warchess-cannon-unsupported','warchess-ship-control-unsupported',
    'warchess-drop-unsupported','warchess-global-pending-unsupported'})

def _rejected(code):
    return (code in _REJECTIONS or code.startswith('warchess-global-unsupported-')
            or code.startswith('warchess-event-unsupported-'))


def chest_index_key(receipt):
    if (type(receipt) not in (list,tuple) or len(receipt)!=5 or not chess.uint(receipt[0],True)
            or receipt[1] not in (10203,10204) or any(not chess.uint(v) for v in receipt[2:])):
        raise ValueError('warchess-index-receipt-invalid')
    return json.dumps(list(receipt),separators=(',',':'))


def _runtime(plan):
    runtime=getattr(plan,'_sqlite_runtime',None)
    if runtime is None:raise ValueError('warchess-sql-required')
    if not chess.save_identity(runtime.store.save_id):raise ValueError('warchess-save-id')
    return runtime


def _current(plan,values):
    runtime=_runtime(plan)
    found=runtime.role_state.get('gear_projectors',{}).get(chess.REPLAY_KEY)
    if found is None:return chess.Projector(values)
    if not isinstance(found,chess.Projector):raise ValueError('warchess-projector-invalid')
    return deepcopy(found)


def _context_for_chapter(plan,values,chapter):
    runtime=_runtime(plan)
    receipts=[]
    if chapter is not None:
        if not chess.uint(chapter,True) or str(chapter) not in chess.CFG['levels']:
            raise ValueError('warchess-context-chapter')
        index=runtime.store.index_map('warchess-chests:'+str(chapter))
        count=len(index)
        if count>10:raise ValueError('warchess-context-index-overflow')
        entries=index.page(limit=11)
        if len(entries)!=count:raise ValueError('warchess-context-index-invalid')
        for key,row in entries:
            if type(key) is not str or chest_index_key(row)!=key or row[0]!=chapter:
                raise ValueError('warchess-context-index-invalid')
            receipts.append(tuple(row))
    from v5_server.business import h08_story_replay
    projectors=runtime.role_state.get('gear_projectors',{})
    story=projectors.get(getattr(h08_story_replay,'REPLAY_KEY',24009))
    provider=getattr(story,'_provider',None) if story is not None else None
    if provider is None:provider=values.get(24009)
    required={level['unlock_condition'][1][1] for level in chess.CFG['levels'].values()
              if type(level['unlock_condition']) is list and len(level['unlock_condition'])==2
              and type(level['unlock_condition'][1]) is list and len(level['unlock_condition'][1])>=2}
    clears=[]
    if provider is not None:
        rows=provider.get('user_chapter_list') if type(provider) is dict else None
        if type(rows) is not list:raise ValueError('warchess-story-provider-invalid')
        for row in rows:
            if type(row) is not dict or not chess.uint(row.get('id'),True) or not chess.uint(row.get('clear_times')):
                raise ValueError('warchess-story-provider-invalid')
            if row['id'] in required and row['clear_times']>0:clears.append(row['id'])
    return {'format_version':1,'save_id':runtime.store.save_id,'receipts':receipts,
            'cleared_stages':sorted(set(clears))}


def context_for_settings(plan,settings,now,values):
    """Read only the relevant confirmed index; never traverse old history."""
    runtime=_runtime(plan)
    history=settings.get('role_transactions') if type(settings) is dict else None
    pending=getattr(history,'pending',())
    facts=[tx for tx in pending if type(tx) is dict and tx.get('kind') in chess.TRANSACTION_KINDS]
    if not facts:return None
    current=runtime.role_state.get('gear_projectors',{}).get(chess.REPLAY_KEY)
    chapter=current._run['chapter'] if isinstance(current,chess.Projector) and current._run is not None else None
    for fact in facts:
        chess.validate_intent(fact)
        if fact['kind']=='warchess_enter':
            proposed=fact['request']['body'].get('chapter_id')
            if chapter is not None and chapter!=proposed:raise ValueError('warchess-context-chapter')
            chapter=proposed
        elif fact['kind']=='warchess_quit':
            pass
    return _context_for_chapter(plan,values,chapter)


def handle_rpc(connection,frame):
    """Prepare an owned p49 reply; one pre-encoded role CAS publishes it."""
    spec=chess.CUSTOM_RPC_SPECS.get(frame.command)
    if spec is None:return None
    request=connection._decode_owned_rpc(frame,f'p49_pb.cs_{frame.command}',
        'warchess-payload-invalid',spec[1],repeated_fields=spec[2],
        optional_fields={'param'} if frame.command==49006 else set())
    if frame.command==49006:request.setdefault('param',0)
    def reply(result,*,transaction=None,revision=None,notes=(),response=None):
        return connection._encode_owned_rpc_reply(frame,frame.command+1,f'p49_pb.sc_{frame.command+1}',
            'warchess-updated' if result==0 else 'warchess-rejected',
            setting=('role_transaction',(transaction,revision)) if transaction is not None else None,
            notifications=list(notes),response_values=response if response is not None else {'result':result})
    plan=connection._plan
    if (getattr(plan,'_sqlite_runtime',None) is None or not getattr(plan,'_role_transactions_enabled',False)
            or frame.command in (49016,49024)):
        return reply(2)
    from v5_server.business.h07_account_snapshot import InitializationError
    from v5_server.business.h07_gear_rpc import _seed_values
    from v5_server.business.h07_role_transactions import inventory_notification
    from v5_server.business.h07_task_rewards import task_progress_notifications
    from v5_server.network.codec import CodecError
    try:
        settings=plan._settings_store.snapshot();now=plan._now();seed=_seed_values(plan)
        current=_current(plan,seed)
        chapter=(request['chapter_id'] if frame.command==49002 else
                 current._run['chapter'] if current._run is not None else None)
        private_context=_context_for_chapter(plan,seed,chapter)
        candidate_values=dict(seed);candidate_values[-49]=private_context
        _day,_days,initial,sources=plan._daily_sign_snapshot(now,settings,include_role_transactions=False)
        providers={49001,32009,28001,15009,17009}
        before_providers={}
        before_own,before,before_sources,_=plan._role_projection(now,settings,initial,sources,
            provider_overlays=before_providers,provider_commands=providers)
        tx=chess.make_intent(current,spec[0],request,now,before_own,candidate_values,
            receipts=private_context['receipts'],save_id=private_context['save_id'])
        candidate=deepcopy(settings);candidate['role_transactions'].append(tx)
        after_providers={};private={chess.REPLAY_KEY:None}
        after_own,after,after_sources,_=plan._role_projection(now,candidate,initial,sources,
            provider_overlays=after_providers,provider_commands=providers,private_projectors=private)
        dto=private[chess.REPLAY_KEY]
        if (type(dto) is not dict or set(dto)!={'response','notifications','claims','rewards','changed'}
                or type(dto['response']) is not dict or type(dto['notifications']) is not list
                or type(dto['claims']) is not list or type(dto['rewards']) is not list
                or type(dto['changed']) is not bool):raise ValueError('warchess-private-response')
        changed=[iid for iid in set(before)|set(after) if before.get(iid,0)!=after.get(iid,0)]
        inventory=inventory_notification(changed,after,after_sources,seed) if changed else None
        notes=[]
        if inventory is not None:notes.append(inventory)
        for command,message,payload in dto['notifications']:
            if command in (49011,49013) and message==f'p49_pb.sc_{command}' and type(payload) is dict:
                notes.append((command,message,deepcopy(payload)))
            elif command==17023 and message=='p17_pb.sc_17023' and type(payload) is dict:
                if inventory is None:
                    inventory=(17023,'p17_pb.sc_17023',{});notes.insert(0,inventory)
                for field,rows in payload.items():
                    if type(rows) is not list:raise ValueError('warchess-grant-notification')
                    target=inventory[2].setdefault(field,[])
                    seen={row['id'] for row in target if type(row) is dict and 'id' in row}
                    target.extend(deepcopy(row) for row in rows if row.get('id') not in seen)
            else:raise ValueError('warchess-notification')
        if before_own!=after_own:
            if before_own.get('hero_info_list')!=after_own.get('hero_info_list'):
                raise ValueError('warchess-unexpected-hero-reward')
            old={r['id']:r['num'] for r in before_own.get('piece_list',[])}
            pieces=[deepcopy(r) for r in after_own.get('piece_list',[]) if old.get(r['id'],0)!=r['num']]
            if pieces:notes.append((14019,'p14_pb.sc_14019',{'piece_list':pieces}))
        old_profile=before_providers.get(32009,seed.get(32009))
        new_profile=after_providers.get(32009,seed.get(32009))
        if old_profile!=new_profile:notes.append((32009,'p32_pb.sc_32009',new_profile))
        progress=task_progress_notifications(seed,settings,candidate,now,checkpoint=plan._sqlite_runtime.task_checkpoint)
        if progress is not None:notes.append(progress)
        if not dto['changed'] and not changed and before_own==after_own:
            return reply(0,notes=notes,response=dto['response'])
        return reply(0,transaction=tx,revision=settings['revision'],notes=notes,response=dto['response'])
    except InitializationError as error:
        if _rejected(str(error.code)):return reply(2)
        raise
    except CodecError:raise
    except ValueError as error:
        if _rejected(str(error)):return reply(2)
        raise
