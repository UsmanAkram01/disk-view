"""The app window (pywebview on Windows' own WebView2)."""
import logging

from .store import data_dir

TITLE = "Disk View"
WEBVIEW2_MISSING = ("Disk View needs the Microsoft Edge WebView2 Runtime, which is missing on this PC.\n\n"
                    "Install it (free) from https://go.microsoft.com/fwlink/p/?LinkId=2124703 and start Disk View again.")


# The page itself may not connect to anything (see the policy in index.html). These keep the engine that draws it off the
# network too: every name lookup fails, everything else is sent to a port on this PC where nothing listens.
OFFLINE = ('--host-resolver-rules="MAP * ~NOTFOUND" --proxy-server=127.0.0.1:9 --proxy-bypass-list=<-loopback> '
           "--disable-background-networking --disable-component-update --disable-domain-reliability --disable-sync --no-pings "
           "--dns-prefetch-disable --disable-quic --disable-breakpad --force-webrtc-ip-handling-policy=disable_non_proxied_udp")


def save_memory(w):
    """Minimised: ask the engine that draws the page to give memory back. Open again: back to normal. The page keeps running."""
    try:
        from Microsoft.Web.WebView2.Core import CoreWebView2MemoryUsageTargetLevel as Level
        from System import Action
        from System.Windows.Forms import FormWindowState
        form = w.native

        def settle():  # looks at the window as it is now, so a quick minimise and restore can't end up the wrong way round
            try:
                small = form.WindowState == FormWindowState.Minimized
                form.browser.webview.CoreWebView2.MemoryUsageTargetLevel = Level.Low if small else Level.Normal
            except Exception:  # noqa: BLE001 - an older engine can't do this; everything else works without it
                logging.getLogger("diskview").info("memory saving isn't available", exc_info=True)
        form.BeginInvoke(Action(settle))
    except Exception:  # noqa: BLE001 - e.g. the window is closing
        logging.getLogger("diskview").info("memory saving isn't available", exc_info=True)


def run_window(engine, folder=None, **window):
    """Show the window and wait until it is closed."""
    import os

    import webview
    from webview.platforms import winforms

    from .backend import UI_URL, Bridge
    if winforms.renderer != "edgechromium":  # pywebview would quietly use the old Internet Explorer engine
        raise RuntimeError(WEBVIEW2_MISSING)
    os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = OFFLINE
    w = None
    bridge = Bridge(engine, lambda: w.get_current_url() if w else None)
    size = {"width": 1500, "height": 940, "min_size": (980, 640)} | window
    w = webview.create_window(TITLE, UI_URL, js_api=bridge, background_color="#060817", **size)
    for change in (w.events.minimized, w.events.restored, w.events.maximized):
        change += lambda: save_memory(w)
    webview.start(gui="edgechromium", private_mode=False, storage_path=os.path.join(folder or data_dir(), "webview"))
