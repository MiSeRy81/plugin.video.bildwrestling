"""Offline Kodi regression tests. No real account data or media."""
import http.client
import http.cookiejar
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from email.message import Message
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugin.video.bildwrestling"))
from resources.lib import auth, proxy

COOKIE_SENTINEL = "synthetic-cookie-value-228"
EPISODE = "https://www.bild.de/sport/synthetic-episode"
MEDIA = "https://bild.cdn.content-discovery.video/test/master.m3u8"

def jar():
    result = http.cookiejar.CookieJar()
    result.set_cookie(http.cookiejar.Cookie(
        0, "test_cookie", COOKIE_SENTINEL, None, False, ".bild.de",
        True, True, "/", True, True, int(time.time())+600, False,
        None, None, {"HttpOnly":None}, False))
    return result

class Response(io.BytesIO):
    def __init__(self, data, mime, url):
        super().__init__(data)
        self.headers = Message()
        self.headers["Content-Type"] = mime
        self.headers["Content-Length"] = str(len(data))
        self.status = 200
        self.url = url
    def geturl(self): return self.url

class PortableTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.profile = self.temp.name
        self.state = proxy.State(self.profile,persistent=False)
        self.server = proxy.LoopbackServer(self.state)
        self.port = self.server.server_address[1]
        proxy.atomic_json(proxy.service_path(self.profile),self.state.descriptor(self.port))
        self.worker = threading.Thread(target=self.server.serve_forever,daemon=True)
        self.worker.start()
        self.addCleanup(self.stop)
    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.worker.join(3)
    def rpc(self,op,body=None):
        return proxy.session_rpc(self.profile,op,self.state.instance,body)
    def call(self,method,path,body=None,headers=None):
        conn=http.client.HTTPConnection("127.0.0.1",self.port,timeout=4)
        try:
            conn.request(method,path,body,headers or {})
            with conn.getresponse() as r: return r.status,r.read()
        finally: conn.close()
    def install(self):
        with patch.object(auth,"verify_subscription",return_value=True):
            self.assertTrue(self.rpc("install",auth.cookies_to_data(jar()))["ok"])
    def test_manifest(self):
        manifest=ET.parse(ROOT/"plugin.video.bildwrestling"/"addon.xml").getroot()
        self.assertEqual(manifest.attrib["version"],proxy.SERVICE_VERSION)
        self.assertEqual(manifest.find("./extension[@point='xbmc.addon.metadata']/platform").text,"all")
        self.assertEqual(manifest.find("./requires/import").attrib["version"],"3.0.1")
    def test_session_profile_and_restart(self):
        self.assertFalse(self.rpc("has")["signed_in"])
        self.install()
        self.assertTrue(self.rpc("has")["signed_in"])
        with patch.object(auth,"verify_subscription",return_value=True):
            self.assertTrue(self.rpc("status")["signed_in"])
        session = Path(self.state.portable_path())
        self.assertTrue(session.is_file())
        saved = auth.cookies_to_data(self.state._load_session())
        self.assertIn(COOKIE_SENTINEL.encode(),saved)
        self.assertFalse(Path(auth.session_path(self.profile)).exists())
        restarted = proxy.State(self.profile,persistent=False)
        self.assertEqual(auth.cookies_to_data(restarted._load_session()),saved)
        for path in Path(self.profile).rglob("*"):
            if path.is_file() and path!=session:
                self.assertNotIn(COOKIE_SENTINEL.encode(),path.read_bytes())
        if os.name!="nt":
            self.assertEqual(session.stat().st_mode & 0o077,0)
            self.assertEqual(Path(proxy.service_path(self.profile)).stat().st_mode & 0o077,0)
    def test_401_refresh_persists_only_after_verification(self):
        self.install()
        def renew(cookies):
            next(iter(cookies)).value = "updated-synthetic-value"
            return "https://www.bild.de/"
        with patch.object(auth,"verify_subscription",side_effect=[auth.SessionRejected(),True]) as verify, \
                patch.object(auth,"_session_handoff",side_effect=renew) as handoff:
            self.assertTrue(self.rpc("status")["signed_in"])
            handoff.assert_called_once()
            self.assertEqual(verify.call_count,2)
        restarted = proxy.State(self.profile,persistent=False)
        self.assertEqual(next(iter(restarted._load_session())).value,"updated-synthetic-value")
    def test_second_401_stops_and_keeps_previous_session(self):
        self.install()
        session = Path(self.state.portable_path())
        before = session.read_bytes()
        with patch.object(auth,"verify_subscription",side_effect=auth.SessionRejected()) as verify, \
                patch.object(auth,"_session_handoff",return_value="https://www.bild.de/") as handoff:
            with self.assertRaises(auth.SessionRejected): self.rpc("status")
            handoff.assert_called_once()
            self.assertEqual(verify.call_count,2)
        self.assertEqual(session.read_bytes(),before)
    def test_network_error_does_not_trigger_login(self):
        self.install()
        with patch.object(auth,"verify_subscription",side_effect=TimeoutError()), \
                patch.object(auth,"_session_handoff") as handoff:
            with self.assertRaisesRegex(auth.IntegrationError,"nicht erreichbar"): self.rpc("status")
            handoff.assert_not_called()
        self.assertTrue(proxy.State(self.profile,persistent=False).has_session())
    def test_service_no_secret_health_or_cookie_export(self):
        code,body=self.call("GET","/health")
        self.assertEqual(code,200)
        self.assertEqual(json.loads(body)["version"],proxy.SERVICE_VERSION)
        self.assertNotIn(self.state.session_key.encode(),body)
        self.assertNotIn(COOKIE_SENTINEL.encode(),body)
        self.install()
        for path in ("/session/has","/session/install","/session/status","/session/logout"):
            self.assertEqual(self.call("GET",path)[0],404)
        self.assertEqual(self.call("POST","/session/status",b"{}",{"Content-Type":"application/json"})[0],403)
        self.assertEqual(self.call("POST","/session/logout",b"{}",{"Content-Type":"application/json","X-Bild-Local-Key":"f"*64})[0],403)
        self.assertEqual(self.call("POST","/session/logout",b"{}",{"Content-Type":"application/json","X-Bild-Local-Key":self.state.session_key,"Origin":"https://example.invalid"})[0],403)
        self.assertEqual(self.call("POST","/session/logout",b"{}",{"Content-Type":"application/json","X-Bild-Local-Key":self.state.session_key,"Host":"example.invalid"})[0],403)
        self.assertTrue(self.rpc("has")["signed_in"])
    def test_rejected_install_does_not_change_session(self):
        self.install()
        before=self.state.session_stamp()
        with patch.object(auth,"verify_subscription",side_effect=auth.IntegrationError("synthetic access denied")):
            with self.assertRaises(auth.IntegrationError): self.rpc("install",auth.cookies_to_data(jar()))
        self.assertTrue(self.rpc("has")["signed_in"])
        self.assertEqual(before,self.state.session_stamp())
    def test_logout_invalidates_tickets_and_cache(self):
        self.install()
        ticket=proxy.create_ticket(self.profile,self.state.instance,EPISODE)
        self.assertTrue(self.state.row(ticket))
        self.state.cache[ticket]={"placeholder":True}
        self.rpc("logout")
        self.assertFalse(self.rpc("has")["signed_in"])
        self.assertFalse(Path(self.state.portable_path()).exists())
        self.assertFalse(proxy.State(self.profile,persistent=False).has_session())
        self.assertFalse(self.state.cache)
        self.assertFalse(Path(proxy.ticket_path(self.profile,ticket)).exists())
        with self.assertRaises(auth.IntegrationError):self.state.row(ticket)
    def test_hls_relay_with_installed_session(self):
        self.install()
        ticket=proxy.create_ticket(self.profile,self.state.instance,EPISODE)
        def upstream(cookie_jar,url,method="GET",range_value=None):
            self.assertIn(COOKIE_SENTINEL,auth.cookies_to_data(cookie_jar).decode())
            if url==MEDIA:
                return Response(b"#EXTM3U\n#EXT-X-TARGETDURATION:5\n#EXTINF:5,\nchunk.ts\n#EXT-X-ENDLIST\n",proxy.HLS_MIME,url)
            return Response(b"SYNTHETIC", "video/mp2t",url)
        with patch.object(auth,"verify_subscription",return_value=True),patch.object(auth,"fetch_authorized_page",return_value="fixture"),patch.object(auth,"official_media_sources",return_value=[MEDIA]),patch.object(proxy,"upstream",side_effect=upstream):
            status,body=self.call("GET","/check/"+ticket)
            self.assertEqual(status,200)
            self.assertEqual(json.loads(body)["mime"],proxy.HLS_MIME)
            status,body=self.call("GET","/video/"+ticket+".m3u8")
            self.assertEqual(status,200)
            self.assertNotIn(b"content-discovery",body)
            path=next(line for line in body.decode().splitlines() if line.startswith("/hls/"))
            self.assertEqual(self.call("GET",path),(200,b"SYNTHETIC"))
        self.rpc("logout")
        self.assertEqual(self.call("GET","/video/"+ticket+".m3u8")[0],403)
    def test_windows_persistent_path_unchanged(self):
        state=proxy.State(self.profile,persistent=True)
        self.assertNotIn("session_key",state.descriptor(self.port))
        def fake_dpapi(data,protect): return b"enc:"+data[::-1] if protect else data[4:][::-1]
        with patch.object(auth,"_win_crypt",side_effect=fake_dpapi):
            original=jar()
            auth.save_session(self.profile,original)
            self.assertTrue(state.has_session())
            self.assertEqual(auth.cookies_to_data(state._load_session()),auth.cookies_to_data(original))
            self.assertNotIn(COOKIE_SENTINEL.encode(),Path(auth.session_path(self.profile)).read_bytes())

if __name__=="__main__": unittest.main(verbosity=2)
