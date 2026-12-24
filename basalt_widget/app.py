"""The window: a frameless, layered, always-on-top card. It is dragged by its header, switched between the
compact and the detailed layout by the button under the title, closed by the cross, and has a menu on a
right-click. It never takes the keyboard focus from the program being used. One runs at a time; where it stood
and how it was set are kept in settings.json beside the package.
"""

import ctypes
import json
import os
import subprocess
import sys
import traceback
from ctypes import POINTER, byref, c_int, c_size_t, c_ssize_t, c_uint, c_void_p, c_wchar
from ctypes import wintypes as wt
from pathlib import Path

from . import collector, gdi, tasks, tray, version, view
from .collector import Collector, log

user32 = gdi.user32
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

SETTINGS = collector.APP_DIR / "settings.json"
ENTRY = collector.APP_DIR / "basalt-widget.pyw"
ICON = collector.APP_DIR / "basalt-widget.ico"
DESKTOP_SHORTCUT = Path(os.environ.get("USERPROFILE", Path.home())) / "Desktop" / "basalt 小组件.lnk"
STARTUP_SHORTCUT = (Path(os.environ.get("APPDATA", Path.home())) / "Microsoft" / "Windows" / "Start Menu"
                    / "Programs" / "Startup" / "Basalt Widget.lnk")
OPACITIES = ((255, "不透明"), (235, "92%"), (215, "84%"), (185, "73%"), (150, "59%"))

CLASS = "BasaltWidget"
WM_DESTROY, WM_SYSCOMMAND, WM_TIMER = 0x0002, 0x0112, 0x0113
WM_MOUSEMOVE, WM_LBUTTONDOWN, WM_LBUTTONUP, WM_LBUTTONDBLCLK, WM_RBUTTONUP = 0x0200, 0x0201, 0x0202, 0x0203, 0x0205
WM_CAPTURECHANGED, WM_MOUSELEAVE, WM_DPICHANGED, WM_DISPLAYCHANGE = 0x0215, 0x02A3, 0x02E0, 0x007E
SW_HIDE, SW_SHOW, SW_SHOWNOACTIVATE = 0, 5, 4
SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER, SWP_NOACTIVATE, SWP_FRAMECHANGED = 0x0001, 0x0002, 0x0004, 0x0010, 0x0020
HWND_TOPMOST, HWND_NOTOPMOST = wt.HWND(-1), wt.HWND(-2)
GWL_EXSTYLE = -20
WS_POPUP = 0x80000000
WS_EX_LAYERED, WS_EX_TOOLWINDOW, WS_EX_TOPMOST, WS_EX_NOACTIVATE = 0x00080000, 0x00000080, 0x00000008, 0x08000000
WS_EX_TRANSPARENT = 0x00000020                               # the mouse falls straight through the window
IDC_ARROW, IDC_HAND = 32512, 32649
MF_STRING, MF_CHECKED, MF_POPUP, MF_SEPARATOR = 0x0000, 0x0008, 0x0010, 0x0800
TPM_RIGHTBUTTON, TPM_RETURNCMD = 0x0002, 0x0100
TME_LEAVE = 0x00000002
CS_DBLCLKS = 0x0008
SC_MAXIMIZE = 0xF030
MENU_TOPMOST, MENU_AUTOSTART, MENU_WATCHDOG, MENU_CONSOLE, MENU_QUIT = 1, 2, 3, 4, 5
MENU_NOTIFY, MENU_SHOW, MENU_ABOUT = 6, 7, 8
MENU_CLICKTHROUGH = 9
MENU_THEME = 100                                           # 100, 101, ... are the theme choices
MENU_OPACITY = 200                                          # 200, 201, ... are the opacity choices
WD_INSTALL, WD_RUN, WD_END, WD_REMOVE, WD_LOG = 300, 301, 302, 303, 304


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("style", wt.UINT), ("lpfnWndProc", c_void_p), ("cbClsExtra", c_int),
                ("cbWndExtra", c_int), ("hInstance", wt.HINSTANCE), ("hIcon", wt.HANDLE), ("hCursor", wt.HANDLE),
                ("hbrBackground", wt.HANDLE), ("lpszMenuName", wt.LPCWSTR), ("lpszClassName", wt.LPCWSTR),
                ("hIconSm", wt.HANDLE)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]


class TRACKMOUSEEVENT(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("dwFlags", wt.DWORD), ("hwndTrack", wt.HWND), ("dwHoverTime", wt.DWORD)]


WNDPROC = ctypes.WINFUNCTYPE(c_ssize_t, wt.HWND, wt.UINT, c_size_t, ctypes.c_ssize_t)

user32.SetProcessDpiAwarenessContext.argtypes = [c_void_p]
user32.SetProcessDpiAwarenessContext.restype = wt.BOOL
user32.GetWindowLongPtrW.argtypes, user32.GetWindowLongPtrW.restype = [wt.HWND, c_int], ctypes.c_ssize_t
user32.SetWindowLongPtrW.argtypes, user32.SetWindowLongPtrW.restype = [wt.HWND, c_int, ctypes.c_ssize_t], ctypes.c_ssize_t
kernel32.GetModuleHandleW.restype, kernel32.GetModuleHandleW.argtypes = wt.HMODULE, [wt.LPCWSTR]
kernel32.CreateMutexW.restype = wt.HANDLE
kernel32.CreateMutexW.argtypes = [c_void_p, wt.BOOL, wt.LPCWSTR]
user32.RegisterClassExW.argtypes, user32.RegisterClassExW.restype = [POINTER(WNDCLASSEXW)], wt.ATOM
user32.CreateWindowExW.restype = wt.HWND
user32.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, c_int, c_int, c_int, c_int,
                                   wt.HWND, wt.HMENU, wt.HINSTANCE, c_void_p]
user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, c_size_t, c_ssize_t]
user32.DefWindowProcW.restype = c_ssize_t
user32.LoadCursorW.argtypes, user32.LoadCursorW.restype = [wt.HINSTANCE, c_void_p], wt.HANDLE
user32.SetCursor.argtypes, user32.SetCursor.restype = [wt.HANDLE], wt.HANDLE
for _name in ("DestroyWindow", "SetForegroundWindow", "SetCapture"):
    getattr(user32, _name).argtypes = [wt.HWND]
user32.ReleaseCapture.argtypes = []
user32.ShowWindow.argtypes = [wt.HWND, c_int]
user32.FindWindowW.argtypes, user32.FindWindowW.restype = [wt.LPCWSTR, wt.LPCWSTR], wt.HWND
user32.PostQuitMessage.argtypes = [c_int]
user32.PostMessageW.argtypes = [wt.HWND, wt.UINT, c_size_t, c_ssize_t]
user32.ScreenToClient.argtypes = user32.ClientToScreen.argtypes = [wt.HWND, POINTER(wt.POINT)]
user32.SetTimer.argtypes = [wt.HWND, ctypes.c_size_t, wt.UINT, c_void_p]
user32.GetMessageW.argtypes, user32.GetMessageW.restype = [POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT], c_int
user32.TranslateMessage.argtypes = [POINTER(wt.MSG)]
user32.DispatchMessageW.argtypes, user32.DispatchMessageW.restype = [POINTER(wt.MSG)], c_ssize_t
user32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, c_int, c_int, c_int, c_int, wt.UINT]
user32.GetWindowRect.argtypes = [wt.HWND, POINTER(wt.RECT)]
user32.GetDpiForWindow.argtypes, user32.GetDpiForWindow.restype = [wt.HWND], wt.UINT
user32.MonitorFromWindow.argtypes, user32.MonitorFromWindow.restype = [wt.HWND, wt.DWORD], wt.HMONITOR
user32.MonitorFromPoint.argtypes, user32.MonitorFromPoint.restype = [wt.POINT, wt.DWORD], wt.HMONITOR
user32.GetMonitorInfoW.argtypes = [wt.HMONITOR, POINTER(MONITORINFO)]
user32.TrackMouseEvent.argtypes = [POINTER(TRACKMOUSEEVENT)]
user32.CreatePopupMenu.restype = wt.HMENU
user32.AppendMenuW.argtypes = [wt.HMENU, wt.UINT, ctypes.c_size_t, wt.LPCWSTR]
user32.DestroyMenu.argtypes = [wt.HMENU]
user32.TrackPopupMenu.argtypes = [wt.HMENU, wt.UINT, c_int, c_int, c_int, wt.HWND, c_void_p]


def work_area(hwnd=None):
    """The rectangle of the monitor the window is on, minus its taskbar; the primary monitor when there is no window."""
    monitor = user32.MonitorFromWindow(hwnd, 2) if hwnd else user32.MonitorFromPoint(wt.POINT(0, 0), 1)
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(info)
    user32.GetMonitorInfoW(monitor, byref(info))
    return info.rcWork


def load_settings():
    try:
        data = json.loads(SETTINGS.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        data = {}
    settings = {"x": None, "y": None, "mode": view.COMPACT, "topmost": True, "opacity": 255,
                "watchdog_show": True, "notify": True, "click_through": False,
                "theme": view.THEME_NAMES[0][0]}
    settings.update({key: value for key, value in data.items() if key in settings} if isinstance(data, dict) else {})
    if settings["mode"] not in (view.COMPACT, view.DETAILED):
        settings["mode"] = view.COMPACT
    if settings["opacity"] not in dict(OPACITIES):
        settings["opacity"] = 255
    if settings["theme"] not in dict(view.THEME_NAMES):
        settings["theme"] = view.THEME_NAMES[0][0]
    settings["watchdog_show"] = bool(settings["watchdog_show"])
    settings["notify"] = bool(settings["notify"])
    settings["click_through"] = bool(settings["click_through"])
    return settings


def save_settings(settings):
    """settings.json holds the window's keys and the collector's own (server, watchdog); the collector's are
    kept on every save by merging over what is there."""
    try:
        data = {}
        if SETTINGS.exists():
            try:
                data = json.loads(SETTINGS.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError):
                data = {}
        if not isinstance(data, dict):
            data = {}
        data.update(settings)
        SETTINGS.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def make_shortcut(path):
    """A shortcut that starts the widget with pythonw (so without a console), with its icon. Returns whether
    the file is there."""
    script = (f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{path}');"
              f"$s.TargetPath='{Path(sys.executable).with_name('pythonw.exe')}';$s.Arguments='\"{ENTRY}\"';"
              f"$s.WorkingDirectory='{collector.APP_DIR}';$s.IconLocation='{ICON},0';"
              f"$s.Description='basalt model server widget';$s.Save()")
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
                   capture_output=True, timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
    return Path(path).exists()


def set_autostart(on):
    """A shortcut in the Start-up folder brings the widget up at the next sign-in. Returns whether it worked."""
    if on:
        make_shortcut(STARTUP_SHORTCUT)
    else:
        try:
            STARTUP_SHORTCUT.unlink()
        except OSError:
            pass
    return STARTUP_SHORTCUT.exists() == on


def open_console():
    os.startfile(collector.server_url() + "/")


def announce(title, body):
    """A balloon on the running widget's tray icon, from another process: the maintenance rounds and the
    command line can say something without owning the card. Returns whether there was a card to say it on."""
    hwnd = user32.FindWindowW(CLASS, None)
    if not hwnd:
        return False
    return tray.Tray(hwnd, ICON).balloon(title, body)


def open_file(path):
    """Show a file with whatever Windows is set up for it."""
    try:
        os.startfile(str(path))
    except OSError:
        log(f"cannot open {path}")


def copy_text(text):
    """The clipboard as Unicode text: the 关于 item puts its lines there so a version report can be pasted
    anywhere. Returns whether it landed."""
    kernel32.GlobalAlloc.argtypes, kernel32.GlobalAlloc.restype = [c_uint, c_size_t], c_void_p
    kernel32.GlobalLock.argtypes, kernel32.GlobalLock.restype = [c_void_p], c_void_p
    kernel32.GlobalFree.argtypes = [c_void_p]
    user32.SetClipboardData.argtypes, user32.SetClipboardData.restype = [wt.UINT, c_void_p], c_void_p
    handle = kernel32.GlobalAlloc(0x0042, (len(text) + 1) * 2)             # GMEM_MOVEABLE | GMEM_ZEROINIT
    if not handle:
        return False
    ctypes.cast(kernel32.GlobalLock(handle), POINTER(c_wchar * (len(text) + 1))).contents.value = text
    kernel32.GlobalUnlock(handle)
    if not user32.OpenClipboard(None):
        kernel32.GlobalFree(handle)
        return False
    user32.EmptyClipboard()
    user32.SetClipboardData(13, handle)                                    # CF_UNICODETEXT: the handle is owned
    user32.CloseClipboard()
    return True


class Widget:
    def __init__(self):
        self.settings = load_settings()
        self.mode = self.settings["mode"]
        self.detail = None                                   # the request whose details are open
        self.hidden = False
        self.pending = []                                    # events that arrived before the tray existed
        self.tray = None
        self.collector = Collector(on_event=self.notify)
        try:
            self.collector.state = self.collector.snapshot()    # the first picture is ready when the card appears
        except Exception:                                         # the card comes up with dashes all the same
            log(traceback.format_exc())
            self.collector.state = collector.empty()
        self.heights = view.heights(self.collector.state)   # the engine's slot count may make the card taller
        self.slot_rows = view.slot_rows(self.collector.state)
        self.collector.start()
        self.painted = None
        self.hwnd = self.surface = None
        self.hover = None
        self.hits = {}
        self.scale = 1.0
        self.drag = None                                         # where the card is held while it is dragged
        self.proc = WNDPROC(self.message)

    # ---- geometry ------------------------------------------------------------------------------
    @property
    def width(self):
        return round(view.W * self.scale)

    @property
    def height(self):
        return round(self.heights[self.mode] * self.scale)

    def rect(self):
        rect = wt.RECT()
        user32.GetWindowRect(self.hwnd, byref(rect))
        return rect

    def place(self, x, y):
        user32.SetWindowPos(self.hwnd, None, int(x), int(y), 0, 0, SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE)

    def inside_work_area(self, x, y):
        """The position moved back onto its monitor when the card would hang off it (a monitor was unplugged,
        the layout got taller, the scaling changed)."""
        work = work_area(self.hwnd) if self.hwnd else work_area()
        x = min(max(x, work.left), work.right - self.width)
        y = min(max(y, work.top), max(work.top, work.bottom - self.height))
        return x, y

    def rebuild_surface(self):
        if self.surface:
            self.surface.close()
        self.surface = gdi.Surface(self.width, self.height)

    def save_position(self):
        rect = self.rect()
        self.settings["x"], self.settings["y"] = rect.left, rect.top
        save_settings(self.settings)

    # ---- drawing -------------------------------------------------------------------------------
    def paint(self):
        if not self.surface:
            return
        rows = view.slot_rows(self.collector.state)
        if rows != self.slot_rows:                     # the engine's slot count changed: grow or shrink the card
            self.slot_rows = rows
            self.heights = view.heights(self.collector.state)
            self.rebuild_surface()
            rect = self.rect()
            self.place(*self.inside_work_area(rect.left, rect.top))
        canvas = gdi.Canvas(self.surface, self.scale)
        try:
            drawn, self.hits = view.draw(canvas, self.collector.state, self.mode, self.heights[self.mode],
                                         self.hover, detail=self.detail)
        finally:
            canvas.close()
        if drawn != self.heights[self.mode]:       # the blank-state estimate missed a dynamic row (the
            self.heights[self.mode] = drawn        # today summary, the request scale, an opened detail):
            self.rebuild_surface()                 # fit the window and draw once more into the fitted
            return self.paint()                    # surface - showing the empty new one flashes the card
        self.painted = self.collector.state
        self.surface.show(self.hwnd, round(view.RADIUS * self.scale), self.settings["opacity"])

    # ---- mouse ---------------------------------------------------------------------------------
    def client(self, lparam):
        """The mouse in client pixels, as the mouse messages carry it."""
        return wt.POINT(ctypes.c_short(lparam & 0xFFFF).value, ctypes.c_short((lparam >> 16) & 0xFFFF).value)

    def screen(self, lparam):
        point = self.client(lparam)
        user32.ClientToScreen(self.hwnd, byref(point))
        return point

    def button_at(self, point):
        for name, (x, y, width, height) in self.hits.items():      # the buttons are in logical pixels
            if x <= point.x / self.scale <= x + width and y <= point.y / self.scale <= y + height:
                return name
        return None

    def in_header(self, point):
        toggle = self.hits.get("toggle")
        return toggle is not None and point.y / self.scale < toggle[1] + toggle[3]

    # ---- actions -------------------------------------------------------------------------------
    def grab(self, lparam):
        """The start of a drag: the card follows the mouse until the button comes up. By hand, because the
        system's own move loop needs an active window and this one never is one."""
        rect, point = self.rect(), self.screen(lparam)
        self.drag = (point.x - rect.left, point.y - rect.top)
        user32.SetCapture(self.hwnd)

    def drag_to(self, lparam):
        point = self.screen(lparam)
        self.place(point.x - self.drag[0], point.y - self.drag[1])

    def drop(self):
        self.drag = None
        user32.ReleaseCapture()
        self.place(*self.inside_work_area(self.rect().left, self.rect().top))
        self.save_position()

    def switch_mode(self):
        rect, work = self.rect(), work_area(self.hwnd)
        bottom = rect.bottom
        self.mode = view.DETAILED if self.mode == view.COMPACT else view.COMPACT
        self.settings["mode"] = self.mode
        self.rebuild_surface()
        y = bottom - self.height if bottom + 24 >= work.bottom else rect.top   # on the taskbar: grow upwards
        self.place(*self.inside_work_area(rect.left, y))
        self.hover = self.detail = None
        self.paint()
        self.save_position()

    def set_topmost(self, on):
        self.settings["topmost"] = on
        user32.SetWindowPos(self.hwnd, HWND_TOPMOST if on else HWND_NOTOPMOST, 0, 0, 0, 0,
                            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
        save_settings(self.settings)

    def apply_click_through(self):
        """Mouse pass-through: the card is always on top, so it can cover what you want to click - with
        this on, the mouse falls straight through the card (its own buttons, dragging and hover
        included); only the tray menu is left in charge. WS_EX_TRANSPARENT on a layered window does
        exactly that. The toggle lives in the tray menu and settings.json remembers it."""
        ex = user32.GetWindowLongPtrW(self.hwnd, GWL_EXSTYLE)
        if self.settings["click_through"]:
            ex |= WS_EX_TRANSPARENT
        else:
            ex &= ~WS_EX_TRANSPARENT
        user32.SetWindowLongPtrW(self.hwnd, GWL_EXSTYLE, ex)

    def popup_menu(self, x, y, client=True):
        """The menu at the mouse: client pixels from the card, screen pixels from the tray. A menu closes on a
        click outside only while its owner is in the foreground, and this window never is: the no-activate
        style comes off for the moment and goes back on."""
        menu = user32.CreatePopupMenu()
        themes, opacity, guard = (user32.CreatePopupMenu() for _ in range(3))
        flag = lambda on: MF_CHECKED if on else MF_STRING
        if not client:
            user32.AppendMenuW(menu, MF_STRING, MENU_SHOW, "显示卡片" if self.hidden else "隐藏卡片")
            user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
        user32.AppendMenuW(menu, flag(self.settings["topmost"]), MENU_TOPMOST, "置顶显示")
        user32.AppendMenuW(menu, flag(self.settings["click_through"]), MENU_CLICKTHROUGH, "鼠标穿透（忽略点击）")
        user32.AppendMenuW(menu, flag(STARTUP_SHORTCUT.exists()), MENU_AUTOSTART, "登录时自动启动")
        user32.AppendMenuW(menu, flag(self.settings["watchdog_show"]), MENU_WATCHDOG, "显示看门狗面板")
        user32.AppendMenuW(menu, flag(self.settings["notify"]), MENU_NOTIFY, "事件通知")
        for index, (key, label) in enumerate(view.THEME_NAMES):
            user32.AppendMenuW(themes, flag(self.settings["theme"] == key), MENU_THEME + index, label)
        user32.AppendMenuW(menu, MF_POPUP, themes, "主题")
        for index, (value, label) in enumerate(OPACITIES):
            user32.AppendMenuW(opacity, flag(self.settings["opacity"] == value), MENU_OPACITY + index, label)
        user32.AppendMenuW(menu, MF_POPUP, opacity, "透明度")
        state = tasks.status()
        user32.AppendMenuW(guard, MF_STRING, WD_INSTALL,
                           "重新安装看门狗" if state["installed"] else "安装看门狗（每 5 分钟）")
        user32.AppendMenuW(guard, MF_STRING, WD_RUN, "立即巡检")
        user32.AppendMenuW(guard, MF_STRING, WD_END, "停止本次运行")
        user32.AppendMenuW(guard, MF_STRING, WD_REMOVE, "卸载看门狗")
        user32.AppendMenuW(guard, MF_SEPARATOR, 0, None)
        user32.AppendMenuW(guard, MF_STRING, WD_LOG, "打开看门狗日志")
        user32.AppendMenuW(menu, MF_POPUP, guard, "看门狗")
        user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
        user32.AppendMenuW(menu, MF_STRING, MENU_CONSOLE, "打开 basalt 控制台")
        user32.AppendMenuW(menu, MF_STRING, MENU_ABOUT, f"关于 · v{version.VERSION}")
        user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
        user32.AppendMenuW(menu, MF_STRING, MENU_QUIT, "退出小组件")

        style = user32.GetWindowLongPtrW(self.hwnd, GWL_EXSTYLE)
        user32.SetWindowLongPtrW(self.hwnd, GWL_EXSTYLE, style & ~WS_EX_NOACTIVATE)
        point = wt.POINT(x, y)
        if client:
            user32.ClientToScreen(self.hwnd, byref(point))
        user32.SetForegroundWindow(self.hwnd)
        command = user32.TrackPopupMenu(menu, TPM_RIGHTBUTTON | TPM_RETURNCMD, point.x, point.y, 0, self.hwnd, None)
        user32.PostMessageW(self.hwnd, 0, 0, 0)                 # WM_NULL: what a menu wants after it closes
        user32.SetWindowLongPtrW(self.hwnd, GWL_EXSTYLE, style)
        user32.SetWindowPos(self.hwnd, None, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE)
        for submenu in (themes, opacity, guard):
            user32.DestroyMenu(submenu)
        user32.DestroyMenu(menu)
        self.run_command(command)

    # ---- the tray -------------------------------------------------------------------------------
    def tray_message(self, lparam):
        """What the tray icon asked for: a left-click shows or hides the card, a right-click opens the menu
        the card has."""
        if lparam == tray.WM_LBUTTONUP:
            self.toggle_visible()
        elif lparam == tray.WM_RBUTTONUP:
            x, y = tray.cursor()
            self.popup_menu(x, y, client=False)

    def toggle_visible(self):
        self.hidden = not self.hidden
        user32.ShowWindow(self.hwnd, SW_HIDE if self.hidden else SW_SHOWNOACTIVATE)

    def notify(self, title, body):
        """A balloon in the tray. The collector starts before the window exists, so what it has to say in
        the meantime waits here and is raised once the tray is up."""
        if self.tray is not None:
            self.tray.balloon(title, body)
        else:
            self.pending.append((title, body))

    # ---- the watchdog's scheduled task ------------------------------------------------------------
    def watchdog_task(self, what, action):
        """One of the watchdog's task actions, and a balloon saying what came of it."""
        try:
            ok, output = action()
        except (OSError, subprocess.SubprocessError) as e:
            ok, output = False, repr(e)
        log(f"watchdog {what}: {'ok' if ok else 'failed'} - {output[:200]}")
        self.notify("看门狗 · " + what if ok else "看门狗" + what + "失败", output[:200])

    def install_watchdog(self):
        script = collector.watchdog_script()
        installer = script.with_name("install-watchdog.ps1")
        basalt_dir = collector.basalt_dir()
        if not installer.exists():
            self.notify("看门狗安装失败", f"找不到 {installer}")
            return
        if not basalt_dir:
            self.notify("看门狗安装失败", "在 settings.json 里设置 basalt_dir（basalt 的部署目录）")
            return
        ok, output = tasks.install(script, installer, basalt_dir, collector.server_url(),
                                   Path(collector.watchdog_paths()[0]).parent)
        log(f"watchdog install: {'ok' if ok else 'failed'} - {output[:300]}")
        self.notify("看门狗已安装" if ok else "看门狗安装失败", output[:220])

    def run_command(self, command):
        if command == MENU_TOPMOST:
            self.set_topmost(not self.settings["topmost"])
        elif command == MENU_CLICKTHROUGH:
            self.settings["click_through"] = not self.settings["click_through"]
            self.apply_click_through()
            save_settings(self.settings)
        elif command == MENU_AUTOSTART:
            if not set_autostart(not STARTUP_SHORTCUT.exists()):
                log("could not change the Start-up shortcut")
        elif command == MENU_WATCHDOG:
            self.settings["watchdog_show"] = not self.settings["watchdog_show"]
            save_settings(self.settings)                       # the collector re-reads the file within a second
            self.paint()
        elif command == MENU_NOTIFY:
            self.settings["notify"] = not self.settings["notify"]
            save_settings(self.settings)
        elif command == MENU_SHOW:
            self.toggle_visible()
        elif command == MENU_ABOUT:
            running = (((self.collector.state or {}).get("metrics") or {}).get("engine") or {}).get("version")
            lines = version.about(running)
            copy_text("\n".join(lines))
            self.notify(f"basalt 小组件 v{version.VERSION}", "\n".join(lines))
        elif command == WD_INSTALL:
            self.install_watchdog()
        elif command == WD_RUN:
            self.watchdog_task("立即巡检", tasks.run_now)
        elif command == WD_END:
            self.watchdog_task("停止本次运行", tasks.end)
        elif command == WD_REMOVE:
            self.watchdog_task("卸载看门狗", tasks.remove)
        elif command == WD_LOG:
            open_file(collector.watchdog_paths()[0])
        elif MENU_THEME <= command < MENU_THEME + len(view.THEME_NAMES):
            self.settings["theme"] = view.THEME_NAMES[command - MENU_THEME][0]
            save_settings(self.settings)
            if isinstance(self.collector.state, dict):         # the collector picks the same value up within a second
                self.collector.state["theme"] = self.settings["theme"]
            self.paint()
        elif MENU_OPACITY <= command < MENU_OPACITY + len(OPACITIES):
            self.settings["opacity"] = OPACITIES[command - MENU_OPACITY][0]
            save_settings(self.settings)
            self.paint()
        elif command == MENU_CONSOLE:
            open_console()
        elif command == MENU_QUIT:
            user32.DestroyWindow(self.hwnd)

    # ---- the window procedure ------------------------------------------------------------------
    def message(self, hwnd, msg, wparam, lparam):
        try:
            if msg == WM_MOUSEMOVE:
                user32.SetCursor(user32.LoadCursorW(None, IDC_ARROW))
                if self.drag:
                    self.drag_to(lparam)
                    return 0
                point = self.client(lparam)
                hovered = self.button_at(point)
                user32.SetCursor(user32.LoadCursorW(None, IDC_HAND if hovered else IDC_ARROW))
                user32.TrackMouseEvent(byref(TRACKMOUSEEVENT(ctypes.sizeof(TRACKMOUSEEVENT), TME_LEAVE, hwnd, 0)))
                if hovered != self.hover:
                    self.hover = hovered
                    self.paint()
                return 0
            if msg == WM_MOUSELEAVE:
                self.hover = None
                self.paint()
                return 0
            if msg == WM_LBUTTONDOWN:
                point = self.client(lparam)
                if self.in_header(point) and self.button_at(point) is None:
                    self.grab(lparam)
                return 0
            if msg == WM_LBUTTONDBLCLK:
                point = self.client(lparam)
                if self.in_header(point) and self.button_at(point) is None:
                    self.drag = None
                    user32.ReleaseCapture()
                    self.switch_mode()
                    self.grab(lparam)                             # the button is still down: the drag goes on
                return 0
            if msg == WM_LBUTTONUP:
                if self.drag:
                    self.drop()
                    return 0
                name = self.button_at(self.client(lparam))
                if name == "close":
                    user32.DestroyWindow(hwnd)
                elif name == "toggle":
                    self.switch_mode()
                elif name == "console":
                    open_console()
                elif name and name.startswith("req:"):        # a request bar, or the way back from its detail
                    self.detail = None if name == "req:back" else name[4:]
                    self.paint()
                return 0
            if msg == WM_CAPTURECHANGED:                          # the capture was taken away mid-drag
                self.drag = None
                return 0
            if msg == WM_RBUTTONUP:
                point = self.client(lparam)
                self.popup_menu(point.x, point.y)
                return 0
            if msg == tray.WM_TRAY:
                self.tray_message(lparam)
                return 0
            if msg == WM_TIMER:
                if self.painted is not self.collector.state:     # only when a new snapshot came in
                    self.paint()
                return 0                                                                      # (ten times a second)
            if msg == WM_DPICHANGED:                              # moved to a monitor with another scaling
                self.scale = (wparam >> 16) / 96 or 1.0
                self.rebuild_surface()
                suggested = wt.RECT.from_address(lparam)
                self.place(*self.inside_work_area(suggested.left, suggested.top))
                self.paint()
                return 0
            if msg == WM_DISPLAYCHANGE:                           # a monitor was plugged in or removed
                self.place(*self.inside_work_area(self.rect().left, self.rect().top))
                self.save_position()
                return 0
            if msg == WM_SYSCOMMAND and wparam & 0xFFF0 == SC_MAXIMIZE:   # nothing to maximize into
                return 0
            if msg == WM_DESTROY:
                self.save_position()
                if self.tray:
                    self.tray.remove()
                user32.PostQuitMessage(0)
                return 0
        except Exception:                                         # a failed message must not take the window down
            log(traceback.format_exc())
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    # ---- start-up ------------------------------------------------------------------------------
    def create(self):
        instance = kernel32.GetModuleHandleW(None)
        wc = WNDCLASSEXW()
        wc.cbSize, wc.style = ctypes.sizeof(wc), CS_DBLCLKS
        wc.lpfnWndProc = ctypes.cast(self.proc, c_void_p)
        wc.hInstance, wc.hCursor = instance, user32.LoadCursorW(None, IDC_ARROW)
        wc.lpszClassName = CLASS
        user32.RegisterClassExW(byref(wc))
        style = WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
        self.hwnd = user32.CreateWindowExW(style, CLASS, "basalt 小组件", WS_POPUP, 0, 0, 200, 100, None, None,
                                           instance, None)
        if not self.hwnd:
            raise OSError(f"the window was not created (error {ctypes.get_last_error()})")
        if self.settings["topmost"]:
            self.set_topmost(True)
        self.scale = user32.GetDpiForWindow(self.hwnd) / 96 or 1.0
        self.rebuild_surface()
        work = work_area()
        x, y = self.settings["x"], self.settings["y"]
        if x is None or y is None:                                # first time: the top-right corner, above the taskbar
            x, y = work.right - self.width - 16, work.top + 16
        self.place(*self.inside_work_area(x, y))
        icon = tray.Tray(self.hwnd, ICON)
        icon.add()
        self.tray = icon
        for title, body in self.pending:                       # what happened while the window came up
            self.tray.balloon(title, body)
        self.pending.clear()
        self.apply_click_through()                             # in case settings.json already has it on
        # The snapshot is replaced whenever basalt pushes a frame (at least once a second, at once when a
        # request changes phase); this only decides how soon after that the card is repainted.
        user32.SetTimer(self.hwnd, 1, 100, None)

    def run(self):
        self.create()
        self.paint()
        user32.ShowWindow(self.hwnd, SW_SHOWNOACTIVATE)
        message = wt.MSG()
        while True:
            got = user32.GetMessageW(byref(message), None, 0, 0)
            if got <= 0:                                          # WM_QUIT, or a failure: either way it is over
                break
            user32.TranslateMessage(byref(message))
            user32.DispatchMessageW(byref(message))


def show_existing():
    hwnd = user32.FindWindowW(CLASS, None)
    if hwnd:
        user32.ShowWindow(hwnd, SW_SHOW)
        user32.SetForegroundWindow(hwnd)


def run(argv=None):
    """The entry under pythonw: there is no console, so what goes wrong goes to the log."""
    user32.SetProcessDpiAwarenessContext(c_void_p(-4))         # per-monitor v2: pixels are real pixels everywhere
    mutex = kernel32.CreateMutexW(None, False, "Local\\BasaltWidget")
    if mutex and kernel32.GetLastError() == 183:               # ERROR_ALREADY_EXISTS: bring that one forward
        show_existing()
        return 0
    try:
        Widget().run()
        return 0
    except Exception:
        log(traceback.format_exc())
        return 1
