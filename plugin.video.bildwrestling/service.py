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
    server=None
    worker=None
    state=None
    try:
        state=proxy.State(profile)
        server=proxy.LoopbackServer(state)
        proxy.atomic_json(proxy.service_path(profile),state.descriptor(server.server_address[1]))
        worker=threading.Thread(target=server.serve_forever,daemon=True)
        worker.start()
        while not monitor.waitForAbort(1):
            pass
    except Exception:
        xbmc.log("[BILD Wrestling] Lokaler Wiedergabedienst konnte nicht starten.",xbmc.LOGERROR)
    finally:
        if server:
            if worker and worker.is_alive(): server.shutdown()
            server.server_close()
        # An old service stopping must not remove a newer service descriptor.
        try:
            info=proxy.read_json(proxy.service_path(profile),{})
            if state is not None and isinstance(info,dict) and info.get("instance")==state.instance:
                os.remove(proxy.service_path(profile))
        except OSError: pass
