# basalt-panel · basalt 桌面监控小组件

[English](README.en.md) · 中文

钉在桌面角落的一张深色卡片，实时显示本机 [basalt](https://github.com/jesdga95/basalt) 模型服务的关键参数和硬件占用。
无边框、置顶、不抢键盘焦点；一个纯 Python 进程（约 55 MB，CPU 不到 0.3%），**只依赖 Python 标准库**。

| 简约模式 | 详细模式 |
|---|---|
| ![简约模式](preview/compact.png) | ![详细模式](preview/detailed.png) |

*（截图由内置的示例数据渲染，不是真实会话）*

深色之外还有纯黑（OLED 友好）和浅色两套配色，右键菜单「主题」即可切换：

| 纯黑 | 浅色 |
|---|---|
| ![纯黑主题](preview/black.png) | ![浅色主题](preview/light.png) |

## 它能看什么

- **服务状态**：运行中 / 加载中 / 已停止，版本号与最新发布对比（有新版时出现琥珀色标签）
- **实时请求**：生成速度（tok/s）或读入速度、上下文占用条；详细模式有近 60 秒的速度曲线
- **槽位**：数量跟随 basalt 引擎的配置（`batch_slots`）——1 个到几十个都行；芯片最多一行放 4 个，
  多于 4 个自动换行，卡片随之变高；每个槽位显示在读入（蓝）、生成（紫）还是空闲，速率小图共用一个纵轴刻度
- **GPU**：显存及构成（专家权重 / KV 缓存 / 其余）、利用率、温度、功耗，近 60 秒走势
- **内存**：物理内存、basalt 进程占用、CPU、已提交，近 60 秒走势
- **最近请求**：最近 8 个请求的用时条，蓝色是读入提示的时间、紫色是生成回答的时间
- **累计**：请求数、输入 token、缓存复用率、本次运行时长
- **看门狗**（可选，见下文）：守护状态、巡检时间、今日干预次数

数据主要来自 basalt 控制台的状态流（`/api/state/stream`，一条常驻连接）：**至少每秒一次，请求状态变化时立刻推**，
所以画面跟着服务动，而不是跟着定时器动。

## 环境要求

- Windows 10 / 11
- Python 3.10+（只用到标准库；开发时用的是 3.12）
- 本机跑着 basalt（默认 `http://127.0.0.1:8080`，可在 settings.json 里改）

## 快速开始

```powershell
git clone https://github.com/crazyMarky/basalt-panel.git
cd basalt-panel
# 直接双击 basalt-widget.pyw，或者：
pythonw basalt-widget.pyw
```

首次出现时贴在主屏右上角；想开机自启就右键卡片勾选「登录时自动启动」。

## 操作

| 操作 | 效果 |
|---|---|
| 按住顶部标题栏拖动 | 移动位置（位置会记住） |
| 点右上「详细 / 收起」，或双击标题栏 | 切换简约 / 详细模式 |
| 点右上角 ✕ | 关闭 |
| 右键卡片 | 菜单：置顶显示、登录时自动启动、看门狗状态（勾选开关）、**主题**（深色 / 纯黑 / 浅色）、**透明度**（5 档）、打开 basalt 控制台、退出 |

## 配置（settings.json，与小组件同目录）

程序运行时会自动写入位置、模式等键；下面这些键也可以手工加进去，改完立即生效（不用重启）：

| 键 | 默认 | 说明 |
|---|---|---|
| `server` | `http://127.0.0.1:8080` | basalt 服务的地址 |
| `theme` | `dark` | 配色主题：`dark` / `black` / `light`（右键菜单里也能换） |
| `opacity` | `255` | 整卡透明度（255 不透明；菜单里 5 档） |
| `watchdog_show` | `true` | 是否显示看门狗面板（右键菜单里也有这个开关） |
| `release_check` | `true` | 是否自动检查 GitHub 上的新版本（关闭后卡片只显示当前版本，完全不再出网） |
| `watchdog_log` | `<小组件目录>\watchdog\watchdog.log` | 看门狗日志路径（见下文） |
| `watchdog_heartbeat` | `<小组件目录>\watchdog\watchdog.heartbeat` | 看门狗心跳路径 |

不配置看门狗时，它显示为「未运行」——这完全正常，看门狗本来就是可选的。

## 看门狗（可选功能）

小组件只**显示**看门狗的状态；看门狗本身是一个独立的小脚本（`watchdog/watchdog.ps1`），每 5 分钟检查一次
`/health`，不健康时先等 45 秒再确认（模型加载约需 20 秒），确认挂了就调用 basalt 部署目录里的
`_script/stop_server.sh` 和 `start_server.sh` 重启服务，每次动作写日志、每次运行写心跳文件。
想暂停它，创建一个 `logs\watchdog.pause` 空文件即可（2 小时后自动恢复守护）。

要不要装看门狗随你——**不装，小组件一切功能照常**，只是那一格显示「未运行」。安装（需要管理员 PowerShell）：

```powershell
cd watchdog
powershell -ExecutionPolicy Bypass -File install-watchdog.ps1 -BasaltDir D:\basalt
```

这会创建任务计划「Basalt Watchdog」（每 5 分钟一次）。删除：`schtasks /delete /tn "Basalt Watchdog" /f`。

## 数据来源与隐私

| 数据 | 来源 |
|---|---|
| 请求、速度、历史、累计、版本、槽位 | basalt 的 `/api/state/stream`（断线自动退回 `/metrics` + `/status`）；槽位数取自引擎（`live.slots.total` / `engine.batch_slots`） |
| 服务状态 | basalt 的 `/health` |
| GPU | 显卡驱动自带的 NVML（nvml.dll），失败时退回 nvidia-smi |
| 内存、CPU、basalt 进程 | Windows API |
| 最新版本 | GitHub API（每 6 小时一次，缓存在本地 `release.json`） |

- **不上传任何数据**：所有数字都来自本机的 basalt 接口和 Windows API；唯一出网请求是查 GitHub 的最新发布版本
  （`release_check` 设为 `false` 可关掉，关掉后完全不出网）。
- 看门狗与小组件之间只通过两个本地文件（日志 + 心跳）交流。

## 排查

- 启动失败 / 数字全是「—」：用 `python basalt-widget.pyw` 在控制台跑一次看报错，或看 `basalt-widget.log`。
- 想重新生成预览图 / 图标：`python -m basalt_widget --shot busy detailed out.png 2`、`python -m basalt_widget --icon basalt-widget.ico`。
- GDI+ 调用出错会静默；设置环境变量 `BASALT_WIDGET_GDI_CHECK=1` 可让它直接抛异常。

## License

[Apache-2.0](LICENSE)
