"""The Windows APIs the card is drawn with, through ctypes: GDI+ for the anti-aliased shapes and text, GDI for
the pixel buffer the card is composed on. The buffer is a DIB section shown through UpdateLayeredWindow, so the
rounded corners are anti-aliased and a click on a transparent corner goes to whatever is behind the card.

Everything here is in logical pixels (the size the layout is written in); Canvas scales the world by the
monitor's DPI factor, so a card is the same physical size at any display scaling.
"""

import ctypes
import os
import struct
import zlib
from ctypes import POINTER, byref, c_float, c_int, c_size_t, c_ubyte, c_uint, c_ushort, c_void_p
from ctypes import wintypes as wt

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
gdiplus = ctypes.WinDLL("gdiplus")


def rgb(hex_string, alpha=1.0):
    """'#34d399' and an opacity -> the ARGB int GDI+ takes."""
    r, g, b = (int(hex_string[i:i + 2], 16) for i in (1, 3, 5))
    return (int(round(alpha * 255)) << 24) | (r << 16) | (g << 8) | b


class PointF(ctypes.Structure):
    _fields_ = [("x", c_float), ("y", c_float)]


class RectF(ctypes.Structure):
    _fields_ = [("x", c_float), ("y", c_float), ("w", c_float), ("h", c_float)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wt.UINT), ("biWidth", wt.LONG), ("biHeight", wt.LONG), ("biPlanes", wt.WORD),
                ("biBitCount", wt.WORD), ("biCompression", wt.UINT), ("biSizeImage", wt.UINT),
                ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.UINT),
                ("biClrImportant", wt.UINT)]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("header", BITMAPINFOHEADER), ("colors", wt.DWORD * 1)]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("op", c_ubyte), ("flags", c_ubyte), ("alpha", c_ubyte), ("format", c_ubyte)]


def _flat(name, *argtypes):
    """A GDI+ flat-API function with its signature fixed: float arguments are only passed right with it.
    With BASALT_WIDGET_GDI_CHECK set, a call that GDI+ refuses raises instead of silently drawing nothing."""
    fn = getattr(gdiplus, name)
    fn.restype, fn.argtypes = c_int, list(argtypes)
    if os.environ.get("BASALT_WIDGET_GDI_CHECK"):

        def checked(*args):
            status = fn(*args)
            if status != 0:
                raise OSError(f"{name}: GDI+ status {status}")
            return status

        return checked
    return fn


UNIT_PIXEL, FORMAT_ARGB = 2, 2498570                      # UnitPixel, PixelFormat32bppARGB
REGULAR, SEMIBOLD, BOLD = 0, 1, 2
SMOOTH_ANTI_ALIAS, TEXT_CLEAR_TYPE = 4, 5                 # SmoothingModeAntiAlias, TextRenderingHintClearTypeGridFit

_startup = _flat("GdiplusStartup", POINTER(c_size_t), c_void_p, c_void_p)
_bitmap_from_scan0 = _flat("GdipCreateBitmapFromScan0", c_int, c_int, c_int, c_int, c_void_p, POINTER(c_void_p))
_graphics_from_image = _flat("GdipGetImageGraphicsContext", c_void_p, POINTER(c_void_p))
_delete_graphics = _flat("GdipDeleteGraphics", c_void_p)
_dispose_image = _flat("GdipDisposeImage", c_void_p)
_set_smoothing = _flat("GdipSetSmoothingMode", c_void_p, c_int)
_set_text_hint = _flat("GdipSetTextRenderingHint", c_void_p, c_int)
_scale_world = _flat("GdipScaleWorldTransform", c_void_p, c_float, c_float, c_int)
_clear = _flat("GdipGraphicsClear", c_void_p, c_uint)
_create_solid = _flat("GdipCreateSolidFill", c_uint, POINTER(c_void_p))
_delete_brush = _flat("GdipDeleteBrush", c_void_p)
_create_path = _flat("GdipCreatePath", c_int, POINTER(c_void_p))
_add_arc = _flat("GdipAddPathArc", c_void_p, c_float, c_float, c_float, c_float, c_float, c_float)
_add_line = _flat("GdipAddPathLine", c_void_p, c_float, c_float, c_float, c_float)
_add_curve = _flat("GdipAddPathCurve", c_void_p, POINTER(PointF), c_int)
_create_path2 = _flat("GdipCreatePath2", POINTER(PointF), POINTER(c_ubyte), c_int, c_int, POINTER(c_void_p))
_close_figure = _flat("GdipClosePathFigure", c_void_p)
_delete_path = _flat("GdipDeletePath", c_void_p)
_fill_path = _flat("GdipFillPath", c_void_p, c_void_p, c_void_p)
_draw_path = _flat("GdipDrawPath", c_void_p, c_void_p, c_void_p)
_draw_line = _flat("GdipDrawLine", c_void_p, c_void_p, c_float, c_float, c_float, c_float)
_fill_ellipse = _flat("GdipFillEllipse", c_void_p, c_void_p, c_float, c_float, c_float, c_float)
_fill_rectangle = _flat("GdipFillRectangle", c_void_p, c_void_p, c_float, c_float, c_float, c_float)
_create_pen = _flat("GdipCreatePen1", c_uint, c_float, c_int, POINTER(c_void_p))
_delete_pen = _flat("GdipDeletePen", c_void_p)
_create_line_brush = _flat("GdipCreateLineBrush", POINTER(PointF), POINTER(PointF), c_uint, c_uint, c_int,
                           POINTER(c_void_p))
_set_line_gamma = _flat("GdipSetLineGammaCorrection", c_void_p, c_int)
_create_path_gradient = _flat("GdipCreatePathGradient", POINTER(PointF), c_int, c_int, POINTER(c_void_p))
_pg_center_color = _flat("GdipSetPathGradientCenterColor", c_void_p, c_uint)
_pg_surround_colors = _flat("GdipSetPathGradientSurroundColorsWithCount", c_void_p, POINTER(c_uint), POINTER(c_int))
_pg_center_point = _flat("GdipSetPathGradientCenterPoint", c_void_p, POINTER(PointF))
_set_pg_gamma = _flat("GdipSetPathGradientGammaCorrection", c_void_p, c_int)
_set_clip_path = _flat("GdipSetClipPath", c_void_p, c_void_p, c_int)
_reset_clip = _flat("GdipResetClip", c_void_p)
_family_from_name = _flat("GdipCreateFontFamilyFromName", wt.LPCWSTR, c_void_p, POINTER(c_void_p))
_delete_family = _flat("GdipDeleteFontFamily", c_void_p)
_generic_family = _flat("GdipGetGenericFontFamilySansSerif", POINTER(c_void_p))
_create_font = _flat("GdipCreateFont", c_void_p, c_float, c_int, c_int, POINTER(c_void_p))
_get_em_height = _flat("GdipGetEmHeight", c_void_p, c_int, POINTER(c_ushort))
_get_cell_ascent = _flat("GdipGetCellAscent", c_void_p, c_int, POINTER(c_ushort))
_get_line_spacing = _flat("GdipGetLineSpacing", c_void_p, c_int, POINTER(c_ushort))
_typographic = _flat("GdipStringFormatGetGenericTypographic", POINTER(c_void_p))
_measure_string = _flat("GdipMeasureString", c_void_p, wt.LPCWSTR, c_int, c_void_p, POINTER(RectF), c_void_p,
                        POINTER(RectF), POINTER(c_int), POINTER(c_int))
_draw_string = _flat("GdipDrawString", c_void_p, wt.LPCWSTR, c_int, c_void_p, POINTER(RectF), c_void_p, c_void_p)
_draw_lines = _flat("GdipDrawLines", c_void_p, c_void_p, POINTER(PointF), c_int)
_draw_curve = _flat("GdipDrawCurve", c_void_p, c_void_p, POINTER(PointF), c_int)
_set_clip_rect = _flat("GdipSetClipRect", c_void_p, c_float, c_float, c_float, c_float, c_int)
_save_graphics = _flat("GdipSaveGraphics", c_void_p, POINTER(c_uint))
_restore_graphics = _flat("GdipRestoreGraphics", c_void_p, c_uint)

user32.UpdateLayeredWindow.argtypes = [wt.HWND, wt.HDC, POINTER(wt.POINT), POINTER(wt.SIZE), wt.HDC,
                                       POINTER(wt.POINT), wt.COLORREF, POINTER(BLENDFUNCTION), wt.DWORD]
user32.GetDC.argtypes, user32.GetDC.restype = [wt.HWND], wt.HDC
user32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
gdi32.CreateCompatibleDC.argtypes, gdi32.CreateCompatibleDC.restype = [wt.HDC], wt.HDC
gdi32.DeleteDC.argtypes = [wt.HDC]
gdi32.CreateDIBSection.restype = wt.HBITMAP
gdi32.CreateDIBSection.argtypes = [wt.HDC, POINTER(BITMAPINFO), wt.UINT, POINTER(c_void_p), wt.HANDLE, wt.DWORD]
gdi32.SelectObject.argtypes, gdi32.SelectObject.restype = [wt.HDC, wt.HGDIOBJ], wt.HGDIOBJ
gdi32.DeleteObject.argtypes = [wt.HGDIOBJ]

_token = c_size_t()
_started = False


def _ensure_started():
    """GDI+ is started once, on the thread that draws (it wants a message queue on it)."""

    class StartupInput(ctypes.Structure):
        _fields_ = [("version", c_uint), ("debug_callback", c_void_p), ("no_background_thread", c_int),
                    ("no_external_codecs", c_int)]

    global _started, _format
    if not _started:
        if _startup(byref(_token), byref(StartupInput(1, None, 0, 0)), None) != 0:
            raise OSError("GDI+ did not start")
        # The typographic format measures a string as its advance width and draws it from the rect's top-left
        # line, where the default format pads every string. It is a shared object: nothing may change it
        # (alignment is done by laying the line out from its right edge instead).
        _format = c_void_p()
        _typographic(byref(_format))
        _started = True


# A run of text is drawn with one font: Chinese with Microsoft YaHei UI, the rest with Segoe UI (digits and Latin
# look better there and its figures are all the same width).
_CJK_RANGES = ((0x2E80, 0x9FFF), (0xF900, 0xFAFF), (0xFE30, 0xFE4F), (0xFF00, 0xFFEF), (0x2190, 0x21FF),
               (0x2460, 0x27BF))
_AMBIGUOUS = "“”‘’…—·×"


def _is_cjk(ch):
    code = ord(ch)
    return any(low <= code <= high for low, high in _CJK_RANGES)


def script_runs(text):
    """[(chunk, is_cjk)]: the string cut where the font has to change."""
    runs = []
    for index, ch in enumerate(text):
        if ch in _AMBIGUOUS:                                   # the sign takes the side of its neighbours
            cjk = index > 0 and _is_cjk(text[index - 1]) or index + 1 < len(text) and _is_cjk(text[index + 1])
        elif ch == " ":
            cjk = runs[-1][1] if runs else False
        else:
            cjk = _is_cjk(ch)
        if runs and runs[-1][1] == cjk:
            runs[-1][0] += ch
        else:
            runs.append([ch, cjk])
    return [(chunk, cjk) for chunk, cjk in runs]


def run(text, size, color, weight=REGULAR):
    """One styled piece of a line: the text, and (size, weight, colour)."""
    return text, (size, weight, color)


class Font:
    """A GDI+ font with what a line needs: how high its letters rise over the baseline, and the line height."""

    def __init__(self, name, style, size):
        family = c_void_p()
        if _family_from_name(name, None, byref(family)) != 0:
            _generic_family(byref(family))
        em, ascent, spacing = c_ushort(), c_ushort(), c_ushort()
        _get_em_height(family, style, byref(em))
        _get_cell_ascent(family, style, byref(ascent))
        _get_line_spacing(family, style, byref(spacing))
        self.handle = c_void_p()
        _create_font(family, float(size), style, UNIT_PIXEL, byref(self.handle))
        _delete_family(family)
        self.ascent = size * ascent.value / em.value
        self.height = size * spacing.value / em.value


_fonts, _space_width, _digit_cells = {}, {}, {}


class Surface:
    """A top-down 32-bit DIB section. GDI+ composes the card straight into its memory (it is also the scan0
    buffer of a GDI+ bitmap with an alpha channel) and UpdateLayeredWindow shows that same memory."""

    def __init__(self, width, height):
        _ensure_started()
        self.width, self.height = width, height
        self.mdc = gdi32.CreateCompatibleDC(None)
        info = BITMAPINFO()
        info.header.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        info.header.biWidth, info.header.biHeight = width, -height
        info.header.biPlanes, info.header.biBitCount = 1, 32
        self.bits = c_void_p()
        self.hbmp = gdi32.CreateDIBSection(self.mdc, byref(info), 0, byref(self.bits), None, 0)
        self.previous = gdi32.SelectObject(self.mdc, self.hbmp)
        self.bitmap = c_void_p()
        if _bitmap_from_scan0(width, height, width * 4, FORMAT_ARGB, self.bits, byref(self.bitmap)) != 0:
            raise OSError("GDI+ could not bind the pixel buffer")
        self.pixels = ctypes.cast(self.bits, POINTER(c_ubyte * (width * height * 4)))

    def premultiply_corners(self, radius):
        """UpdateLayeredWindow wants premultiplied alpha. Inside the card every pixel is opaque; only the
        anti-aliased edge of the four rounded corners is not, and there RGB is scaled by its alpha."""
        w, h, px = self.width, self.height, self.pixels.contents
        side = min(radius + 2, w, h)
        for y0 in range(side):
            for x0 in range(side):
                for x, y in ((x0, y0), (w - 1 - x0, y0), (x0, h - 1 - y0), (w - 1 - x0, h - 1 - y0)):
                    i = (y * w + x) * 4
                    a = px[i + 3]
                    if a and a != 255:
                        px[i] = px[i] * a // 255
                        px[i + 1] = px[i + 1] * a // 255
                        px[i + 2] = px[i + 2] * a // 255

    def show(self, hwnd, corner_radius, opacity=255):
        """Put the buffer on the window (and size the window to it) as a layered, per-pixel-alpha image."""
        self.premultiply_corners(corner_radius)
        screen = user32.GetDC(None)
        try:
            size, origin = wt.SIZE(self.width, self.height), wt.POINT(0, 0)
            blend = BLENDFUNCTION(0, 0, opacity, 1)                  # AC_SRC_OVER, AC_SRC_ALPHA
            user32.UpdateLayeredWindow(hwnd, screen, None, byref(size), self.mdc, byref(origin), 0,
                                       byref(blend), 2)              # ULW_ALPHA
        finally:
            user32.ReleaseDC(None, screen)

    def png_bytes(self, alpha=False):
        """The buffer as a PNG file: opaque RGB (the --shot preview), or RGBA with whatever was left transparent
        kept that way (the icon)."""
        w, h, channels = self.width, self.height, 4 if alpha else 3
        raw = bytes(memoryview(self.pixels.contents))
        rows = []
        for row in range(h):                                       # BGRA -> RGB, or BGRA -> RGBA
            line = raw[row * w * 4:(row + 1) * w * 4]
            out = bytearray(w * channels)
            out[0::channels], out[1::channels], out[2::channels] = line[2::4], line[1::4], line[0::4]
            if alpha:
                out[3::channels] = line[3::4]
            rows.append(b"\x00" + bytes(out))

        def chunk(kind, data):
            return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)

        header = struct.pack(">IIBBBBB", w, h, 8, 6 if alpha else 2, 0, 0, 0)
        return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
                + chunk(b"IDAT", zlib.compress(b"".join(rows), 6)) + chunk(b"IEND", b""))

    def close(self):
        if getattr(self, "bitmap", None):
            _dispose_image(self.bitmap)
            self.bitmap = None
        if getattr(self, "mdc", None):
            gdi32.SelectObject(self.mdc, self.previous)
            gdi32.DeleteObject(self.hbmp)
            gdi32.DeleteDC(self.mdc)
            self.mdc = None


class Canvas:
    """One frame's drawing: a GDI+ graphics over a Surface, and the DPI scale."""

    def __init__(self, surface, scale=1.0):
        self.surface = surface
        self.g = c_void_p()
        _graphics_from_image(surface.bitmap, byref(self.g))
        _set_smoothing(self.g, SMOOTH_ANTI_ALIAS)
        # ClearType, not grey anti-aliasing. Measured on this buffer: GDI+ honours it, the strokes come out on
        # whole pixels with coloured edges, and the alpha channel is left as it is (text only ever lands on the
        # opaque inside of the card). With grey anti-aliasing an 11-pixel Chinese stroke spread over two
        # half-lit columns, which is what made the card look out of focus.
        _set_text_hint(self.g, TEXT_CLEAR_TYPE)
        if scale != 1.0:
            _scale_world(self.g, scale, scale, 0)

    def close(self):
        if self.g:
            _delete_graphics(self.g)
            self.g = None

    # ---- shapes -------------------------------------------------------------------------------
    def _round_path(self, x, y, w, h, r):
        """A rounded rectangle as a path: when w or h is below 2r the radius shrinks to half of it."""
        r = max(0.0, min(r, w / 2, h / 2))
        path = c_void_p()
        _create_path(0, byref(path))                               # FillModeAlternate
        if r == 0:
            _add_line(path, x, y, x + w, y)
            _add_line(path, x + w, y, x + w, y + h)
            _add_line(path, x + w, y + h, x, y + h)
            _add_line(path, x, y + h, x, y)
        else:
            d = 2 * r
            _add_arc(path, x + w - d, y, d, d, 270, 90)
            _add_arc(path, x + w - d, y + h - d, d, d, 0, 90)
            _add_arc(path, x, y + h - d, d, d, 90, 90)
            _add_arc(path, x, y, d, d, 180, 90)
        _close_figure(path)
        return path

    def _brush(self, color):
        brush = c_void_p()
        _create_solid(color, byref(brush))
        return brush

    def _pen(self, color, width):
        pen = c_void_p()
        _create_pen(color, width, UNIT_PIXEL, byref(pen))
        return pen

    def gradient(self, x, y, w, h, c1, c2, vertical=False):
        """A linear gradient brush (the caller frees it with free()). c1 is at the left (or top) edge."""
        a, b = (PointF(x, y), PointF(x, y + h)) if vertical else (PointF(x, y), PointF(x + w, y))
        brush = c_void_p()
        _create_line_brush(byref(a), byref(b), c1, c2, 3, byref(brush))        # WrapModeTileFlipXY: a linear
        _set_line_gamma(brush, 1)                                            # gradient has no Clamp
        return brush

    @staticmethod
    def free(brush):
        _delete_brush(brush)

    def fill_round(self, x, y, w, h, r, color):
        path = self._round_path(x, y, w, h, r)
        brush = self._brush(color)
        _fill_path(self.g, brush, path)
        _delete_brush(brush)
        _delete_path(path)

    def fill_round_gradient(self, x, y, w, h, r, c1, c2):
        path = self._round_path(x, y, w, h, r)
        brush = self.gradient(x, y, w, h, c1, c2)
        _fill_path(self.g, brush, path)
        _delete_brush(brush)
        _delete_path(path)

    def stroke_round(self, x, y, w, h, r, color, width=1.0):
        path = self._round_path(x, y, w, h, r)
        pen = self._pen(color, width)
        _draw_path(self.g, pen, path)
        _delete_pen(pen)
        _delete_path(path)

    def fill_circle(self, cx, cy, radius, color):
        brush = self._brush(color)
        _fill_ellipse(self.g, brush, cx - radius, cy - radius, 2 * radius, 2 * radius)
        _delete_brush(brush)

    def fill_rect(self, x, y, w, h, color):
        brush = self._brush(color)
        _fill_rectangle(self.g, brush, x, y, w, h)
        _delete_brush(brush)

    def line(self, x1, y1, x2, y2, color, width=1.0):
        pen = self._pen(color, width)
        _draw_line(self.g, pen, x1, y1, x2, y2)
        _delete_pen(pen)

    def polyline(self, points, color, width=1.5):
        if len(points) >= 2:
            pen = self._pen(color, width)
            array = (PointF * len(points))(*(PointF(x, y) for x, y in points))
            _draw_lines(self.g, pen, array, len(points))
            _delete_pen(pen)

    @staticmethod
    def _points(points):
        return (PointF * len(points))(*(PointF(x, y) for x, y in points))

    def curve(self, points, color, width=1.5):
        """A smooth line through the points (a cardinal spline, so a curve may overshoot its highest point
        a little: clip the graphics to the chart while drawing it)."""
        if len(points) >= 2:
            array = self._points(points)
            pen = self._pen(color, width)
            _draw_curve(self.g, pen, array, len(points))
            _delete_pen(pen)

    def fill_curve_area(self, points, base_y, brush):
        """What lies between a curve through the points and the line y = base_y."""
        if len(points) >= 2:
            array = self._points(points)
            path = c_void_p()
            _create_path(0, byref(path))                            # FillModeAlternate
            _add_curve(path, array, len(points))
            _add_line(path, points[-1][0], points[-1][1], points[-1][0], base_y)
            _add_line(path, points[-1][0], base_y, points[0][0], base_y)
            _close_figure(path)
            _fill_path(self.g, brush, path)
            _delete_path(path)

    def save(self):
        """The graphics' state (its clip above all) to hand back to restore()."""
        state = c_uint()
        _save_graphics(self.g, byref(state))
        return state.value

    def restore(self, state):
        _restore_graphics(self.g, state)

    def clip_rect(self, x, y, w, h):
        """Narrows the clip to this rectangle until the next restore() (it keeps what clip there was)."""
        _set_clip_rect(self.g, x, y, w, h, 1)                       # CombineModeIntersect

    def glow(self, cx, cy, radius, color, strength=1.0):
        """A soft radial light: transparent at the rim, `color` at `strength` of its opacity in the middle."""
        r = radius
        corners = (PointF * 4)(PointF(cx - r, cy - r), PointF(cx + r, cy - r), PointF(cx + r, cy + r),
                               PointF(cx - r, cy + r))
        brush = c_void_p()
        _create_path_gradient(corners, 4, 4, byref(brush))             # WrapModeClamp
        _pg_center_color(brush, (color & 0x00FFFFFF) | (int((color >> 24) * strength) << 24))
        edge = c_uint(color & 0x00FFFFFF)                             # the same hue, fully transparent
        _pg_surround_colors(brush, byref(edge), byref(c_int(1)))
        _pg_center_point(brush, byref(PointF(cx, cy)))
        _set_pg_gamma(brush, 1)
        path = c_void_p()
        _create_path(0, byref(path))
        _add_line(path, cx - r, cy - r, cx + r, cy - r)
        _add_line(path, cx + r, cy - r, cx + r, cy + r)
        _add_line(path, cx + r, cy + r, cx - r, cy + r)
        _fill_path(self.g, brush, path)
        _delete_path(path)
        _delete_brush(brush)

    def clip_round(self, x, y, w, h, r):
        path = self._round_path(x, y, w, h, r)
        _set_clip_path(self.g, path, 0)                        # CombineModeReplace: the graphics keeps a copy
        _delete_path(path)                                     # of it; the path itself must go, or every frame leaks one

    def unclip(self):
        _reset_clip(self.g)

    def clear(self, color):
        _clear(self.g, color)

    # ---- text ---------------------------------------------------------------------------------
    def font(self, cjk, size, weight):
        """The cached font for Chinese (is_cjk) or Latin at a size and weight."""
        key = (cjk, size, weight)
        if key not in _fonts:
            if cjk:
                _fonts[key] = Font("Microsoft YaHei UI", int(weight > 0), size)
            elif weight == SEMIBOLD:
                _fonts[key] = Font("Segoe UI Semibold", REGULAR, size)
            else:
                _fonts[key] = Font("Segoe UI", int(weight == BOLD), size)
        return _fonts[key]

    def measure(self, font, text):
        """The advance width of a text run drawn with this font. The typographic format drops spaces at
        both ends of a string, and a run that changes font often ends in one: they are added back."""
        width = self._box(font, text).w
        stripped = text.strip()
        if len(stripped) != len(text):
            key = (font.handle.value,)
            if key not in _space_width:
                probe = cv_a = self.measure_raw(font, "a")
                _space_width[key] = self.measure_raw(font, "a a") - 2 * cv_a
            width += (len(text) - len(stripped)) * _space_width[key]
        return width

    def measure_raw(self, font, text):
        return self._box(font, text).w

    def line_height(self, size, weight=REGULAR, cjk=True):
        return self.font(cjk, size, weight).height

    def width(self, runs):
        """How wide the line will be, without drawing it."""
        return sum(piece[3] for piece in self._pieces(runs))

    def _box(self, font, text):
        """Where a text run drawn from (0, 0) ends: the top of its line is y = 0."""
        box = RectF()
        _measure_string(self.g, text, -1, font.handle, byref(RectF(0, 0, 1e6, 1e6)), _format, byref(box), None, None)
        return box

    def _digit_cells(self, font):
        """Segoe UI's figures are all one width, but Segoe UI Semibold's are not (its 1 is narrow): there each
        digit is laid in a cell of the widest one, so a figure that changes does not make its neighbours jump.
        0 means the font needs no cells."""
        key = font.handle.value
        if key not in _digit_cells:
            widths = {self.measure_raw(font, digit) for digit in "0123456789"}
            _digit_cells[key] = max(widths) if len(widths) > 1 else 0
        return _digit_cells[key]

    def _pieces(self, runs):
        """[(text, font, colour, width, shift)]: the runs cut by script, each measured."""
        pieces = []
        for text, (size, weight, color) in runs:
            for chunk, cjk in script_runs(text):
                font = self.font(cjk, size, weight)
                cell, rest = self._digit_cells(font), ""
                piece = lambda t: (t, font, color, self.measure(font, t), 0)
                if cell:
                    for ch in chunk:
                        if ch in "0123456789":
                            if rest:
                                pieces.append(piece(rest))
                                rest = ""
                            width = self.measure_raw(font, ch)
                            pieces.append((ch, font, color, cell, (cell - width) / 2))
                        else:
                            rest += ch
                else:
                    rest = chunk
                if rest:
                    pieces.append(piece(rest))
        return pieces

    def text(self, x, y, runs, align="left"):
        """One line whose top is y. runs: [(text, (size, weight, colour))], all on one baseline.
        Returns the line's width."""
        pieces = self._pieces(runs)
        width = sum(piece[3] for piece in pieces)
        x -= width if align == "right" else width / 2 if align == "center" else 0
        baseline = y + max((font.ascent for _, font, _, _, _ in pieces), default=0)
        for chunk, font, color, w, shift in pieces:
            if chunk.strip():
                brush = self._brush(color)
                _draw_string(self.g, chunk, -1, font.handle, byref(RectF(x + shift, baseline - font.ascent, 1e6, 1e6)),
                             _format, brush)
                _delete_brush(brush)
            x += w
        return width
