"""The snapshot the card shows. basalt's state arrives on its own state stream (the whole of it, pushed at
least once a second), with /health asked once a second beside it; the graphics card comes through NVML;
memory, CPU and the basalt processes through the Windows APIs; the watchdog's heartbeat and log are read;
the newest basalt release is asked on GitHub every six hours; and what has happened since the widget was
last run is read back from history.sqlite3 (store.py).
Every source stands alone: when one fails the others still answer and its figures show a dash.
"""

import ctypes
import http.client
import json
import random
import subprocess
import threading
import time
import urllib.request
from collections import deque
from ctypes import POINTER, byref, c_int, c_size_t, c_uint, c_ulonglong, c_void_p
from ctypes import wintypes as wt
from pathlib import Path

from . import version
from .store import History

APP_DIR = Path(__file__).resolve().parent.parent
LOG = APP_DIR / "basalt-widget.log"
RELEASE_CACHE = APP_DIR / "release.json"
SETTINGS = APP_DIR / "settings.json"
RELEASES = "https://api.github.com/repos/jesdga95/basalt/releases/latest"
TREND = 60                                                  # samples of the hardware figures kept for the charts:
                                                            # one a second, the last minute (as basalt's own history)
WEEK = 7                                                    # days the history section charts

# What settings.json may hold for this module (besides the window's keys): the server's address, whether the
# watchdog panel is shown at all, whether the newest-release check runs, where the watchdog writes, what the
# tokens are priced at, and what the tray says out loud. All optional; these are the defaults.
DEFAULTS = {"server": "http://127.0.0.1:8080", "watchdog_show": True, "release_check": True,
            "theme": "dark", "watchdog_log": None, "watchdog_heartbeat": None,
            "cost_in": None, "cost_out": None,             # US dollars per million tokens, for the card's cost
            "notify": True, "alert_vram": 95, "alert_temp": 80,
            "history_keep": 90, "basalt_dir": None, "watchdog_script": None}

_settings, _settings_stamp = {}, None


def read_settings():
    """settings.json, re-read when the file changes (the menu may flip a key while the card is running)."""
    global _settings, _settings_stamp
    try:
        stat = SETTINGS.stat()
        stamp = (stat.st_mtime_ns, stat.st_size)
    except OSError:
        stamp = None
    if stamp != _settings_stamp:
        try:
            data = json.loads(SETTINGS.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            data = {}
        _settings = data if isinstance(data, dict) else {}
        _settings_stamp = stamp
    return _settings


def server_url():
    """The model server's address, as settings.json's "server" has it (or the default port)."""
    return str(read_settings().get("server") or DEFAULTS["server"]).rstrip("/")


def watchdog_paths():
    """(log, heartbeat) of the watchdog. Without paths in settings.json the files are looked for beside the
    widget; when they are not there the watchdog shows as 未运行."""
    paths = read_settings()
    log_path = paths.get("watchdog_log") or DEFAULTS["watchdog_log"]
    heartbeat = paths.get("watchdog_heartbeat") or DEFAULTS["watchdog_heartbeat"]
    return (Path(log_path) if log_path else APP_DIR / "watchdog" / "watchdog.log",
            Path(heartbeat) if heartbeat else APP_DIR / "watchdog" / "watchdog.heartbeat")


def watchdog_script():
    """The watchdog's script: settings.json's watchdog_script, else the copy beside the package (the
    layout the repository ships). The widget installs the task from it; it does not run it itself."""
    path = read_settings().get("watchdog_script") or DEFAULTS["watchdog_script"]
    return Path(path) if path else APP_DIR / "watchdog" / "watchdog.ps1"


def basalt_dir():
    """Where basalt is deployed: the directory the watchdog restarts through _script/stop_server.sh and
    start_server.sh. Nothing is guessed - without it the menu says so."""
    path = read_settings().get("basalt_dir") or DEFAULTS["basalt_dir"]
    return Path(path) if path else None


def watchdog_shown():
    return bool(read_settings().get("watchdog_show", DEFAULTS["watchdog_show"]))


def setting_number(key, default):
    """A number from settings.json: the default when the key is missing or is not a number."""
    try:
        return float(read_settings().get(key, default))
    except (TypeError, ValueError):
        return float(default)


def notify_on():
    """Whether the tray speaks up about what happens (settings.json's "notify")."""
    return bool(read_settings().get("notify", DEFAULTS["notify"]))


def alert_vram():
    """The video-memory share, in percent, that raises a balloon."""
    return setting_number("alert_vram", DEFAULTS["alert_vram"])


def alert_temp():
    """The GPU temperature, in °C, that raises a balloon."""
    return setting_number("alert_temp", DEFAULTS["alert_temp"])


def keep_days():
    """How many days of history history.sqlite3 keeps."""
    return int(setting_number("history_keep", DEFAULTS["history_keep"]))

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
psapi = ctypes.WinDLL("psapi", use_last_error=True)


def log(message):
    """One line in the widget's log (there is no console under pythonw). Kept to its last 200 lines."""
    try:
        if LOG.exists() and LOG.stat().st_size > 100_000:
            lines = LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-200:]
            LOG.write_text("\n".join(lines) + "\n", encoding="utf-8")
        with LOG.open("a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {message}\n")
    except OSError:
        pass


class Basalt:
    """/health, asked once a second; and the endpoints asked only while the state stream is not answering.
    A figure that has not been replaced is shown as it was (the version, the last request) while the card
    says the service is down.

    The timeouts are generous on purpose: basalt answers these from its serving loop, so under a heavy
    request they can take seconds - and a card that flips to 已停止 on every slow answer is worse than one
    that lags a little."""

    def __init__(self, base=None):
        self.base = base or server_url()
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # never through a proxy
        self.keep = {"metrics": None, "status": None}

    def _get(self, path, timeout):
        with self.opener.open(self.base + path, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))

    def health(self):
        """(service, health): up, loading, down or error."""
        try:
            health = self._get("/health", 8)
            if not isinstance(health, dict):
                raise ValueError("not the expected object")
        except (OSError, http.client.HTTPException, ValueError):
            return "down", None
        if health.get("loading") or not health.get("loaded"):
            return "loading", health
        if health.get("status") != "ok":
            return "error", health
        return "up", health

    def poll(self):
        """(metrics, status) straight from the endpoints, for while the stream is down: basalt allows eight
        streams at once and the consoles open in a browser may be holding them all."""
        for name, path in (("metrics", "/metrics"), ("status", "/status")):
            try:
                self.keep[name] = self._get(path, 8)
            except (OSError, http.client.HTTPException, ValueError):
                pass
        return self.keep["metrics"], self.keep["status"]


class NvmlUtilization(ctypes.Structure):
    _fields_ = [("gpu", c_uint), ("memory", c_uint)]


class NvmlMemory(ctypes.Structure):
    _fields_ = [("total", c_ulonglong), ("free", c_ulonglong), ("used", c_ulonglong)]


CLOCK_SM, CLOCK_MEM, TEMPERATURE_GPU = 1, 2, 0


class Gpu:
    """The graphics card's figures through NVML, the library the driver installs in System32 (one call, no
    process started); the nvidia-smi tool answers when that library cannot be loaded."""

    QUERY = ("name,memory.used,memory.total,utilization.gpu,temperature.gpu,power.draw,power.limit,fan.speed,"
             "clocks.sm,clocks.mem")

    def __init__(self):
        self.lib = self.handle = None
        try:
            self.lib = ctypes.WinDLL("nvml")
        except OSError:
            log("nvml.dll not found: the GPU figures come from nvidia-smi")
            return
        lib = self.lib
        for name in ("nvmlInit", "nvmlShutdown", "nvmlDeviceGetHandleByIndex_v2", "nvmlDeviceGetName",
                     "nvmlDeviceGetUtilizationRates", "nvmlDeviceGetMemoryInfo", "nvmlDeviceGetTemperature",
                     "nvmlDeviceGetPowerUsage", "nvmlDeviceGetPowerManagementLimit", "nvmlDeviceGetFanSpeed",
                     "nvmlDeviceGetClockInfo"):
            getattr(lib, name).restype = c_int
        if lib.nvmlInit() != 0:
            log(f"nvmlInit failed: {lib.nvmlInit.restype}")
            self.lib = None
            return
        handle = c_void_p()
        if lib.nvmlDeviceGetHandleByIndex_v2(0, byref(handle)) != 0:
            lib.nvmlShutdown()
            self.lib = None
            return
        self.handle = handle
        name = ctypes.create_string_buffer(96)
        lib.nvmlDeviceGetName(handle, name, 96)
        self.name = name.value.decode("ascii", "replace").strip()

    def read(self):
        return self._nvml() if self.handle else self._smi()

    def _nvml(self):
        lib, h, number = self.lib, self.handle, c_uint()

        def value(function, *args):
            return number.value if function(h, *args, byref(number)) == 0 else None

        util, mem = NvmlUtilization(), NvmlMemory()
        if lib.nvmlDeviceGetUtilizationRates(h, byref(util)) != 0 or lib.nvmlDeviceGetMemoryInfo(h, byref(mem)) != 0:
            return None
        return {"name": self.name, "util": util.gpu, "mem_used": mem.used, "mem_total": mem.total,
                "temp": value(lib.nvmlDeviceGetTemperature, c_int(TEMPERATURE_GPU)),
                "power": (value(lib.nvmlDeviceGetPowerUsage) or 0) / 1000,
                "power_limit": (value(lib.nvmlDeviceGetPowerManagementLimit) or 0) / 1000,
                "fan": value(lib.nvmlDeviceGetFanSpeed),
                "sm_clock": value(lib.nvmlDeviceGetClockInfo, c_int(CLOCK_SM)),
                "mem_clock": value(lib.nvmlDeviceGetClockInfo, c_int(CLOCK_MEM))}

    def _smi(self):
        run = subprocess.run(["nvidia-smi", f"--query-gpu={self.QUERY}", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=10, creationflags=subprocess.CREATE_NO_WINDOW)
        name, *cells = (cell.strip() for cell in run.stdout.strip().splitlines()[0].split(","))

        def number(cell, scale=1.0):
            return float(cell) * scale if cell.replace(".", "", 1).isdigit() else None

        return {"name": name, "util": number(cells[2]), "mem_used": number(cells[0], 2 ** 20),
                "mem_total": number(cells[1], 2 ** 20), "temp": number(cells[3]), "power": number(cells[4]),
                "power_limit": number(cells[5]), "fan": number(cells[6]), "sm_clock": number(cells[7]),
                "mem_clock": number(cells[8])}


class MemoryStatus(ctypes.Structure):
    _fields_ = [("length", wt.DWORD), ("load", wt.DWORD), ("total_phys", c_ulonglong),
                ("avail_phys", c_ulonglong), ("total_page_file", c_ulonglong), ("avail_page_file", c_ulonglong),
                ("total_virtual", c_ulonglong), ("avail_virtual", c_ulonglong), ("avail_extended", c_ulonglong)]


kernel32.GlobalMemoryStatusEx.argtypes = [POINTER(MemoryStatus)]
kernel32.GetSystemTimes.argtypes = [POINTER(wt.FILETIME)] * 3


def memory():
    status = MemoryStatus()
    status.length = ctypes.sizeof(status)
    if not kernel32.GlobalMemoryStatusEx(byref(status)):
        return None
    return {"total": status.total_phys, "avail": status.avail_phys,
            "commit_total": status.total_page_file, "commit_avail": status.avail_page_file}


def filetime(t):
    return (t.dwHighDateTime << 32) | t.dwLowDateTime


class Cpu:
    """The system-wide load between two reads: the share of time the processors were not idle."""

    def __init__(self):
        self.previous = None

    def read(self):
        idle, kernel, user = wt.FILETIME(), wt.FILETIME(), wt.FILETIME()
        if not kernel32.GetSystemTimes(byref(idle), byref(kernel), byref(user)):
            return None
        now = (filetime(idle), filetime(kernel) + filetime(user))
        if self.previous is None or now[1] <= self.previous[1]:
            self.previous = now
            return None
        load = 100 * (1 - (now[0] - self.previous[0]) / (now[1] - self.previous[1]))
        self.previous = now
        return max(0.0, min(100.0, load))


class ProcessEntry(ctypes.Structure):
    _fields_ = [("size", wt.DWORD), ("usage", wt.DWORD), ("pid", wt.DWORD), ("heap", c_size_t),
                ("module", wt.DWORD), ("threads", wt.DWORD), ("ppid", wt.DWORD), ("priority", ctypes.c_long),
                ("flags", wt.DWORD), ("name", wt.WCHAR * 260)]


class ProcessMemory(ctypes.Structure):
    _fields_ = [("size", wt.DWORD), ("faults", wt.DWORD), ("peak_working_set", c_size_t), ("working_set", c_size_t),
                ("quota", c_size_t * 4), ("pagefile", c_size_t), ("peak_pagefile", c_size_t)]


kernel32.CreateToolhelp32Snapshot.restype = wt.HANDLE
kernel32.Process32FirstW.argtypes = [wt.HANDLE, POINTER(ProcessEntry)]
kernel32.Process32NextW.argtypes = [wt.HANDLE, POINTER(ProcessEntry)]
kernel32.OpenProcess.restype = wt.HANDLE
psapi.GetProcessMemoryInfo.argtypes = [wt.HANDLE, POINTER(ProcessMemory), wt.DWORD]


def processes():
    """The basalt.exe processes and their children (the Python server is one): count, working set, private."""
    table = {}
    snap = kernel32.CreateToolhelp32Snapshot(2, 0)                      # TH32CS_SNAPPROCESS
    entry = ProcessEntry()
    entry.size = ctypes.sizeof(entry)
    ok = kernel32.Process32FirstW(snap, byref(entry))
    while ok:
        table[entry.pid] = (entry.ppid, entry.name)
        ok = kernel32.Process32NextW(snap, byref(entry))
    kernel32.CloseHandle(snap)
    roots = {pid for pid, (_, name) in table.items() if name.lower() == "basalt.exe"}
    working_set = private = count_ = 0
    for pid in roots | {pid for pid, (ppid, _) in table.items() if ppid in roots}:
        handle = kernel32.OpenProcess(0x1000, False, pid)                # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            continue
        memory_ = ProcessMemory()
        memory_.size = ctypes.sizeof(memory_)
        if psapi.GetProcessMemoryInfo(handle, byref(memory_), memory_.size):
            working_set += memory_.working_set
            private += memory_.pagefile
            count_ += 1
        kernel32.CloseHandle(handle)
    return {"count": count_, "working_set": working_set, "private": private}


def watchdog(now):
    """{'age': seconds since the watchdog last ran, 'today': restarts it made today, 'last': its last
    restart and how that went, 'last_line': the last line of its log}."""
    log_path, heartbeat = watchdog_paths()
    try:
        age = now - heartbeat.stat().st_mtime
    except OSError:
        age = None
    try:
        lines = log_path.read_text(encoding="utf-8-sig", errors="replace").splitlines()[-400:]
    except OSError:
        lines = []
    today = time.strftime("%Y-%m-%d")
    last = None
    for index, line in enumerate(lines):
        if "restarting" in line:
            outcome = next((f for f in lines[index + 1:index + 3] if "restart OK" in f or "restart FAILED" in f), "")
            last = {"time": line[11:16], "ok": "restart OK" in outcome}
    return {"age": age, "today": sum(1 for line in lines if line.startswith(today) and "restarting" in line),
            "last": last, "last_line": lines[-1][20:] if lines else ""}


class Release:
    """The newest basalt release on GitHub: asked at most every six hours and kept on disk between runs.
    The running version comes from basalt itself and is kept the same way. The whole block is optional
    (settings.json's "release_check"): off, it never touches the network and the card just shows the
    running version."""

    EVERY = 6 * 3600

    def __init__(self):
        try:
            self.data = json.loads(RELEASE_CACHE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = {}

    def enabled(self):
        return bool(read_settings().get("release_check", DEFAULTS["release_check"]))

    def shown(self):
        """What the card may show: with the check off, the GitHub side (latest, checked, error) is dropped
        and only what basalt itself reported stays."""
        if self.enabled():
            return dict(self.data)
        return {key: value for key, value in self.data.items() if key in ("current", "commit")}

    def _save(self):
        try:
            RELEASE_CACHE.write_text(json.dumps(self.data), encoding="utf-8")
        except OSError:
            pass

    def saw(self, version, commit):
        if version and self.data.get("current") != version:
            self.data.update(current=version, commit=commit)
            self._save()

    def refresh(self):
        """In its own thread: the network is slow when it is there at all."""
        if not self.enabled():
            return
        if self.data.get("latest") and time.time() - self.data.get("checked", 0) < self.EVERY:
            return
        try:
            request = urllib.request.Request(RELEASES, headers={"User-Agent": "basalt-widget"})
            with urllib.request.urlopen(request, timeout=10) as response:
                tag = json.loads(response.read().decode("utf-8"))["tag_name"]
            self.data.update(latest=tag.lstrip("v"), checked=time.time())
            self.data.pop("error", None)
        except OSError as e:                                   # URLError, timeouts, a dead DNS
            self.data.update(checked=time.time(), error=f"网络不可达（{e.__class__.__name__}）")
        except (ValueError, KeyError, TypeError):
            self.data.update(checked=time.time(), error="GitHub 返回了无法识别的内容")
        self._save()


class StateStream(threading.Thread):
    """One long connection to the console's state stream, the card's main source: basalt pushes its whole
    state on it (all /metrics has, and a row per slot) at least once a second, and at once when a request
    changes phase. It holds at most 8 clients, so this is kept open rather than asked for again and again;
    while it is down the card asks /metrics and /status once a second instead."""

    def __init__(self, base=None, on_frame=None):
        super().__init__(name="state-stream", daemon=True)
        self.url = (base or server_url()) + "/api/state/stream"
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.on_frame = on_frame                             # called for every frame that arrives
        self.frame, self.at = None, 0.0

    def fresh(self, now, within=4.0):
        """The last frame, if it is recent enough to pass for the present."""
        return self.frame if self.frame is not None and now - self.at < within else None

    def run(self):
        pause = 1.0
        while True:
            try:
                with self.opener.open(self.url, timeout=25) as response:   # a frame comes at least every second
                    pause = 1.0
                    for line in response:
                        if not line.startswith(b"data:"):
                            continue
                        try:
                            frame = json.loads(line[5:].decode("utf-8"))
                        except ValueError:
                            continue                           # half a line: the next one will do
                        if isinstance(frame, dict):
                            self.frame, self.at = frame, time.time()
                            if self.on_frame:
                                self.on_frame()
            except (OSError, http.client.HTTPException):
                pass                                           # basalt is down, full, or the stream broke: come back
            self.frame = None
            time.sleep(pause)
            pause = min(pause * 2, 5.0)


def guarded(function, fallback, what):
    try:
        return function()
    except Exception as e:                                     # a failed source is a dash, never a dead thread
        log(f"{what}: {e!r}")
        return fallback


class Collector(threading.Thread):
    """Replaces self.state with a fresh snapshot: once a second from its own measuring, and again whenever
    basalt's stream pushes a frame (so the card moves when basalt does, not when a timer says so)."""

    INTERVAL = 1
    HISTORY_EVERY = 5                                         # seconds between folding basalt's counters in

    def __init__(self, on_event=None):
        super().__init__(name="collector", daemon=True)
        self.basalt, self.gpu, self.cpu, self.release = Basalt(), Gpu(), Cpu(), Release()
        self.stream = StateStream(on_frame=self.refresh)
        self.history = History(keep=keep_days())
        self.on_event = on_event                              # (title, body): the tray's balloon
        self.state = {}
        self.measured = {}                                    # the figures this process measures, as last measured
        self.service, self.health = "down", None
        self.trend = {key: deque(maxlen=TREND) for key in ("util", "power", "temp", "ram", "basalt", "cpu")}
        self.remembered, self.alerts = 0.0, {}                # when the history was last fed; the alert cooldowns
        self.seen = {"service": None, "watchdog": None}       # what happened since the last second
        self.history_block = {"today": {}, "week": [], "recent": [], "prices": (0, 0)}
        self.stream.start()                                   # last: a frame may arrive at any moment

    def run(self):
        while True:
            started = time.time()
            try:
                self.state = self.snapshot()
            except Exception as e:                             # keep the last snapshot and go on
                log(f"snapshot failed: {e!r}")
            if self.release.enabled() and (
                    not self.release.data.get("latest")
                    or time.time() - self.release.data.get("checked", 0) >= Release.EVERY):
                threading.Thread(target=self.release.refresh, daemon=True).start()
            time.sleep(max(0.2, self.INTERVAL - (time.time() - started)))

    def snapshot(self):
        """Measures what this process measures itself (the service's health included), then composes."""
        now = time.time()
        self.service, self.health = self.basalt.health()
        gpu = guarded(self.gpu.read, None, "GPU")
        mem = guarded(memory, None, "内存")
        cpu = guarded(self.cpu.read, None, "CPU")
        procs = guarded(processes, None, "basalt 进程")
        # basalt keeps a history of its own rates only; the hardware curves are kept here, one point a second
        for key, value in (("util", gpu and gpu.get("util")), ("power", gpu and gpu.get("power")),
                           ("temp", gpu and gpu.get("temp")),
                           ("ram", mem and (mem["total"] - mem["avail"]) / 2 ** 30),
                           ("basalt", procs and procs["working_set"] / 2 ** 30), ("cpu", cpu)):
            self.trend[key].append(value)
        self.measured = {"gpu": gpu, "mem": mem, "cpu": cpu, "procs": procs,
                         "watchdog": guarded(lambda: watchdog(now), {}, "看门狗"),
                         "watchdog_show": watchdog_shown(),
                         "theme": read_settings().get("theme")}   # the view picks its palette by this
        self._events(now, gpu)
        return self.compose()

    def _events(self, now, gpu):
        """What happened in the last second: the service came or went, the watchdog restarted it, a newer
        basalt is out, or a figure crossed the line settings.json draws. Each one is a balloon in the tray."""
        if self.seen["service"] is None:
            self.seen["service"] = self.service               # the first look is the state, not an event
        elif self.service != self.seen["service"]:
            before, self.seen["service"] = self.seen["service"], self.service
            if self.service == "up" and before == "loading":
                self._notify("模型加载完成", "basalt 可以用了")
            elif self.service == "up" and before in ("down", "error"):
                self._notify("basalt 已恢复", "服务重新开始响应，可以用了")
            elif self.service in ("down", "error"):
                self._notify("basalt 无响应",
                             "看门狗会在下次巡检时拉起" if watchdog_shown() else "可手动启动 basalt")
        watchdog = (self.measured.get("watchdog") or {}).get("last")
        if watchdog and watchdog != self.seen["watchdog"]:
            if self.seen["watchdog"] is not None:             # the first one seen is history, not news
                self._notify("看门狗拉起了 basalt",
                             f"{watchdog.get('time')} 重启" + ("成功" if watchdog.get("ok") else "，四分钟后仍不健康"))
            self.seen["watchdog"] = watchdog
        self._release_event()
        if gpu:
            total = gpu.get("mem_total") or 0
            if total:
                share = 100 * (gpu.get("mem_used") or 0) / total
                self._crossing("vram", now, share >= alert_vram(), f"显存 {share:.0f}%",
                               f"已用 {share:.0f}%（阈值 {alert_vram():.0f}%）")
            temp = gpu.get("temp")
            if temp is not None:
                self._crossing("temp", now, temp >= alert_temp(), f"GPU {temp:.0f}°C",
                               f"温度 {temp:.0f}°C（阈值 {alert_temp():.0f}°C）")

    def _release_event(self):
        """A newer basalt than the one running: announced once per version."""
        current, latest = self.release.data.get("current"), self.release.data.get("latest")
        here, there = version.series(current), version.series(latest)
        if not (here and there and there > here) or self.history.marked("notify.release") == latest:
            return
        self.history.mark("notify.release", latest)
        self._notify(f"basalt v{latest} 已发布", f"当前运行 v{current}；升级方式见 README")

    def _crossing(self, key, now, above, title, body):
        """A figure crossed its threshold: said when it does, and at most once every half hour."""
        was, spoke_at = self.alerts.get(key, (False, 0.0))
        self.alerts[key] = (above, spoke_at)
        if above and not was and now - spoke_at >= 1800:
            self.alerts[key] = (above, now)
            self._notify(title, body)

    def _notify(self, title, body):
        if self.on_event:
            try:
                self.on_event(title, body)
            except Exception as e:
                log(f"通知失败: {e!r}")

    def prices(self, totals):
        """(input, output) per million tokens in US dollars: what settings.json says (cost_in / cost_out),
        or what basalt reports when it was started with prices of its own. Zero means not priced."""
        def given(key, reported):
            try:
                value = max(float(read_settings().get(key) or 0), 0.0)
            except (TypeError, ValueError):
                value = 0.0
            return value or max(float(reported or 0), 0.0)

        totals = totals or {}
        return (given("cost_in", totals.get("cost_input_per_million")),
                given("cost_out", totals.get("cost_output_per_million")))

    def _remember(self, metrics, now):
        """Basalt's counters and requests, folded into history.sqlite3: every few seconds, because that file
        is written and read back rather than kept in memory. The block the card shows is read here too -
        once per fold, not once per frame."""
        if now - self.remembered < self.HISTORY_EVERY:
            return
        self.remembered = now
        metrics = metrics or {}
        self.history.remember(metrics.get("requests") or [])   # before observe: the first look folds in
        self.history.observe(metrics.get("totals") or {}, now)  # what these requests already show
        self.history_block = self._read_history(metrics.get("totals") or {})

    def _read_history(self, totals):
        """Today, the last seven days and the requests the file holds: the card's history section."""
        prices = self.prices(totals)
        try:
            return {"today": self.history.today(prices), "week": self.history.week(prices, WEEK),
                    "recent": self.history.requests(12), "agg": self.history.agg(60),
                    "day_stats": self.history.day_stats(), "prices": prices}
        except Exception as e:
            log(f"history read: {e!r}")
            return {"today": {}, "week": [], "recent": [], "prices": prices}

    def refresh(self):
        """A frame came down the stream (on the stream's own thread): a new snapshot from it and the figures
        as last measured."""
        if self.measured and self.stream.fresh(time.time()) is not None:
            try:
                self.state = self.compose()
            except Exception as e:
                log(f"stream snapshot failed: {e!r}")

    def compose(self):
        """The snapshot: basalt's state from the stream when it is answering, else from the endpoints."""
        now = time.time()
        frame = self.stream.fresh(now) if self.service == "up" else None
        if frame is not None:
            metrics, status, slots = frame, None, frame.get("slots") or []
        elif self.service == "up":
            metrics, status = self.basalt.poll()
            slots = None
        else:
            metrics, status, slots = self.basalt.keep["metrics"], None, None
        # basalt 0.11 moved the version up to a top-level "build" {"version", "commit"}; 0.10 kept it
        # inside metrics.engine ("version", and the engine's own self-report under "engine")
        engine = (metrics or {}).get("engine") or {}
        build = (metrics or {}).get("build") or {}
        self.release.saw(build.get("version") or engine.get("engine") or engine.get("version"),
                         build.get("commit") or engine.get("commit"))
        self._remember(metrics, now)
        return {
            "now": now,
            "service": self.service,
            "health": self.health,
            "metrics": metrics,
            "status": status,
            "slots": slots,
            "slot_count": self.slot_count(metrics, slots),
            **self.measured,
            "trend": {key: list(values) for key, values in self.trend.items()},
            "release": self.release.shown(),
            "history": self.history_block,
        }

    @staticmethod
    def slot_count(metrics, slots):
        """How many slots the engine runs: what its live state says, else its configured batch size, else
        what actually arrived on the stream or in the history. The card's slot grid and its height follow
        this figure, and it stays stable while the service is down (the last metrics are kept)."""
        live = ((metrics or {}).get("live") or {}).get("slots") or {}
        history = ((metrics or {}).get("history") or {}).get("slot_tok_s") or []
        for value in (live.get("total") if isinstance(live, dict) else None,
                      (metrics or {}).get("engine", {}).get("batch_slots"),
                      len(slots) if slots else None, len(history)):
            try:
                if value and int(value) >= 1:
                    return int(value)
            except (TypeError, ValueError):
                pass
        return 4


def empty():
    """A snapshot with nothing in it yet: every figure shows a dash."""
    return {"now": time.time(), "service": "down", "health": None, "metrics": None, "status": None,
            "slots": None, "gpu": None, "mem": None, "cpu": None, "procs": None, "trend": {},
            "watchdog": {}, "watchdog_show": watchdog_shown(), "release": {},
            "history": {"today": {}, "week": [], "recent": [], "prices": (0, 0)}}


def history_sample(now=None):
    """Seven days of history as history.sqlite3 would return them: the six before today quiet, today busy.
    The --shot preview draws the history section from this."""
    now = now or time.time()
    week = []
    for offset in range(WEEK - 1, -1, -1):
        day = time.strftime("%Y-%m-%d", time.localtime(now - offset * 86400))
        fresh = day == time.strftime("%Y-%m-%d", time.localtime(now))
        requests = 412 if fresh else 168 + (offset * 53) % 120
        prompt, reused = requests * 86_000, int(requests * 86_000 * .917)
        written = requests * 410
        week.append({"day": day, "requests": requests, "prompt": prompt, "reused": reused, "written": written,
                     "prompt_ms": requests * 900_000.0, "decode_ms": requests * 260_000.0,
                     "reuse": reused / prompt, "cost": (prompt * .6 + written * 2.4) / 1e6, "priced": True,
                     "today": fresh, "drafts": {"offered": requests * 520, "accepted": int(requests * 330),
                                                "seen": requests, "rate": 330 / 520}})
    return {"today": week[-1], "week": week, "recent": [], "prices": (.6, 2.4)}


def sample(kind="busy", slot_count=None):
    """A snapshot of the real shape with made-up figures: the --shot preview, the tests. slot_count fakes
    a different engine (1, 20, ...); without it, four."""
    now = time.time()
    dice = random.Random(7)                                    # the same wiggles every time
    gb = 2 ** 30
    try:
        n = max(int(slot_count or 4), 1)
    except (TypeError, ValueError):
        n = 4

    def wave(base, amplitude, start=0.0):
        """TREND points rising from `start` to about `base` and wandering there."""
        return [start + (base - start) * min(1.0, i / 6) + dice.uniform(-amplitude, amplitude) for i in range(TREND)]

    apis = ("/v1/chat/completions", "/v1/messages", "/v1/responses")

    def request(ago, whole, read, out, index):
        """A finished request: how long it took on the whole, on reading the prompt, and what it wrote -
        every field basalt's own /metrics reports, the detail view included."""
        return {"id": f"r_{15900 + index * 7}", "time": now - ago, "slot": index % n, "path": apis[index % 3],
                "output_tokens": out, "decode_tok_s": out / max(whole - read, .1),
                "prompt_tokens": 263177 - index * 21000, "reused": int((263177 - index * 21000) * .59),
                "ttft_s": round(read * .4, 2), "prompt_ms": read * 1000, "finish": "stop",
                "drafts_offered": out * 2, "drafts_accepted": out, "draft_len": round(3.6 - index * .11, 2),
                "hit_rate": .59, "pcie_share": 0.0, "ssd_share": None, "duration_s": whole}

    def slot_row(index, state, rate=0.0, prompt=0, done=0, ctx=0):
        return {"id": index, "state": state, "tok_s": rate,
                "generated": 547 if state == "decoding" else 0, "max_tokens": 1400 if state == "decoding" else None,
                "prompt_tokens": prompt, "prefill_done": done, "ctx_used": ctx, "n_ctx": 442368}

    rate = [0.0] * 40 + [62, 97, 121, 139, 151, 157, 162, 158, 164, 159, 166, 162, 169, 171, 166, 163, 168, 170, 167, 173]
    quiet = [0.0] * TREND
    lengths = [(12, 9.2, 1.1, 1078), (260, 5.4, .3, 412), (1800, 1.9, .2, 88), (3600, 142.0, 61.2, 26676),
               (7200, 318.5, 210.4, 1940), (9600, 2.4, .2, 301), (12000, 88.7, .9, 15320), (14400, 12.3, 11.6, 96)]
    common = {
        "now": now,
        "health": {"status": "ok", "loaded": True, "loading": False},
        "gpu": {"name": "NVIDIA GeForce RTX 5070", "util": 97, "mem_used": 10.7 * gb, "mem_total": 11.94 * gb,
                "temp": 54, "power": 149.6, "power_limit": 250.0, "fan": 22, "sm_clock": 2940, "mem_clock": 14001},
        "mem": {"total": 47.1 * gb, "avail": 6.7 * gb, "commit_total": 111.1 * gb, "commit_avail": 78.0 * gb},
        "cpu": 31.4,
        "procs": {"count": 3, "working_set": 22.8 * gb, "private": 23.1 * gb},
        "trend": {"util": wave(96, 2), "power": wave(148, 3), "temp": wave(54, .6), "ram": wave(40.4, .08),
                  "basalt": wave(22.8, .04), "cpu": wave(31, 4)},
        "watchdog": {"age": 42, "today": 1, "last": {"time": "22:07", "ok": True},
                     "last_line": "restart OK: basalt is serving again"},
        "watchdog_show": True,
        "release": {"current": "0.11.0", "commit": "14a54d7236", "latest": "0.11.0", "checked": now - 7200},
        "history": {**history_sample(now),
                    "recent": [request(*length, index) for index, length in enumerate(lengths[:8])],
                    "agg": {"count": 60, "reused": .993, "wait": 330.9},
                    "day_stats": {"count": 412, "speed_avg": 162.0, "ttft_med": 0.56, "dur_med": 4.1}},
        "slot_count": n,
        "slots": [slot_row(0, "decoding", 166.2, 263177, 263177, 263724)]
                 + ([slot_row(1, "prefill", 0, 422859, 204800, 204800)] if n > 1 else [])
                 + [slot_row(i, "idle", 0, 0, 0, 410073 if i == 2 else 0) for i in range(2, n)],
        "metrics": {
            "build": {"version": "0.11.0", "commit": "14a54d7236"},
            "engine": {"model": "qwen4-35b-a3b", "max_context": 442368, "engine": "0.11.0", "commit": "14a54d7236",
                       "batch_slots": n},
            "live": {"state": "generating", "tok_s": 166.2, "phase": "answering", "queued": 0,
                     "slots": {"total": n, "active": 2 if n > 1 else 1},
                     "kv": {"used_tokens": 587, "capacity_tokens": 412928}},
            "history": {"tok_s": rate, "prefill_tok_s_mean": quiet,
                        "slot_tok_s": [rate] + [quiet] * (n - 1)},
            "hardware": {"gpus": [{"vram_parts": {"experts": 5.24 * gb, "kv": 0.05 * gb, "other": 5.4 * gb}}]},
            "requests": [request(*length, index) for index, length in enumerate(lengths)],
            "totals": {"since": now - 18 * 86400, "requests": 14334, "prompt": 1117854556, "reused": 1025923477,
                       "prompt_ms": 14569581.2, "decode_ms": 28489369.1},
            "started": now - 3 * 3600 - 12 * 60,
        },
        "status": {"busy": True, "generated": 547, "max_tokens": 1400, "slot": 0, "prompt_tokens": 263177,
                   "elapsed_s": 3.8, "phase": "answering"},
    }
    if kind == "idle":
        common["service"] = "up"
        common["gpu"].update(util=3, power=27.4, fan=0, sm_clock=987, temp=40)
        common["mem"]["avail"] = 28.9 * gb
        common["cpu"] = 6.2
        common["procs"].update(working_set=11.1 * gb, private=11.4 * gb)
        common["trend"] = {"util": wave(3, 1), "power": wave(27, 1), "temp": wave(40, .5), "ram": wave(18.2, .06),
                           "basalt": wave(11.1, .03), "cpu": wave(6, 2)}
        common["metrics"]["live"] = {"state": "idle", "slots": {"total": 4, "active": 0}, "queued": 0,
                                     "kv": {"used_tokens": 0, "capacity_tokens": 417792}}
        common["metrics"]["history"] = {"tok_s": quiet, "prefill_tok_s_mean": quiet, "slot_tok_s": [quiet] * n}
        common["slots"] = [slot_row(i, "idle", 0, 0, 0, 263724 if i == 0 else 0) for i in range(n)]
        common["metrics"]["live"]["slots"] = {"total": n, "active": 0}
        common["status"] = {"busy": False}
    elif kind == "reading":
        common["service"] = "up"
        common["gpu"].update(util=88, power=131.0)
        common["metrics"]["live"].update(state="reading", tok_s=None, phase=None, prefill_tok_s_mean=7742.0,
                                         slots={"total": n, "active": 1})
        common["metrics"]["history"] = {"tok_s": quiet, "prefill_tok_s_mean": wave(7742, 300),
                                        "slot_tok_s": [quiet] * n}
        common["slots"][0].update(state="idle", tok_s=0.0)
        common["status"] = {"busy": True, "generated": 0, "prompt_tokens": 422859, "elapsed_s": 27.0, "max_tokens": 45634}
    elif kind == "down":
        common.update(service="down", health=None, status=None, procs=None, metrics=None, slots=None)
        common["gpu"].update(util=2, mem_used=1.5 * gb, power=18.0, fan=0, temp=40, sm_clock=210)
        common["cpu"] = 5.1
        common["mem"]["avail"] = 29.2 * gb
        common["trend"] = {"util": wave(2, .5), "power": wave(18, .8), "temp": wave(40, .4), "ram": wave(17.9, .05),
                           "basalt": [], "cpu": wave(5, 2)}
        common["release"] = {"current": "0.11.0", "commit": "14a54d7236", "latest": "0.11.1", "checked": now - 600}
    else:
        common["service"] = "up"
    return common
