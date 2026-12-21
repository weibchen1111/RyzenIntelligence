# RyzenIntelligence (Skydive-Qwen4 for Windows)

Windows 本地低延迟 Computer-Use Agent，基于 **Strata + Qwen4-35B-A3B** 复现视频《我用Qwen4 35B复刻了Skydive》中的四层工程架构。

## 四层架构

| 层级 | 文件 | 核心能力 |
|---|---|---|
| 客户端交互层 | `app.py` / `cli.py` | 始终置顶悬浮输入条，`WDA_EXCLUDEFROMCAPTURE` 使其对截图完全隐身；支持 `Win+H` 语音输入与 `Esc` 随时中止 |
| 桌面感知与执行层 | `skydive/observe.py`、`skydive/actions.py` | `mss` 高速截屏 + Windows UI Automation 控件树提取；确定性鼠标/键盘/分屏/画图原语（`click_element`、纯 ASCII 键盘输入、剪贴板中文输入、`circle`/`path`、`snap`、`launch`） |
| 任务主循环层 | `skydive/agent.py` | 屏幕稳定后后台自动**预热 KV 缓存**（话还没说完，画面先到）；一次**批量规划多步动作**；纯文本编辑器自动走 `Ctrl+Home`/`Down`/`End` 精准行定位 |
| 推理引擎层 | Strata + `skydive/engine.py` | 显式开启 `--vision gpu` 显卡读图 + 图片哈希 Embedding 缓存 + conversation cache 状态复用 |

## 实测表现（RTX 4070 Ti SUPER 16 GB + Ryzen 9 5900X + 64 GB RAM）

### 1. 屏幕预热加速（dry-run）
| 模式 | KV 缓存命中 | 首字延迟 (TTFT) | 整轮回复 |
|---|---|---|---|
| 冷启动（截图与指令同时发） | 0 / 2284 tok | 2049 ms | 2845 ms |
| 预热命中（先发截图，再发指令） | 2234 / 2284 tok | **482 ms** | **972 ms** |

### 2. 实机端到端任务验证
- **简单任务**（`"打开计算器算 47*16"`）：**2 轮、4.9 秒**（含进程启动总耗时 `5.55 秒`），计算器真实显示 `752`。
- **复杂跨窗口任务**（记事本左分屏 + 计算器右分屏 + 连续算完 `268+157`、`47*16`、`903-468` + 从 History 读出结果回填记事本等号后 + `Ctrl+S` 保存）：**3 轮、11.8 秒**（含进程启动总耗时 `12.53 秒`，共 26 个动作），全部正确落盘。

## 快速开始（新机器一键复现）

### 1. 准备 Strata 与 Qwen4-35B-A3B
安装 [Strata](https://github.com/Niko1221/Strata) 并准备好 `Qwen4-35B-A3B-Balanced.strata`（含 Vision 与 MTP 文件，默认路径 `%USERPROFILE%\Documents\Qwen4-35B-A3B-Strata\Qwen4-35B-A3B-Balanced.strata`，也可通过 `-ModelPath` 指定）。

### 2. 安装 Python 依赖
```powershell
git clone https://github.com/weibchen1111/RyzenIntelligence.git
cd RyzenIntelligence
powershell -ExecutionPolicy Bypass -File .\setup.ps1
```

### 3. 启动与运行
```powershell
# 1) 启动 Strata 推理服务（默认强制开启 --vision gpu）
powershell -ExecutionPolicy Bypass -File .\start-strata.ps1

# 2) Dry-run 演练（只规划，不移动鼠标）
.\.venv\Scripts\python.exe cli.py "打开计算器算 47*16" --dry-run

# 3) 实机运行（3 秒后开始；把鼠标甩到屏幕左上角可随时紧急中止）
.\.venv\Scripts\python.exe cli.py "打开计算器算 47*16"

# 4) 一键运行复杂跨窗口演练（左记事本 + 右计算器算三题并回填保存）
powershell -ExecutionPolicy Bypass -File .\examples\run-math-demo.ps1

# 5) 启动悬浮输入条（回车执行，Esc 停止，右键拖动，Win+H 语音输入）
.\run-bar.bat
```

## 已知限制
- 依赖系统 `Win+H` 做语音转文字，尚非原生端到端语音全双工。
- 预热缓存仅命中每轮对话的第 1 步；动作触发画面变化后，后续轮次为新帧推理（约 1.8~2.5 秒/轮），因此通过**批量规划多步动作**压缩总轮数。
- 切换 `--effort low` 画图能力更强，但单轮耗时会增加数秒，且预热与执行需使用相同的 `effort`。
