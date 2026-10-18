"""Own a pinned local captcha bridge and resource-index probe through its private stdio lifecycle.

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
import secrets
import socket
import ssl
import subprocess
import sys
import threading
import time
import uuid
from urllib.parse import urlencode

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
    parser.add_argument('--mode', choices=('tls-captcha-bridge',), default='tls-captcha-bridge')
    parser.add_argument('--certificate', type=Path)
    parser.add_argument('--private-key', type=Path)
    parser.add_argument('--base-response', type=Path)
    parser.add_argument('--certificate-der-sha256')
    parser.add_argument('--base-response-sha256')
    parser.add_argument('--open-certificate', required=True, type=Path)
    parser.add_argument('--open-private-key', required=True, type=Path)
    parser.add_argument('--update-response', required=True, type=Path)
    parser.add_argument('--resource-index', required=True, type=Path)
    parser.add_argument('--open-certificate-der-sha256', required=True)
    parser.add_argument('--update-response-sha256', required=True)
    parser.add_argument('--resource-index-sha256', required=True)
    parser.add_argument('--web-certificate', required=True, type=Path)
    parser.add_argument('--web-private-key', required=True, type=Path)
    parser.add_argument('--web-certificate-der-sha256', required=True)
    parser.add_argument('--captcha-page', required=True, type=Path)
    parser.add_argument('--captcha-page-sha256', required=True)
    args = parser.parse_args()
    if (not args.python.is_absolute() or not args.output.is_absolute()
            or not 1024 <= args.port <= 65535 or not 30 <= args.ttl <= 3600):
        parser.error('absolute paths, unprivileged port, and bounded ttl required')
    paths = (args.certificate, args.private_key, args.base_response,
             args.open_certificate, args.open_private_key, args.update_response, args.resource_index, args.web_certificate, args.web_private_key, args.captcha_page)
    digests = (args.certificate_der_sha256, args.base_response_sha256,
               args.open_certificate_der_sha256, args.update_response_sha256, args.resource_index_sha256, args.web_certificate_der_sha256, args.captcha_page_sha256)
    if not all(path is not None and path.is_absolute() for path in paths) or not all(
            value is not None and len(value) == 64 and all(c in '0123456789abcdef' for c in value)
            for value in digests):
        parser.error('absolute artifact paths and lowercase SHA-256 bindings required')
    private_root = ROOT / 'qa' / 'h05' / 'tls-captcha-20261014-a'
    # Reparse ancestors may redirect a protected output into an unreviewed ACL.
    for path in (*paths, args.python, args.output, private_root):
        if '..' in path.parts:
            parser.error('parent traversal forbidden')
        for ancestor in (path, *path.parents):
            if ancestor.exists() and (ancestor.is_symlink() or getattr(ancestor.lstat(), 'st_file_attributes', 0) & 0x400):
                parser.error('reparse path forbidden')
    if not args.output.resolve().is_relative_to(private_root.resolve(strict=True)):
        parser.error('output must inherit the reviewed private identity ACL')
    args.output.mkdir(parents=False, exist_ok=False)
    instance = str(uuid.uuid4())
    captcha_data = {'providerType': 'geetest_v3', 'success': True,
                    'clientInitParam': {'success': True, 'captchaId': secrets.token_hex(16),
                    'challenge': secrets.token_hex(16), 'newFailback': True,
                    'geetestUserId': secrets.token_hex(16), 'offline': False}}
    captcha_response = args.output / 'captcha-response.json'
    captcha_raw = json.dumps({'errorCode': '0', 'data': captcha_data}, separators=(',', ':')).encode('ascii')
    captcha_response.write_bytes(captcha_raw)
    captcha_digest = hashlib.sha256(captcha_raw).hexdigest()
    web_der = ssl.PEM_cert_to_DER_cert(args.web_certificate.read_text(encoding='ascii'))
    web_thumbprint = hashlib.sha1(web_der).hexdigest().upper()
    artifact = args.output / 'sdk-probe-config.json'
    probe_config = {
        'format_version': 1, 'tuple': {'app': 307, 'resource': 321, 'version': '5.3.1'},
        'mode': 'tls-captcha-bridge', 'base_certificate_der_sha256': args.certificate_der_sha256,
        'open_certificate_der_sha256': args.open_certificate_der_sha256,
        'base_response_sha256': args.base_response_sha256,
        'update_response_sha256': args.update_response_sha256,
        'resource_index_sha256': args.resource_index_sha256,
        'web_certificate_der_sha256': args.web_certificate_der_sha256,
        'captcha_response_sha256': captcha_digest,
        'captcha_page_sha256': args.captcha_page_sha256,
    }
    artifact.write_text(json.dumps(probe_config), encoding='utf-8')
    entry = 'v5_server.business.h05_tls_captcha_bridge'
    artifact_paths = {
        'sdk_probe_config': str(artifact), 'base_tls_certificate_pem': str(args.certificate),
        'base_tls_private_key_pem': str(args.private_key),
        'open_tls_certificate_pem': str(args.open_certificate),
        'open_tls_private_key_pem': str(args.open_private_key),
        'sdk_base_response': str(args.base_response), 'sdk_update_response': str(args.update_response),
        'sdk_resource_index': str(args.resource_index),
        'web_tls_certificate_pem': str(args.web_certificate),
        'web_tls_private_key_pem': str(args.web_private_key),
        'sdk_captcha_response': str(captcha_response), 'sdk_captcha_page': str(args.captcha_page),
    }
    handlers = [
        'CONNECT prod-api-activity.ys4fun.com:443', 'CONNECT open.ys4fun.com:443',
        'GET /__ag_local_probe/status',
        'GET https://prod-api-activity.ys4fun.com/skzy-activity/gateway/get?action=base&version=307',
        'GET https://open.ys4fun.com/mix-sdk-api/pass/game/updateversion/getLatest',
        'GET /pc/resources/assethash_307_321_a66c600ea8c72f003e03969fdd352250.bytes',
        'CONNECT webstatic.ys4fun.com:443',
        'POST https://open.ys4fun.com/sdk-api/pass/captcha/init',
        'GET https://webstatic.ys4fun.com/gameweb/prod/geetest.html',
        'OBSERVE POST https://open.ys4fun.com/sdk-api/pass/user/login',
    ]
    config = {
        'phase': 'sdk', 'entry': entry,
        'modules': {name: str(ROOT / path) for name, path in {
            'v5_server': 'v5_server/__init__.py',
            'v5_server.business': 'v5_server/business/__init__.py',
            'v5_server.business.h06_session': 'v5_server/business/h06_session.py',
            'v5_server.network': 'v5_server/network/__init__.py',
            'v5_server.network.codec': 'v5_server/network/codec.py',
            'v5_server.network.framing': 'v5_server/network/framing.py',
            'v5_server.business.h05_tls_base_probe': 'v5_server/business/h05_tls_base_probe.py',
            'v5_server.business.h05_tls_startup_probe': 'v5_server/business/h05_tls_startup_probe.py',
            'v5_server.business.h05_tls_resources_probe': 'v5_server/business/h05_tls_resources_probe.py',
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
        'captcha_response_sha256': captcha_digest,
        'captcha_page_sha256': args.captcha_page_sha256,
        'web_certificate_der_sha256': args.web_certificate_der_sha256,
        'official_captcha_values_used': False, 'identity_success_enabled': False,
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
                        or value.get('sdk_passed') is not False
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
                         'mode': args.mode, 'sdk_passed': False, 'hall_passed': False,
                         'business_passed': False, 'business_acceptance': False,
                         'web_certificate_thumbprint': web_thumbprint,
                         'web_certificate_der_sha256': args.web_certificate_der_sha256,
                         'captcha_response_sha256': captcha_digest,
                         'captcha_page_sha256': args.captcha_page_sha256}:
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
            fixtures = (
                ('prod-api-activity.ys4fun.com', args.certificate, args.certificate_der_sha256,
                 '/skzy-activity/gateway/get?action=base&version=307', args.base_response_sha256),
                ('open.ys4fun.com', args.open_certificate, args.open_certificate_der_sha256,
                 '/mix-sdk-api/pass/game/updateversion/getLatest?platformType=pc&appId=bd2fc85f8ecd35fd13deec46560bb36a&timestamp=1791741600000&nonce=LOCALONLY123&channelId=9&signature=' + '0' * 32,
                 args.update_response_sha256),
            )
            for host, certificate, der_digest, target, body_digest in fixtures:
                with socket.create_connection(('127.0.0.1', args.port), timeout=5) as client:
                    client.sendall(('CONNECT ' + host + ':443 HTTP/1.1\r\nHost: ' + host + ':443\r\n\r\n').encode('ascii'))
                    response = bytearray()
                    while not response.endswith(b'\r\n\r\n'):
                        chunk = client.recv(1)
                        if not chunk or len(response) >= 4096:
                            raise RuntimeError('Synthetic CONNECT response bounds rejected')
                        response.extend(chunk)
                    if bytes(response) != b'HTTP/1.1 200 Connection Established\r\nConnection: keep-alive\r\n\r\n':
                        raise RuntimeError('Synthetic CONNECT response mismatch')
                    tls_context = ssl.create_default_context(cadata=certificate.read_text(encoding='ascii'))
                    with tls_context.wrap_socket(client, server_hostname=host) as secure:
                        if hashlib.sha256(secure.getpeercert(binary_form=True)).hexdigest() != der_digest:
                            raise RuntimeError('Synthetic peer DER mismatch')
                        secure.sendall(('GET ' + target + ' HTTP/1.1\r\nHost: ' + host + '\r\n\r\n').encode('ascii'))
                        reply = http.client.HTTPResponse(secure)
                        reply.begin()
                        body = reply.read(16385)
                        if reply.status != 200 or len(body) > 16384 or hashlib.sha256(body).hexdigest() != body_digest:
                            raise RuntimeError('Synthetic response binding mismatch')
            report['synthetic_two_host_tls_and_exact_responses_passed'] = True
            resource_path = '/pc/resources/assethash_307_321_a66c600ea8c72f003e03969fdd352250.bytes'
            expected_index = args.resource_index.read_bytes()
            def fetch_resource(target, extra_headers=None):
                client = http.client.HTTPConnection('127.0.0.1', args.port, timeout=15)
                try:
                    client.request('GET', target, headers={'Host': '127.0.0.1:' + str(args.port), **(extra_headers or {})})
                    response = client.getresponse()
                    body = response.read(16 * 1024 * 1024 + 1)
                    return response.status, response.getheader('Content-Range'), body
                finally:
                    client.close()
            status, content_range, body = fetch_resource(resource_path)
            if status != 200 or content_range is not None or hashlib.sha256(body).hexdigest() != args.resource_index_sha256:
                raise RuntimeError('Complete index response binding rejected')
            split = len(expected_index) // 2
            parts = []
            for start, end in ((0, split - 1), (split, len(expected_index) - 1)):
                status, content_range, chunk = fetch_resource('http://127.0.0.1:' + str(args.port) + resource_path,
                    {'Range': 'bytes=' + str(start) + '-' + str(end)})
                if status != 206 or content_range != 'bytes ' + str(start) + '-' + str(end) + '/' + str(len(expected_index)):
                    raise RuntimeError('Index range contract rejected')
                parts.append(chunk)
            if b''.join(parts) != expected_index:
                raise RuntimeError('Index range reassembly mismatch')
            status, content_range, body = fetch_resource('/pc/resources/voice_package_list_307_321.bytes')
            if status != 404 or body:
                raise RuntimeError('Unavailable voice metadata must remain explicit')
            report['synthetic_full_and_range_index_hashes_passed'] = True
            report['unavailable_voice_manifest_404_passed'] = True
            def tls_request(host, certificate, der_digest, method, target, payload=b'', media=None):
                with socket.create_connection(('127.0.0.1', args.port), timeout=5) as sock:
                    sock.sendall(('CONNECT ' + host + ':443 HTTP/1.1\r\nHost: ' + host + ':443\r\n\r\n').encode('ascii'))
                    head = bytearray()
                    while not head.endswith(b'\r\n\r\n'):
                        piece = sock.recv(1)
                        if not piece or len(head) >= 4096:
                            raise RuntimeError('Bridge CONNECT bounds failed')
                        head.extend(piece)
                    if bytes(head) != b'HTTP/1.1 200 Connection Established\r\nConnection: keep-alive\r\n\r\n':
                        raise RuntimeError('Bridge CONNECT mismatch')
                    tls = ssl.create_default_context(cadata=certificate.read_text(encoding='ascii'))
                    with tls.wrap_socket(sock, server_hostname=host) as secure:
                        if hashlib.sha256(secure.getpeercert(binary_form=True)).hexdigest() != der_digest:
                            raise RuntimeError('Bridge peer mismatch')
                        raw = (method + ' ' + target + ' HTTP/1.1\r\nHost: ' + host + '\r\n').encode('ascii')
                        if media:
                            raw += ('Content-Type: ' + media + '\r\nContent-Length: ' + str(len(payload)) + '\r\n').encode('ascii')
                        secure.sendall(raw + b'\r\n' + payload)
                        reply = http.client.HTTPResponse(secure)
                        reply.begin()
                        body = reply.read(32769)
                        if len(body) > 32768:
                            raise RuntimeError('Bridge response bounds failed')
                        return reply.status, body
            payload = ('appId=bd2fc85f8ecd35fd13deec46560bb36a&timestamp=1791979200000&nonce=LOCALONLY123&signature=' + '0'*32).encode('ascii')
            status, body = tls_request('open.ys4fun.com', args.open_certificate, args.open_certificate_der_sha256,
                'POST', '/sdk-api/pass/captcha/init', payload, 'application/x-www-form-urlencoded')
            if status != 200 or hashlib.sha256(body).hexdigest() != captcha_digest:
                raise RuntimeError('Local captcha response binding failed')
            # Native captcha and Mix version query are separate contracts.
            # All of these are synthetic opaque values, not an observed native sample.
            opaque_values = {'appId': 'LOCAL_NATIVE_APP_SENTINEL', 'timestamp': '1700000000',
                             'nonce': 'LOCAL_NONCE_SENTINEL/+', 'signature': 'LOCAL_SIGNATURE_SENTINEL=='}
            payload = urlencode(opaque_values).encode('ascii')
            status, body = tls_request('open.ys4fun.com', args.open_certificate, args.open_certificate_der_sha256,
                'POST', '/sdk-api/pass/captcha/init', payload, 'application/x-www-form-urlencoded')
            if status != 200 or hashlib.sha256(body).hexdigest() != captcha_digest:
                raise RuntimeError('Native opaque contract was incorrectly constrained by Mix query rules')
            report['opaque_captcha_contract_independent_of_mix_query_passed'] = True
            init = captcha_data['clientInitParam']
            target = '/gameweb/prod/geetest.html?captchaId=' + init['captchaId'] + '&challenge=' + init['challenge'] + '&success=true'
            status, body = tls_request('webstatic.ys4fun.com', args.web_certificate, args.web_certificate_der_sha256, 'GET', target)
            if status != 200 or hashlib.sha256(body).hexdigest() != args.captcha_page_sha256:
                raise RuntimeError('Local captcha page binding failed')
            status, body = tls_request('webstatic.ys4fun.com', args.web_certificate, args.web_certificate_der_sha256, 'GET', target + '&unexpected=value')
            if status != 400:
                raise RuntimeError('Unknown captcha query accepted')
            payload = b'phone=13800000000&password=SYNTHETIC_SECRET_SENTINEL&appId=bd2fc85f8ecd35fd13deec46560bb36a'
            status, body = tls_request('open.ys4fun.com', args.open_certificate, args.open_certificate_der_sha256,
                'POST', '/sdk-api/pass/user/login', payload, 'application/x-www-form-urlencoded')
            if status != 400:
                raise RuntimeError('Identity success must stay disabled')
            report['synthetic_captcha_page_and_password_refusal_passed'] = True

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
        with socket.socket() as released:
            if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
                released.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            released.bind(('127.0.0.1', args.port))
        report['listener_closed_by_exclusive_bind'] = True
        record_thread.join(timeout=2)
        journal.flush()
        if args.self_test:
            raw_events = (args.output / 'service-events.jsonl').read_text(encoding='utf-8')
            if any(value in raw_events for value in ('SYNTHETIC_SECRET_SENTINEL', '13800000000', init['captchaId'], init['challenge'])):
                raise RuntimeError('Sensitive request or opaque captcha value exported')
            if any(value in raw_events for value in opaque_values.values()):
                raise RuntimeError('Synthetic opaque request values exported')
            event_rows = [json.loads(line) for line in raw_events.split('\n') if line]
            captcha_shapes = [row for row in event_rows if row['event']=='sdk_captcha_request_shape']
            if len(captcha_shapes)!=2 or any(row['observation_state']!='parsed' for row in captcha_shapes):
                raise RuntimeError('Expected captcha metadata was not recorded')
            if any(captcha_shapes[-1]['legacy_constraint_checks'].values()):
                raise RuntimeError('Opaque fixture unexpectedly matched legacy constraints')
            replies = [row for row in event_rows if row['event']=='extension_response_sent']
            if any(row['http_status']!=200 for row in replies if row['request_kind']=='captcha-init') or not any(
                    row['request_kind']=='account-login' and row['http_status']==400 for row in replies):
                raise RuntimeError('Explicit response status events do not match wire behavior')
            report['sensitive_values_absent_from_events'] = True
            report['explicit_http_status_and_metadata_privacy_passed'] = True
        report['service_stderr_bytes'] = stderr_path.stat().st_size
        if report['service_stderr_bytes']:
            raise RuntimeError('Service stderr was not empty')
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
