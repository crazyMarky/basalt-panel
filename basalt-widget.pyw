"""The widget's entry: start it with pythonw.exe (no console window), from the desktop shortcut or the Start-up
folder. A second start brings the running one forward instead."""
import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))                                # a shortcut names the file; Python adds its folder

try:
    from basalt_widget.__main__ import main
except Exception:                                            # no console under pythonw: the log is the only witness
    (HERE / "basalt-widget.log").open("a", encoding="utf-8").write(traceback.format_exc())
    sys.exit(1)

sys.exit(main())
