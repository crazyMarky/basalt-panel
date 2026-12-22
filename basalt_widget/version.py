"""The panel's own version, and the rule it follows.

The first two numbers are basalt's: a panel is built for the servers it monitors, so it moves when basalt
moves (0.10.x -> 0.11.x) and never claims to work with a series it was not built against. The last number
is the panel's own and moves whenever the panel changes - so 0.10.1, 0.10.2 ... are the panel's releases
inside basalt's 0.10 series, and the first panel for basalt 0.11 is 0.11.0.

    python -m basalt_widget --version        what is running
"""

MAJOR_MINOR = "0.10"            # the basalt series this panel is built for
PATCH = 1                       # the panel's own releases inside that series
VERSION = f"{MAJOR_MINOR}.{PATCH}"
REPO = "https://github.com/crazyMarky/basalt-panel"


def series(version):
    """The first two numbers of a version, as a comparable tuple (a malformed one as None)."""
    try:
        return tuple(int(part) for part in str(version).lstrip("v").split(".")[:2])
    except ValueError:
        return None


def follows(running):
    """"up to date" | "behind" | "ahead" | None: how the panel's series compares with the basalt that runs.
    The panel is behind when basalt has moved to a newer series than the one it was built for."""
    here, there = series(MAJOR_MINOR), series(running)
    if not here or not there:
        return None
    return "up to date" if here == there else ("behind" if there > here else "ahead")


def about(running=None):
    """The two lines the 关于 menu item shows (and puts on the clipboard)."""
    state = follows(running)
    line = f"面板 v{VERSION} · 对齐 basalt {MAJOR_MINOR}.x"
    if state == "behind":
        line += f"（运行的是 {running}，面板 built for {MAJOR_MINOR}.x）"
    elif running:
        line += f" · 正在监控 {running}"
    return [line, REPO]