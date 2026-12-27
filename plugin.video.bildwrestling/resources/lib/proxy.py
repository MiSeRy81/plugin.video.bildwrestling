"""Loopback-only streaming relay for authorized, provider-declared progressive video.
No passwords, login tokens or remote media URLs are passed to Kodi's player.
HLS playlists are relayed through opaque local paths; provider encryption is not removed.
No recording, persistence or alteration of media or DRM.
"""
import json
import os
import re
import secrets
import threading
import time
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.error import HTTPError,URLError
from urllib.parse import urlsplit,urljoin
from . import auth, catalog

SERVICE_VERSION="0.3.4"
TICKET_TTL=8*3600
SESSION_TTL=30*60
CHUNK=64*1024
HLS_MIME="application/vnd.apple.mpegurl"
HLS_TYPES={HLS_MIME,"application/x-mpegurl","audio/mpegurl","audio/x-mpegurl"}
HLS_MAX_PLAYLIST=2_000_000
HLS_MAX_RESOURCES=30000
HLS_RESOURCE_RE=re.compile(r"^[a-f0-9]{32}$")
HLS_URI_RE=re.compile(r'(?<![A-Z0-9_-])URI="([^"\r\n]+)"')
HLS_MEDIA_TYPES={"video/mp2t","video/mp4","video/webm","audio/mp4","audio/aac","audio/mpeg","audio/ac3","audio/eac3","application/octet-stream","binary/octet-stream","text/vtt","application/mp4","application/ttml+xml"}
TOKEN_RE=re.compile(r"^[0-9a-f]{64}$")
RANGE_RE=re.compile(r"^bytes=(?:\d+-\d*|-\d+)$")

def read_json(path, default=None):
    try:
        with open(path,encoding="utf-8") as f: return json.load(f)
    except (OSError,ValueError): return default

def atomic_json(path,data):
    os.makedirs(os.path.dirname(path),mode=0o700,exist_ok=True)
    tmp=path+"."+secrets.token_hex(4)+".tmp"
    try:
        # Restrict newly created descriptors and tickets to the Kodi OS user
        # where mode bits are supported (Windows inherits profile ACLs).
        fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,"w",encoding="utf-8") as f: json.dump(data,f,ensure_ascii=False)
        os.replace(tmp,path)
    finally:
        try: os.remove(tmp)
        except FileNotFoundError: pass

def service_path(profile): return os.path.join(profile,"native_service.json")
def ticket_path(profile,token): return os.path.join(profile,"tickets",token+".json")
def status_path(profile): return os.path.join(profile,"last_playback_status.json")

class SessionStorageError(auth.IntegrationError):
    def __init__(self):
        super().__init__("Kodi konnte die Sitzung im lokalen Profil nicht speichern. Bitte den freien Speicher und die Schreibrechte prüfen.")

def session_rpc(profile,operation,instance,body=None):
    """Private loopback RPC; no proxy, redirect, remote URL or cookie export."""
    if operation not in ("has","install","status","logout"):
        raise auth.IntegrationError("Ungültiger lokaler Kontovorgang.")
    info=read_json(service_path(profile),{})
    if not isinstance(info,dict): info={}
    port=info.get("port"); key=info.get("session_key")
    if (type(port) is not int or not 1<=port<=65535 or info.get("instance")!=instance or
            not isinstance(key,str) or not TOKEN_RE.fullmatch(key)):
        raise auth.IntegrationError("Lokaler Kontodienst nicht bereit. Kodi vollständig neu starten.")
    payload=body if body is not None else b"{}"
    if not isinstance(payload,bytes) or not 1<=len(payload)<=auth.MAX_SESSION_BYTES:
        raise auth.IntegrationError("Ungültige Größe der lokalen Sitzungsdaten.")
    connection=HTTPConnection("127.0.0.1",port,timeout=65 if operation=="status" else 45)
    try:
        connection.request("POST","/session/"+operation,body=payload,headers={
            "Content-Type":"application/json","X-Bild-Local-Key":key,"Accept":"application/json"})
        with connection.getresponse() as response:
            # Never follow a redirect or expose untrusted responses to Kodi logs.
            if response.status not in (200,400,403,409,500,503):
                raise auth.IntegrationError("Lokaler Kontodienst antwortet unerwartet. Kodi neu starten.")
            result=auth.json_response(response)
        if response.status!=200 or result.get("ok") is not True:
            # Only known error codes cross this boundary, never provider text.
            reason=result.get("reason")
            if reason=="reauth": raise auth.SessionRejected()
            if reason=="entitlement": raise auth.EntitlementError()
            if reason=="storage": raise SessionStorageError()
            if reason=="remove":
                raise auth.IntegrationError("Kodi konnte die lokale Sitzungsdatei nicht entfernen.")
            if reason=="network":
                raise auth.IntegrationError("BILD-Kontodienst nicht erreichbar. Bitte die Verbindung prüfen und später erneut versuchen.")
            status=result.get("http")
            if reason=="account_http" and type(status) is int and 400<=status<=599:
                raise auth.AccountHTTPError(status)
            if reason=="unconfirmed":
                raise auth.IntegrationError("BILD konnte die Sitzung nicht bestätigen. Bitte den Anmeldestatus später erneut prüfen.")
            if response.status==403:
                raise auth.IntegrationError("Der lokale Kontodienst hat die Anfrage abgelehnt. Bitte Kodi vollständig neu starten.")
            raise auth.IntegrationError("Lokaler Kontodienst konnte den Vorgang nicht bestätigen. Bitte Anmeldung und Netzwerk prüfen.")
        return result
    except (HTTPException,OSError,ValueError) as exc:
        raise auth.IntegrationError("Lokaler Kontodienst nicht erreichbar. Kodi vollständig neu starten.") from None
    finally:
        connection.close()

def create_ticket(profile,instance,episode,quality=1080):
    episode=catalog.page_url(episode)
    if not episode: raise auth.IntegrationError("Ungültige Folgenseite.")
    token=secrets.token_hex(32)
    atomic_json(ticket_path(profile,token),{"instance":instance,"episode":episode,"created":time.time(),"quality":quality})
    return token

def clear_tickets(profile):
    p=os.path.join(profile,"tickets")
    try:
        for name in os.listdir(p):
            if name.endswith(".json") and TOKEN_RE.fullmatch(name[:-5]):
                try: os.remove(os.path.join(p,name))
                except OSError: pass
    except OSError: pass

def prune_tickets(profile):
    p=os.path.join(profile,"tickets")
    try:
        for name in os.listdir(p):
            if not name.endswith(".json") or not TOKEN_RE.fullmatch(name[:-5]): continue
            path=os.path.join(p,name); row=read_json(path,{})
            if not isinstance(row,dict) or not isinstance(row.get("created"),(int,float)) or time.time()-row["created"]>TICKET_TTL:
                try: os.remove(path)
                except OSError: pass
    except OSError: pass

def is_progressive(response,url):
    typ=response.headers.get("Content-Type","").split(";",1)[0].strip().lower()
    final=urlsplit(response.geturl())
    # No HLS/DASH rewriting nor pretending a DRM stream is an MP4.
    if typ=="video/mp4": return "video/mp4"
    if typ=="video/webm": return "video/webm"
    if typ in ("application/octet-stream","binary/octet-stream") and final.path.lower().endswith(".mp4"):
        return "video/mp4"
    raise auth.IntegrationError("BILD liefert keinen unterstützten MP4/WebM-Stream.")

def upstream(jar,url,method="GET",range_value=None):
    headers={"Accept":"application/vnd.apple.mpegurl,application/x-mpegURL,video/mp4,video/webm,video/mp2t,application/octet-stream,*/*;q=0.1",
             "Referer":"https://www.bild.de/","Origin":"https://www.bild.de"}
    if range_value:
        if not RANGE_RE.fullmatch(range_value): raise auth.IntegrationError("Ungültige Bereichsanfrage des Players.")
        headers["Range"]=range_value
    return auth.request(jar,url,method,headers=headers,media=True)

def media_error(code):
    if code in (401,403): return "BILD hat den Videoabruf verweigert (HTTP %d). Prüfe Abo, Anmeldung und Streamfreigabe."%code
    if code==404: return "Die Folge ist nicht mehr verfügbar (HTTP 404)."
    if code==451: return "BILD hat den Inhalt für diesen Zugriff nicht freigegeben (HTTP 451)."
    return "BILD antwortet beim Videoabruf mit HTTP %d."%code

def is_hls(response):
    typ=response.headers.get("Content-Type","").split(";",1)[0].strip().lower()
    final=urlsplit(response.geturl())
    return typ in HLS_TYPES or (final.path.lower().endswith(".m3u8") and typ in ("","application/octet-stream","binary/octet-stream","text/plain"))

def detect_media(response,url):
    if is_hls(response): return HLS_MIME
    return is_progressive(response,url)

def verified_media(jar,url):
    if auth.is_hls_source(url):
        try:
            with upstream(jar,url,"GET") as r:
                final=r.geturl()
                if not auth.allowed_url(final,True) or not is_hls(r):
                    raise auth.IntegrationError("Keine gueltige HLS-Antwort.")
                return HLS_MIME,final
        except HTTPError as e:
            code=e.code;e.close();raise auth.IntegrationError(media_error(code)) from None
    # Header-only detection; live media body is never requested here except
    # a one-byte-range header request for servers that do not support HEAD.
    try:
        with upstream(jar,url,"HEAD") as r:
            mime=detect_media(r,url)
            final=r.geturl()
            if not auth.allowed_url(final,True): raise auth.IntegrationError("Nicht freigegebene Video-Zieladresse.")
            return mime,final
    except HTTPError as e:
        code=e.code;e.close()
        if code not in (405,501): raise auth.IntegrationError(media_error(code))
    try:
        with upstream(jar,url,"GET","bytes=0-0") as r:
            mime=detect_media(r,url)
            final=r.geturl()
            if not auth.allowed_url(final,True): raise auth.IntegrationError("Nicht freigegebene Video-Zieladresse.")
            return mime,final
    except HTTPError as e:
        code=e.code;e.close();raise auth.IntegrationError(media_error(code))

def new_hls_state():
    return {"hls_resources":{},"hls_reverse":{},"hls_lock":threading.RLock(),"checked":time.time()}

def hls_local_resource(resolved,ticket,base,uri,kind):
    if not isinstance(uri,str) or not uri or len(uri)>8192 or any(c in uri for c in ("\r","\n","\x00","\\","{$")):
        raise auth.IntegrationError("Nicht unterstützter HLS-Verweis.")
    target=urljoin(base,uri)
    if not auth.allowed_url(target,True) or urlsplit(target).fragment:
        raise auth.IntegrationError("HLS verweist auf ein nicht freigegebenes Ziel: "+auth.safe_redirect_host(target)+".")
    suffix=urlsplit(target).path.lower().rsplit("/",1)[-1]
    if kind=="auto":
        kind="playlist" if suffix.endswith(".m3u8") else "media"
    ext=".m3u8" if kind=="playlist" else (".key" if kind=="key" else next((e for e in (".ts",".m4s",".mp4",".aac",".vtt",".mp3",".ac3",".webvtt") if suffix.endswith(e)),".bin"))
    with resolved["hls_lock"]:
        key=(target,kind)
        rid=resolved["hls_reverse"].get(key)
        if not rid:
            if len(resolved["hls_resources"])>=HLS_MAX_RESOURCES:
                raise auth.IntegrationError("HLS-Wiedergabe enthält zu viele Verweise.")
            rid=secrets.token_hex(16)
            resolved["hls_resources"][rid]=(target,kind)
            resolved["hls_reverse"][key]=rid
    return "/hls/"+ticket+"/"+rid+ext

def rewrite_hls(data,base,resolved,ticket):
    try: content=data.decode("utf-8-sig")
    except UnicodeError: raise auth.IntegrationError("BILD liefert eine ungültige HLS-Playlist.") from None
    if not content.startswith("#EXTM3U"):
        raise auth.IntegrationError("BILD liefert keine gültige HLS-Playlist.")
    # Select a declared variant without changing its URL or encryption.
    lines=content.splitlines()
    variants=[]
    for i,line in enumerate(lines[:-1]):
        if line.startswith("#EXT-X-STREAM-INF:") and not lines[i+1].startswith("#"):
            match=re.search(r"(?:[:,])RESOLUTION=\d+x(\d+)",line)
            if match: variants.append((i,int(match.group(1))))
    if variants:
        limit=resolved.get("quality",1080)
        eligible=[h for _,h in variants if h<=limit]
        chosen=max(eligible) if eligible else min(h for _,h in variants)
        resolved["selected_height"]=chosen
        resolved["available_heights"]=sorted(set(h for _,h in variants))
        skip={j for i,h in variants if h!=chosen for j in (i,i+1)}
        content="\n".join(line for i,line in enumerate(lines) if i not in skip)
    result=[];next_kind="auto"
    for raw in content.splitlines():
        line=raw.strip()
        if not line: continue
        if line.startswith("#"):
            # Keep HLS directives but drop ordinary comments, which could contain URLs.
            if not line.startswith("#EXT"):continue
            tag=line.split(":",1)[0]
            if tag in ("#EXT-X-CONTENT-STEERING","#EXT-X-DEFINE"):
                raise auth.IntegrationError("Diese HLS-Steuerungsfunktion wird noch nicht unterstützt.")
            kind="auto"
            if tag in ("#EXT-X-KEY","#EXT-X-SESSION-KEY"):
                method=re.search(r"(?:^|[:,])METHOD=([^,]+)",line)
                keyformat=re.search(r'(?:^|[:,])KEYFORMAT="([^"]+)"',line)
                # Preserve standard AES-128 identity encryption; the native player
                # retrieves the provider-supplied key. No DRM removal or key derivation.
                if not method or method.group(1) not in ("NONE","AES-128") or (keyformat and keyformat.group(1)!="identity"):
                    raise auth.IntegrationError("BILD verwendet ein nicht unterstütztes HLS-Verschlüsselungs- oder DRM-Verfahren.")
                kind="key"
            elif tag in ("#EXT-X-MEDIA","#EXT-X-I-FRAME-STREAM-INF","#EXT-X-RENDITION-REPORT","#EXT-X-IMAGE-STREAM-INF"):
                kind="playlist"
            elif tag in ("#EXT-X-MAP","#EXT-X-PART","#EXT-X-PRELOAD-HINT"):
                kind="media"
            if tag=="#EXT-X-STREAM-INF": next_kind="playlist"
            line=HLS_URI_RE.sub(lambda m:'URI="'+hls_local_resource(resolved,ticket,base,m.group(1),kind)+'"',line)
            # Fail closed on URI attributes we could not rewrite, rather than
            # giving Kodi an unfiltered external URL (or a provider token).
            if re.search(r'(?:^|[,:])(?:[A-Z-]*URI)=(?!"/hls/)',line):
                raise auth.IntegrationError("Nicht unterstützter HLS-URI-Verweis.")
            result.append(line)
        else:
            result.append(hls_local_resource(resolved,ticket,base,line,next_kind))
            next_kind="auto"
    return ("\n".join(result)+"\n").encode("utf-8")

def preflight_hls(resolved,ticket):
    try:
        with upstream(resolved["jar"],resolved["url"],"GET") as response:
            raw=response.read(HLS_MAX_PLAYLIST+1)
            if len(raw)>HLS_MAX_PLAYLIST:raise auth.IntegrationError("HLS-Playlist ist zu groß.")
            rewrite_hls(raw,response.geturl(),resolved,ticket)
    except HTTPError as exc:
        code=exc.code;exc.close();raise auth.IntegrationError(media_error(code)) from None

class State:
    def __init__(self,profile,persistent=None):
        self.profile=profile
        self.instance=secrets.token_hex(16)
        self.persistent=(os.name=="nt") if persistent is None else bool(persistent)
        self.session_key=secrets.token_hex(32)
        self._session_data=None
        self._session_generation=0
        self.lock=threading.RLock()
        self.cache={}
        prune_tickets(profile)
    def portable_path(self):
        return os.path.join(self.profile,"bild_session.json")
    def descriptor(self,port):
        info={"port":port,"instance":self.instance}
        if not self.persistent: info["session_key"]=self.session_key
        return info
    def _load_session(self):
        if self.persistent: return auth.load_session(self.profile)
        if self._session_data is None:
            try:
                with open(self.portable_path(),"rb") as f:
                    data=f.read(auth.MAX_SESSION_BYTES+1)
                if not 1<=len(data)<=auth.MAX_SESSION_BYTES: raise ValueError()
                self._session_data=auth.cookies_to_data(auth.data_to_cookies(data))
            except (OSError,ValueError,auth.IntegrationError):
                raise auth.IntegrationError("Bitte zuerst in Kodi bei BILDplus anmelden.") from None
        jar=auth.data_to_cookies(self._session_data)
        if not len(jar):
            raise auth.IntegrationError("Die BILDplus-Sitzung ist abgelaufen. Bitte erneut anmelden.")
        return jar
    def has_session(self):
        with self.lock:
            if self.persistent: return os.path.isfile(auth.session_path(self.profile))
            try: return bool(len(self._load_session()))
            except auth.IntegrationError: return False
    def session_stamp(self):
        if self.persistent: return os.stat(auth.session_path(self.profile)).st_mtime_ns
        return self._session_generation
    def _save_portable(self,jar,install=False):
        # Called under the service lock, only after a successful account check
        # and before requesting any episode, playlist or media resources.
        clean=auth.cookies_to_data(jar)
        if len(clean)>auth.MAX_SESSION_BYTES or not len(auth.data_to_cookies(clean)):
            raise auth.IntegrationError("Keine gültige BILDplus-Sitzung.")
        if not install and clean==self._session_data:
            return
        try:
            atomic_json(self.portable_path(),json.loads(clean))
        except OSError:
            raise SessionStorageError() from None
        self._session_data=clean
    def _verified_session(self):
        jar=self._load_session()
        try:
            if self.persistent:
                auth.verify_subscription(jar)
            else:
                auth.verify_saved_session(jar)
                self._save_portable(jar)
        except (auth.SessionRejected,auth.EntitlementError):
            # Stop queued segment requests from rechecking a rejected stream.
            # Keep the account file until a new login succeeds or logout.
            self.cache.clear()
            if not self.persistent:
                clear_tickets(self.profile)
            raise
        return jar
    def session_operation(self,operation,data):
        if self.persistent: raise auth.IntegrationError("Lokaler Kontovorgang nicht verfügbar.")
        with self.lock:
            if operation=="has": return {"ok":True,"signed_in":self.has_session()}
            if operation=="install":
                jar=auth.data_to_cookies(data)
                if not len(jar): raise auth.IntegrationError("Keine gültige BILDplus-Sitzung.")
                # Only a genuinely authorized account can replace an older session.
                auth.verify_subscription(jar)
                self._save_portable(jar,install=True)
                self._session_generation+=1
                self.cache.clear()
                clear_tickets(self.profile)
                return {"ok":True}
            if operation=="status":
                if not self.has_session(): return {"ok":True,"signed_in":False}
                self._verified_session()
                return {"ok":True,"signed_in":True}
            if operation=="logout":
                try: os.remove(self.portable_path())
                except FileNotFoundError: pass
                except OSError: return {"ok":False,"reason":"remove"}
                self._session_data=None
                self._session_generation+=1
                self.cache.clear()
                clear_tickets(self.profile)
                return {"ok":True}
            raise auth.IntegrationError("Ungültiger lokaler Kontovorgang.")
    def row(self,token):
        if not TOKEN_RE.fullmatch(token): raise auth.IntegrationError("Ungültige Wiedergabefreigabe.")
        row=read_json(ticket_path(self.profile,token),{})
        if (not isinstance(row,dict) or row.get("instance")!=self.instance or
            not isinstance(row.get("created"),(int,float)) or time.time()-row["created"]>TICKET_TTL):
            raise auth.IntegrationError("Die Wiedergabefreigabe ist abgelaufen. Folge erneut auswählen.")
        if not catalog.page_url(row.get("episode","")): raise auth.IntegrationError("Ungültige Folgenseite.")
        if not self.has_session():
            raise auth.IntegrationError("Es besteht keine aktive BILDplus-Sitzung. Bitte erneut anmelden.")
        return row
    def resolve(self,token):
        # Resolve one genuine BILD session and one source per ticket.
        # Avoid repeated account requests for each seek, while checking
        # ticket presence and current session file on every request.
        with self.lock:
            row=self.row(token)
            now=time.time()
            for key,v in list(self.cache.items()):
                if now-v["created"]>TICKET_TTL: self.cache.pop(key,None)
            stamp=self.session_stamp()
            cached=self.cache.get(token)
            if cached and cached["session_stamp"]==stamp:
                if cached["mime"]==HLS_MIME:
                    if now-cached["checked"]>=SESSION_TTL:
                        if self.persistent:
                            auth.verify_subscription(cached["jar"])
                        else:
                            # Recheck the latest account, never the older snapshot
                            # of a stream. Retain its media-only cookies in RAM.
                            jar=self._verified_session()
                            keys={(c.domain,c.path,c.name) for c in jar}
                            for c in cached["jar"]:
                                key=(c.domain,c.path,c.name)
                                if key not in cached["account_keys"] and key not in keys and not c.is_expired():
                                    jar.set_cookie(c)
                            cached["account_keys"]=keys
                            cached["jar"]=jar
                        cached["checked"]=now
                    return cached
                if now-cached["created"]<SESSION_TTL:return cached
            try:
                jar=self._verified_session()
            except auth.SessionRejected:
                raise
            except auth.IntegrationError as exc:
                raise auth.IntegrationError("Kontoprüfung: "+str(exc)) from None
            account_keys={(c.domain,c.path,c.name) for c in jar}
            try:
                html=auth.fetch_authorized_page(jar,row["episode"])
                quality=row.get("quality",1080)
                if quality not in (720,1080,2160): quality=1080
                source_diag={}
                urls=auth.official_media_sources(html,quality,source_diag)
                if not any(auth.is_hls_source(u) for u in urls):
                    try:
                        mobile=auth.fetch_authorized_page(jar,row["episode"],mobile=True)
                        mobile_diag={}
                        mobile_urls=auth.official_media_sources(mobile,quality,mobile_diag)
                        urls=list(dict.fromkeys([u for u in mobile_urls if auth.is_hls_source(u)]+urls))
                        source_diag["mobile_hls"]=sum(auth.is_hls_source(u) for u in mobile_urls)
                    except (auth.IntegrationError,OSError):
                        source_diag["mobile_hls"]="nicht erreichbar"
            except auth.IntegrationError as exc:
                raise auth.IntegrationError("Folgenseite: "+str(exc)) from None
            except HTTPError as exc:
                exc.close()
                raise auth.IntegrationError("Folgenseite: BILD antwortet mit HTTP %d."%exc.code) from None
            try:
                for url in urls[:8]:
                    try:
                        mime,final=verified_media(jar,url)
                        if mime==HLS_MIME:
                            trial={"jar":jar,"url":final,"quality":quality}
                            trial.update(new_hls_state())
                            preflight_hls(trial,token)
                        break
                    except (auth.IntegrationError, OSError) as exc:
                        last_error=auth.IntegrationError("Videoquelle nicht erreichbar.") if isinstance(exc,OSError) else exc
                        if auth.is_hls_source(url): source_diag["hls_error"]=str(last_error)
                else: raise last_error
            except auth.IntegrationError as exc:
                raise auth.IntegrationError("Videoabruf: "+str(exc)) from None
            data={"jar":jar,"url":final if mime==HLS_MIME else url,"mime":mime,"created":now,"session_stamp":stamp,"quality":quality,"source_diag":source_diag,"hls_candidates":sum(auth.is_hls_source(u) for u in urls)}
            if mime==HLS_MIME:
                data.update(new_hls_state())
                data["account_keys"]=account_keys
            self.cache[token]=data
            return data
    def set_status(self,success,message):
        try: atomic_json(status_path(self.profile),{"ok":bool(success),"message":str(message),"time":time.time()})
        except OSError: pass

class LoopbackServer(ThreadingHTTPServer):
    daemon_threads=True
    allow_reuse_address=False
    def __init__(self,state):
        self.state=state
        super().__init__(("127.0.0.1",0),Handler)
        self.timeout=.5

class Handler(BaseHTTPRequestHandler):
    protocol_version="HTTP/1.0"
    server_version="LocalVideoRelay"
    sys_version=""
    def log_message(self,*args): pass
    def do_POST(self):
        # Account RPC is local, POST only, with an independent capability.
        # Foreign browser origins, request smuggling and credential export are
        # rejected. Replies never contain credentials or raw provider errors.
        state=self.server.state
        host=self.headers.get("Host","")
        keys=self.headers.get_all("X-Bild-Local-Key",[])
        match=re.fullmatch(r"/session/(has|install|status|logout)",self.path)
        if (state.persistent or not match or host!="127.0.0.1:"+str(self.server.server_address[1]) or
                self.headers.get("Origin") is not None or self.headers.get("Sec-Fetch-Site") is not None or
                len(keys)!=1 or not TOKEN_RE.fullmatch(keys[0]) or
                not secrets.compare_digest(keys[0],state.session_key)):
            self.json_reply(403,{"ok":False});return
        lengths=self.headers.get_all("Content-Length",[])
        if (self.headers.get("Transfer-Encoding") is not None or
                self.headers.get("Content-Type")!="application/json" or len(lengths)!=1 or
                not re.fullmatch(r"[0-9]{1,7}",lengths[0]) or
                not 1<=int(lengths[0])<=auth.MAX_SESSION_BYTES):
            self.json_reply(400,{"ok":False});return
        try:
            self.connection.settimeout(10)
            body=self.rfile.read(int(lengths[0]))
            if len(body)!=int(lengths[0]): raise ValueError()
            self.json_reply(200,state.session_operation(match.group(1),body))
        except auth.SessionRejected: self.json_reply(409,{"ok":False,"reason":"reauth"})
        except auth.AccountHTTPError as exc:
            self.json_reply(409,{"ok":False,"reason":"account_http","http":exc.status})
        except auth.EntitlementError: self.json_reply(409,{"ok":False,"reason":"entitlement"})
        except SessionStorageError: self.json_reply(409,{"ok":False,"reason":"storage"})
        except auth.IntegrationError: self.json_reply(409,{"ok":False,"reason":"unconfirmed"})
        except (OSError,HTTPException): self.json_reply(503,{"ok":False,"reason":"network"})
        except (ValueError,TypeError): self.json_reply(400,{"ok":False})
        except Exception: self.json_reply(500,{"ok":False})
    def json_reply(self,status,data):
        payload=json.dumps(data,ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Content-Length",str(len(payload)))
        self.send_header("Cache-Control","no-store")
        self.end_headers()
        if self.command!="HEAD": self.wfile.write(payload)
    def error(self,exc,status=403):
        message=str(exc) if isinstance(exc,auth.IntegrationError) else "Netzwerk- oder Wiedergabefehler. Bitte DNS, AdGuard und BILD-Konto prüfen."
        self.server.state.set_status(False,message)
        result={"ok":False,"message":message}
        if isinstance(exc,auth.SessionRejected): result["reason"]="reauth"
        try: self.json_reply(status,result)
        except (BrokenPipeError,ConnectionResetError,OSError): pass
    def serve_hls(self,resolved,ticket,target,kind):
        # Playlists are fetched only after a real account and source validation.
        # Segments/keys come from the returned playlist and are never written to disk.
        range_value=self.headers.get("Range") if kind!="playlist" else None
        if range_value and not RANGE_RE.fullmatch(range_value):
            self.send_error(416);return
        method="GET" if kind=="playlist" else self.command
        try:
            response=upstream(resolved["jar"],target,method,range_value)
        except HTTPError as e:
            code=e.code;e.close();raise auth.IntegrationError(media_error(code))
        with response:
            if kind=="playlist" or is_hls(response):
                if kind=="key":raise auth.IntegrationError("Unerwartete HLS-Schlüsselantwort.")
                if method=="HEAD":
                    self.send_response(200);self.send_header("Content-Type",HLS_MIME);self.end_headers();return
                raw=response.read(HLS_MAX_PLAYLIST+1)
                if len(raw)>HLS_MAX_PLAYLIST:raise auth.IntegrationError("HLS-Playlist ist zu groß.")
                data=rewrite_hls(raw,response.geturl(),resolved,ticket)
                self.send_response(200);self.send_header("Content-Type",HLS_MIME)
                self.send_header("Content-Length",str(len(data)));self.send_header("Cache-Control","no-store");self.end_headers()
                if self.command!="HEAD":self.wfile.write(data)
                return
            typ=response.headers.get("Content-Type","").split(";",1)[0].strip().lower()
            if typ not in HLS_MEDIA_TYPES:
                raise auth.IntegrationError("BILD liefert kein unterstütztes HLS-Medienformat.")
            self.send_response(response.status);self.send_header("Content-Type",typ)
            for key in ("Content-Length","Content-Range","Accept-Ranges","Last-Modified","ETag"):
                val=response.headers.get(key)
                if val:self.send_header(key,val)
            self.send_header("Cache-Control","no-store");self.end_headers()
            if self.command=="HEAD":return
            while True:
                chunk=response.read(CHUNK)
                if not chunk:break
                self.wfile.write(chunk)

    def do_HEAD(self): self.do_GET()
    def do_GET(self):
        # The service never listens on a LAN interface. Also reject foreign
        # Host headers, which prevents browser DNS-rebinding requests.
        host=self.headers.get("Host","")
        if host not in ("127.0.0.1:"+str(self.server.server_address[1]),"localhost:"+str(self.server.server_address[1])):
            self.send_error(403)
            return
        path=urlsplit(self.path).path
        if path=="/health":
            self.json_reply(200,{"ok":True,"instance":self.server.state.instance,"version":SERVICE_VERSION})
            return
        m=re.fullmatch(r"/(check|video)/([0-9a-f]{64})(?:\.(?:mp4|webm|m3u8))?",path)
        hls=re.fullmatch(r"/hls/([0-9a-f]{64})/([0-9a-f]{32})(?:\.[a-z0-9]+)?",path)
        if not m and not hls:
            self.send_error(404)
            return
        if hls: mode,token="hls",hls.group(1)
        else:mode,token=m.groups()
        state=self.server.state
        media_headers_sent=False
        try:
            resolved=state.resolve(token)
            if mode=="check":
                if resolved["mime"]==HLS_MIME:preflight_hls(resolved,token)
                state.set_status(True,"BILDplus-Sitzung und Videoquelle bestätigt ("+("HLS" if resolved["mime"]==HLS_MIME else "MP4/WebM")+"). HLS-Kandidaten: "+str(resolved.get("hls_candidates",0))+". Verfügbare Höhen: "+", ".join(map(str,resolved.get("available_heights",[])))+". Auswahl: "+str(resolved.get("selected_height","unbekannt"))+". HTML-Diagnose: "+", ".join(str(k)+"="+str(v) for k,v in sorted(resolved.get("source_diag",{}).items())))
                self.json_reply(200,{"ok":True,"mime":resolved["mime"]})
                return
            if mode=="hls":
                if resolved["mime"]!=HLS_MIME:raise auth.IntegrationError("Keine HLS-Wiedergabefreigabe.")
                with resolved["hls_lock"]:resource=resolved["hls_resources"].get(hls.group(2))
                if not resource:raise auth.IntegrationError("HLS-Verweis ist abgelaufen oder unbekannt.")
                self.serve_hls(resolved,token,*resource);return
            if resolved["mime"]==HLS_MIME:
                self.serve_hls(resolved,token,resolved["url"],"playlist");return
            range_value=self.headers.get("Range")
            if range_value and not RANGE_RE.fullmatch(range_value):
                self.send_error(416)
                return
            try:
                response=upstream(resolved["jar"],resolved["url"],self.command,range_value)
            except HTTPError as e:
                if e.code==416:
                    self.send_response(416)
                    if e.headers.get("Content-Range"): self.send_header("Content-Range",e.headers["Content-Range"])
                    self.end_headers(); return
                raise auth.IntegrationError(media_error(e.code))
            with response:
                mime=is_progressive(response,resolved["url"])
                self.send_response(response.status)
                self.send_header("Content-Type",mime)
                for key in ("Content-Length","Content-Range","Accept-Ranges","Last-Modified","ETag"):
                    val=response.headers.get(key)
                    if val: self.send_header(key,val)
                self.send_header("Cache-Control","no-store")
                self.end_headers()
                media_headers_sent=True
                if self.command=="HEAD": return
                # Stream on demand in chunks, without saving a media file.
                while True:
                    chunk=response.read(CHUNK)
                    if not chunk: break
                    self.wfile.write(chunk)
        except (BrokenPipeError,ConnectionResetError):
            return
        except (auth.IntegrationError,URLError,TimeoutError,OSError,ValueError) as exc:
            if media_headers_sent:
                state.set_status(False,"Die Videoverbindung wurde während der Wiedergabe unterbrochen.")
            else:
                self.error(exc)
        except Exception:
            if media_headers_sent:
                state.set_status(False,"Die Videoverbindung wurde während der Wiedergabe unterbrochen.")
            else:
                self.error(auth.IntegrationError("Unerwarteter Wiedergabefehler. Keine weiteren Zugriffsschritte ausgeführt."),500)
