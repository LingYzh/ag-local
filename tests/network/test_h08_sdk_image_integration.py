"""Synthetic local TCP and controller persistence integration, no native game."""
import asyncio
import base64
from copy import deepcopy
import email.utils
import hashlib
import hmac
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[2]
for path in (ROOT, Path(__file__).parent):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import test_h07_gear_rpc as gear_support
from test_h08_dorm_layout import _values, _layout, _map_by_type
from test_h08_sdk_images import JPEG, Delegate, request
from test_h07_role_collection_rpc import _SCHEMA_PATH
from v5_server.business import h08_sdk_images as images, h08_dorm_layout as dorm
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec


class ImageRpcIntegration(unittest.IsolatedAsyncioTestCase):
    async def test_http_expect_upload_and_cold_rpc_replay(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        store = images.LocalImageStore(root / 'images')
        self.addCleanup(store.close)
        extension = images.SdkImageExtension(Delegate(), store, 'app', 'channel')
        errors = []

        async def server(reader, writer):
            try:
                raw = await reader.readuntil(b'\r\n\r\n')
                result = await extension.handle_stream_request(reader, writer, raw, 'update')
                writer.write(result.response)
                await writer.drain()
            except Exception as exc:
                errors.append(type(exc).__name__)
            finally:
                writer.close()
                await writer.wait_closed()

        listener = await asyncio.start_server(server, '127.0.0.1', 0)
        self.addAsyncCleanup(self._close_server, listener)
        port = listener.sockets[0].getsockname()[1]
        now = int(time.time())
        query = images.STS_PATH + '?appId=app&timestamp='+str(now)+'&nonce=abc&channelId=channel&signature='+'a'*32
        r, w = await asyncio.open_connection('127.0.0.1', port)
        w.write(request('GET',query,{'Content-Length':0}))
        await w.drain()
        response = await r.read()
        w.close(); await w.wait_closed()
        self.assertTrue(response.startswith(b'HTTP/1.1 200 '))
        creds = json.loads(response.split(b'\r\n\r\n',1)[1])['data']
        path = '/'+creds['prefix']+'1'*32+'/room_edit/picture_123.jpg'
        date = email.utils.formatdate(now,usegmt=True)
        canonical = '\n'.join(['PUT','','image/jpeg',date,'x-oss-security-token:'+creds['securityToken'],'x-oss-storage-class:Standard','/open'+path])
        sig = base64.b64encode(hmac.new(creds['accessKeySecret'].encode(),canonical.encode(),hashlib.sha1).digest()).decode()
        headers = {'Content-Type':'image/jpeg','Content-Length':len(JPEG),'Date':date,'x-oss-security-token':creds['securityToken'],'x-oss-storage-class':'Standard','Authorization':'OSS '+creds['accessKeyId']+':'+sig,'Expect':'100-continue'}
        r, w = await asyncio.open_connection('127.0.0.1',port)
        w.write(request('PUT',path,headers)); await w.drain()
        self.assertEqual(await r.readuntil(b'\r\n\r\n'),b'HTTP/1.1 100 Continue\r\n\r\n')
        w.write(JPEG); await w.drain()
        self.assertTrue((await r.read()).startswith(b'HTTP/1.1 200 '))
        w.close(); await w.wait_closed()
        r, w = await asyncio.open_connection('127.0.0.1',port)
        w.write(request('GET',path)); await w.drain()
        get = await r.read(); w.close(); await w.wait_closed()
        self.assertEqual(get.split(b'\r\n\r\n',1)[1],JPEG)
        self.assertEqual(errors,[])

        self.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)
        values = _values()
        plan = gear_support.GearAtomicRpcTests._plan(self, root/'settings.json', values)
        plan._sdk_images = store
        connection = gear_support.GearAtomicRpcTests._connection(self, plan)
        moved = deepcopy(_layout(values,8))
        placement = next(row for row in _map_by_type(moved)[5]['furniture_pos'] if row['furniture_id'] == 951114)
        placement['rotation'] = 90000
        denied, _ = gear_support.GearAtomicRpcTests._send(self, connection, 58010, {'architecture_id':8,'furniture_layout':moved,'picture_link':'https://example.invalid/forged.jpg'})
        self.assertEqual(denied, {'result':2})
        self.assertEqual(plan._settings_store.snapshot()['role_transactions'],[])
        result, _ = gear_support.GearAtomicRpcTests._send(self, connection, 58010, {'architecture_id':8,'furniture_layout':moved,'picture_link':images.BASE+path})
        self.assertEqual(result, {'result':0})
        snapshot = plan._settings_store.snapshot()
        self.assertEqual(len(snapshot['role_transactions']),1)
        self.assertNotIn('picture_link',snapshot['role_transactions'][0]['request'])
        plan._settings_store.close()
        cold = gear_support.GearAtomicRpcTests._plan(self, root/'settings.json', values)
        reopened = cold._settings_store.snapshot()
        self.assertEqual(reopened['role_transactions'],snapshot['role_transactions'])
        projector = dorm.Projector(values)
        for tx in reopened['role_transactions']:
            projector.apply(tx, {}, values, {}, {})
        rendered = projector.render_into(deepcopy(values))
        self.assertEqual(_layout(rendered,8),dorm._canonical_layout(moved))
        self.assertEqual(images.LocalImageStore(root/'images').read(path),JPEG)

    async def _close_server(self, listener):
        listener.close()
        await listener.wait_closed()
