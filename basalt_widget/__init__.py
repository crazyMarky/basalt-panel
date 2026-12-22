"""The basalt desktop widget: a frameless, always-on-top card with the model server's live figures and the
machine's load beside them. Nothing here needs a package beyond Python itself: the window and the drawing are
Windows' own APIs through ctypes.

    pythonw basalt-widget.pyw            the widget
    python -m basalt_widget --shot ...   one card as a PNG, to look at the layout without a window
"""
