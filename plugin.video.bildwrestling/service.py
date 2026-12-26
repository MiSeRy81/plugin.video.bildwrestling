"""Kodi service: keep the loopback transport alive while the native player runs."""
import os
import threading
import xbmc
import xbmcaddon
import xbmcvfs
from resources.lib import proxy

if __name__=="__main__":
    monitor=xbmc.Monitor()
    profile=xbmcvfs.translatePath(xbmcaddon.Addon().getAddonInfo("profile"))
    if not xbmc.getCondVisibility("System.Platform.Windows"):
        xbmc.log("[BILD Wrestling] Nativer Wiedergabedienst nur für Windows.",xbmc.LOGINFO)
    else:
        server=None
        worker=None
        try:
            state=proxy.State(profile)
            server=proxy.LoopbackServer(state)
            proxy.atomic_json(proxy.service_path(profile),{"port":server.server_address[1],"instance":state.instance})
            worker=threading.Thread(target=server.serve_forever,daemon=True)
            worker.start()
            while not monitor.waitForAbort(1):
                pass
        except Exception:
            xbmc.log("[BILD Wrestling] Lokaler Wiedergabedienst konnte nicht starten.",xbmc.LOGERROR)
        finally:
            if server:
                if worker: server.shutdown()
                server.server_close()
            try: os.remove(proxy.service_path(profile))
            except OSError: pass
