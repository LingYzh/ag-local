"""Own a pinned SDK route probe through its private stdio lifecycle.

This controller never launches a client or forwards traffic. Its stdin accepts
status/shutdown; expiry requests verified shutdown. No PID-based termination.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import http.client
import json
from pathlib import Path
import queue
import socket
import ssl
import subprocess
import sys
import threading
import time
import uuid

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.runtime.build_phase_manifest import build


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--python', required=True, type=Path)
    parser.add_argument('--python-sha256', required=True)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--port', type=int, default=18183)
    parser.add_argument('--ttl', type=int, default=900)
    parser.add_argument('--self-test', action='store_true')
    parser.add_argument('--mode', choices=('connect-observation', 'tls-base'), default='connect-observation')
    parser.add_argument('--certificate', type=Path)
    parser.add_argument('--private-key', type=Path)
    parser.add_argument('--base-response', type=Path)
    parser.add_argument('--certificate-der-sha256')
    parser.add_argument('--base-response-sha256')
    args = parser.parse_args()
    if (not args.python.is_absolute() or not args.output.is_absolute()
            or not 1024 <= args.port <= 65535 or not 30 <= args.ttl <= 3600):
        parser.error('absolute paths, unprivileged port, and bounded ttl required')
    tls_paths = (args.certificate, args.private_key, args.base_response)
    tls_hashes = (args.certificate_der_sha256, args.base_response_sha256)
    if args.mode == 'tls-base':
        if (not all(path is not None and path.is_absolute() for path in tls_paths)
                or not all(value is not None and len(value) == 64
                           and all(char in '0123456789abcdef' for char in value) for value in tls_hashes)):
            parser.error('TLS mode requires absolute artifact paths and SHA-256 bindings')
        # Captured temporary key files must inherit the reviewed private ACL.
        private_root = (ROOT / 'qa' / 'h05' / 'tls-base-20261012-b').resolve()
        if not args.output.resolve().is_relative_to(private_root):
            parser.error('TLS outputs must be inside the reviewed private identity directory')
    elif any(value is not None for value in (*tls_paths, *tls_hashes)):
        parser.error('TLS artifacts are not applicable to connect observation')
    args.output.mkdir(parents=True, exist_ok=False)
    instance = str(uuid.uuid4())
    artifact = args.output / 'sdk-probe-config.json'
    probe_config = {
        'format_version': 1, 'tuple': {'app': 307, 'resource': 321, 'version': '5.3.1'},
        'mode': args.mode, 'authority': 'prod-api-activity.ys4fun.com:443',
    }
    entry = 'v5_server.business.h05_proxy_probe'
    artifact_paths = {'sdk_probe_config': str(artifact)}
    handlers = ['CONNECT prod-api-activity.ys4fun.com:443', 'GET /__ag_local_probe/status']
    if args.mode == 'tls-base':
        entry = 'v5_server.business.h05_tls_base_probe'
        probe_config.update(certificate_der_sha256=args.certificate_der_sha256,
                            base_response_sha256=args.base_response_sha256)
        artifact_paths.update(tls_certificate_pem=str(args.certificate),
                              tls_private_key_pem=str(args.private_key),
                              sdk_base_response=str(args.base_response))
        handlers.append('GET https://prod-api-activity.ys4fun.com/skzy-activity/gateway/get?action=base&version=307')
    artifact.write_text(json.dumps(probe_config), encoding='utf-8')
    config = {
        'phase': 'sdk', 'entry': entry,
        'modules': {name: str(ROOT / path) for name, path in {
            'v5_server': 'v5_server/__init__.py',
            'v5_server.business': 'v5_server/business/__init__.py',
            # The real package initializer exports the pure H06 contracts.
            # Bind these imports too; importing them does not enable listeners.
            'v5_server.business.h06_session': 'v5_server/business/h06_session.py',
            'v5_server.network': 'v5_server/network/__init__.py',
            'v5_server.network.codec': 'v5_server/network/codec.py',
            'v5_server.network.framing': 'v5_server/network/framing.py',
            entry: entry.replace('.', '/') + '.py',
        }.items()},
        'artifacts': artifact_paths,
        'listeners': [{'capability': 'sdk', 'address': '127.0.0.1', 'port': args.port}],
        'handlers': {'sdk': handlers},
    }
    binding, _ = build(config, args.python, args.python_sha256,
                       args.output / 'binding', args.output)
    manifest = json.loads(Path(binding['path']).read_bytes())
    records = queue.Queue()
    commands = queue.Queue()
    process = None
    verified = False
    shutdown_requested = False
    report = {
        'format_version': 1, 'instance': instance, 'manifest_sha256': binding['sha256'],
        'recorded_utc': datetime.now(timezone.utc).isoformat(),
        'source_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'port': args.port, 'ttl_seconds': args.ttl, 'synthetic_self_test': args.self_test,
        'client_started': False, 'sdk_passed': False, 'hall_passed': False,
        'forced_termination': False,
        'mode': args.mode,
    }
    stderr_path = args.output / 'service-stderr.txt'
    stderr = stderr_path.open('x', encoding='utf-8')
    journal = (args.output / 'service-events.jsonl').open('x', encoding='utf-8')

    def pump():
        for line in process.stdout:
            if len(line) > 8192:
                records.put({'event': 'controller_invalid_record'})
                return
            journal.write(line)
            journal.flush()
            try:
                value = json.loads(line)
            except ValueError:
                value = {'event': 'controller_invalid_record'}
            records.put(value)

    def send(command):
        process.stdin.write(json.dumps({'command': command, 'instance': instance}) + '\n')
        process.stdin.flush()

    def expect(event, timeout=20):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                value = records.get(timeout=max(0.001, min(0.5, deadline - time.monotonic())))
            except queue.Empty:
                if process.poll() is not None:
                    raise RuntimeError('Probe exited before expected private lifecycle signal')
                continue
            if value.get('instance') != instance:
                raise RuntimeError('Private probe identity mismatch')
            if value.get('event') == event:
                if event in ('ready', 'status') and (
                        value.get('manifest_sha256') != binding['sha256']
                        or value.get('capabilities') != ['sdk']
                        or value.get('mode') != args.mode
                        or value.get('business_acceptance') is not False
                        or value.get('hall_passed') is not False):
                    raise RuntimeError('Private probe phase mismatch')
                return value
        raise TimeoutError('Private probe signal deadline exceeded')

    def health():
        client = http.client.HTTPConnection('127.0.0.1', args.port, timeout=5)
        try:
            client.request('GET', '/__ag_local_probe/status', headers={'X-AGLocal-Instance': instance})
            response = client.getresponse()
            raw = response.read(4097)
            if response.status != 200 or len(raw) > 4096:
                raise RuntimeError('Health response rejected')
            value = json.loads(raw)
            if value != {'instance': instance, 'manifest_sha256': binding['sha256'],
                         'mode': args.mode, 'sdk_passed': False, 'hall_passed': False}:
                raise RuntimeError('Health identity mismatch')
        finally:
            client.close()

    try:
        process = subprocess.Popen([
            str(args.python), '-I', '-S', '-B', manifest['bootstrap']['path'],
            '--manifest', binding['path'], '--manifest-sha256', binding['sha256'],
            '--instance-id', instance,
        ], env=manifest['environment'], cwd=manifest['cwd'], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=stderr, text=True, encoding='utf-8', bufsize=1)
        record_thread = threading.Thread(target=pump, daemon=True)
        record_thread.start()
        expect('ready')
        send('status')
        expect('status')
        verified = True
        health()
        report['startup_admission_and_health_passed'] = True
        if args.self_test:
            with socket.create_connection(('127.0.0.1', args.port), timeout=5) as client:
                client.sendall(b'CONNECT prod-api-activity.ys4fun.com:443 HTTP/1.1\r\nHost: prod-api-activity.ys4fun.com:443\r\n\r\n')
                response = bytearray()
                while not response.endswith(b'\r\n\r\n'):
                    chunk = client.recv(1)
                    if not chunk:
                        raise RuntimeError('CONNECT closed before headers completed')
                    response.extend(chunk)
                    if len(response) > 4096:
                        raise RuntimeError('Probe response exceeded bound')
                if args.mode == 'connect-observation':
                    if bytes(response) != b'HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n' or client.recv(1):
                        raise RuntimeError('Synthetic CONNECT response mismatch')
                else:
                    if bytes(response) != b'HTTP/1.1 200 Connection Established\r\nConnection: keep-alive\r\n\r\n':
                        raise RuntimeError('Synthetic CONNECT response mismatch')
                    tls_context = ssl.create_default_context(cadata=args.certificate.read_text(encoding='ascii'))
                    with tls_context.wrap_socket(client, server_hostname='prod-api-activity.ys4fun.com') as secure:
                        if hashlib.sha256(secure.getpeercert(binary_form=True)).hexdigest() != args.certificate_der_sha256:
                            raise RuntimeError('Peer certificate binding mismatch')
                        secure.sendall(b'GET /skzy-activity/gateway/get?action=base&version=307 HTTP/1.1\r\nHost: prod-api-activity.ys4fun.com\r\n\r\n')
                        base_response = http.client.HTTPResponse(secure)
                        base_response.begin()
                        body = base_response.read(16385)
                        if (base_response.status != 200 or len(body) > 16384
                                or hashlib.sha256(body).hexdigest() != args.base_response_sha256):
                            raise RuntimeError('Synthetic base response binding mismatch')
                        report['synthetic_base_response_sha256'] = hashlib.sha256(body).hexdigest()
            if args.mode == 'connect-observation':
                expect('proxy_route_observed', timeout=5)
                report['synthetic_connect_502_passed'] = True
            else:
                expect('sdk_base_response_sent', timeout=5)
                report['synthetic_tls_and_base_response_passed'] = True
        else:
            print(json.dumps({'event': 'controller_ready', 'instance': instance,
                              'manifest_sha256': binding['sha256'], 'port': args.port,
                              'output': str(args.output), 'ttl_seconds': args.ttl,
                              'mode': args.mode}), flush=True)

            def stdin_pump():
                for line in sys.stdin:
                    commands.put(line.strip())
                commands.put('shutdown')
            threading.Thread(target=stdin_pump, daemon=True).start()
            deadline = time.monotonic() + args.ttl
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise RuntimeError('Probe exited before controlled shutdown')
                try:
                    command = commands.get(timeout=max(0.001, min(0.5, deadline - time.monotonic())))
                except queue.Empty:
                    continue
                if command == 'shutdown':
                    break
                if command == 'status':
                    send('status')
                    print(json.dumps(expect('status', timeout=5)), flush=True)
                else:
                    print(json.dumps({'event': 'controller_command_rejected'}), flush=True)
        # Repeat instance verification before requesting lifecycle shutdown.
        send('status')
        expect('status', timeout=5)
        send('shutdown')
        shutdown_requested = True
        expect('stopped', timeout=10)
        code = process.wait(timeout=5)
        if code != 0:
            raise RuntimeError('Verified shutdown exited unsuccessfully')
        report['graceful_shutdown_exit_code'] = code
        with socket.socket() as client:
            client.settimeout(1)
            report['listener_closed'] = client.connect_ex(('127.0.0.1', args.port)) != 0
        if not report['listener_closed']:
            raise RuntimeError('Listener still active after shutdown')
        report['passed'] = True
    except (OSError, ValueError, RuntimeError, TimeoutError, subprocess.SubprocessError) as error:
        report['passed'] = False
        report['failure_class'] = type(error).__name__
        # Closing this private pipe triggers the service's documented EOF exit;
        # never terminate by a transient PID or forcefully kill a process.
        if process is not None and process.stdin is not None:
            process.stdin.close()
        if process is not None:
            try:
                report['failure_exit_code'] = process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                report['owned_probe_not_exited'] = True
    finally:
        report['private_identity_verified'] = verified
        report['shutdown_requested'] = shutdown_requested
        if process is not None and process.poll() is not None:
            if process.stdin is not None and not process.stdin.closed:
                process.stdin.close()
            if 'record_thread' in locals():
                record_thread.join(timeout=2)
            if process.stdout is not None:
                process.stdout.close()
        stderr.close()
        journal.close()
        (args.output / 'controller-report.json').write_text(
            json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'event': 'controller_complete', **report}), flush=True)
    return 0 if report.get('passed') else 1


if __name__ == '__main__':
    raise SystemExit(main())
