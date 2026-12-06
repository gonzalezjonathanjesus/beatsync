"""Vidrio nativo de macOS para la ventana de BeatSync, con las APIs oficiales de Apple.

El fondo es un NSVisualEffectView en modo "detrás de la ventana" con el material HUD (oscuro y
translúcido): deja ver el escritorio y las ventanas de atrás desenfocados. Es el mismo recurso que usa
macOS 26 (Tahoe) para que las ventanas dejen ver lo de atrás.

Probado en un MacBook Pro con Tahoe 26.3: NSGlassEffectView (Liquid Glass) NO sirve como fondo de
ventana: refracta lo que hay DENTRO de la ventana (es para controles que flotan sobre el contenido), así
que detrás de la página quedaba negro. Y el material "fondo de ventana" (21) es casi opaco. Se puede
volver a probar Liquid Glass con BEATSYNC_MAC_GLASS=1, y otro material con BEATSYNC_GLASS_MATERIAL=n.

La barra de título se vuelve transparente y el vidrio la cubre (fullSizeContentView), con los
botones de cerrar/minimizar/zoom flotando arriba a la izquierda como en las apps de Apple.

Todo lo de AppKit corre en el hilo principal (si se llama desde otro hilo, AppKit lo ignora: por eso
antes la ventana quedaba en modo claro, gris y sin contraste). Si algo falla, la ventana queda como
estaba y la interfaz usa su fondo propio.

"""
from __future__ import annotations

import os
import threading

TITLEBAR_H = 28                  # alto de la barra de título transparente (pt)
NS_WINDOW_BELOW = -1             # NSWindowBelow
NS_FULL_SIZE_CONTENT = 1 << 15   # NSWindowStyleMaskFullSizeContentView
NS_TITLE_HIDDEN = 1              # NSWindowTitleHidden
NS_VIEW_SIZABLE = 2 | 16         # NSViewWidthSizable | NSViewHeightSizable
MAT_UNDER_WINDOW = 21            # NSVisualEffectMaterialUnderWindowBackground (casi opaco: no se usa)
MAT_HUD = 13                     # NSVisualEffectMaterialHUDWindow: oscuro y translúcido
BLEND_BEHIND_WINDOW = 0          # NSVisualEffectBlendingModeBehindWindow
STATE_ACTIVE = 1                 # NSVisualEffectStateActive (también con la ventana sin foco)
GLASS_REGULAR = 0                # NSGlassEffectViewStyleRegular (el "clear" deja casi sin contraste)

NS_WINDOW_ABOVE = 1              # NSWindowAbove
NS_VIEW_MIN_Y_MARGIN = 8         # NSViewMinYMargin: queda pegada arriba al cambiar el alto

last = {"material": None, "error": None}
_drag_cls = None


def _drag_strip_class():
    """Franja invisible sobre la página, a la altura de la barra de título: la página web se come los
    clics, así que esta vista le pasa el arrastre (y el doble clic) a la ventana, como la barra de título."""
    global _drag_cls
    if _drag_cls is None:
        import AppKit  # type: ignore

        class BeatSyncDragStrip(AppKit.NSView):
            def mouseDownCanMoveWindow(self):
                return True

            def acceptsFirstMouse_(self, event):
                return True

            def mouseDown_(self, event):
                win = self.window()
                if event.clickCount() == 2:      # lo que el usuario eligió en Escritorio y Dock
                    action = AppKit.NSUserDefaults.standardUserDefaults().stringForKey_("AppleActionOnDoubleClick")
                    if action == "Minimize":
                        win.performMiniaturize_(None)
                    elif action != "None":
                        win.performZoom_(None)
                    return
                win.performWindowDragWithEvent_(event)

        _drag_cls = BeatSyncDragStrip
    return _drag_cls


def _find_webview(view):
    wk = _cls("WKWebView")
    if (wk is not None and view.isKindOfClass_(wk)) or "WKWebView" in type(view).__name__:
        return view
    for sub in view.subviews():
        found = _find_webview(sub)
        if found is not None:
            return found
    return None


def _cls(name):
    import objc  # type: ignore
    try:
        return objc.lookUpClass(name)
    except objc.nosuchclass_error:
        return None


def _install(title: str) -> bool:
    import AppKit  # type: ignore

    app = AppKit.NSApplication.sharedApplication()
    win = next((w for w in app.windows() if w.title() == title), None) or app.mainWindow()
    if win is None:
        raise LookupError("no encontré la ventana")
    content = win.contentView()
    web = _find_webview(content)
    if web is None:
        raise LookupError("no encontré la vista web")

    # ventana oscura, sin fondo propio y con la barra de título integrada al vidrio
    win.setAppearance_(AppKit.NSAppearance.appearanceNamed_("NSAppearanceNameDarkAqua"))
    win.setOpaque_(False)
    win.setBackgroundColor_(AppKit.NSColor.clearColor())
    win.setHasShadow_(True)
    win.setTitlebarAppearsTransparent_(True)
    win.setTitleVisibility_(NS_TITLE_HIDDEN)
    win.setStyleMask_(win.styleMask() | NS_FULL_SIZE_CONTENT)
    web.setValue_forKey_(False, "drawsBackground")       # la página deja ver lo de atrás

    # si la vista web es el contentView, se la mete en un contenedor para poner el vidrio debajo
    if web is content:
        frame = content.frame()
        container = AppKit.NSView.alloc().initWithFrame_(frame)
        win.setContentView_(container)
        web.setFrame_(container.bounds())
        web.setAutoresizingMask_(NS_VIEW_SIZABLE)
        container.addSubview_(web)
        win.makeFirstResponder_(web)
        content = container
    else:   # si pywebview ya había puesto un efecto, se saca (este lo reemplaza)
        for sub in list(content.subviews()):
            if sub is not web and "VisualEffect" in str(sub.className()):
                sub.removeFromSuperview()

    bounds = content.bounds()
    glass_cls = _cls("NSGlassEffectView") if os.environ.get("BEATSYNC_MAC_GLASS") == "1" else None
    if glass_cls is not None:
        fx = glass_cls.alloc().initWithFrame_(bounds)
        try:
            fx.setStyle_(int(os.environ.get("BEATSYNC_GLASS_STYLE", GLASS_REGULAR)))
        except Exception:
            pass
        tint = float(os.environ.get("BEATSYNC_GLASS_TINT", "0.35"))
        if tint > 0:
            try:   # un tinte oscuro leve: el texto blanco se lee aunque atrás haya algo claro
                fx.setTintColor_(AppKit.NSColor.colorWithCalibratedWhite_alpha_(0.0, tint))
            except Exception:
                pass
        last["material"] = "liquid-glass"
    else:
        fx = AppKit.NSVisualEffectView.alloc().initWithFrame_(bounds)
        fx.setMaterial_(int(os.environ.get("BEATSYNC_GLASS_MATERIAL", MAT_HUD)))
        fx.setBlendingMode_(BLEND_BEHIND_WINDOW)
        fx.setState_(STATE_ACTIVE)
        fx.setAppearance_(AppKit.NSAppearance.appearanceNamed_("NSAppearanceNameDarkAqua"))
        last["material"] = "vibrancy"
    fx.setAutoresizingMask_(NS_VIEW_SIZABLE)
    content.addSubview_positioned_relativeTo_(fx, NS_WINDOW_BELOW, web)

    # arrastrar la ventana desde arriba (la barra de título ahora está debajo de la página)
    bar_h = max(TITLEBAR_H, win.frame().size.height - win.contentLayoutRect().size.height)
    strip = _drag_strip_class().alloc().initWithFrame_(
        AppKit.NSMakeRect(0, bounds.size.height - bar_h, bounds.size.width, bar_h))
    strip.setAutoresizingMask_(2 | NS_VIEW_MIN_Y_MARGIN)      # ancho variable, pegada arriba
    content.addSubview_positioned_relativeTo_(strip, NS_WINDOW_ABOVE, web)
    if os.environ.get("BEATSYNC_DEBUG_GLASS"):
        _dump(win)
    return True


def _dump(win):
    """Diagnóstico (BEATSYNC_DEBUG_GLASS=1): la ventana y sus vistas, para ver qué pinta qué."""
    def walk(v, depth=0):
        f = v.frame()
        extra = ""
        try:
            extra = f" opaque={bool(v.isOpaque())}"
        except Exception:
            pass
        print("  " * depth + f"{v.className()} ({f.origin.x:.0f},{f.origin.y:.0f} {f.size.width:.0f}x{f.size.height:.0f}){extra}")
        if depth < 3:
            for s in v.subviews():
                walk(s, depth + 1)
    print(f"[glass] window opaque={bool(win.isOpaque())} bg={win.backgroundColor()} mask={win.styleMask()} "
          f"appearance={win.appearance().name() if win.appearance() else None}")
    walk(win.contentView())
    try:
        walk(win.contentView().superview())   # el marco de la ventana (barra de título)
    except Exception:
        pass


def _install_on_main(title: str, timeout: float) -> tuple[bool, Exception | None]:
    from PyObjCTools import AppHelper  # type: ignore

    done = threading.Event()
    result: dict = {"ok": False, "exc": None}

    def work():
        try:
            result["ok"] = _install(title)
        except Exception as e:  # noqa: BLE001
            result["exc"] = e
        finally:
            done.set()

    AppHelper.callAfter(work)
    if not done.wait(timeout):
        return False, TimeoutError("el hilo principal no respondió")
    return result["ok"], result["exc"]


def apply(title: str, wait_s: float = 10.0) -> bool:
    """Pone el vidrio. Se puede llamar desde cualquier hilo: el trabajo se hace en el principal.
    pywebview llama a la función de inicio antes de que la ventana exista: se reintenta hasta que aparece."""
    import time
    deadline = time.time() + wait_s
    while True:
        ok, exc = _install_on_main(title, 5.0)
        if ok:
            last["error"] = None
            return True
        if isinstance(exc, LookupError) and time.time() < deadline:   # la ventana todavía no está
            time.sleep(0.2)
            continue
        last["material"] = None
        last["error"] = f"{type(exc).__name__}: {exc}" if exc else "desconocido"
        print("BeatSync: sin vidrio en Mac:", last["error"])
        return False
