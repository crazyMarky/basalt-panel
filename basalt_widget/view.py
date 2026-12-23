"""The card: what goes where, in the compact and in the detailed layout.

draw() reads the snapshot collector.py builds, draws it through a gdi.Canvas and returns the card's height and
where its buttons are (in the card's own pixels, for the window to hit-test). The compact card is the figures
at a glance; the detailed one is charts first: the last minute or two as curves with the numbers on top of
them, and as few words as will say what they are. A colour means the same thing all over the card: blue is a
prompt being read, violet a reply being written.

The height never changes with the data: a widget that grew and shrank with its figures would be maddening, so
every row is always there and shows a dash when there is nothing to put in it.
"""

import math
import time

from . import gdi
from .gdi import BOLD, SEMIBOLD, run

W, PAD, RADIUS = 400, 20, 16
TALL = 2000                          # longer than the detailed card can ever be: the measuring canvas
X0, X1 = PAD, W - PAD                # the content runs between these two
CW = X1 - X0
COMPACT, DETAILED = "compact", "detailed"
BODY, LABEL, HERO, TILE = 11.5, 10.5, 34, 15
SPAN = 60                            # points a chart holds across its width: basalt's minute, the collector's too

# ---- themes ---------------------------------------------------------------------------------
# Three of them: the deep navy the card shipped with, a pure black one for OLED screens, and a paper
# light one. A theme is a plain dict of colours; apply_theme() rebinds the card's colour constants to
# it, and draw() applies the snapshot's theme first, so the whole card follows one setting.
# "sep/track/..." take (hex, opacity): lines and fills that must go dark on the light theme.
THEMES = {
    "dark": dict(bg="#0d101a", text="#e8eaf2", glow_blue="#2b3a67", glow_violet="#3d2b5f", chip="#9fb0d0",
                 sep=("#ffffff", .07), track=("#ffffff", .08), hairline=("#ffffff", .10),
                 panel=("#ffffff", .035), grid=("#ffffff", .06),
                 green="#34d399", green_text="#6ee7b7", amber="#f59e0b", amber_light="#fbbf24",
                 amber_text="#fbbf24", red="#f87171", red_text="#fca5a5",
                 violet="#818cf8", violet_light="#a78bfa", blue="#38bdf8", blue_light="#7dd3fc",
                 cyan="#22d3ee", cyan_light="#67e8f9", teal="#2dd4bf", teal_light="#5eead4", slate="#94a3b8"),
    "black": dict(bg="#000000", text="#dde1ec", glow_blue="#18213d", glow_violet="#241a36", chip="#8fa0c0",
                  sep=("#ffffff", .06), track=("#ffffff", .07), hairline=("#ffffff", .09),
                  panel=("#ffffff", .03), grid=("#ffffff", .05)),
    "light": dict(bg="#eef0f6", text="#1e2436", glow_blue="#b9c6e9", glow_violet="#cdbcec", chip="#5c6b90",
                  sep=("#3a4157", .16), track=("#3a4157", .07), hairline=("#3a4157", .24),
                  panel=("#3a4157", .05), grid=("#3a4157", .10),
                  green="#10b981", green_text="#047857", amber="#d97706", amber_light="#f59e0b",
                  amber_text="#b45309", red="#ef4444", red_text="#b91c1c",
                  violet="#6366f1", violet_light="#818cf8", blue="#0ea5e9", blue_light="#38bdf8",
                  cyan="#0891b2", cyan_light="#22d3ee", teal="#0d9488", teal_light="#2dd4bf", slate="#64748b"),
}
# "black" keeps the dark theme's accents: only the background goes black.
THEMES["black"].update({key: value for key, value in THEMES["dark"].items() if key not in THEMES["black"]})
THEME_NAMES = (("dark", "深色"), ("black", "纯黑"), ("light", "浅色"))


def apply_theme(name=None):
    """Rebind the card's colour constants to a named theme (an unknown name keeps the dark one)."""
    t = THEMES.get(name) or THEMES["dark"]
    for key, value in (
        ("BG", gdi.rgb(t["bg"])), ("TEXT", gdi.rgb(t["text"])),
        ("GLOW_BLUE", gdi.rgb(t["glow_blue"])), ("GLOW_VIOLET", gdi.rgb(t["glow_violet"])),
        ("SEP", gdi.rgb(*t["sep"])), ("TRACK", gdi.rgb(*t["track"])), ("HAIRLINE", gdi.rgb(*t["hairline"])),
        ("PANEL", gdi.rgb(*t["panel"])), ("GRID", gdi.rgb(*t["grid"])), ("CHIP", gdi.rgb(t["chip"])),
        ("GREEN", gdi.rgb(t["green"])), ("GREEN_TEXT", gdi.rgb(t["green_text"])),
        ("AMBER", gdi.rgb(t["amber"])), ("AMBER_LIGHT", gdi.rgb(t["amber_light"])),
        ("AMBER_TEXT", gdi.rgb(t["amber_text"])), ("RED", gdi.rgb(t["red"])), ("RED_TEXT", gdi.rgb(t["red_text"])),
        ("VIOLET", gdi.rgb(t["violet"])), ("VIOLET_LIGHT", gdi.rgb(t["violet_light"])),
        ("BLUE", gdi.rgb(t["blue"])), ("BLUE_LIGHT", gdi.rgb(t["blue_light"])),
        ("CYAN", gdi.rgb(t["cyan"])), ("CYAN_LIGHT", gdi.rgb(t["cyan_light"])),
        ("TEAL", gdi.rgb(t["teal"])), ("TEAL_LIGHT", gdi.rgb(t["teal_light"])), ("SLATE", gdi.rgb(t["slate"])),
    ):
        globals()[key] = value
    globals()["MUTED"], globals()["DIM"], globals()["FAINT"] = muted(.60), muted(.50), muted(.37)


def muted(opacity):
    """The text colour at another opacity (follows the current theme)."""
    return fade(TEXT, opacity)


def fade(color, alpha):
    """The same hue at another opacity."""
    return (int(round(alpha * 255)) << 24) | (color & 0x00FFFFFF)


apply_theme("dark")                                        # the card's colours until a draw says otherwise


def pill(fg, alpha_bg=.12, alpha_edge=.25):
    """(text colour, background, edge) of a status pill in that colour."""
    hue = fg & 0x00FFFFFF
    return fg, (int(alpha_bg * 255) << 24) | hue, (int(alpha_edge * 255) << 24) | hue


def gb(byte_count):
    """Bytes -> GiB, as a number to format."""
    return (byte_count or 0) / 2 ** 30


def count(value):
    return f"{int(value):,}" if value is not None else "—"


def toks(value):
    """A token count the way it reads best: 980, 9,850, 26.7K, 263K, 1.2M. K is 1024 tokens and M is 1024 squared,
    the way a context size is always quoted (this model's 442,368 is 432K, as the header says)."""
    if value is None:
        return "—"
    if value >= 1024 * 1024:
        return f"{value / 1024 ** 2:.1f}M"
    if value >= 1024 * 100:
        return f"{value / 1024:.0f}K"
    if value >= 1024 * 10:
        return f"{value / 1024:.1f}K"
    return f"{int(value):,}"


def big(value):
    """A token total the way it reads best: 11.2 亿, 4.2 万, 980."""
    if value is None:
        return "—"
    if value >= 1e8:
        return f"{value / 1e8:.1f} 亿"
    if value >= 1e4:
        return f"{value / 1e4:.1f} 万"
    return f"{int(value):,}"


def ago(seconds):
    if seconds is None:
        return "—"
    if seconds < 60:
        return f"{int(seconds)} 秒前"
    if seconds < 3600:
        return f"{int(seconds // 60)} 分钟前"
    if seconds < 86400:
        return f"{seconds / 3600:.1f} 小时前"
    return f"{int(seconds // 86400)} 天前"


def clock(stamp):
    return time.strftime("%H:%M:%S", time.localtime(stamp))


def duration(seconds):
    """3 小时 12 分 / 45 秒 / 2 天 3 小时."""
    seconds = int(seconds or 0)
    if seconds < 60:
        return f"{seconds} 秒"
    if seconds < 3600:
        return f"{seconds // 60} 分 {seconds % 60} 秒"
    if seconds < 86400:
        return f"{seconds // 3600} 小时 {seconds % 3600 // 60} 分"
    return f"{seconds // 86400} 天 {seconds % 86400 // 3600} 小时"


def hours(milliseconds):
    return (milliseconds or 0) / 3.6e6


def hms(seconds):
    """"3:12" (hours:minutes) for a tile."""
    seconds = int(seconds or 0)
    return f"{seconds // 3600}:{seconds % 3600 // 60:02d}"


PHASES = {"answering": "生成回答", "thinking": "思考中", "tool call complete": "工具调用完成", "loading": "加载中"}
WEEKDAYS = "一二三四五六日"                               # tm_wday: Monday is 0


def request(st, now):
    """What the request blocks show, sorted out once: whether something runs, its figures, the histories."""
    up = st["service"] == "up"
    m, s = st.get("metrics") or {}, st.get("status") or {}
    live = m.get("live") or {}
    busy = up and live.get("state") not in (None, "idle", "asleep", "unloaded")
    finished = sorted((r for r in m.get("requests") or [] if r.get("time")), key=lambda r: r["time"], reverse=True)
    reading = up and live.get("state") == "reading"        # the prompt is being read: nothing is generated yet
    row = next((r for r in st.get("slots") or [] if r.get("state") == "prefill"), None)
    history = m.get("history") or {}

    def kept(key):
        return [v for v in (history.get(key) or []) if v is not None] if up else []

    return {
        "busy": busy,
        "reading": reading,
        "tok_s": live.get("tok_s"),
        "prefill_rate": live.get("prefill_tok_s_mean"),
        "read_done": row and row.get("prefill_done"),
        "read_total": row and row.get("prompt_tokens"),
        "read_slot": row and row.get("id"),
        "phase": "读入提示" if reading else PHASES.get(live.get("phase") or s.get("phase"), "生成中"),
        "slot": (row and row["id"]) if reading and row else s.get("slot") if busy and s.get("busy") else None,
        "generated": s.get("generated") if busy and s.get("busy") else live.get("generated"),
        "max_tokens": s.get("max_tokens") if busy and s.get("busy") else None,
        "elapsed": s.get("elapsed_s") if busy and s.get("busy") else live.get("elapsed_s"),
        "prompt_tokens": (s.get("prompt_tokens") or live.get("prompt_tokens") or 0) if busy else 0,
        "max_ctx": (m.get("engine") or {}).get("max_context"),
        "slots_total": (live.get("slots") or {}).get("total") or 0,
        "queued": live.get("queued") or 0,
        "last": finished[0] if finished else None,
        "recent": finished[:8],
        "history": kept("tok_s"),
        "prefill_history": kept("prefill_tok_s_mean"),
        "slot_history": [[value for value in (column or []) if value is not None]
                         for column in (history.get("slot_tok_s") or [])] if up else [],
    }


def status_pill(st):
    """(text, text colour, background, edge, dot colour, brand dot colour) for the service state."""
    health = st.get("health") or {}
    if st["service"] == "up":
        return "运行中", *pill(GREEN_TEXT), GREEN, GREEN
    if st["service"] == "loading":
        percent = health.get("percent")
        return f"加载中 {int(percent)}%" if percent is not None else "加载中", *pill(AMBER_TEXT), AMBER, AMBER
    text, colour = ("异常", AMBER_TEXT) if st["service"] == "error" else ("已停止", RED_TEXT)
    return text, *pill(colour, .10, .22), RED, RED


def watchdog_state(wd):
    """('ok' | 'lost' | 'off', text, colour): the watchdog's own last run is what counts."""
    age = wd.get("age")
    if age is None:
        return "off", "未运行", FAINT
    if age > 15 * 60:
        return "lost", f"失联 {ago(age)}", AMBER_TEXT
    return "ok", "守护中", GREEN_TEXT


def trend(st, key):
    """The collector's last minute of one hardware figure, without its gaps."""
    return [value for value in ((st.get("trend") or {}).get(key) or []) if value is not None]


def trace(values, x, y, w, h, peak):
    """The points of a chart: `values` oldest to newest, the newest at the right edge and the others at their
    distance from it (a chart that has just started fills up from the right), zero at the bottom."""
    if len(values) < 2:
        return []
    values = values[-SPAN:]
    peak, step = max(peak, 1e-6), w / (SPAN - 1)
    return [(x + w - (len(values) - 1 - i) * step, y + h - 1 - min(max(value / peak, 0.0), 1.0) * (h - 3))
            for i, value in enumerate(values)]


def slot_value(state, rate, row):
    """What a slot shows: how far its read is while it reads, its rate while it writes."""
    if state == "idle":
        return "—"
    if state == "prefill":
        return f"{(row.get('prefill_done') or 0) / row['prompt_tokens']:.0%}" if row.get("prompt_tokens") else "读入"
    return f"{rate:.0f} t/s"


class Card:
    """One frame: the cursor walks down the card, each block draws itself and leaves the cursor below it."""

    def __init__(self, cv, st, mode, hover=None, now=None, detail=None):
        self.cv, self.st, self.mode, self.hover = cv, st, mode, hover
        self.now = now or time.time()
        self.req = request(st, self.now)
        self.wd = st.get("watchdog") or {}
        self.wd_on = st.get("watchdog_show", True)             # the watchdog panel can be switched off
        self.rel = st.get("release") or {}
        self.detail = detail                                   # the request whose details are open, or None
        self.y = 18.0
        self.hits = {}
        try:
            count = int(st.get("slot_count") or 0)
        except (TypeError, ValueError):
            count = 0
        self.slot_count = count if count >= 1 else 4          # the engine's own count; the grid follows it
        self.slot_rows = self.slot_states()

    @property
    def detailed(self):
        return self.mode == DETAILED

    def slot_states(self):
        """Per slot: (state, rate, the stream's row). Without rows (the stream is down) the last rate in
        basalt's own history says whether the slot works."""
        up = self.st["service"] == "up"
        rows = {}
        for row in self.st.get("slots") or []:                 # the stream's ids may be numbers or strings
            try:
                rows[int(row.get("id"))] = row
            except (TypeError, ValueError):
                pass
        rates = self.req["slot_history"]
        result = []
        for index in range(max(self.slot_count, 1)):
            row = rows.get(index) if up else None
            rate = row.get("tok_s") if row else ((rates[index] or [0])[-1] if index < len(rates) else 0)
            state = row.get("state", "idle") if row else ("decoding" if rate and rate > 0.5 else "idle")
            result.append((state, rate or 0.0, row or {}))
        return result

    # ---- building blocks ------------------------------------------------------------------------
    def section(self, title, right=None, legend=()):
        """A rule, then the title; at the right the section's own hint, rightmost, and the legend of
        coloured squares to its left - a section that explains its colours also says what the hint is."""
        cv = self.cv
        cv.line(X0, self.y, X1, self.y, SEP)
        self.y += 10
        cv.text(X0, self.y, [run(title, LABEL, DIM)])
        x = X1
        if legend:
            x -= self.legend_width(legend)
            self.legend(x, self.y, legend)
        if right:
            if legend:
                x -= 14
            cv.text(x, self.y, right, align="right")
        self.y += cv.line_height(LABEL) + 8

    def legend_width(self, items):
        """How wide legend() makes these."""
        return sum((11 if colour is not None else 0) + self.cv.width([run(word, LABEL, MUTED)]) + 12
                   for word, colour in items) - 12

    def legend(self, x, y, items):
        """Coloured squares with a word each, from x. [(word, colour)]: a word without a colour has no square."""
        for word, colour in items:
            if colour is not None:
                self.cv.fill_rect(x, y + 4, 7, 7, colour)
                x += 11
            x += self.cv.text(x, y, [run(word, LABEL, MUTED)]) + 12

    def advance(self, size=BODY, extra=0.0):
        self.y += self.cv.line_height(size) + extra

    def triple(self, items):
        """Three label-and-value pairs across the width, each left-aligned in a third."""
        for index, (label, value, colour) in enumerate(items):
            runs = [run(label, BODY, muted(.6))]
            if value is not None:
                runs.append(run(value, BODY, colour or TEXT, SEMIBOLD))
            self.cv.text(X0 + index * CW / 3, self.y, runs)

    def pairs(self, items, rows=8, columns=2, line=13):
        """Label and value pairs in a grid, `columns` to a line. The room taken is the size of the block,
        not of the content: a detail opened in place of a chart leaves the card exactly as tall as it was."""
        cv = self.cv
        for index, (label, value) in enumerate(items[:rows * columns]):
            row, column = divmod(index, columns)
            cv.text(X0 + column * CW / columns, self.y + row * line,
                    [run(label + " ", LABEL, muted(.6)), run(value, LABEL, TEXT, SEMIBOLD)])
        self.y += rows * line + 10

    def tiles(self, items, height=44):
        """Numbers over their captions, side by side. [(value, caption, colour)]."""
        cv, gap = self.cv, 8
        width = (CW - gap * (len(items) - 1)) / len(items)
        for index, (value, caption, colour) in enumerate(items):
            x = X0 + index * (width + gap)
            cv.fill_round(x, self.y, width, height, 9, PANEL)
            cv.text(x + 11, self.y + 6, [run(value, TILE, colour or TEXT, SEMIBOLD)])
            cv.text(x + 11, self.y + 25, [run(caption, LABEL, FAINT)])
        self.y += height + 12

    def bar(self, ratio, colour, light, thick=8):
        """A progress bar across the width; returns how far the fill reaches."""
        cv = self.cv
        cv.fill_round(X0, self.y, CW, thick, thick / 2, TRACK)
        width = max(min(ratio, 1.0) * CW, 8.0)
        if ratio > 0:
            cv.fill_round_gradient(X0, self.y, width, thick, thick / 2, colour, light)
        self.y += thick + 8
        return width

    def chart(self, x, y, w, h, lines, peak):
        """Curves over one 0..peak scale in a faint panel. lines: [(values, colour, light, filled)]."""
        cv = self.cv
        cv.fill_round(x, y, w, h, 8, PANEL)
        cv.line(x + 8, y + h / 2, x + w - 8, y + h / 2, GRID)
        state = cv.save()
        cv.clip_round(x + 1, y + 1, w - 2, h - 2, 7)
        for values, colour, light, filled in lines:
            points = trace(values, x + 2, y, w - 4, h, peak)
            if len(points) < 2:
                continue
            if filled:
                brush = cv.gradient(x, y, w, h, fade(light, .26), fade(light, 0), vertical=True)
                cv.fill_curve_area(points, y + h, brush)
                cv.free(brush)
            cv.curve(points, light, 1.5)
        cv.restore(state)

    def chevron(self, cx, cy, up, colour):
        sign = -1 if up else 1
        self.cv.line(cx - 4, cy - sign * 2, cx, cy + sign * 2, colour, 1.4)
        self.cv.line(cx, cy + sign * 2, cx + 4, cy - sign * 2, colour, 1.4)

    def badge(self, x, y, text, colour, background, edge):
        """A pill with a word in it; returns where it ends."""
        cv = self.cv
        width = cv.width([run(text, LABEL, colour, SEMIBOLD)]) + 16
        cv.fill_round(x, y, width, 19, 9.5, background)
        cv.stroke_round(x + .5, y + .5, width - 1, 18, 9, edge)
        cv.text(x + width / 2, y + 2.5, [run(text, LABEL, colour, SEMIBOLD)], align="center")
        return x + width

    # ---- the blocks -----------------------------------------------------------------------------
    def header(self):
        cv = self.cv
        top = self.y
        text, colour, background, edge, dot, brand_dot = status_pill(self.st)
        # the brand tile: the tray icon's look redrawn as vectors - a deep tile, a bold "b", the green dot
        tx, ty, s = X0 + 1, top + 2, 19
        cv.fill_round(tx, ty, s, s, 5, CHIP)
        cv.stroke_round(tx + .5, ty + .5, s - 1, s - 1, 4.5, TRACK)
        cv.text(tx + 3.5, ty - 1, [run("b", 14, TEXT, BOLD)])
        cv.fill_circle(tx + 14, ty + 13.5, 2.6, GREEN)
        brand_w = cv.text(X0 + 26, top - 3, [run("basalt", 17, TEXT, SEMIBOLD)])

        current, latest = self.rel.get("current"), self.rel.get("latest")
        try:
            newer = bool(current and latest and tuple(map(int, latest.split("."))) > tuple(map(int, current.split("."))))
        except ValueError:                                      # a tag that is not three numbers
            newer = False
        x = self.badge(X0 + 26 + brand_w + 9, top, f"v{current}" if current else "v—", CHIP, TRACK, HAIRLINE)
        if newer:
            _, background, edge = pill(AMBER_TEXT, .12, .28)
            self.badge(x + 6, top, f"新版 v{latest}", AMBER_TEXT, background, edge)

        pill_w = cv.width([run(text, BODY, colour, SEMIBOLD)]) + 11 + 7 + 6 + 11
        pill_x = X1 - 28 - pill_w
        cv.fill_round(pill_x, top, pill_w, 21, 10.5, background)
        cv.stroke_round(pill_x + .5, top + .5, pill_w - 1, 20, 10, edge)
        cv.fill_circle(pill_x + 11 + 3.5, top + 10.5, 3.5, dot)
        cv.text(pill_x + 24, top + 2.5, [run(text, BODY, colour, SEMIBOLD)])

        cx, cy, s = X1 - 11, top + 10.5, 4.5                      # the close button
        close = TEXT if self.hover == "close" else FAINT
        cv.line(cx - s, cy - s, cx + s, cy + s, close, 1.3)
        cv.line(cx + s, cy - s, cx - s, cy + s, close, 1.3)
        self.hits["close"] = (X1 - 24, top - 4, 24, 26)

        self.y = top + 27
        engine = (self.st.get("metrics") or {}).get("engine") or {}
        gpu = self.st.get("gpu") or {}
        if self.st["service"] == "up":
            sub = " · ".join(part for part in (engine.get("model"), f"{(engine.get('max_context') or 0) // 1024}K 上下文",
                                               gpu.get("name", "").replace("NVIDIA GeForce ", "")) if part)
        elif self.st["service"] == "loading":
            sub = "正在加载模型，约需 20 秒"
        else:
            if self.wd_on:
                state, _, _ = watchdog_state(self.wd)
                sub = "服务未响应" + (f" · 看门狗 {ago(self.wd.get('age'))}巡检过" if state == "ok" else "")
            else:
                sub = "服务未响应"
        cv.text(X0, self.y, [run(sub, BODY, muted(.5))])
        label = "收起" if self.detailed else "详细"
        colour = TEXT if self.hover == "toggle" else MUTED
        cv.text(X1 - 15, self.y, [run(label, BODY, colour)], align="right")
        self.chevron(X1 - 8, self.y + 7, self.detailed, colour)
        self.hits["toggle"] = (X1 - 62, self.y - 6, 62, 26)
        self.advance(extra=9)

    def speed(self):
        """The request of the moment: how fast, as a number and (detailed) as the last minute's curve, then
        how much of the context it holds."""
        cv, req = self.cv, self.req
        reading = req["reading"]
        history = req["prefill_history"] if reading else req["history"]
        context = req["prompt_tokens"] if req["busy"] else (req["last"] or {}).get("prompt_tokens") or 0
        max_ctx = req["max_ctx"] or 1
        peak = max(history) if history else 0
        if self.detailed:
            right = [run(f"近 60 秒 · 峰值 {peak:,.0f} tok/s", LABEL, FAINT)]
        else:
            right = [run(f"上下文 {toks(context)} / {toks(max_ctx)} tok · {context / max_ctx:.0%}", LABEL, FAINT)]
        self.section("实时请求", right)
        top = self.y
        if req["busy"] and reading:
            rate = req["prefill_rate"] or 0                  # how fast the prompt goes into the cache
            cv.text(X0, top - 3, [run(f"{rate:,.0f}", HERO, TEXT, BOLD), run(" tok/s 读入", 12, muted(.45), SEMIBOLD)])
            where = req["phase"] + (f" · 槽 s{req['read_slot']}" if req["read_slot"] is not None else "")
            cv.text(X1, top + 3, [run(f"{where} · 已用 {duration(req['elapsed'])}", BODY, MUTED)], align="right")
            second = (f"已读 {toks(req['read_done'])} / {toks(req['read_total'])} tok"
                      if req["read_done"] is not None else "正在把提示读进缓存")
            cv.text(X1, top + 20, [run(second, BODY, TEXT, SEMIBOLD)], align="right")
        elif req["busy"]:
            tok_s = req["tok_s"] or 0
            cv.text(X0, top - 3, [run(f"{tok_s:.1f}", HERO, TEXT, BOLD), run(" tok/s", 12, muted(.45), SEMIBOLD)])
            first = req["phase"] + (f" · 槽 s{req['slot']}" if req["slot"] is not None else "") + f" · 已用 {duration(req['elapsed'])}"
            cv.text(X1, top + 3, [run(first, BODY, MUTED)], align="right")
            second = f"本次已生成 {toks(req['generated'])} tok"
            if req["max_tokens"]:
                second += f" / {toks(req['max_tokens'])}"
            cv.text(X1, top + 20, [run(second, BODY, TEXT, SEMIBOLD)], align="right")
        else:
            idle = self.st["service"] == "up"
            cv.text(X0, top + 12, [run("空闲" if idle else "—", 24, MUTED if idle else FAINT)])
            last = req["last"] if idle else None
            if last:
                rate = last.get("decode_tok_s") or 0
                cv.text(X1, top + 22, [run(f"上次 {clock(last['time'])} · ", BODY, MUTED),
                                       run(f"{toks(last.get('output_tokens'))} tok", BODY, TEXT, SEMIBOLD),
                                       run(f" @ {rate:.0f} tok/s" if rate > 0 else "，没有输出", BODY, MUTED)],
                        align="right")
            elif self.st["service"] == "loading":
                cv.text(X1, top + 22, [run("模型加载中，稍候即可使用", BODY, AMBER_TEXT)], align="right")
            elif not idle:
                if self.wd_on:
                    state = watchdog_state(self.wd)[0]
                    waiting = ("看门狗将在下次巡检时拉起", MUTED) if state == "ok" else ("看门狗失联，需手动启动", AMBER_TEXT)
                else:
                    waiting = ("服务未响应，可手动启动 basalt", MUTED)
                cv.text(X1, top + 22, [run(waiting[0], BODY, waiting[1])], align="right")
        self.y = top + 44

        colour, light = (BLUE, BLUE_LIGHT) if reading else (VIOLET, VIOLET_LIGHT)
        if self.detailed:
            # an idle service has a flat line at zero: kept, but dim, so that it does not read as activity
            self.chart(X0, self.y, CW, 64, [(history, colour, light if req["busy"] else fade(light, .4), True)], max(peak, 40.0))
            self.y += 64 + 8
        reached = req["read_done"] if reading and req["read_done"] is not None else context   # of the bar
        self.bar(reached / max_ctx, colour, light)
        if self.detailed:
            if req["busy"]:
                meta = [run("上下文 ", BODY, MUTED), run(toks(context), BODY, TEXT, SEMIBOLD),
                        run(f" / {toks(max_ctx)} tok（{context / max_ctx:.0%}）", BODY, MUTED)]
            elif context:
                meta = [run("上次上下文 ", BODY, MUTED), run(toks(context), BODY, TEXT, SEMIBOLD),
                        run(f" / {toks(max_ctx)} tok（{context / max_ctx:.0%}）", BODY, MUTED)]
            else:
                meta = [run("尚无请求" if self.st["service"] == "up" else "服务恢复后显示", BODY, FAINT)]
            cv.text(X0, self.y, meta)
            self.advance(extra=12)
        else:
            self.y += 4

    def slots(self):
        if self.detailed:
            self.slot_charts()
        else:
            self.slot_chips()

    def slot_chips(self):
        """The compact card's slot strip: one chip per slot, lit while it works. At most four to a row;
        one to three slots sit in a single, wider row; more flow onto further rows."""
        cv = self.cv
        count = max(len(self.slot_rows), 1)
        per_row, gap, height = min(count, 4), 8, 30
        width = (CW - gap * (per_row - 1)) / per_row
        for index, (state, rate, row) in enumerate(self.slot_rows):
            line, col = divmod(index, per_row)
            x, top = X0 + col * (width + gap), self.y + line * (height + 12)
            busy = state != "idle"
            tint, light = (BLUE, BLUE_LIGHT) if state == "prefill" else (VIOLET, VIOLET_LIGHT)
            cv.fill_round(x, top, width, height, 9, fade(tint, .16) if busy else TRACK)
            cv.text(x + 9, top + 8, [run(f"s{index}", LABEL, TEXT if busy else FAINT, SEMIBOLD)])
            cv.text(x + width - 9, top + 8, [run(slot_value(state, rate, row), LABEL, light if busy else FAINT, SEMIBOLD)],
                    align="right")
        self.y += ((count + per_row - 1) // per_row) * (height + 12)

    def slot_charts(self):
        """The slots side by side, each with its rate over the last minute on one scale shared by all of
        them, then how much of its context its conversation holds. At most four to a row; one to three
        slots sit in a single, wider row; more flow onto further rows."""
        cv, req, up = self.cv, self.req, self.st["service"] == "up"
        active = sum(1 for state, _, _ in self.slot_rows if state != "idle")
        kv = ((self.st.get("metrics") or {}).get("live") or {}).get("kv") or {}
        right = f"进行中 {active} / {self.slot_count}" + (f" · 排队 {req['queued']}" if req["queued"] else "")
        if kv and up:
            right += f" · KV {toks(kv.get('used_tokens'))} / {toks(kv.get('capacity_tokens'))} tok"
        self.section("槽位", [run(right, LABEL, FAINT)], legend=(("生成", VIOLET_LIGHT), ("读入", BLUE_LIGHT)))
        count = max(len(self.slot_rows), 1)
        per_row, gap, height = min(count, 4), 8, 72
        width = (CW - gap * (per_row - 1)) / per_row
        history = req["slot_history"]
        peak = max([max(column) for column in history if column] + [40.0])
        for index, (state, rate, row) in enumerate(self.slot_rows):
            line, col = divmod(index, per_row)
            x, top = X0 + col * (width + gap), self.y + line * (height + 12)
            busy = state != "idle"
            tint, light = (BLUE, BLUE_LIGHT) if state == "prefill" else (VIOLET, VIOLET_LIGHT)
            cv.fill_round(x, top, width, height, 10, fade(tint, .10) if busy else TRACK)
            values = [value for value in (history[index] if index < len(history) else []) if value is not None]
            saved = cv.save()
            cv.clip_round(x + 4, top + 4, width - 8, 32, 7)
            points = trace(values, x + 6, top + 5, width - 12, 29, peak)
            if len(points) >= 2:
                ink = light if busy else fade(light, .35)     # an idle slot's flat line at zero is kept dim
                brush = cv.gradient(x, top, x + width, top + 35, fade(ink, .30), fade(ink, 0), vertical=True)
                cv.fill_curve_area(points, top + 35, brush)
                cv.free(brush)
                cv.curve(points, ink, 1.3)
            cv.restore(saved)
            cv.text(x + 9, top + 39, [run(f"s{index}", LABEL, TEXT if busy else FAINT, SEMIBOLD)])
            cv.text(x + width - 9, top + 39, [run(slot_value(state, rate, row), LABEL, light if busy else FAINT, SEMIBOLD)],
                    align="right")
            used, n_ctx = row.get("ctx_used") or 0, row.get("n_ctx") or 1   # the slot's conversation
            cv.fill_round(x + 9, top + 61, width - 18, 3, 1.5, TRACK)
            if used:
                cv.fill_round_gradient(x + 9, top + 61, max((width - 18) * min(used / n_ctx, 1.0), 3), 3, 1.5, tint, light)
        self.y += ((count + per_row - 1) // per_row) * (height + 12)

    def gpu(self):
        cv, g = self.cv, self.st.get("gpu")
        used, total = gb(g and g.get("mem_used")), gb(g and g.get("mem_total"))
        ratio = used / total if g and total else 0
        hot = ratio >= .97
        temp = g.get("temp") if g else None
        if not self.detailed:
            self.section("GPU 显存", [run(f"{used:.1f} / {total:.1f} GB" if g else "—", LABEL, MUTED)])
            self.bar(ratio, RED if hot else BLUE, RED if hot else BLUE_LIGHT)
            self.y += 7
            self.triple([("利用率 ", f"{g['util']:.0f}%" if g else None, TEXT),
                         ("温度 ", f"{temp:.0f}°C" if temp is not None else None, AMBER_TEXT if temp is not None and temp >= 80 else TEXT),
                         ("功耗 ", f"{g['power']:.0f} / {g['power_limit']:.0f} W" if g else None, TEXT)])
            self.advance(extra=12)
            return
        limit = g.get("power_limit") if g and g.get("power_limit") else 250
        self.section("GPU", [run("近 60 秒", LABEL, FAINT)], legend=(("利用率", CYAN), ("功耗", AMBER)))
        self.chart(X0, self.y, CW, 58, [(trend(self.st, "util"), CYAN, CYAN_LIGHT, True),
                                        ([value / limit * 100 for value in trend(self.st, "power")], AMBER, AMBER_LIGHT, False)], 100)
        self.y += 58 + 8
        self.tiles([("—", "利用率", None), ("—", "温度", None), ("—", "功耗", None)] if not g else
                   [(f"{g['util']:.0f}%", "利用率", TEXT),
                    (f"{temp:.0f}°C", "温度", AMBER_TEXT if temp is not None and temp >= 80 else TEXT),
                    (f"{g['power']:.0f} W", f"功耗 · 上限 {limit:.0f} W", TEXT)])
        self.bar(ratio, RED if hot else BLUE, RED if hot else BLUE_LIGHT)
        parts = self.vram_parts(g, ratio)
        legend = [("显存", BLUE_LIGHT), (f"{used:.1f} / {total:.1f} GB", None)] + parts
        self.legend(X0, self.y, legend)
        self.y += self.cv.line_height(LABEL) + 12

    def vram_parts(self, g, ratio):
        """Inside the video memory bar: what the model's experts, the KV cache and the rest of basalt's share
        take, then everything else on the card. Returns the legend as [(word, colour)]."""
        cv = self.cv
        parts = (((self.st.get("metrics") or {}).get("hardware") or {}).get("gpus") or [{}])[0].get("vram_parts")
        if self.st["service"] != "up" or not parts or not g or not g.get("mem_used"):
            return []
        width = max(min(ratio, 1.0) * CW, 8.0)
        left, legend, base = X0, [], self.y - 16                 # the bar was drawn just above
        state = cv.save()
        cv.clip_round(X0, base, width, 8, 4)                    # the segments keep the bar's rounded ends
        for name, key, colour in (("专家", "experts", VIOLET), ("KV", "kv", TEAL), ("其余", "other", SLATE)):
            size = max(gb(parts.get(key)), 0.0)
            legend.append((f"{name} {size:.1f}G" if size >= 1 else f"{name} {size * 1024:.0f}M", colour))
            share = min(size / gb(g["mem_used"]), 1.0) * width
            cv.fill_rect(left, base, share, 8, colour)
            left += share
        cv.restore(state)
        rest = gb(g["mem_used"]) - sum(gb(parts.get(key)) for key in ("experts", "kv", "other"))   # other programs
        legend.append((f"其他 {rest:.1f}G" if rest >= 1 else f"其他 {rest * 1024:.0f}M", BLUE_LIGHT))
        return legend

    def memory(self):
        cv, mem, procs = self.cv, self.st.get("mem"), self.st.get("procs") or {}
        total, used = gb(mem and mem.get("total")), gb(mem and mem.get("total") - mem.get("avail"))
        cpu = self.st.get("cpu")
        own = gb(procs.get("working_set")) if procs else None
        full = total and used / total >= .9
        if not self.detailed:
            self.section("内存", [run(f"{used:.1f} / {total:.1f} GB" if mem else "—", LABEL, MUTED)])
            self.bar(used / total if total else 0, TEAL, TEAL_LIGHT)
            self.y += 7
            commit = (gb(mem["commit_total"] - mem["commit_avail"]), gb(mem["commit_total"])) if mem else (None, None)
            self.triple([("basalt ", f"{own:.1f} GB" if own is not None else None, TEXT),
                         ("CPU ", f"{cpu:.0f}%" if cpu is not None else None, TEXT),
                         ("已提交 ", f"{commit[0]:.0f} / {commit[1]:.0f} GB" if mem else None, TEXT)])
            self.advance(extra=12)
            return
        self.section("内存", [run("近 60 秒", LABEL, FAINT)], legend=(("已用", TEAL), ("basalt 进程", VIOLET_LIGHT)))
        self.chart(X0, self.y, CW, 58, [(trend(self.st, "ram"), TEAL, TEAL_LIGHT, True),
                                        (trend(self.st, "basalt"), VIOLET, VIOLET_LIGHT, False)], total or 1)
        self.y += 58 + 8
        self.tiles([("—", "已用", None), ("—", "basalt 进程", None), ("—", "CPU 负载", None)] if not mem else
                   [(f"{used:.1f} GB", f"已用 · 共 {total:.1f} GB", AMBER_TEXT if full else TEXT),
                    (f"{own:.1f} GB" if own is not None else "—", "basalt 进程", VIOLET_LIGHT),
                    (f"{cpu:.0f}%" if cpu is not None else "—", "CPU 负载", TEXT)])

    def request_log(self):
        """The last requests as plain sentences, newest at the bottom. A quiet line says what the request
        did; an amber line says what it was slow at - re-reading a context the cache had lost, generation
        dragged down by a busy GPU, or an interrupted one. The header sums the recent window in three
        figures. Clicking a line opens it in full."""
        cv, rows = self.cv, 8
        recent = list((self.st.get("history") or {}).get("recent") or [])[:rows][::-1]
        opened = self._opened(recent)
        if opened is not None:
            self.request_detail(opened)
            return
        agg = (self.st.get("history") or {}).get("agg") or {}
        head = []
        if agg.get("count"):
            head.append(f"{agg['count']} 根")
        if agg.get("reused") is not None:
            head.append(f"复用 {agg['reused']:.1%}")
        if agg.get("wait"):
            head.append(f"等待共 {agg['wait'] / 60:.1f} 分" if agg["wait"] >= 60 else f"等待共 {agg['wait']:.0f} 秒")
        self.section("最近请求", [run("点击看明细", LABEL, FAINT)],
                     legend=(((" · ".join(head)), None),) if head else None)
        for index in range(rows):
            top = self.y + index * 13 + 3
            row = recent[index] if index < len(recent) else None
            if row is None:
                continue
            name = f"req:{row.get('id')}"
            self.hits[name] = (X0, top - 3, CW, 13)
            hovered = self.hover == name
            tone = TEXT if hovered else MUTED
            runs = [run(clock(row["time"]), LABEL, FAINT if not hovered else TEXT)]
            ttft, decode, out = row.get("ttft_s"), row.get("decode_tok_s"), row.get("output_tokens") or 0
            re_read = (row.get("prompt_tokens") or 0) - (row.get("reused") or 0)
            if row.get("finish") and row["finish"] != "stop":
                runs.append(run(f"中断（{row['finish']}）", LABEL, RED_TEXT))
            elif (ttft or 0) >= 2.5:
                if re_read >= 5000:
                    k = re_read / 1000
                    runs.append(run(f"首字 {ttft:.0f} 秒 · 重读 {k:.0f}K" if k >= 10 else f"首字 {ttft:.1f} 秒 · 重读 {k:.1f}K",
                                    LABEL, AMBER_TEXT))
                elif (row.get("prompt_tokens") or 0) >= 100000:
                    runs.append(run(f"首字 {ttft:.0f} 秒 · {(row['prompt_tokens'] + 5000) // 10000} 万字上下文",
                                    LABEL, AMBER_TEXT))
                else:
                    runs.append(run(f"首字 {ttft:.1f} 秒", LABEL, AMBER_TEXT))
            elif decode is not None and decode < 60 and out >= 200:
                runs.append(run(f"生成仅 {decode:.0f} 字/秒 · GPU 被挤", LABEL, AMBER_TEXT))
            else:
                runs.append(run(f"生成 {out:,} 字 · {decode:.0f} 字/秒" if decode is not None else "生成 —",
                                LABEL, tone))
            cv.text(X0, top - 3, runs)
            whole = row.get("duration_s") or 0
            label = f"{whole:.1f} s" if whole < 10 else f"{whole:.0f} s"
            cv.text(X1, top - 3, [run(label, LABEL, MUTED)], align="right")
        self.y += rows * 13 + 10

    def _opened(self, requests):
        """The request whose details are open: one of the bars on the card, or one history.sqlite3 kept
        after basalt's own window (ten requests) had rotated past it."""
        if not self.detail:
            return None
        for row in list(requests) + list((self.st.get("history") or {}).get("recent") or []):
            if str(row.get("id")) == str(self.detail):
                return row
        return None

    def request_detail(self, req):
        """One request in full: what it cost, how fast it went, and what the speculative decoding made of
        it. The 返回 button sits where the bars' caption was, and the block is the same size as the bars."""
        cv = self.cv
        top = self.y
        back = TEXT if self.hover == "req:back" else MUTED
        self.section(f"请求明细 {req.get('id') or ''}", [run("返回", BODY, back)])
        width = cv.width([run("返回", BODY, back)])
        self.hits["req:back"] = (X1 - width - 9, top + 7, width + 18, cv.line_height(BODY) + 8)

        def measure(value, suffix, digits=1):
            return f"{value:.{digits}f}{suffix}" if value is not None else "—"

        offered = req.get("drafts_offered")
        self.pairs([
            ("时间", clock(req["time"]) if req.get("time") else "—"),
            ("槽", f"s{req['slot']}" if req.get("slot") is not None else "—"),
            ("接口", req.get("path") or "—"),
            ("结束", req.get("finish") or "—"),
            ("总用时", measure(req.get("duration_s"), " 秒")),
            ("读入", measure((req.get("prompt_ms") or 0) / 1000, " 秒")),
            ("提示", f"{toks(req.get('prompt_tokens'))} tok"),
            ("复用", f"{toks(req.get('reused'))} tok"),
            ("命中率", measure(100 * req.get("hit_rate"), "%") if req.get("hit_rate") is not None else "—"),
            ("输出", f"{toks(req.get('output_tokens'))} tok"),
            ("生成", measure(req.get("decode_tok_s"), " tok/s", 0)),
            ("首字延迟", measure(req.get("ttft_s"), " 秒", 2)),
            ("草稿接受", f"{req.get('drafts_accepted') or 0:,} / {offered:,}" if offered else "—"),
            ("接受率", measure(100 * req.get("drafts_accepted") / offered, "%") if offered else "—"),
            ("草稿长度", measure(req.get("draft_len"), "", 2)),
            ("PCIe / SSD", " / ".join(f"{value:.0%}" if value is not None else "—"
                                      for value in (req.get("pcie_share"), req.get("ssd_share")))),
        ])

    def totals(self):
        """Since the counters began: four numbers, then how the time went between reading and writing."""
        cv, m = self.cv, self.st.get("metrics") or {}
        t = m.get("totals") or {}
        since = time.strftime("%m-%d", time.localtime(t["since"])) if t.get("since") else None
        self.section("累计", [run(f"自 {since} 起" if since else "—", LABEL, FAINT)])
        reuse = (t.get("reused") or 0) / t["prompt"] if t.get("prompt") else None
        read, written = hours(t.get("prompt_ms")), hours(t.get("decode_ms"))
        self.tiles([(count(t.get("requests")), "次请求", TEXT), (big(t.get("prompt")), "输入 tok", TEXT),
                    (f"{reuse:.1%}" if reuse is not None else "—", "缓存复用", GREEN_TEXT),
                    (hms(self.now - m["started"]) if m.get("started") else "—", "已运行 时:分", TEXT)], height=42)
        whole = read + written
        width = self.bar(read / whole if whole else 0, BLUE, BLUE_LIGHT)   # always drawn: an empty one keeps the height
        if whole:
            base = self.y - 16
            state = cv.save()
            cv.clip_round(X0, base, CW, 8, 4)
            cv.fill_rect(X0 + width, base, CW - width, 8, VIOLET)
            cv.restore(state)
            self.legend(X0, self.y, [(f"读入 {read:.1f} 小时", BLUE), (f"生成 {written:.1f} 小时", VIOLET_LIGHT)])
        self.y += self.cv.line_height(LABEL) + 12

    def today(self):
        """What the widget remembered: today's counters and the last seven days. basalt keeps its own only
        since the server started, and only the last ten requests; history.sqlite3 keeps these."""
        cv = self.cv
        history = self.st.get("history") or {}
        day = history.get("today") or {}
        drafts = day.get("drafts") or {}
        prices = history.get("prices") or (0, 0)
        reuse, accepted = day.get("reuse"), drafts.get("rate")
        parts = [f"复用 {reuse:.1%}" if reuse is not None else "复用 —",
                 f"草稿接受 {accepted:.1%}" if accepted is not None else "草稿接受 —"]
        title = "今日 · 近 7 天"
        room = CW - cv.width([run(title, LABEL, DIM)]) - 14               # the title is on the left
        while len(parts) > 1 and cv.width([run(" · ".join(parts), LABEL, FAINT)]) > room:
            parts.pop()                                                   # the least important goes first
        self.section(title, [run(" · ".join(parts), LABEL, FAINT)])
        cost = day.get("cost")
        self.tiles([(count(day.get("requests")), "今日请求", TEXT),
                    (toks(day.get("prompt")), "今日输入 tok", TEXT),
                    (toks(day.get("written")), "今日输出 tok", TEXT),
                    (f"${cost:,.2f}" if cost is not None else "—", "今日成本",
                     GREEN_TEXT if cost is not None else None)], height=42)
        self.week_chart(history.get("week") or [], bool(day.get("priced")))

    def week_chart(self, week, priced=False):
        """The last seven days as stacked bars: the tokens the cache already held (teal) under the ones it
        did not (blue), today's bar in full colour. basalt's own history is a minute long; this is the
        widget's, and it outlives both the server and the widget being restarted."""
        cv = self.cv
        top, height = self.y, 34
        rows = [row for row in week if isinstance(row, dict)][-7:]
        cv.fill_round(X0, top, CW, height, 8, PANEL)
        cv.line(X0 + 8, top + height / 2, X1 - 8, top + height / 2, GRID)
        peak = max([max(row.get("prompt") or 0 for row in rows)] + [1]) if rows else 0
        if rows:
            slot, usable = CW / len(rows), height - 8
            bar = min(slot - 16, 26)
            for index, row in enumerate(rows):
                x = X0 + index * slot + (slot - bar) / 2
                held = min(row.get("reused") or 0, peak) / peak * usable
                fresh = min(max((row.get("prompt") or 0) - (row.get("reused") or 0), 0), peak) / peak * usable
                today = bool(row.get("today"))
                if held > 0:
                    cv.fill_round(x, top + height - 4 - held, bar, held, 3, TEAL if today else fade(TEAL, .5))
                if fresh > 0:                                       # a sliver of new tokens still gets seen
                    fresh = max(fresh, 3.0)
                    cv.fill_round(x, top + height - 4 - held - fresh, bar, fresh, 3,
                                  BLUE_LIGHT if today else fade(BLUE, .55))
        else:
            cv.text(X0 + 10, top + 11, [run("历史从今日开始积累", LABEL, FAINT)])
        self.y = top + height + 5
        slot = CW / max(len(rows), 1)
        for index, row in enumerate(rows):
            try:
                stamp = time.mktime(time.strptime(row.get("day") or "", "%Y-%m-%d"))
                name = WEEKDAYS[time.localtime(stamp).tm_wday]
            except ValueError:
                name = "·"
            today = bool(row.get("today"))
            runs = [run(name, 9, TEXT, SEMIBOLD)] if today else [run(name, 9, FAINT)]
            cv.text(X0 + index * slot + slot / 2, self.y, runs, align="center")
        self.y += cv.line_height(9) + 6
        legend = [("复用", TEAL), ("新增", BLUE)]
        x = X0 + self.legend_width(legend) + 10
        self.legend(X0, self.y, legend)
        prices = (self.st.get("history") or {}).get("prices") or (0, 0)
        note = f"峰值 {toks(peak)} tok/日" if peak else "尚无记录"
        note += f" · 定价 ${prices[0]:g} / ${prices[1]:g} 每百万 tok" if priced else " · 未定价"
        cv.text(x, self.y, [run(note, LABEL, FAINT)])
        self.y += cv.line_height(LABEL) + 10

    def footer(self):
        cv = self.cv
        cv.line(X0, self.y, X1, self.y, SEP)
        self.y += 13
        if self.wd_on:
            state, text, colour = watchdog_state(self.wd)
            width = cv.text(X0, self.y, [run("看门狗", BODY, muted(.75))])
            tw = cv.width([run(text, LABEL, colour, SEMIBOLD)])
            px = X0 + width + 8
            cv.fill_round(px, self.y - 1, tw + 26, 19, 9.5, TRACK)
            cv.fill_circle(px + 9.5, self.y + 8.5, 3, GREEN if state == "ok" else AMBER if state == "lost" else FAINT)
            cv.text(px + 16, self.y + 2, [run(text, LABEL, colour, SEMIBOLD)])
            x = px + tw + 26 + 10
            if state == "ok":
                x += cv.text(x, self.y + 1, [run(f"{ago(self.wd['age'])}巡检", LABEL, MUTED)]) + 8
            if state != "off" and self.wd.get("today"):
                cv.text(x, self.y + 1, [run(f"今日干预 {self.wd['today']} 次", LABEL, AMBER_TEXT)])
        elif not self.detailed:
            cv.text(X0, self.y + 1, [run(clock(self.now), LABEL, FAINT)])   # nothing to guard: just the time
        if self.detailed:
            colour = TEXT if self.hover == "console" else MUTED
            width = cv.text(X1, self.y, [run("打开 basalt 控制台", BODY, colour)], align="right")
            x = X1 - width - 7
            cv.line(x, self.y + 11, x + 7, self.y + 4, colour, 1.3)
            cv.line(x + 7, self.y + 4, x + 4, self.y + 4, colour, 1.3)
            cv.line(x + 7, self.y + 4, x + 7, self.y + 7, colour, 1.3)
            self.hits["console"] = (x - 13, self.y - 6, width + 26, 27)
        elif self.wd_on:
            cv.text(X1, self.y + 1, [run(clock(self.now), LABEL, FAINT)], align="right")
        self.y += cv.line_height(BODY) + 15


def draw(cv, st, mode, height=None, hover=None, now=None, detail=None):
    """The whole card. height is the size the window was given (the clip and the background are cut to it);
    without it the card is drawn full length and only its height is wanted. Returns (height, buttons).
    The snapshot's "theme" chooses the palette; "detail" is the request whose details are open."""
    apply_theme(st.get("theme") if isinstance(st, dict) else None)
    height = height or TALL
    cv.clip_round(0, 0, W, height, RADIUS)
    cv.clear(0)
    cv.fill_round(0, 0, W, height, RADIUS, BG)
    cv.glow(W * .86, -30, 300, GLOW_BLUE, .85)
    cv.glow(W * .08, height * .78, 300, GLOW_VIOLET, .9)
    cv.stroke_round(.5, .5, W - 1, height - 1, RADIUS, HAIRLINE)
    card = Card(cv, st, mode, hover, now, detail)
    card.header()
    card.speed()
    card.slots()
    card.gpu()
    card.memory()
    if mode == DETAILED:
        card.request_log()
        card.totals()
        card.today()
    card.footer()
    cv.unclip()
    return math.ceil(card.y), card.hits


ROW_HEIGHT = {COMPACT: 42, DETAILED: 84}         # what one further row of slot chips / charts adds


def slot_rows(state=None):
    """How many rows the slot grid needs: the chips flow at most four to a row, one to three slots sit
    in a single (wider) row. The count comes from the engine; a missing one counts as four."""
    try:
        count = int((state or {}).get("slot_count") or 4)
    except (TypeError, ValueError):
        count = 4
    count = max(count, 1)
    return -(-count // min(count, 4))


def heights(state=None):
    """How tall each layout is: the base card (one row of slots) measured by drawing it once, plus a
    row's height for every further row the engine's slot count needs."""
    surface = gdi.Surface(W, TALL)
    cv = gdi.Canvas(surface)
    try:
        blank = {"service": "down", "metrics": None}
        base = {mode: draw(cv, blank, mode)[0] for mode in (COMPACT, DETAILED)}
    finally:
        cv.close()
        surface.close()
    extra = slot_rows(state) - 1
    return {mode: base[mode] + extra * ROW_HEIGHT[mode] for mode in (COMPACT, DETAILED)}
