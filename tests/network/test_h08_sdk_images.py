import asyncio
import base64
import email.utils
import hashlib
import hmac
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from v5_server.business import h08_sdk_images as images
from v5_server.business import h05_tls_resources_probe as resources


# Synthetic marker fixture; it is not a native-game screenshot.
JPEG = bytes.fromhex('ffd8 ffc0 000b 08 0001 0001 01 011100 ffda 0008 01 0100 003f00 010203 ffd9')
NOW = 1793434231


class Delegate:
    async def handle_request(self, reader, raw, role):
        return resources.ExtensionResult(b'HTTP/1.1 200 OK\r\n\r\n', 'delegate')


class Writer:
    def __init__(self): self.data = b''
    def write(self, b): self.data += b
    async def drain(self): pass


def request(method, target, headers=None):
    h = {'Host': images.HOST}
    h.update(headers or {})
    return (method + ' ' + target + ' HTTP/1.1\r\n' + ''.join(k+': '+str(v)+'\r\n' for k,v in h.items()) + '\r\n').encode()


def reader(data):
    r = asyncio.StreamReader()
    r.feed_data(data)
    r.feed_eof()
    return r


def body(result):
    return result.response.split(b'\r\n\r\n',1)[1]


class ImagesTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.now = NOW
        self.root = Path(self.tmp.name) / 'store'
        self.store = images.LocalImageStore(self.root,clock=lambda:self.now)
        self.ext = images.SdkImageExtension(Delegate(),self.store,'app','channel')

    def tearDown(self): self.tmp.cleanup()

    async def issue(self):
        target = images.STS_PATH+'?appId=app&timestamp='+str(self.now)+'&nonce=abc&channelId=channel&signature='+'a'*32
        result = await self.ext.handle_request(reader(b''),request('GET',target), 'update')
        self.assertEqual(result.status,200)
        return json.loads(body(result))['data']

    def signed(self, creds, data=JPEG, *, filename='room_edit/picture_123.jpg', **changes):
        path = '/'+creds['prefix']+'1'*32+'/'+filename
        date = email.utils.formatdate(self.now,usegmt=True)
        md5 = changes.pop('md5','')
        text = '\n'.join(['PUT',md5,'image/jpeg',date,'x-oss-security-token:'+creds['securityToken'],'x-oss-storage-class:Standard','/open'+path])
        sig = base64.b64encode(hmac.new(creds['accessKeySecret'].encode(),text.encode(),hashlib.sha1).digest()).decode()
        headers = {'Content-Type':'image/jpeg','Content-Length':len(data),'Date':date,'x-oss-security-token':creds['securityToken'],'x-oss-storage-class':'Standard','Authorization':'OSS '+creds['accessKeyId']+':'+sig}
        if md5: headers['Content-MD5'] = md5
        headers.update(changes)
        return path,headers

    async def test_oath_photo_upload_and_cold_read(self):
        creds = await self.issue()
        path, headers = self.signed(creds, filename='oath/picture_1234567890_1095.jpg')
        result = await self.ext.handle_request(reader(JPEG), request('PUT', path, headers), 'update')
        self.assertEqual(result.status, 200)
        result = await self.ext.handle_request(reader(b''), request('GET', path), 'update')
        self.assertEqual(body(result), JPEG)
        cold = images.LocalImageStore(self.root)
        self.assertTrue(cold.validate_picture_link(images.BASE + path, category='oath'))
        self.assertFalse(cold.validate_picture_link(images.BASE + path, category='room_edit'))
        self.assertEqual(cold.read(path), JPEG)

    async def test_roundtrip_and_reopen(self):
        creds = await self.issue()
        path, headers = self.signed(creds,md5=base64.b64encode(hashlib.md5(JPEG).digest()).decode())
        result = await self.ext.handle_request(reader(JPEG),request('PUT',path,headers),'update')
        self.assertEqual(result.status,200)
        self.assertIn(hashlib.md5(JPEG).hexdigest().encode(),result.response)
        result = await self.ext.handle_request(reader(b''),request('GET',path),'update')
        self.assertEqual(body(result),JPEG)
        self.assertTrue(self.store.validate_picture_link(images.BASE+path))
        self.assertTrue(self.store.validate_picture_link(images.BASE+':443'+path))
        for url in ('https://user@'+images.HOST+path,images.BASE+':444'+path,images.BASE+path+'?x=1',images.BASE+path+'#x',images.BASE+path+'?',images.BASE+path+'#'):
            self.assertFalse(self.store.validate_picture_link(url))
        result = await self.ext.handle_request(reader(b''),request('GET',path,{'Host':images.HOST+':443'}),'update')
        self.assertEqual(body(result),JPEG)
        result = await self.ext.handle_request(reader(b''),request('GET',path,{'Host':images.HOST+':444'}),'update')
        self.assertEqual(result.status,400)
        reopened = images.LocalImageStore(self.root,clock=lambda:self.now)
        self.assertEqual(reopened.read(path),JPEG)
        self.assertFalse(reopened.credentials)

    async def test_reject_invalid_uploads(self):
        creds = await self.issue()
        path, headers = self.signed(creds)
        for mutation in ({'x-oss-security-token':'wrong'}, {'Authorization':'OSS bad'}, {'Content-Type':'text/plain'}, {'Date':'Sat, 01 Jan 2000 00:00:00 GMT'}, {'Content-Length':str(images.MAX_IMAGE_BYTES+1)}, {'Content-MD5':'wrong'}):
            h = dict(headers); h.update(mutation)
            r = await self.ext.handle_request(reader(JPEG),request('PUT',path,h),'update')
            self.assertEqual(r.status,400)
        self.assertEqual((await self.ext.handle_request(reader(JPEG[:-2]),request('PUT',path,headers),'update')).status,400)
        self.assertFalse(self.store.index)
        self.now += images.CREDENTIAL_TTL
        self.assertEqual((await self.ext.handle_request(reader(JPEG),request('PUT',path,headers),'update')).status,400)

    async def test_expect_and_routing(self):
        creds = await self.issue()
        path, headers = self.signed(creds,Expect='100-continue')
        writer = Writer()
        result = await self.ext.handle_stream_request(reader(JPEG),writer,request('PUT',path,headers),'update')
        self.assertEqual(result.status,200)
        self.assertEqual(writer.data,b'HTTP/1.1 100 Continue\r\n\r\n')
        result = await self.ext.handle_request(reader(b''),request('GET','/unrelated'),'update')
        self.assertEqual(result.request_kind,'delegate')

    async def test_invalid_path_and_sts_query(self):
        creds = await self.issue()
        path, headers = self.signed(creds)
        for bad in (path.replace('/room_edit/','/../'),path.replace('/room_edit/','/%2e%2e/'),path+'?x=1'):
            self.assertEqual((await self.ext.handle_request(reader(JPEG),request('PUT',bad,headers),'update')).status,400)
        bad = images.STS_PATH+'?appId=other&timestamp='+str(self.now)+'&nonce=x&channelId=channel&signature='+'a'*32
        self.assertEqual((await self.ext.handle_request(reader(b''),request('GET',bad),'update')).status,400)

    async def test_sts_bodies_and_header_rejection(self):
        url = images.STS_PATH+'?appId=app&timestamp='+str(self.now)+'&nonce=abc&channelId=channel&signature='+'a'*32
        rejected = await self.ext.handle_request(reader(b''),request('POST',url),'update')
        self.assertEqual(rejected.status,400)
        self.assertEqual(self.store.credentials,{})
        for payload,ctype,expected in [(b'{}','application/json',200),(b'a=b','application/x-www-form-urlencoded',200),(b'{"a":{}}','application/json',400),(b'a=%xy','application/x-www-form-urlencoded',400),(b'a=1&a=2','application/x-www-form-urlencoded',400)]:
            result = await self.ext.handle_request(reader(payload),request('GET',url,{'Content-Type':ctype,'Content-Length':len(payload)}),'update')
            self.assertEqual(result.status,expected)
        raw = request('GET',url,{'Content-Length':'0'}).replace(b'Host:',b'Host: open.ys4fun.com\r\nHost:',1)
        self.assertEqual((await self.ext.handle_request(reader(b''),raw,'update')).status,400)
        valid = request('GET',url,{'Host':images.HOST+':443'})
        result = await self.ext.handle_request(reader(b''),valid,'update')
        self.assertEqual(result.status,200)
        self.assertEqual(result.events,(('sdk_image',{'stage':'sts-issued','body_bytes':0}),))

    async def test_bad_jpeg_and_tampered_signature(self):
        creds = await self.issue()
        bad = b'not a jpeg'
        path, headers = self.signed(creds,bad)
        self.assertEqual((await self.ext.handle_request(reader(bad),request('PUT',path,headers),'update')).status,400)
        path, headers = self.signed(creds)
        authorization, signature = headers['Authorization'].rsplit(':', 1)
        tampered_first_character = 'B' if signature[0] == 'A' else 'A'
        headers['Authorization'] = authorization + ':' + tampered_first_character + signature[1:]
        self.assertEqual((await self.ext.handle_request(reader(JPEG),request('PUT',path,headers),'update')).status,400)
        self.assertEqual(list(self.store.objects.iterdir()),[])

    def test_symlink_root_rejected(self):
        link = Path(self.tmp.name) / 'link'
        try:
            link.symlink_to(self.root, target_is_directory=True)
        except OSError:
            self.skipTest('symlink privilege unavailable')
        with self.assertRaises(images.ImageError): images.LocalImageStore(link)

    def test_corrupt_index_and_quota(self):
        self.store.index_path.write_text('{"version":1,"objects":{"bad":{}}}',encoding='utf8')
        with self.assertRaises(images.ImageError): images.LocalImageStore(self.root)
        self.store.index = {'x':{'bytes':images.MAX_STORE_BYTES}}
        with self.assertRaises(images.ImageError): self.store.put('/'+images.PREFIX+'0'*32+'/'+'1'*32+'/room_edit/picture_1.jpg',JPEG)

    def test_jpeg(self):
        self.assertEqual(images._jpeg_dimensions(JPEG),(1,1))
        with self.assertRaises(images.ImageError): images._jpeg_dimensions(JPEG[:-2])
        with self.assertRaises(images.ImageError): images._jpeg_dimensions(JPEG.replace(bytes.fromhex('0001 0001'),bytes.fromhex('2000 0001'),1))


if __name__ == '__main__': unittest.main()
