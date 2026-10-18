"""Loopback-only H06 trial entry; no SDK or hall implementation."""
from __future__ import annotations

import asyncio
from dataclasses import asdict, fields
import json
import sys

from v5_server.business.h06_session import SCHEMA_SHA256, SessionBroker, SessionConfig, SessionError
from v5_server.network.codec import Codec
from v5_server.network.framing import FrameDirection, FramingError, IncrementalFrameDecoder, encode_server_frame


def prepare(context):
    manifest = context['manifest']
    if set(context['artifacts']) != {'schema', 'session_config'}:
        raise SessionError('h06-artifact-role-set')
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise SessionError('h06-duplicate-config-key')
            result[key] = value
        return result
    config = json.loads(context['artifacts']['session_config'], object_pairs_hook=pairs)
    if set(config) != {'format_version', 'tuple', 'mode', 'identity'} or config['format_version'] != 1:
        raise SessionError('h06-config-version')
    if config['tuple'] != {'app': 307, 'resource': 321, 'version': '5.3.1'}:
        raise SessionError('h06-config-tuple')
    if config['mode'] not in ('gateway', 'authentication'):
        raise SessionError('h06-config-mode')
    identity = config['identity']
    if set(identity) != {item.name for item in fields(SessionConfig)}:
        raise SessionError('h06-config-identity-fields')
    # Trial identifiers must be newly configured locally, never official account state.
    if not isinstance(identity['account'], str) or not identity['account'].startswith('ag-local-'):
        raise SessionError('h06-local-account-required')
    local = SessionConfig(**identity)
    rows = {row['capability']: row for row in manifest['listeners']}
    if set(rows) not in ({'gateway'}, {'gateway', 'authentication'}):
        raise SessionError('h06-listener-capabilities')
    expected_handlers = {'gateway': [10038]}
    if 'authentication' in rows:
        if manifest['phase'] != 'authentication' or rows['authentication']['port'] != local.game_port:
            raise SessionError('h06-game-listener-binding')
        expected_handlers['authentication'] = [10042, 10200] if config['mode'] == 'authentication' else [10042]
    elif manifest['phase'] != 'gateway' or config['mode'] != 'gateway':
        raise SessionError('h06-phase-mode-binding')
    if manifest['handlers'] != expected_handlers:
        raise SessionError('h06-handler-binding')
    if manifest['artifacts']['schema']['sha256'] != SCHEMA_SHA256:
        raise SessionError('h06-schema-binding')
    broker = SessionBroker(Codec(context['artifacts']['schema'], SCHEMA_SHA256), local)
    return broker, config['mode'], rows


async def serve(context, broker, mode, rows):
    instance = context['instance_id']
    stop = asyncio.Event()
    tasks = set()
    writers = set()
    servers = []
    next_connection = 0
    exit_code = 1

    def event(name, **values):
        print(json.dumps({'event': name, 'instance': instance, **values}), flush=True)

    async def connection(reader, writer, kind):
        nonlocal next_connection
        task = asyncio.current_task()
        if len(tasks) >= 4 or stop.is_set():
            writer.close()
            await writer.wait_closed()
            return
        tasks.add(task)
        writers.add(writer)
        next_connection += 1
        connection_id = next_connection
        handler = broker.new_connection(kind, mode)
        decoder = IncrementalFrameDecoder(FrameDirection.CLIENT)
        last_command = None
        try:
            while not stop.is_set():
                chunk = await asyncio.wait_for(reader.read(4096), timeout=30)
                if not chunk:
                    decoder.finish()
                    break
                for frame in decoder.feed(chunk):
                    last_command = frame.command
                    response = handler.handle(frame)
                    record = handler.events[-1]
                    event('phase_request', connection=connection_id, **asdict(record))
                    if response is not None:
                        writer.write(encode_server_frame(response))
                        await asyncio.wait_for(writer.drain(), timeout=5)
                        event('phase_response_sent', connection=connection_id, command=response.command)
                    # Remain at the boundary without inventing initialization data.
        except SessionError as error:
            record = handler.events[-1]
            event('connection_rejected', connection=connection_id, **asdict(record))
        except (FramingError, TimeoutError, OSError):
            event('connection_rejected', connection=connection_id, phase=kind, command=last_command,
                  code='tcp-input-invalid-or-timeout')
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except OSError:
                pass
            writers.discard(writer)
            tasks.discard(task)

    async def control():
        nonlocal exit_code
        while not stop.is_set():
            line = await asyncio.to_thread(sys.stdin.readline, 4097)
            if not line:
                stop.set()
                return
            try:
                if len(line) > 4096 or not line.endswith('\n'):
                    raise ValueError()
                request = json.loads(line)
                if set(request) != {'command', 'instance'} or request['instance'] != instance:
                    raise ValueError()
                if request['command'] == 'status':
                    event('status', capabilities=sorted(rows), mode=mode, hall_passed=False,
                          manifest_sha256=context['manifest_sha256'])
                elif request['command'] == 'shutdown':
                    exit_code = 0
                    stop.set()
                    return
                else:
                    raise ValueError()
            except (ValueError, TypeError):
                event('control_rejected', code='control-input-invalid')

    try:
        for capability, row in rows.items():
            kind = 'gateway' if capability == 'gateway' else 'game'
            def accept(reader, writer, selected=kind):
                return connection(reader, writer, selected)
            servers.append(await asyncio.start_server(accept, row['address'], row['port'],
                                                      limit=8192, backlog=4))
        event('ready', capabilities=sorted(rows), mode=mode, hall_passed=False,
              manifest_sha256=context['manifest_sha256'])
        await control()
    finally:
        stop.set()
        for server in servers:
            server.close()
        for server in servers:
            await server.wait_closed()
        for writer in tuple(writers):
            writer.close()
        if tasks:
            _, pending = await asyncio.wait(tuple(tasks), timeout=5)
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
    event('stopped', hall_passed=False)
    return exit_code


def run(context):
    try:
        broker, mode, rows = prepare(context)
    except (SessionError, ValueError, KeyError, TypeError) as error:
        code = error.code if isinstance(error, SessionError) else 'h06-config-invalid'
        print(json.dumps({'event': 'phase_rejected', 'instance': context['instance_id'],
                          'phase': context['manifest']['phase'], 'code': code}), file=sys.stderr, flush=True)
        return 1
    return asyncio.run(serve(context, broker, mode, rows))
