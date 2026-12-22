"""The watchdog's scheduled task, from the widget's menu instead of from a PowerShell window: installed,
run now, ended and removed with schtasks, Windows' own tool. What it reports is parsed from its output;
the state words are the system's own (就绪 / 正在运行 on a Chinese Windows), so a foreign language is told
from the exit code and from whichever of those words does appear."""

import csv
import ctypes
import io
import locale
import subprocess

TASK = "Basalt Watchdog"
FLAGS = subprocess.CREATE_NO_WINDOW


def _decodings():
    """The encodings Windows' own tools may have written in, best guess first: UTF-8, the locale's, and
    the console's code page (which is what schtasks actually uses - 936 on a Chinese Windows)."""
    names = ["utf-8", locale.getpreferredencoding(False)]
    try:
        names.append("cp%d" % ctypes.WinDLL("kernel32").GetConsoleOutputCP())
    except OSError:
        pass
    return list(dict.fromkeys(names))


def _decode(data):
    for name in _decodings():
        try:
            return data.decode(name)
        except (UnicodeDecodeError, LookupError):
            continue
    return data.decode("utf-8", "replace")


def _run(command, timeout=60):
    run = subprocess.run(command, capture_output=True, timeout=timeout, creationflags=FLAGS)
    return run.returncode, (_decode(run.stdout or b"") + _decode(run.stderr or b"")).strip()


def _schtasks(*args, timeout=40):
    return _run(["schtasks", *args], timeout)


def status():
    """{'installed': bool, 'running': bool, 'state': str}: what the task says about itself. The columns are
    TaskName, Next Run Time, Status; the state's words are the system's own."""
    code, output = _schtasks("/query", "/tn", TASK, "/fo", "csv", "/nh")
    if code != 0:
        return {"installed": False, "running": False, "state": ""}
    cells = next(csv.reader(io.StringIO(output)), [])
    state = cells[2] if len(cells) > 2 else ""
    return {"installed": True, "running": "运行" in state or "running" in state.lower(), "state": state}


def install(script, installer, basalt_dir, url, log_dir):
    """Create the task through the deployment's own installer. Returns (succeeded, what it said)."""
    code, output = _run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(installer),
                         "-BaseUrl", url, "-BasaltDir", str(basalt_dir), "-LogDir", str(log_dir),
                         "-TaskName", TASK], timeout=120)
    return code == 0, output or f"schtasks exited with {code}"


def run_now():
    """One patrol, at once, instead of waiting for the next five-minute tick."""
    code, output = _schtasks("/run", "/tn", TASK)
    return code == 0, output or f"schtasks exited with {code}"


def end():
    """End the run that is going (the watchdog sleeps 45 s while it re-probes)."""
    code, output = _schtasks("/end", "/tn", TASK)
    return code == 0, output or f"schtasks exited with {code}"


def remove():
    code, output = _schtasks("/delete", "/tn", TASK, "/f")
    return code == 0, output or f"schtasks exited with {code}"