"""python -m basalt_widget                        the widget (run it with pythonw.exe: no console)
   python -m basalt_widget --shot KIND MODE FILE [SCALE] [REQUEST_ID] [THEME]
                                                  one card as a PNG, to look at a layout without a window
                                                  (KIND busy | idle | reading | down, MODE compact | detailed,
                                                  REQUEST_ID opens that request's detail, e.g. r_15900,
                                                  THEME dark | black | light)
   python -m basalt_widget --icon FILE            the icon for the shortcuts, drawn with the card's palette
   python -m basalt_widget --version              the panel's version and the basalt series it follows
"""

import struct
import sys


def shot(kind, mode, out, scale=1.0, detail=None, theme=None):
    from . import collector, gdi, view

    height = view.heights()[mode]
    surface = gdi.Surface(round(view.W * scale), round(height * scale))
    canvas = gdi.Canvas(surface, scale)
    try:
        state = collector.sample(kind)
        if theme:
            state["theme"] = theme
        drawn, _ = view.draw(canvas, state, mode, height, None, None, detail)
        with open(out, "wb") as f:
            f.write(surface.png_bytes())
    finally:
        canvas.close()
        surface.close()
    print(f"{out}: {view.W} x {drawn} (scale {scale})")


def icon(out):
    """The widget's icon: the card in miniature, a dark rounded tile with its status light and its initial."""
    from . import gdi, view

    images = []
    for size in (16, 32, 48, 64, 128, 256):
        surface = gdi.Surface(size, size)
        canvas = gdi.Canvas(surface, size / 64)
        canvas.fill_round(1, 1, 62, 62, 14, view.BG)
        canvas.clip_round(1, 1, 62, 62, 14)
        canvas.glow(52, 8, 40, view.GLOW_BLUE, .9)
        canvas.unclip()
        canvas.stroke_round(1.5, 1.5, 61, 61, 13.5, view.HAIRLINE)
        canvas.text(29, -3, [gdi.run("b", 46, view.TEXT, gdi.BOLD)], align="center")
        canvas.fill_circle(47, 47, 8.5, view.BG)
        canvas.fill_circle(47, 47, 6.5, view.GREEN)
        images.append(surface.png_bytes(alpha=True))
        canvas.close()
        surface.close()

    directory, offset = struct.pack("<HHH", 0, 1, len(images)), 6 + 16 * len(images)
    entries, data = b"", b""
    for size, image in zip((16, 32, 48, 64, 128, 256), images):  # a width of 0 means 256
        entries += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(image), offset + len(data))
        data += image
    with open(out, "wb") as f:
        f.write(directory + entries + data)
    print(f"{out}: {len(images)} sizes")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--shot"]:
        shot(argv[1], argv[2], argv[3], float(argv[4]) if len(argv) > 4 else 1.0,
             argv[5] if len(argv) > 5 else None, argv[6] if len(argv) > 6 else None)
        return 0
    if argv[:1] == ["--icon"]:
        icon(argv[1])
        return 0
    if argv[:1] == ["--version"]:
        from . import version
        print(f"basalt-panel {version.VERSION} (basalt {version.MAJOR_MINOR}.x) {version.REPO}")
        return 0
    if argv[:1] == ["--notify"]:
        from .app import announce
        print(f"balloon on the running widget: {announce(argv[1], ' '.join(argv[2:]))}")
        return 0
    if argv[:1] == ["--shortcut"]:                              # a shortcut to the widget at that path
        from .app import make_shortcut
        print(f"{argv[1]}: {'created' if make_shortcut(argv[1]) else 'NOT created'}")
        return 0
    if argv[:1] == ["--autostart"]:
        from .app import set_autostart
        print(f"start at sign-in: {'on' if set_autostart(argv[1] == 'on') else 'unchanged'}")
        return 0
    from .app import run
    return run(argv)


if __name__ == "__main__":
    sys.exit(main())
