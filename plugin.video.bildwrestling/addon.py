"""Kodi 21 and 22 front end for the public BILD wrestling catalogue."""
import json
import os
import re
import sys
import time
import http.cookiejar
from urllib.parse import parse_qs, urlencode
from urllib.request import build_opener, ProxyHandler, Request
from urllib.error import HTTPError

import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin
import xbmcvfs

from resources.lib import catalog as cat
from resources.lib import auth, proxy

ADDON = xbmcaddon.Addon()
NAME = ADDON.getAddonInfo("name")
ROOT = xbmcvfs.translatePath(ADDON.getAddonInfo("path"))
PROFILE = xbmcvfs.translatePath(ADDON.getAddonInfo("profile"))
BASE = sys.argv[0]
HANDLE = int(sys.argv[1])
ICON = os.path.join(ROOT, "icon.png")
FANART = os.path.join(ROOT, "fanart.jpg")
CACHE = os.path.join(PROFILE, "catalogue.json")
CACHE_TTL = 600
DIALOG = xbmcgui.Dialog()

def route(**kwargs):
    return BASE + "?" + urlencode(kwargs)

def media(name):
    return os.path.join(ROOT, "resources", "media", name + ".png")

def add(label, mode, art=None, plot="", video=None, **args):
    item = xbmcgui.ListItem(label=label)
    item.setArt({"thumb": art or ICON, "icon": art or ICON, "fanart": FANART})
    info = item.getVideoInfoTag()
    info.setTitle(label)
    if plot:
        info.setPlot(plot)
    if video:
        info.setTitle(video["title"])
        info.setTvShowTitle(cat.SHOWS[video["show"]])
        info.setMediaType("episode")
        if video.get("duration"):
            info.setDuration(int(video["duration"]))
        if video.get("date"):
            info.setPremiered(video["date"])
        item.setProperty("IsPlayable", "true")
    xbmcplugin.addDirectoryItem(HANDLE, route(mode=mode, **args), item, isFolder=(video is None))

def finish(success=True):
    xbmcplugin.endOfDirectory(HANDLE, succeeded=success, cacheToDisc=False)

def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default

def write_json(path, data):
    try:
        os.makedirs(PROFILE, exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, path)
    except OSError:
        xbmc.log("[BILD Wrestling] Konnte lokale Daten nicht speichern.", xbmc.LOGWARNING)

def get_catalogue(refresh=False):
    cached = read_json(CACHE, {})
    if not isinstance(cached, dict):
        cached = {}
    if not refresh and cached.get("items") and time.time() - cached.get("timestamp", 0) < CACHE_TTL:
        return cached["items"], False
    try:
        html = cat.fetch(cat.HOME)
        items = cat.parse_teasers(html)
        if not items:
            raise ValueError("Keine Folgen gefunden")
        write_json(CACHE, {"timestamp": time.time(), "items": items})
        return items, False
    except Exception as exc:
        xbmc.log("[BILD Wrestling] Katalogabruf fehlgeschlagen: " + type(exc).__name__, xbmc.LOGWARNING)
        if cached.get("items"):
            return cached["items"], True
        raise

def folder_menu():
    xbmcplugin.setContent(HANDLE, "files")
    xbmcplugin.addSortMethod(HANDLE, xbmcplugin.SORT_METHOD_UNSORTED)

def main():
    folder_menu()
    for show, label in cat.SHOWS.items():
        add(label, "show", media(show), show=show)
    add("Alle aktuellen Folgen", "all", media("all"))
    add("Konto & Einstellungen", "account_menu", media("account"))
    finish()

def get_selected(show, refresh=False):
    all_items, stale = get_catalogue(refresh)
    selected = [v for v in all_items if show == "all" or v["show"] == show]
    if stale:
        DIALOG.notification(NAME, "BILD nicht erreichbar – letzter Katalog wird angezeigt.", xbmcgui.NOTIFICATION_WARNING, 5000)
    return selected, stale

def episode_rows(items, mixed=False):
    xbmcplugin.setContent(HANDLE, "videos")
    for item in cat.sort_items(items):
        if item.get("duration") and item["duration"] < 25*60:
            continue
        date = item.get("date", "")
        date_label = ""
        if date:
            y,m,d = date.split("-")
            date_label = d+"."+m+"."+y+" · "
        mark = " [BILDplus]" if item.get("premium") else ""
        label = date_label + item["title"] + mark
        plot = item.get("description", "") or ("BILDplus-Abonnement erforderlich." if item.get("premium") else "")
        add(label, "play", item.get("thumb") or media(item["show"]), plot, video=item, url=item["url"])

def list_show(show, refresh=False):
    if show != "all" and show not in cat.SHOWS:
        return finish(False)
    try:
        items, stale = get_selected(show, refresh)
    except Exception:
        DIALOG.ok(NAME, "Die BILD-Seite konnte nicht geladen werden. Prüfe deine Internetverbindung und wähle „Erneut versuchen“.")
        add("Erneut versuchen", "refresh", media("network"), show=show)
        finish()
        return
    if not items:
        DIALOG.notification(NAME, "Keine Folgen dieser Sendung im aktuellen Katalog gefunden.", xbmcgui.NOTIFICATION_INFO, 5000)
    # Publication dates for location-only titles, durations and better thumbnails
    # are public metadata on the official episode pages.
    if items and not stale:
        # Retrieve public metadata for the chosen category, not media streams.
        # Save successful checks inside the ten-minute catalogue cache.
        missing = [v for v in items if not v.get("metadata_checked")]
        if missing:
            enriched = {v["url"]: v for v in cat.enrich(missing)}
            items = [enriched.get(v["url"], v) for v in items]
            saved = read_json(CACHE, {})
            if isinstance(saved, dict) and saved.get("items"):
                saved["items"] = [enriched.get(v["url"], v) for v in saved["items"]]
                write_json(CACHE, saved)
    episode_rows(items, mixed=show == "all")
    if show != "all":
        add("Ältere Folgen suchen", "archive", media(show),
            "Durchsucht die von BILD verlinkten Video-Empfehlungen nach weiteren Folgen dieser Sendung.", show=show)
    add("Aktualisieren", "refresh", media("network"), show=show)
    finish()

def archive_show(show):
    if show not in cat.SHOWS:
        return finish(False)
    try:
        items, stale = get_selected(show)
    except Exception:
        DIALOG.ok(NAME, "Der Katalog konnte nicht geladen werden.")
        return finish(False)
    if not items:
        DIALOG.ok(NAME, "Keine Ausgangsfolgen für die Suche gefunden.")
        return finish(False)
    progress = xbmcgui.DialogProgress()
    progress.create(NAME, "Weitere Folgen auf BILD.de suchen …")
    try:
        def update(count, total):
            progress.update(min(100, int(count*100/total)), "Offizielle Folgenseiten geprüft: %d von höchstens %d" % (count, total))
        found, errors = cat.archive(items, show, max_pages=20, cancel=progress.iscanceled, progress=update)
        canceled = progress.iscanceled()
    finally:
        progress.close()
    if canceled or errors:
        DIALOG.notification(NAME, "Teilergebnis: Suche abgebrochen oder einzelne Seiten nicht erreichbar.", xbmcgui.NOTIFICATION_WARNING, 5000)
    else:
        DIALOG.notification(NAME, "%d verlinkte Folgen gefunden." % len(found), xbmcgui.NOTIFICATION_INFO, 4000)
    episode_rows(found)
    finish()

def windows():
    return xbmc.getCondVisibility("System.Platform.Windows")

def portable_account(operation,body=None):
    _,instance=service_info()
    return proxy.session_rpc(PROFILE,operation,instance,body)

def has_account():
    if windows(): return os.path.isfile(auth.session_path(PROFILE))
    return portable_account("has").get("signed_in") is True

def login_local(reauth=False):
    if not windows():
        try: service_info()
        except auth.IntegrationError as exc:
            DIALOG.ok(NAME,str(exc)); return False
    storage=("Nur die bestätigten Sitzungs-Cookies werden verschlüsselt für deinen Windows-Benutzer gespeichert. " if windows() else
        "Die bestätigten Sitzungscookies werden unverschlüsselt im lokalen Kodi-Profil gespeichert. Nur auf einem vertrauenswürdigen Gerät verwenden. ")
    heading="BILDplus – Sitzung abgelehnt (HTTP 401)" if reauth else "BILDplus – experimenteller Login"
    question="Jetzt erneut anmelden?" if reauth else "Jetzt anmelden?"
    if not DIALOG.yesno(heading,
            "Die Anmeldung erfolgt per HTTPS direkt bei myPass. Das Passwort wird nicht gespeichert. "+storage+
            question,nolabel="Abbrechen",yeslabel="Anmelden"):
        return False
    jar=http.cookiejar.CookieJar()
    try:
        # First confirm the real server supplied an expected login form.
        flow=auth.new_login_flow(jar)
    except auth.IntegrationError as exc:
        DIALOG.ok(NAME,str(exc)); return False
    except HTTPError as exc:
        message=auth.provider_error(exc,"Anmeldeformular")
        DIALOG.ok(NAME,message); return False
    except Exception:
        DIALOG.ok(NAME,"myPass ist gerade nicht erreichbar. Prüfe deine Internetverbindung und versuche es später erneut."); return False
    if not DIALOG.yesno("BILDplus – Bedingungen zur Anmeldung",
            "Für den regulären myPass-Login gelten die BILD-Bezahlangebote AGB und die BILD-Bezahlangebote Datenschutzerklärung. "
            "AGB: https://www.bild.de/corporate-site/agb/bild-de/artikel-agb-2952414.bild.html | Datenschutz: https://bilddse.de/ "
            "Bestätigst du die BILD-Bedingungen für diesen Anmeldevorgang?",
            nolabel="Abbrechen",yeslabel="Bestätigen"):
        return False
    identifier=DIALOG.input("BILDplus – E-Mail-Adresse",type=xbmcgui.INPUT_ALPHANUM)
    if not identifier: return False
    password=DIALOG.input("BILDplus – Passwort (wird nicht gespeichert)",type=xbmcgui.INPUT_ALPHANUM,option=xbmcgui.ALPHANUM_HIDE_INPUT)
    if not password: return False
    busy=xbmcgui.DialogProgressBG()
    busy.create(NAME,"BILDplus-Anmeldung und Aboberechtigung prüfen …")
    def verification_prompt(step):
        if step=="send":
            return DIALOG.yesno("BILDplus – E-Mail bestätigen",
                "myPass möchte deine E-Mail-Adresse bestätigen. Soll der offizielle Anmeldedienst einen Bestätigungscode an deine eingegebene Adresse senden?",
                nolabel="Abbrechen",yeslabel="Code senden")
        if step=="code":
            return DIALOG.input("BILDplus – E-Mail-Bestätigungscode eingeben",type=xbmcgui.INPUT_ALPHANUM,option=xbmcgui.ALPHANUM_HIDE_INPUT)
        return None
    try:
        auth.login(jar,flow,identifier.strip(),password,approved=True,verification_prompt=verification_prompt)
        if windows():
            auth.save_session(PROFILE,jar)
            proxy.clear_tickets(PROFILE)
        else:
            portable_account("install",auth.cookies_to_data(jar))
    except auth.IntegrationError as exc:
        busy.close()
        DIALOG.ok(NAME,str(exc)); return False
    except HTTPError as exc:
        busy.close()
        message=auth.provider_error(exc)
        DIALOG.ok(NAME,message); return False
    except Exception:
        busy.close()
        DIALOG.ok(NAME,"Die Anmeldung konnte nicht abgeschlossen werden. Bitte versuche es später erneut."); return False
    finally:
        password=None
        identifier=None
    busy.close()
    message=("BILDplus-Sitzung bestätigt, verschlüsselt gespeichert und lokal erneut gelesen." if windows() else
        "BILDplus-Sitzung bestätigt und lokal gespeichert.")
    DIALOG.ok(NAME,message)
    return True

def account_menu():
    folder_menu()
    add("BILDplus anmelden", "login", media("account"))
    add("Anmeldestatus prüfen", "account_status", media("account"))
    add("Abmelden", "logout", media("account"), "Entfernt nur die gespeicherte Anmeldung auf diesem Gerät.")
    add("Videoqualität", "quality", media("settings"))
    finish()

def account_status():
    busy=xbmcgui.DialogProgressBG()
    busy.create(NAME,"BILDplus-Berechtigung prüfen …")
    rejected=False
    try:
        if windows():
            jar=auth.load_session(PROFILE)
            auth.verify_subscription(jar)
        elif portable_account("status").get("signed_in") is not True:
            raise auth.IntegrationError("Keine aktive BILDplus-Sitzung. Bitte erneut anmelden.")
        message="BILDplus-Sitzung und Aboberechtigung bestätigt."
    except auth.SessionRejected:
        rejected=True
    except auth.IntegrationError as exc:
        message=str(exc)
    except Exception:
        message="BILD-Kontodienst nicht erreichbar."
    finally:
        busy.close()
    if rejected:
        login_local(reauth=True)
    else:
        DIALOG.ok(NAME,message)
    finish(False)

def local_logout():
    if DIALOG.yesno(NAME,"Die lokale BILDplus-Sitzung entfernen? Du musst dich anschließend erneut anmelden."):
        try:
            if windows():
                auth.delete_session(PROFILE)
                proxy.clear_tickets(PROFILE)
            else: portable_account("logout")
            DIALOG.ok(NAME,"Lokale Sitzung entfernt. Die Anmeldung auf anderen Geräten bleibt unverändert.")
        except (auth.IntegrationError,OSError) as exc:
            DIALOG.ok(NAME,str(exc) if isinstance(exc,auth.IntegrationError) else "Lokale Sitzung konnte nicht entfernt werden.")
    finish(False)

def local_json(url,timeout):
    # Explicitly disable system proxies for the loopback transport.
    o=build_opener(ProxyHandler({}))
    try:
        with o.open(Request(url,headers={"Accept":"application/json"}),timeout=timeout) as r:
            return auth.json_response(r)
    except HTTPError as exc:
        try: return auth.json_response(exc)
        except Exception: return {"ok":False,"message":"Lokaler Dienst antwortet mit HTTP %d."%exc.code}

def service_info():
    info=proxy.read_json(proxy.service_path(PROFILE),{})
    if not isinstance(info,dict):
        raise auth.IntegrationError("Lokaler Wiedergabedienst nicht bereit. Kodi vollständig neu starten.")
    port=info.get("port"); instance=info.get("instance")
    if type(port) is not int or not 1<=port<=65535 or not isinstance(instance,str) or not re.fullmatch(r"[a-f0-9]{32}",instance):
        raise auth.IntegrationError("Lokaler Wiedergabedienst nicht bereit. Kodi vollständig neu starten.")
    base="http://127.0.0.1:"+str(port)
    try: health=local_json(base+"/health",3)
    except Exception: raise auth.IntegrationError("Lokaler Wiedergabedienst nicht erreichbar. Kodi vollständig neu starten.")
    if not health.get("ok") or health.get("instance")!=instance:
        raise auth.IntegrationError("Lokaler Wiedergabedienst konnte nicht bestätigt werden. Kodi neu starten.")
    if health.get("version")!=proxy.SERVICE_VERSION:
        raise auth.IntegrationError("Der alte Wiedergabedienst läuft noch. Kodi vollständig beenden und neu starten.")
    return base,instance

def checked_source(url):
    busy=xbmcgui.DialogProgressBG()
    busy.create(NAME,"Autorisierte BILDplus-Videoquelle wird geprüft …")
    try:
        base,instance=service_info()
        token=proxy.create_ticket(PROFILE,instance,url,video_quality())
        result=local_json(base+"/check/"+token,65)
        if result.get("ok") is not True:
            if result.get("reason")=="reauth":
                raise auth.SessionRejected()
            raise auth.IntegrationError(result.get("message") or "BILD hat die Videoquelle nicht freigegeben.")
        return base,token,result.get("mime")
    finally:
        busy.close()

def play_native(url):
    result_item=xbmcgui.ListItem()
    success=False
    try:
        stored=has_account()
        if not stored and not login_local():
            return
        try:
            base,token,mime=checked_source(url)
        except auth.SessionRejected:
            # Ask at most once per episode. Login clears old tickets, so the
            # second check must use a new ticket, even for the same episode.
            if not stored: raise
            if not login_local(reauth=True): return
            base,token,mime=checked_source(url)
        extensions={"video/mp4":".mp4","video/webm":".webm",proxy.HLS_MIME:".m3u8"}
        if mime not in extensions:
            raise auth.IntegrationError("Nicht unterstütztes Videoformat.")
        result_item=xbmcgui.ListItem(path=base+"/video/"+token+extensions[mime])
        result_item.setMimeType(mime)
        result_item.setContentLookup(False)
        result_item.setProperty("IsPlayable","true")
        if mime==proxy.HLS_MIME and xbmc.getCondVisibility("System.HasAddon(inputstream.adaptive)"):
            result_item.setProperty("inputstream","inputstream.adaptive")
            result_item.setProperty("inputstream.adaptive.manifest_type","hls")
        success=True
    except auth.IntegrationError as exc:
        DIALOG.ok(NAME,str(exc))
    except Exception:
        DIALOG.ok(NAME,"Die Videoquelle oder der lokale Dienst ist nicht erreichbar. Prüfe deine Internetverbindung und starte Kodi bei Bedarf neu.")
    finally:
        xbmcplugin.setResolvedUrl(HANDLE,success,result_item)

def video_quality():
    value=proxy.read_json(os.path.join(PROFILE,"quality.json"),1080)
    return value if value in (720,1080,2160) else 1080

def choose_quality():
    values=[2160,720,1080]
    choice=DIALOG.select("Videoqualität",["Automatisch (bis 2160p)","720p bevorzugen","1080p bevorzugen"],preselect=values.index(video_quality()))
    if choice>=0: proxy.atomic_json(os.path.join(PROFILE,"quality.json"),values[choice])
    finish(False)

def dispatch():
    p={k:v[0] for k,v in parse_qs(sys.argv[2].lstrip("?") if len(sys.argv)>2 else "").items()}
    mode=p.get("mode","")
    if mode=="show": list_show(p.get("show",""))
    elif mode=="all": list_show("all")
    elif mode=="refresh": list_show(p.get("show","all"),True)
    elif mode=="archive": archive_show(p.get("show",""))
    elif mode=="play": play_native(p.get("url",""))
    elif mode=="account_menu": account_menu()
    elif mode=="login": login_local(); finish(False)
    elif mode=="logout": local_logout()
    elif mode=="account_status": account_status()
    elif mode=="quality": choose_quality()
    else: main()

if __name__=="__main__":
    try: dispatch()
    except Exception:
        xbmc.log("[BILD Wrestling] Unerwarteter Fehler in der nativen Testversion.",xbmc.LOGERROR)
        DIALOG.ok(NAME,"Unerwarteter Fehler. Keine externe Browser-Wiedergabe gestartet.")
        finish(False)
