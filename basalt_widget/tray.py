"""The tray icon and the balloons. Shell_NotifyIcon is Windows' own: an icon in the notification area,
the card's menu on its right-click, and a balloon that says what happened without taking the keyboard
focus - so the card stays a card and the events still reach you when you are not looking at it.
The icon is the widget's own (basalt-widget.ico); when it cannot be loaded there is no tray at all and
the events go to the log instead."""

import ctypes
from ctypes import POINTER, byref, c_int
from ctypes import wintypes as wt

from . import gdi
from .collector import log

user32 = gdi.user32
shell32 = ctypes.WinDLL("shell32", use_last_error=True)

WM_TRAY = 0x0400 + 1024                                 # WM_USER + 1024: what the tray posts to the window
NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_INFO = 0x01, 0x02, 0x04, 0x20
NIIF_INFO, NIIF_WARNING = 0x01, 0x02
IMAGE_ICON = 1
LR_LOADFROMFILE, LR_DEFAULTSIZE = 0x0010, 0x0040
WM_LBUTTONUP, WM_RBUTTONUP = 0x0202, 0x0205


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wt.DWORD), ("Data2", wt.WORD), ("Data3", wt.WORD), ("Data4", wt.BYTE * 8)]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("hWnd", wt.HWND), ("uID", wt.UINT), ("uFlags", wt.UINT),
                ("uCallbackMessage", wt.UINT), ("hIcon", wt.HANDLE), ("szTip", wt.WCHAR * 128),
                ("dwState", wt.DWORD), ("dwStateMask", wt.DWORD), ("szInfo", wt.WCHAR * 256),
                ("uTimeout", wt.UINT), ("szInfoTitle", wt.WCHAR * 64), ("dwInfoFlags", wt.DWORD),
                ("guidItem", GUID), ("hBalloonIcon", wt.HANDLE)]


user32.LoadImageW.argtypes = [wt.HINSTANCE, wt.LPCWSTR, wt.UINT, c_int, c_int, wt.UINT]
user32.LoadImageW.restype = wt.HANDLE
shell32.Shell_NotifyIconW.argtypes = [wt.UINT, POINTER(NOTIFYICONDATAW)]
shell32.Shell_NotifyIconW.restype = wt.BOOL
user32.GetCursorPos.argtypes = [POINTER(wt.POINT)]


class Tray:
    """The notification-area icon: add() puts it there, balloon() raises one over it, remove() takes it
    away again. Every call is guarded - a tray that will not appear must not take the card down."""

    def __init__(self, hwnd, icon, tip="basalt 小组件"):
        self.hwnd, self.tip, self.added = hwnd, tip, False
        try:
            self.icon = user32.LoadImageW(None, str(icon), IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE)
        except OSError as e:
            log(f"tray icon: {e!r}")
            self.icon = None

    def _data(self, flags):
        data = NOTIFYICONDATAW()
        data.cbSize = ctypes.sizeof(data)
        data.hWnd, data.uID = self.hwnd, 1
        data.uFlags, data.uCallbackMessage = flags, WM_TRAY
        data.hIcon = self.icon
        data.szTip = self.tip[:127]
        return data

    def add(self):
        if not self.icon:
            return False
        try:
            self.added = bool(shell32.Shell_NotifyIconW(NIM_ADD, self._data(NIF_MESSAGE | NIF_ICON | NIF_TIP)))
        except OSError as e:
            log(f"tray add: {e!r}")
        return self.added

    def remove(self):
        if self.added:
            try:
                shell32.Shell_NotifyIconW(NIM_DELETE, self._data(NIF_MESSAGE))
            except OSError:
                pass
            self.added = False

    def balloon(self, title, body, warning=False):
        """One balloon in the corner of the screen. It never takes the focus, and nothing of the card is
        disturbed; the title is 63 characters and the body 255, which is what the shell allows. A MODIFY
        on an icon that is not there simply fails, so this works from another process too (app.announce)."""
        data = self._data(NIF_MESSAGE | NIF_ICON | NIF_TIP | NIF_INFO)
        data.szInfo, data.szInfoTitle = str(body)[:255], str(title)[:63]
        data.dwInfoFlags = NIIF_WARNING if warning else NIIF_INFO
        try:
            return bool(shell32.Shell_NotifyIconW(NIM_MODIFY, data))
        except OSError as e:
            log(f"tray balloon: {e!r}")
            return False


def cursor():
    """The mouse, in screen pixels: where the tray's menu is opened."""
    point = wt.POINT()
    user32.GetCursorPos(byref(point))
    return point.x, point.y