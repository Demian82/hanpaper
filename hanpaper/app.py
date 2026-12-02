"""Hanpaper (한페이퍼) desktop app: the local server in a native window
(Edge WebView2 on Windows, WKWebView on macOS, WebKitGTK or Qt WebEngine on Linux).

  python hanpaper/app.py                 from source
  Hanpaper.exe / Hanpaper.app / Hanpaper installed

One instance per user: starting it again brings the open window to the front.
"""
import json
import os
import pathlib
import subprocess
import sys
import threading
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import paths  # noqa: E402

RUNNING = os.path.join(paths.DATA, "running.json")
WINSTATE = os.path.join(paths.DATA, "window.json")


def _already_running():
    """Ask a running copy (if any) to show itself. True when it answered."""
    try:
        info = json.load(open(RUNNING, encoding="utf-8"))
        req = urllib.request.Request(f"http://127.0.0.1:{info['port']}/api/focus", b"{}",
                                     {"Content-Type": "application/json", "X-PB-Token": info["token"]})
        urllib.request.urlopen(req, timeout=2)
        return True
    except Exception:  # noqa: BLE001  no running copy (or a stale file)
        return False


def _hwnd():
    import ctypes
    from ctypes import wintypes
    u32, me, found = ctypes.windll.user32, os.getpid(), []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(h, _):
        pid = wintypes.DWORD()
        u32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value == me and u32.IsWindowVisible(h) and u32.GetWindowTextLengthW(h):
            found.append(h)
        return True
    u32.EnumWindows(each, 0)
    return found[0] if found else None


def _caption(dark, color):
    """Windows 11: title bar in the app's colour so frame and page read as one surface."""
    if not paths.WIN:
        return
    try:
        import ctypes
        hwnd = _hwnd()
        if not hwnd:
            return
        dwm = ctypes.windll.dwmapi
        v = ctypes.c_int(1 if dark else 0)
        dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(v), 4)
        if color and color.startswith("#") and len(color) == 7:
            r, g, b = int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)
            c = ctypes.c_int(r | (g << 8) | (b << 16))
            dwm.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(c), 4)
            t = ctypes.c_int(0xF0F0F0 if dark else 0x1F1F1F)
            dwm.DwmSetWindowAttribute(hwnd, 36, ctypes.byref(t), 4)
    except Exception:  # noqa: BLE001
        pass


def _linux_dark():
    """Detect system dark theme on Linux (xdg-desktop-portal -> gsettings -> GTK_THEME)."""
    try:
        r = subprocess.run(
            ["gdbus", "call", "--session", "--dest", "org.freedesktop.portal.Desktop",
             "--object-path", "/org/freedesktop/portal/desktop",
             "--method", "org.freedesktop.portal.Settings.Read",
             "org.freedesktop.appearance", "color-scheme"],
            capture_output=True, text=True, timeout=1)
        if r.returncode == 0:
            if "uint32 1" in r.stdout:
                return True
            if "uint32 2" in r.stdout:
                return False
    except Exception:  # noqa: BLE001
        pass
    try:
        r = subprocess.run(["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"],
                           capture_output=True, text=True, timeout=1)
        if r.returncode == 0 and r.stdout.strip():
            return "dark" in r.stdout.lower()
    except Exception:  # noqa: BLE001
        pass
    try:
        r = subprocess.run(["gsettings", "get", "org.gnome.desktop.interface", "gtk-theme"],
                           capture_output=True, text=True, timeout=1)
        if r.returncode == 0 and "dark" in r.stdout.lower():
            return True
    except Exception:  # noqa: BLE001
        pass
    return "dark" in os.environ.get("GTK_THEME", "").lower()


def _system_dark():
    if paths.WIN:
        try:
            import winreg
            k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
            return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
        except OSError:
            return False
    if paths.MAC:
        try:
            r = subprocess.run(["defaults", "read", "-g", "AppleInterfaceStyle"], capture_output=True, text=True, timeout=2)
            return "Dark" in r.stdout
        except Exception:  # noqa: BLE001
            return False
    if paths.LINUX:
        return _linux_dark()
    return False


def reveal(path):
    try:
        if paths.WIN:
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        elif paths.MAC:
            subprocess.Popen(["open", "-R", path])
        else:
            full = os.path.abspath(path)
            uri = pathlib.Path(full).as_uri()
            try:
                r = subprocess.run(
                    ["gdbus", "call", "--session", "--dest", "org.freedesktop.FileManager1",
                     "--object-path", "/org/freedesktop/FileManager1",
                     "--method", "org.freedesktop.FileManager1.ShowItems", f"['{uri}']", ""],
                    capture_output=True, timeout=2)
                if r.returncode == 0:
                    return
            except Exception:  # noqa: BLE001
                pass
            target = full if os.path.isdir(full) else os.path.dirname(full)
            subprocess.Popen(["xdg-open", target])
    except OSError:
        pass


def main():
    if _already_running():
        return
    import webview
    import server

    srv, port = server.make_server(8790)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    json.dump({"port": port, "token": server.TOKEN, "pid": os.getpid()}, open(RUNNING, "w", encoding="utf-8"))

    try:
        geo = json.load(open(WINSTATE, encoding="utf-8"))
    except (OSError, ValueError):
        geo = {}
    dark = _system_dark()
    wayland = paths.LINUX and bool(os.environ.get("WAYLAND_DISPLAY"))
    wx = None if wayland else (geo.get("x") if isinstance(geo.get("x"), int) else None)
    wy = None if wayland else (geo.get("y") if isinstance(geo.get("y"), int) else None)
    ww = geo.get("w") if isinstance(geo.get("w"), int) and geo.get("w") > 0 else 1560
    wh = geo.get("h") if isinstance(geo.get("h"), int) and geo.get("h") > 0 else 960
    window = webview.create_window(
        paths.APP_NAME, f"http://127.0.0.1:{port}/",
        width=ww, height=wh, x=wx, y=wy,
        maximized=bool(geo.get("max")), min_size=(1100, 680), text_select=True,
        background_color="#17181b" if dark else "#f5f5f2")

    dlg_open = webview.FileDialog.OPEN if hasattr(webview, "FileDialog") else webview.OPEN_DIALOG
    dlg_save = webview.FileDialog.SAVE if hasattr(webview, "FileDialog") else webview.SAVE_DIALOG

    def pick():
        r = window.create_file_dialog(dlg_open, allow_multiple=False, file_types=("논문 파일 (*.pdf;*.zip;*.tar.gz;*.tgz;*.tar;*.gz;*.tex;*.docx)", "PDF (*.pdf)", "LaTeX 소스 (*.zip;*.tar.gz;*.tgz;*.tar;*.gz;*.tex)", "Word (*.docx)", "모든 파일 (*.*)"))
        f = (r if isinstance(r, str) else (r[0] if r else "")) or ""
        return os.path.normpath(f) if f else ""

    def save(name):
        start = os.path.join(os.path.expanduser("~"), "Documents")
        if not os.path.isdir(start):
            start = os.path.expanduser("~")
        ext = os.path.splitext(name)[1].lower() or ".pdf"
        label = {".pdf": "PDF (*.pdf)", ".zip": "LaTeX 소스 압축 (*.zip)", ".docx": "Word (*.docx)", ".md": "Markdown (*.md)"}.get(ext, f"(*{ext})")
        r = window.create_file_dialog(dlg_save, directory=start, save_filename=name, file_types=(label,))
        f = (r if isinstance(r, str) else (r[0] if r else "")) or ""
        if not f:
            return ""
        return f if f.lower().endswith(ext) else f + ext

    def focus():
        try:
            window.restore()
            window.show()
        except Exception:  # noqa: BLE001
            pass
        if paths.WIN:
            import ctypes
            h = _hwnd()
            if h:
                if ctypes.windll.user32.IsIconic(h):
                    ctypes.windll.user32.ShowWindow(h, 9)
                ctypes.windll.user32.SetForegroundWindow(h)

    server.HOOKS.update(app=True, pick=pick, save=save, focus=focus, reveal=reveal, theme=lambda d, c: _caption(bool(d), c))

    maxed = {"on": bool(geo.get("max"))}

    def on_closing():
        try:
            st = dict(geo, max=maxed["on"])
            if not maxed["on"]:
                if isinstance(window.width, int) and window.width > 0:
                    st["w"] = window.width
                if isinstance(window.height, int) and window.height > 0:
                    st["h"] = window.height
                if not wayland and isinstance(window.x, int) and isinstance(window.y, int):
                    st.update(x=window.x, y=window.y)
            json.dump(st, open(WINSTATE, "w", encoding="utf-8"))
        except Exception:  # noqa: BLE001
            pass
        return True

    window.events.maximized += lambda *a: maxed.update(on=True)
    window.events.restored += lambda *a: maxed.update(on=False)
    window.events.closing += on_closing
    window.events.shown += lambda *a: _caption(dark, "#17181b" if dark else "#f5f5f2")

    start_kw = {"private_mode": False, "storage_path": os.path.join(paths.DATA, "webview"), "debug": "--debug" in sys.argv}
    if paths.LINUX:
        icon = os.path.join(paths.STATIC, "logo.png")
        if os.path.isfile(icon):
            start_kw["icon"] = icon
        if os.environ.get("HANPAPER_GUI"):
            start_kw["gui"] = os.environ["HANPAPER_GUI"]
    try:
        webview.start(**start_kw)
    except Exception as ex:
        if paths.LINUX:
            sys.stderr.write(
                f"Hanpaper: Linux WebView 백엔드를 시작하지 못했습니다 ({ex}).\n"
                "GTK 백엔드(PyGObject + webkit2gtk-4.1) 또는 Qt 백엔드(qtpy + PySide6 / PyQt6-WebEngine)를 설치하거나,\n"
                "브라우저 모드로 실행하세요: python hanpaper/server.py\n"
            )
            raise SystemExit(1)
        raise
    finally:
        try:
            os.remove(RUNNING)
        except OSError:
            pass


if __name__ == "__main__":
    main()
