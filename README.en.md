# basalt-panel · a desktop widget for your local basalt server

[中文](README.md) · English

A dark card pinned to a corner of your desktop, showing the vital signs of a local
[basalt](https://github.com/jesdga95/basalt) model server and of the machine around it. Frameless,
always on top, never steals the keyboard focus; one pure-Python process (about 55 MB, under 0.3% of
one core) that **needs nothing beyond the Python standard library**.

| Compact | Detailed |
|---|---|
| ![compact mode](preview/compact.png) | ![detailed mode](preview/detailed.png) |

*(the screenshots are rendered from the built-in sample data, not from a real session)*

In the detailed mode, clicking a request bar opens that request in full - time to first token, draft
acceptance, cache hit rate and the rest - in exactly the room the bars take, so the card never changes
size under you:

![request detail](preview/detail.png)

Besides the deep navy there is a pure black theme (OLED friendly) and a paper light one; switch them
in the right-click menu under 主题 (theme):

| Black | Light |
|---|---|
| ![black theme](preview/black.png) | ![light theme](preview/light.png) |

## What it shows

- **Service state**: running / loading / stopped, the running version against the newest release
  (an amber tag appears when a new version is out)
- **Live request**: generation speed (tok/s) or prompt-reading speed, a context bar; the detailed
  mode adds the last minute's speed curve
- **Slots**: however many the basalt engine runs (its `batch_slots`) - one to a few dozen; the chips
  flow four to a row and further rows make the card taller; each shows reading a prompt (blue),
  writing a reply (violet) or idle, with per-slot rate charts on one shared scale
- **GPU**: video memory and what is inside it (expert weights / KV cache / the rest), utilization,
  temperature, power, and the last minute's trend
- **Memory**: physical memory, the basalt processes, CPU, commit charge, and their trend
- **Recent requests**: the last 8 as stacked time bars (blue = reading the prompt, violet = writing the
  reply) drawn on ONE printed scale - the ticks above the bars (0 / midpoint / ceiling, adapting to the
  recent window) say what a bar's length means, so waiting is read the way a chart is. Newest on top;
  a row that outruns the scale draws full width with a break notch. The right-hand note is the whole
  duration, turning amber when a row deserves a look - re-reading tokens, a dragged-down GPU, an
  interrupted request in red. **Click any row** for the full record (16 fields)
- **Totals**: request count, input tokens, cache reuse, uptime
- **Today**: today's requests, input and output tokens, and the **day's average generation speed**
  as the fourth tile, plus a summary line - median time to the first token, median whole duration,
  the last seven days' request count. The data lives in the widget's own `history.sqlite3` and
  survives restarts of both basalt and the widget - basalt's own counters start at the server's
  start and its request window holds ten. A local deployment watches speed and efficiency, not bills
- **Watchdog** (optional, see below): guard state, last patrol, interventions today; the menu can
  install, patrol, stop and remove it
- **Tray**: an icon in the notification area - left-click hides or shows the card, right-click opens
  the same menu (with 鼠标穿透 / mouse pass-through - when the always-on-top card covers something you
  want to click, the mouse falls straight through); the service coming back, the watchdog restarting it, a newer basalt, or video memory
  and temperature crossing their thresholds raise a balloon that never takes the focus

The data comes mainly from the console's state stream (`/api/state/stream`, one persistent
connection): pushed **at least once a second, and at once whenever a request changes phase** - so the
card moves when the server moves, not when a timer says so.

## Requirements

- Windows 10 / 11
- Python 3.10+ (standard library only; developed on 3.12)
- a local basalt server (default `http://127.0.0.1:8080`, configurable in settings.json)

## Quick start

```powershell
git clone https://github.com/crazyMarky/basalt-panel.git
cd basalt-panel
# double-click basalt-widget.pyw, or:
pythonw basalt-widget.pyw
```

It appears at the top-right of the primary screen; right-click it and tick "登录时自动启动"
(sign-in autostart) if you want it always there.

## Using it

| Action | Effect |
|---|---|
| drag the header | move the card (the position is remembered) |
| the 详细/收起 button, or double-click the header | switch compact / detailed mode |
| the ✕ in the corner | close |
| click a request bar (detailed) | open that request's full record; 返回 closes it |
| right-click | menu: keep on top, sign-in autostart, watchdog panel, event notifications, **theme** (dark / black / light), **opacity** (5 levels), **watchdog** (install / patrol now / stop this run / remove / open the log), open the basalt console, about, quit |
| the tray icon, left / right | hide or show the card; the same menu, plus show / hide |

The tray icon may sit in the taskbar's "^" overflow; drag it out to keep it visible.

The interface language is Chinese; the states read 运行中 (running), 加载中 (loading), 已停止 (stopped).

## Configuration (settings.json, beside the package)

The widget writes its own keys (position, mode, ...) while running; you can also add these by hand -
they take effect without a restart:

| key | default | meaning |
|---|---|---|
| `server` | `http://127.0.0.1:8080` | where the basalt server answers |
| `theme` | `dark` | colour theme: `dark` / `black` / `light` (also in the right-click menu) |
| `opacity` | `255` | the card's opacity (255 = opaque; 5 levels in the menu) |
| `watchdog_show` | `true` | whether the watchdog panel is shown (also in the right-click menu) |
| `release_check` | `true` | whether to check GitHub for a newer release (off: the card shows only the running version and never touches the network) |
| `notify` | `true` | the tray's balloons (see below); also a menu toggle |
| `alert_vram` | `95` | the video-memory share, in percent, that raises a balloon (at most once every half hour) |
| `alert_temp` | `80` | the GPU temperature, in °C, that raises a balloon |
| `cost_in` | (none) | the price of a million input tokens in US dollars. The card no longer shows cost; the price only backs re-pricing and exports of `history.sqlite3` |
| `cost_out` | (none) | the price of a million output tokens; same |
| `history_keep` | `90` | how many days `history.sqlite3` keeps |
| `basalt_dir` | (none) | where basalt is deployed; the menu's watchdog install asks for it |
| `watchdog_script` | `<widget folder>\watchdog\watchdog.ps1` | the watchdog script's path |
| `watchdog_log` | `<widget folder>\watchdog\watchdog.log` | where the watchdog's log lives (see below) |
| `watchdog_heartbeat` | `<widget folder>\watchdog\watchdog.heartbeat` | where the watchdog's heartbeat lives |

Without a watchdog installed the panel simply says 未运行 (not running) - that is perfectly normal;
the watchdog is optional.

## History and notifications

- **History**: basalt's counters start at the server's start and its request window holds ten. The
  widget folds its counters into `history.sqlite3` every five seconds and keeps every request it saw,
  so the today block outlives restarts of both. Delete the file to start over; the first
  day is counted from the moment the widget is installed.
- **Prices**: the file holds raw counters, so changing `cost_in` / `cost_out` re-prices the whole
  history on the next read. The formula is basalt's own: a prompt splits into cache writes and cache
  hits at the input price, and what was written at the output price. The panel shows no cost - what a
  local deployment watches is speed and efficiency, not a bill.
- **Notifications**: the service coming back from a stop, the model finishing its load, the watchdog
  restarting basalt, a newer basalt on GitHub, video memory or temperature crossing their thresholds -
  each is a balloon in the tray, never stealing the focus. From the command line:
  `python -m basalt_widget --notify TITLE BODY`.

## The watchdog (optional)

The widget only **displays** the watchdog's state. The watchdog itself is a small separate script
(`watchdog/watchdog.ps1`): every 5 minutes it checks `/health`; if the server is not healthy it
re-probes once after 45 s (loading takes about 20 s), and if it is still down it restarts the server
through the deployment's `_script/stop_server.sh` and `start_server.sh`. Every action is logged and
every run writes a heartbeat file the widget reads. To stand it down on purpose, create an empty
`logs\watchdog.pause` file (it resumes watching after 2 h).

Installing it is up to you - **without it, everything else on the card works exactly the same**.
Either from the menu - 看门狗 → 安装看门狗, which uses `basalt_dir` and `watchdog_script` from
settings.json and tells you the result in a balloon (the same submenu patrols, stops, removes and
opens the log) - or by hand (elevated PowerShell):

```powershell
cd watchdog
powershell -ExecutionPolicy Bypass -File install-watchdog.ps1 -BasaltDir D:\basalt
```

That creates a scheduled task named "Basalt Watchdog" (every 5 minutes). Remove it with
`schtasks /delete /tn "Basalt Watchdog" /f`.

## Versions

The first two numbers are basalt's: a panel built for basalt 0.10.x is released as 0.10.x, and when
basalt moves to 0.11 the panel moves to 0.11.0. The last number is the panel's own (0.10.1, 0.10.2 …).
`python -m basalt_widget --version` prints the running version and the basalt series it follows; the
menu's 关于 puts the same two lines, with the repository address, on the clipboard and in a balloon.

## Data sources and privacy

| data | source |
|---|---|
| requests, rates, histories, totals, version, slots | basalt's `/api/state/stream` (falls back to `/metrics` + `/status` while it is down); the slot count comes from the engine (`live.slots.total` / `engine.batch_slots`) |
| service state | basalt's `/health` |
| GPU | NVML from the display driver (nvml.dll), falling back to nvidia-smi |
| memory, CPU, basalt processes | Windows APIs |
| newest release | the GitHub API (every 6 h, cached in a local `release.json`) |
| today, request records | the widget's own `history.sqlite3` (sqlite3 from the standard library) |

- **Nothing is uploaded anywhere**: every number comes from the local basalt endpoints and Windows
  APIs; the only request that leaves the machine asks GitHub for the newest release (set
  `release_check` to `false` to turn that off too - then nothing ever leaves the machine).
- The watchdog and the widget talk through two local files (a log and a heartbeat) and nothing else.

## Troubleshooting

- It will not start / every figure is a dash: run `python basalt-widget.pyw` in a console to see the
  error, or read `basalt-widget.log`.
- Regenerating the previews / the icon: `python -m basalt_widget --shot busy detailed out.png 2`,
  `python -m basalt_widget --icon basalt-widget.ico`.
- GDI+ failures are silent by default; set `BASALT_WIDGET_GDI_CHECK=1` to raise them.

## License

[Apache-2.0](LICENSE)
