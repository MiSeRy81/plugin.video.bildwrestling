"""Experimental, regular BILD web login via HTTPS within Kodi.
Uses the actual provider's CSRF flow and cookies. No password persistence.
"""
import base64
try:
    import ctypes
except ImportError:
    ctypes=None  # Some embedded Kodi Python builds omit native FFI.
import datetime as dt
import http.cookiejar
import json
import os
import re
import time
from urllib.parse import urlencode, urlsplit, parse_qs, unquote
from urllib.request import build_opener, HTTPCookieProcessor, HTTPRedirectHandler, Request
from urllib.error import HTTPError, URLError

AUTH = "https://consumer-api.prod.auth.bild.de"
SIGNIN = "https://signin.auth.bild.de"
WHOAMI = "https://whoami-api.prod.ps.bild.de"
SERVICE = WHOAMI + "/api/login/session?" + urlencode({"serviceId":"BDEp","service":"https://www.bild.de/","flow":"login"})
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) BILD-Wrestling-Kodi/0.3.4" if os.name=="nt" else
      "Mozilla/5.0 (compatible; BILD-Wrestling-Kodi/0.3.4; Kodi)")
AUTH_HOSTS = {"consumer-api.prod.auth.bild.de","signin.auth.bild.de","whoami-api.prod.ps.bild.de","www.bild.de","m.bild.de","bild.de","meinkonto.bild.de"}
MEDIA_HOSTS = {"hds.ak.token.bild.de","hls.ak.token.bild.de","bild.cdn.content-discovery.video"}
TIMEOUT = 15
MAX_JSON = 2_000_000

class IntegrationError(Exception):
    """Only public-safe diagnostic strings; never put provider responses here."""

class SessionRejected(IntegrationError):
    """Only for an HTTP 401 during the account check, never a media error."""
    def __init__(self):
        super().__init__("BILD hat die Sitzung nicht bestätigt (HTTP 401). Bitte erneut anmelden.")

class AccountHTTPError(IntegrationError):
    def __init__(self, status):
        self.status = status
        super().__init__("Die BILD-Kontoprüfung ist fehlgeschlagen (HTTP %d). Bitte später erneut versuchen." % status)

class EntitlementError(IntegrationError):
    def __init__(self):
        super().__init__("BILD hat die BILDplus-Berechtigung nicht bestätigt. Bitte das Abo prüfen.")

def allowed_url(url, media=False):
    try:
        p = urlsplit(url)
        if p.scheme != "https" or not p.hostname or p.username or p.password or p.port not in (None,443):
            return False
        # The provider's actual redirect may point at its CDN. Only an
        # authenticated, provider-returned media URL can reach that opener.
        if media:
            return p.hostname in MEDIA_HOSTS or p.hostname in ("bild.de","bildstatic.de") or p.hostname.endswith((".bild.de",".bildstatic.de",".akamaized.net",".akamaihd.net",".akafms.net"))
        return p.hostname in AUTH_HOSTS
    except (ValueError,TypeError):
        return False

def safe_redirect_host(url):
    """Only a short DNS hostname and scheme, never query, path, userinfo or IP."""
    try:
        p=urlsplit(url)
        scheme=p.scheme if p.scheme in ("http","https") else "anderes Protokoll"
        host=p.hostname or ""
        # Redact literal IPs, local/private names, malformed or unusually long
        # labels (which could contain opaque identifiers).
        labels=host.split(".")
        if (len(host)>120 or len(labels)<2 or not re.fullmatch(r"[a-z]{2,24}",labels[-1]) or
            labels[-1] in ("local","localhost","internal","lan","home","test","invalid","onion") or
            not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,30}[a-z0-9])?",label) for label in labels) or
            any(re.fullmatch(r"[a-f0-9]{16,}",label) for label in labels)):
            host="[aus Datenschutzgründen ausgeblendet]"
        port="; anderer Port" if p.port not in (None,443) else ""
        return scheme+" / "+host+port
    except (ValueError,TypeError):
        return "ungültige Zieladresse"

class RestrictedRedirect(HTTPRedirectHandler):
    def __init__(self,media=False):
        self.media=media
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if req.get_method() not in ("GET","HEAD"):
            # Password POSTs must never be replayed or forwarded, even to a BILD domain.
            raise IntegrationError("Anmeldung verlangt eine zusätzliche Weiterleitung. Nicht unterstützt.")
        if not allowed_url(newurl,self.media):
            scope="Video-CDN" if self.media else "BILD-Kontodienst/Folgenseite"
            raise IntegrationError("Der Anbieter hat auf ein nicht freigegebenes Ziel weitergeleitet. Schritt: "+scope+". Quelle: "+safe_redirect_host(req.full_url)+". Ziel: "+safe_redirect_host(newurl)+". HTTP "+str(code)+".")
        r=super().redirect_request(req,fp,code,msg,headers,newurl)
        if r and req.get_method()=="HEAD":
            r.method="HEAD"
        return r

def opener(jar,media=False):
    return build_opener(HTTPCookieProcessor(jar),RestrictedRedirect(media))

def request(jar,url,method="GET",data=None,headers=None,media=False):
    if not allowed_url(url,media):
        raise IntegrationError("Nicht zugelassene Zieladresse.")
    hdr={"User-Agent":UA,"Accept":"application/json","Accept-Language":"de-DE,de;q=0.9","Accept-Encoding":"identity"}
    hdr.update(headers or {})
    req=Request(url,data=data,headers=hdr,method=method)
    return opener(jar,media).open(req,timeout=TIMEOUT)

def json_response(resp):
    raw=resp.read(MAX_JSON+1)
    if len(raw)>MAX_JSON:
        raise IntegrationError("Die Anbieterantwort war zu groß.")
    try:
        out=json.loads(raw)
    except (ValueError,UnicodeError):
        raise IntegrationError("Der Anbieter hat kein unterstütztes JSON-Format gesendet.")
    if not isinstance(out,dict):
        raise IntegrationError("Unerwartete Antwort des Anbieters.")
    return out

def flow_action(flow):
    ui=flow.get("ui") or {}
    action=ui.get("action","")
    p=urlsplit(action)
    ident=flow.get("id")
    if (not ident or p.scheme!="https" or p.netloc!="consumer-api.prod.auth.bild.de" or
        p.path!="/self-service/login" or parse_qs(p.query).get("flow")!=[ident] or
        str(ui.get("method","")).upper()!="POST"):
        raise IntegrationError("Das Anmeldeformular passt nicht zum erwarteten offiziellen myPass-Ablauf.")
    fields={}
    for n in ui.get("nodes",[]):
        a=n.get("attributes") or {}
        if n.get("group") in ("default","password") and a.get("name"):
            fields[a["name"]]=a
    if not all(name in fields for name in ("identifier","password","method","csrf_token")):
        raise IntegrationError("Die Passwort-Anmeldung ist für diese Sitzung nicht verfügbar.")
    csrf=fields["csrf_token"].get("value")
    if not isinstance(csrf,str) or not csrf:
        raise IntegrationError("Der Anmeldedienst hat keinen gültigen CSRF-Wert geliefert.")
    return action,csrf

def new_login_flow(jar):
    url=AUTH+"/self-service/login/browser?"+urlencode({"return_to":SERVICE})
    with request(jar,url,headers={"Origin":SIGNIN,"Referer":SIGNIN+"/login"}) as r:
        flow=json_response(r)
    if flow.get("type")!="browser":
        raise IntegrationError("Unerwarteter Typ der Anmeldesitzung.")
    flow_action(flow)
    return flow

# Numeric message IDs used by the official myPass Web form.
MESSAGE_IDS = {
    4000001: "Allgemeiner Fehler des Anmeldedienstes.",
    4000002: "Ein erforderliches Formularfeld fehlt.",
    4000003: "Ein Formularfeld ist zu kurz.",
    4000004: "Ein Formularfeld erfüllt nicht das erforderliche Format.",
    4000006: "myPass meldet ungültige Anmeldedaten. E-Mail und Passwort prüfen.",
    4000010: "Das Konto muss zusätzlich verifiziert werden.",
    4000017: "Ein Formularfeld ist zu lang.",
    4010011: "myPass meldet, dass das Konto deaktiviert ist.",
}
ERROR_IDS = {
    "security_csrf_violation": "Die Sicherheitsprüfung der Login-Sitzung ist fehlgeschlagen (CSRF).",
    "security_identity_mismatch": "Der Anmeldedienst hat die Sitzungszuordnung abgelehnt.",
    "session_aal1_required": "Eine zusätzliche Anmeldung ist erforderlich.",
    "session_aal2_required": "Eine zusätzliche Sicherheitsprüfung (z. B. MFA) ist erforderlich.",
    "session_aal2_enrollment_required": "Eine zusätzliche Sicherheitsmethode muss eingerichtet werden.",
    "session_already_available": "myPass meldet eine bereits vorhandene Sitzung.",
    "browser_location_change_required": "myPass verlangt einen zusätzlichen Bestätigungs- oder Weiterleitungsschritt.",
    "self_service_flow_expired": "Die Anmeldesitzung ist abgelaufen.",
    "oauth2_consent_error": "Die Freigabe erfordert einen zusätzlichen Bestätigungsschritt.",
    "validation_error": "Das Login-Formular wurde nicht akzeptiert.",
    "bad_request": "Der Dienst hat das Login-Formular abgelehnt.",
    "security_unauthorized": "Der Anmeldedienst hat den Zugriff verweigert.",
}
SAFE_FIELDS={"identifier","password","method","csrf_token","transient_payload","tacs","code","totp_code"}
TAC_NAMES=("BILD-Bezahlangebote AGB","BILD-Bezahlangebote Datenschutzerklärung")

def terms_confirmation(approved):
    """The website submits actual consent records. Never generate them without
    explicit confirmation from the user in the Kodi dialog."""
    if approved is not True:
        raise IntegrationError("Anmeldung ohne Bestätigung der BILD-Bedingungen abgebrochen.")
    stamp=dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00","Z")
    return [{"tacName":name,"approvalDate":stamp} for name in TAC_NAMES]

def error_for_status(code):
    if code in (400,401):
        return "myPass hat den Anmeldeversuch nicht bestätigt. Der genaue Grund ist nicht bekannt."
    if code==403:
        return "Der Anmeldedienst hat den Zugriff verweigert. DNS/AdGuard oder eine zusätzliche Prüfung können die Ursache sein."
    if code==410:
        return "Die Anmeldesitzung ist abgelaufen. Bitte erneut anmelden."
    if code==429:
        return "Zu viele Anfragen. Bitte später erneut versuchen."
    return "Anmeldedienst antwortet mit HTTP %d."%code

def sanitized_provider_error(code,payload,phase="Anmeldung"):
    """Read only fixed, safe message identifiers, never provider text/context."""
    if not isinstance(payload,dict): payload={}
    codes=[]
    fields=[]
    err=payload.get("error")
    err_id=err.get("id") if isinstance(err,dict) else None
    if not isinstance(err_id,str) or err_id not in ERROR_IDS: err_id=None
    ui=payload.get("ui") if isinstance(payload.get("ui"),dict) else {}
    def messages(value):
        if not isinstance(value,list): return
        for item in value:
            if not isinstance(item,dict): continue
            n=item.get("id")
            if type(n) is int and 1000000<=n<=9999999 and n not in codes:
                codes.append(n)
            elif isinstance(n,str) and re.fullmatch(r"[1-9][0-9]{6}",n) and int(n) not in codes:
                codes.append(int(n))
    messages(ui.get("messages"))
    nodes=ui.get("nodes")
    if isinstance(nodes,list):
        for node in nodes:
            if not isinstance(node,dict): continue
            mm=node.get("messages")
            if mm:
                attrs=node.get("attributes") or {}
                name=attrs.get("name") if isinstance(attrs,dict) else None
                if isinstance(name,str) and name in SAFE_FIELDS and name not in fields:
                    fields.append(name)
            messages(mm)
    messages(payload.get("messages"))
    detail=[]
    if err_id: detail.append(ERROR_IDS[err_id])
    for n in codes[:5]:
        if n in MESSAGE_IDS and MESSAGE_IDS[n] not in detail:
            detail.append(MESSAGE_IDS[n])
    if not detail:
        detail.append(error_for_status(code))
    meta=["HTTP "+str(code)]
    if err_id: meta.append(err_id)
    if codes: meta.append("Meldung: "+", ".join(str(n) for n in codes[:5]))
    if fields: meta.append("Feld: "+", ".join(fields[:4]))
    return phase+": "+" ".join(detail)+"\n\nDiagnose: "+" | ".join(meta)

def provider_error(exc,phase="Anmeldung"):
    try:
        try: payload=json_response(exc)
        except Exception: payload={}
        return sanitized_provider_error(exc.code,payload,phase)
    finally:
        try: exc.close()
        except Exception: pass

def verified_service_url(url):
    """Only the exact previously requested BILD session exchange, not arbitrary URLs."""
    if not isinstance(url,str) or not allowed_url(url): return False
    p=urlsplit(url); expected=urlsplit(SERVICE)
    return (p.netloc==expected.netloc and p.path==expected.path and not p.fragment and
            parse_qs(p.query,keep_blank_values=True)==parse_qs(expected.query,keep_blank_values=True))

def redirect_diagnostic(url):
    # No raw URLs, query values, cookies, tokens, or arbitrary path fragments.
    if not isinstance(url,str) or not url:
        return "Zielfeld fehlt oder ist ungültig."
    if not allowed_url(url):
        return "Ziel ist kein zugelassener BILD/myPass-HTTPS-Host."
    p=urlsplit(url)
    if p.path in ("/api/login/session","/api/login/on-page-session") and p.hostname==urlsplit(WHOAMI).hostname:
        return "Ziel ist BILD-Sitzungsdienst, aber die Parameter stimmen nicht mit der angeforderten Sitzung überein."
    if p.hostname==urlsplit(SIGNIN).hostname:
        routes={"/login":"Login", "/verification":"E-Mail-Verifizierung", "/settings":"Kontoeinstellungen", "/account-completion":"Konto ergänzen", "/change-password":"Passwort ändern", "/recovery":"Kontowiederherstellung"}
        return "Ziel ist myPass-Anmeldeseite ("+routes.get(p.path,"anderer Ablauf")+")."
    return "Ziel ist ein anderer zugelassener BILD/myPass-Dienst."

def verification_action(flow,flow_id):
    ui=flow.get("ui") or {}
    action=ui.get("action","")
    p=urlsplit(action)
    if (flow.get("type")!="browser" or flow.get("id")!=flow_id or
        not allowed_url(action) or p.netloc!=urlsplit(AUTH).netloc or
        p.path!="/self-service/verification" or p.fragment or
        parse_qs(p.query,keep_blank_values=True)!={"flow":[flow_id]} or
        str(ui.get("method","")).upper()!="POST"):
        raise IntegrationError("Das myPass-Verifizierungsformular entspricht nicht dem erwarteten Ablauf.")
    fields={}
    for node in ui.get("nodes",[]):
        if not isinstance(node,dict): continue
        attrs=node.get("attributes") or {}
        if node.get("group") in ("default","code") and isinstance(attrs,dict) and not attrs.get("disabled"):
            name=attrs.get("name")
            if isinstance(name,str): fields[name]=attrs
    csrf=fields.get("csrf_token",{}).get("value")
    if not isinstance(csrf,str) or not csrf:
        raise IntegrationError("myPass hat keinen gültigen CSRF-Wert zur E-Mail-Prüfung geliefert.")
    return action,csrf,fields

def verification_post(jar,flow,flow_id,field,value):
    action,csrf,fields=verification_action(flow,flow_id)
    if field not in ("email","code") or field not in fields:
        raise IntegrationError("myPass bietet diese E-Mail-Prüfung nicht im aktuellen Formular an.")
    payload={"method":"code","csrf_token":csrf,field:value,
             "transient_payload":{"tenant":"bild","stage":"prod","flowId":flow_id}}
    try:
        with request(jar,action,"POST",json.dumps(payload).encode("utf-8"),headers={"Content-Type":"application/json","Origin":SIGNIN,"Referer":SIGNIN+"/verification"}) as r:
            return json_response(r)
    except HTTPError as e:
        raise IntegrationError(provider_error(e,"E-Mail-Bestätigung"))
    finally:
        payload=None

def complete_verification(jar,continuation,identifier,prompt):
    details=continuation.get("flow")
    flow_id=details.get("id") if isinstance(details,dict) else None
    if not isinstance(flow_id,str) or not re.fullmatch(r"[A-Za-z0-9-]{1,100}",flow_id):
        raise IntegrationError("myPass verlangt E-Mail-Verifizierung, lieferte aber keine unterstützte Formular-ID. Diagnose: show_verification_ui.")
    if not callable(prompt):
        raise IntegrationError("myPass verlangt eine E-Mail-Bestätigung. Diagnose: show_verification_ui.")
    try:
        with request(jar,AUTH+"/self-service/verification/flows?"+urlencode({"id":flow_id}),headers={"Origin":SIGNIN,"Referer":SIGNIN+"/verification"}) as r:
            flow=json_response(r)
    except HTTPError as e:
        raise IntegrationError(provider_error(e,"E-Mail-Bestätigungsformular"))
    verification_action(flow,flow_id)
    if flow.get("state")=="choose_method":
        if prompt("send") is not True:
            raise IntegrationError("E-Mail-Bestätigung abgebrochen.")
        flow=verification_post(jar,flow,flow_id,"email",identifier)
        verification_action(flow,flow_id)
    if flow.get("state")=="sent_email":
        code=prompt("code")
        if not isinstance(code,str) or not code.strip():
            raise IntegrationError("E-Mail-Bestätigung abgebrochen.")
        code=code.strip()
        if not re.fullmatch(r"[0-9]{4,12}",code):
            raise IntegrationError("Bitte den numerischen Bestätigungscode aus deiner E-Mail eingeben.")
        try:
            flow=verification_post(jar,flow,flow_id,"code",code)
        finally:
            code=None
    # The provider must report a passed challenge; do not infer success from HTTP 200.
    if flow.get("id")!=flow_id or flow.get("state")!="passed_challenge":
        raise IntegrationError("myPass hat die E-Mail-Bestätigung nicht als erfolgreich gemeldet. Diagnose: show_verification_ui.")
    return_to=flow.get("return_to")
    if return_to and not verified_service_url(return_to):
        raise IntegrationError("E-Mail bestätigt. myPass verlangt noch eine andere Weiterleitung. Bitte erneut in Kodi anmelden.")
    return True

def login(jar,flow,identifier,password,approved=False,verification_prompt=None):
    action,csrf=flow_action(flow)
    tacs=terms_confirmation(approved)
    data=json.dumps({"identifier":identifier,"password":password,"method":"password","csrf_token":csrf,
                     "transient_payload":{"tenant":"bild","stage":"prod","flowId":flow["id"],"tacs":tacs}}).encode("utf-8")
    try:
        with request(jar,action,"POST",data,headers={"Content-Type":"application/json","Origin":SIGNIN,"Referer":SIGNIN+"/login"}) as r:
            result=json_response(r)
    except HTTPError as e:
        raise IntegrationError(provider_error(e))
    finally:
        data=None
        password=None
    continuations=result.get("continue_with",[]) or []
    if not isinstance(continuations,list) or any(not isinstance(c,dict) for c in continuations):
        raise IntegrationError("myPass hat einen unbekannten Anmeldeschritt geliefert.")
    verification=None
    for continuation in continuations:
        action=continuation.get("action")
        if action=="show_verification_ui" and verification is None:
            verification=continuation
        elif action=="redirect_browser_to":
            # Ory's ContinueWithRedirectBrowserTo JSON property has the same
            # name as its action, not redirect_to. Never follow arbitrary URLs.
            target=continuation.get("redirect_browser_to")
            if not verified_service_url(target):
                raise IntegrationError("myPass verlangt eine andere Weiterleitung. Diagnose: redirect_browser_to. "+redirect_diagnostic(target))
            # This is only the normal, previously requested BILD session handoff.
            continue
        else:
            label=action if action in ("show_verification_ui","show_settings_ui","redirect_browser_to","set_ory_session_token") else "unbekannt"
            raise IntegrationError("myPass verlangt einen noch nicht unterstützten Anmeldeschritt. Diagnose: "+label+".")
    if verification:
        complete_verification(jar,verification,identifier,verification_prompt)
    # Do not accept an inactive session; account verification is not by itself a login.
    session=result.get("session")
    if not isinstance(session,dict) or session.get("active") is False:
        if not isinstance(result.get("identity"),dict) or isinstance(session,dict) and session.get("active") is False:
            if verification:
                raise IntegrationError("E-Mail bestätigt. Bitte erneut in Kodi anmelden, um die BILDplus-Sitzung zu starten.")
            raise IntegrationError("myPass hat keine erfolgreiche Sitzung zurückgemeldet.")
    # Complete exactly the normal BILD website session transfer, not a forged token.
    try:
        _session_handoff(jar)
        verify_subscription(jar)
    except HTTPError as e:
        raise IntegrationError(provider_error(e,"BILD-Sitzungsfreigabe nach myPass-Anmeldung"))
    except IntegrationError as e:
        if verification:
            raise IntegrationError("E-Mail bestätigt. BILDplus-Sitzung noch nicht freigegeben. Bitte erneut in Kodi anmelden. "+str(e))
        raise
    return True

def _session_handoff(jar):
    """The same fixed HTTPS GET for login and for an existing myPass session."""
    with request(jar,SERVICE,headers={"Accept":"text/html,application/json","Referer":SIGNIN+"/login"}) as r:
        return r.geturl()

def verify_saved_session(jar):
    """One regular handoff on a rejected stored session. Never replay a login POST."""
    try:
        return verify_subscription(jar)
    except SessionRejected:
        jar.clear_expired_cookies()
        if not len(jar):
            raise
    try:
        target=_session_handoff(jar)
    except HTTPError as exc:
        exc.close()
        if exc.code==401:
            raise SessionRejected() from None
        raise AccountHTTPError(exc.code) from None
    # Stop at an interactive login or verification page. A redirect or HTTP
    # success alone never counts as proof of identity or subscription.
    if not allowed_url(target) or urlsplit(target).hostname not in (
            urlsplit(WHOAMI).hostname,"www.bild.de","bild.de","m.bild.de"):
        raise SessionRejected()
    return verify_subscription(jar)

def read_entitlement(jar):
    # The actual BILD web UI reads this server-issued cookie to present BILDplus.
    # This is an additional check; the media server itself must authorize access.
    for ck in jar:
        if ck.name=="asinfo" and ck.domain.lstrip(".") in ("bild.de","www.bild.de","whoami-api.prod.ps.bild.de") and not ck.is_expired():
            try:
                raw=unquote(ck.value.strip('"'))
                info=json.loads(base64.urlsafe_b64decode(raw + "="*((-len(raw))%4)))
                purchase=info.get("purchaseData") or {}
                ent=purchase.get("entitlements") if isinstance(purchase,dict) else None
                if isinstance(ent,list):
                    return "bildplus" in ent
            except (ValueError,TypeError,AttributeError):
                continue
    return None

def verify_subscription(jar):
    # This is the same account-info service used by the BILD web login.
    try:
        with request(jar,WHOAMI+"/api/userinfo",headers={"Origin":"https://www.bild.de","Referer":"https://www.bild.de/"}) as r:
            info=json_response(r)
    except HTTPError as e:
        e.close()
        if e.code==401:
            raise SessionRejected() from None
        raise AccountHTTPError(e.code) from None
    if not info or info.get("error"):
        raise IntegrationError("BILD hat die Kontositzung nicht bestätigt.")
    # An explicit current account response takes precedence over a stale cookie.
    candidates=info.get("entitlements")
    if candidates is None and isinstance(info.get("purchaseData"),dict):
        candidates=info["purchaseData"].get("entitlements")
    ent=("bildplus" in candidates) if isinstance(candidates,list) else read_entitlement(jar)
    if ent is not True:
        raise EntitlementError()
    return True

if ctypes is not None:
    class Blob(ctypes.Structure):
        # Windows DATA_BLOB: DWORD length and native-size BYTE* pointer.
        _fields_=[("cbData",ctypes.c_uint32),("pbData",ctypes.c_void_p)]

MAX_SESSION_BYTES=4_000_000

def _win_crypt(data,protect):
    if os.name!="nt" or ctypes is None:
        raise IntegrationError("Windows-DPAPI steht auf dieser Plattform nicht zur Verfügung.")
    operation="Verschlüsselung" if protect else "Entschlüsselung"
    if not isinstance(data,bytes) or not 1<=len(data)<=MAX_SESSION_BYTES:
        raise IntegrationError("Ungültige Größe für Windows-Sitzungsdaten.")
    arr=ctypes.create_string_buffer(data,len(data))
    inblob=Blob(len(data),ctypes.addressof(arr))
    out=Blob()
    free=None
    try:
        # Independent DLL function objects per call, rather than ctypes.windll's
        # shared attribute cache. Explicit Win32 types and thread-local error info
        # are important in Kodi's separate Python plugin and service interpreters.
        crypt=ctypes.WinDLL("crypt32.dll",use_last_error=True)
        kernel=ctypes.WinDLL("kernel32.dll",use_last_error=True)
        free=kernel.LocalFree
        free.argtypes=[ctypes.c_void_p];free.restype=ctypes.c_void_p
        fun=crypt.CryptProtectData if protect else crypt.CryptUnprotectData
        description_type=ctypes.c_wchar_p if protect else ctypes.POINTER(ctypes.c_wchar_p)
        fun.argtypes=[ctypes.POINTER(Blob),description_type,ctypes.POINTER(Blob),ctypes.c_void_p,ctypes.c_void_p,ctypes.c_uint32,ctypes.POINTER(Blob)]
        fun.restype=ctypes.c_int
        ctypes.set_last_error(0)
        ok=fun(ctypes.byref(inblob),"BILD Wrestling session" if protect else None,None,None,None,1,ctypes.byref(out))
        if not ok:
            number=ctypes.get_last_error()
            raise IntegrationError("Windows-DPAPI: "+operation+" fehlgeschlagen (Win32-Code %d)."%number)
        if not out.pbData or not 1<=out.cbData<=MAX_SESSION_BYTES:
            raise IntegrationError("Windows-DPAPI: ungültiges Ergebnis bei der "+operation+".")
        return ctypes.string_at(out.pbData,out.cbData)
    except IntegrationError:
        raise
    except (OSError,ValueError,TypeError,AttributeError,ctypes.ArgumentError) as exc:
        # Exception messages may contain runtime data. Only the class is shown.
        number=getattr(exc,"winerror",None)
        code="; Win32-Code %d"%number if type(number) is int else ""
        raise IntegrationError("Windows-DPAPI: "+operation+" konnte nicht ausgeführt werden ("+type(exc).__name__+code+").") from None
    finally:
        if out.pbData and free is not None:
            if not protect and 0<out.cbData<=MAX_SESSION_BYTES:
                ctypes.memset(out.pbData,0,out.cbData)
            free(out.pbData)
        ctypes.memset(ctypes.addressof(arr),0,len(data))

COOKIE_FIELDS=("version","name","value","port","port_specified","domain","domain_specified","domain_initial_dot","path","path_specified","secure","expires","discard","comment","comment_url","rfc2109")

def cookies_to_data(jar):
    result=[]
    for c in jar:
        host=c.domain.lstrip(".")
        if c.is_expired() or not (host=="bild.de" or host.endswith(".bild.de")):
            continue
        row={key:getattr(c,key) for key in COOKIE_FIELDS}
        row["rest"]=dict(c._rest)
        result.append(row)
    return json.dumps(result,ensure_ascii=False).encode("utf-8")

def data_to_cookies(data):
    jar=http.cookiejar.CookieJar()
    try:
        cookies=json.loads(data)
    except (ValueError,TypeError,UnicodeError):
        raise IntegrationError("Sitzungsdiagnose: Entschlüsselung erfolgreich, aber das Cookie-Datenformat ist ungültig (JSON).") from None
    if not isinstance(cookies,list):
        raise IntegrationError("Sitzungsdiagnose: Ungültige Cookie-Liste.")
    for row in cookies:
        try:
            if not isinstance(row,dict): raise TypeError()
            values={k:row[k] for k in COOKIE_FIELDS}
            values["rest"]=row.get("rest",{})
            c=http.cookiejar.Cookie(**values)
            host=c.domain.lstrip(".")
            if (host=="bild.de" or host.endswith(".bild.de")) and not c.is_expired():
                jar.set_cookie(c)
        except (ValueError,KeyError,TypeError,AttributeError,OverflowError) as exc:
            raise IntegrationError("Sitzungsdiagnose: Ein gespeicherter Cookie kann nicht wiederhergestellt werden ("+type(exc).__name__+").") from None
    return jar

def session_path(profile):
    return os.path.join(profile,"bild_session.dpapi")

def _read_session_file(path):
    try:
        with open(path,"rb") as f: encrypted=f.read(MAX_SESSION_BYTES+1)
    except FileNotFoundError:
        raise IntegrationError("Bitte zuerst in Kodi bei BILDplus anmelden.") from None
    except OSError as exc:
        code=getattr(exc,"winerror",None)
        label="; Win32-Code %d"%code if type(code) is int else ""
        raise IntegrationError("Sitzungsdiagnose: Sitzungsdatei konnte nicht gelesen werden ("+type(exc).__name__+label+").") from None
    if not 1<=len(encrypted)<=MAX_SESSION_BYTES:
        raise IntegrationError("Sitzungsdiagnose: Verschlüsselte Sitzungsdatei hat eine ungültige Größe.")
    return _win_crypt(encrypted,False)

def save_session(profile,jar):
    os.makedirs(profile,exist_ok=True)
    data=cookies_to_data(jar)
    restored=data_to_cookies(data)
    if not len(restored):
        raise IntegrationError("BILDplus-Anmeldung bestätigt, aber keine speicherbaren Sitzungscookies erhalten.")
    encrypted=_win_crypt(data,True)
    p=session_path(profile)
    temp=p+".tmp"
    try:
        with open(temp,"wb") as f:
            f.write(encrypted)
            f.flush()
            os.fsync(f.fileno())
        # Prove the temporary file can be decrypted and reconstructed before
        # replacing the older session or reporting login success.
        recovered=_read_session_file(temp)
        if recovered!=data:
            raise IntegrationError("Sitzungsdiagnose: Gespeicherte Sitzungsdaten stimmen nach dem Entschlüsseln nicht überein.")
        if not len(data_to_cookies(recovered)):
            raise IntegrationError("Sitzungsdiagnose: Keine gültigen Sitzungscookies nach der Wiederherstellung.")
        os.replace(temp,p)
    except OSError as exc:
        raise IntegrationError("Sitzungsdiagnose: Windows konnte die verschlüsselte Sitzungsdatei nicht speichern ("+type(exc).__name__+").") from None
    finally:
        try: os.remove(temp)
        except OSError: pass

def load_session(profile):
    jar=data_to_cookies(_read_session_file(session_path(profile)))
    if not len(jar):
        raise IntegrationError("Sitzungsdiagnose: Die gespeicherten Cookies sind abgelaufen. Bitte erneut anmelden.")
    return jar

def delete_session(profile):
    for p in (session_path(profile),session_path(profile)+".tmp"):
        try: os.remove(p)
        except FileNotFoundError: pass

def fetch_authorized_page(jar,url,mobile=False):
    from . import catalog
    url=catalog.page_url(url)
    if not url: raise IntegrationError("Ungültige BILD-Folgenseite.")
    if mobile: url=url.replace("https://www.bild.de/","https://m.bild.de/",1)
    with request(jar,url,headers={"Accept":"text/html,application/xhtml+xml","Referer":"https://m.bild.de/" if mobile else "https://www.bild.de/"}) as r:
        raw=r.read(catalog.MAX_BYTES+1)
        if len(raw)>catalog.MAX_BYTES: raise IntegrationError("Die Folgenseite ist zu groß.")
        return raw.decode(r.headers.get_content_charset() or "utf-8",errors="replace")

def is_hls_source(url):
    p=urlsplit(url)
    return p.path.lower().endswith(".m3u8") or (p.hostname=="hds.ak.token.bild.de" and re.fullmatch(r"/[a-f0-9]{24},delivery=hls",p.path) is not None)

def official_media_sources(html, quality=1080, diagnostic=None):
    candidates = []
    from .catalog import MetadataParser,objects
    parser=MetadataParser()
    parser.feed(html)
    for data in parser.objects:
        for obj in objects(data):
            typ=obj.get("@type",[])
            typ=[typ] if isinstance(typ,str) else typ or []
            if "VideoObject" not in typ: continue
            url=obj.get("contentUrl")
            if not isinstance(url,str): continue
            try:
                p=urlsplit(url)
                if allowed_url(url,True) and p.hostname in MEDIA_HOSTS:
                    height = obj.get("height", 0)
                    try: height = int(height)
                    except (TypeError, ValueError): height = 0
                    candidates.append((url, height))
            except ValueError: pass
    # Also inspect provider-supplied player configuration in the authorized HTML.
    # Never construct signatures or derive URLs from unrelated media addresses.
    from html import unescape
    from html.parser import HTMLParser
    class PlayerData(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.values=[]
            self.scripts=0
        def handle_starttag(self, tag, attrs):
            if tag == "script": self.scripts += 1
            self.values.extend(v for k,v in attrs if v and (k.startswith("data-") or k in ("src","content","href")))
    player=PlayerData()
    player.feed(html)
    hls=[]
    for value in [html]+player.values:
        normalized=unescape(value)
        for _ in range(3):
            normalized=re.sub(r'\\u00(26|3[dD]|2[fF]|3[aA]|3[fF]|22|25)',lambda m:chr(int(m.group(1),16)),normalized).replace(r'\/', '/').replace(r'\\', '\\')
            normalized=unescape(normalized)
        for match in re.finditer(r'https://[^\s"\'<>\\]+', normalized):
            url=match.group(0)
            try:
                parts=urlsplit(url)
                if parts.hostname in MEDIA_HOSTS and allowed_url(url,True) and is_hls_source(url):
                    hls.append(url)
            except ValueError:
                continue
    if diagnostic is not None:
        diagnostic.update({"scripts":player.scripts,"attributes":len(player.values),"mp4":len(candidates),"hls_markers":html.lower().count('m3u8'),"player_markers":html.lower().count('bitmovin'),"html_size":len(html)})
    if not candidates and not hls:
        raise IntegrationError("Auf der Folgenseite steht keine unterstützte offizielle Video-Adresse.")
    def rank(item):
        url, height = item
        if height and height <= quality: return (2, height)
        if not height: return (1, 0)
        return (0, -height)
    return list(dict.fromkeys(hls + [url for url, height in sorted(candidates, key=rank, reverse=True)]))

def official_media_source(html):
    return official_media_sources(html)[0]
