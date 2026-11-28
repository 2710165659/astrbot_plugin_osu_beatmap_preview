# Changelog

## [0.6.x]

### [0.6.1] - 2026-11-28

#### 修复

- 修复回放预览命令 `:0` 模式后缀未正确解析，导致核心收到无效模式的问题。
- 更新 README、`help.html` 和 `help.png`，补充 `:0` 对应 osu 模式的说明。

### [0.6.0] - 2026-11-08

#### 新增

- 支持引用完整 Yumu 成绩图后发送 `/v` 系列命令，通过 CPU OCR 提取 bid；两种预处理结果须一致且达到置信度阈值。新增识别开关、超时、置信度和调试日志配置，支持忙碌保护与超时提示。
- 支持引用单个 `.osu` / `.osz` 谱面文件，获取文件后直接传入核心；文件内容、输出限制及包内难度选择由核心处理。
- 支持回放预览：引用单个 `.osr` 文件、使用 `score=<统一成绩ID>` 或统一成绩链接，或使用 `user="玩家名"` 查询玩家成绩。来源语法通用于 `/v`、`/vp`、`/vg`、`/vgc`、`/vgcl`、`/vv` 和 `/预览`。
- 玩家查询支持指定 bid、`--recent` / `--best`、`--include-fails` 和 `mode=`；回放请求中的 `:1/:2/:3` 分别映射为 Taiko / Catch / Mania 查询模式。用户名支持引号包裹的空格并保留大小写。
- 引用成绩图配合 `user=` 可识别 bid 后查询该玩家在谱面的成绩；显式 bid 优先，`score=` 来源不读取图片中的 bid。

#### 变更

- 回放沿用原有时间、缓存、背景及单屏 GIF 参数；`/vv` 默认仍从 `preview` 开始预览 30 秒。回放参数冲突、Mod 限制和资源校验统一交给核心处理，错误直接反馈。
- 更新 README、`help.html` 和 `help.png`，补充图片识别、文件引用及回放预览用法；删除详细 Mod 支持表和规则列表，改为“绝大部分 Mod 都支持”的简要说明。

#### 升级说明

- 新增 Pillow、RapidOCR、ONNX Runtime、NumPy 和 OpenCV 依赖，手动部署需在 AstrBot 的 Python 环境安装更新后的 `requirements.txt`，再重载插件。
- 文件输入及回放预览需要支持相应参数的核心版本，可发送 `/v update` 更新；在线回放获取需要在 `core_env` 配置 `OSU_API_TOKEN`，或 `OSU_CLIENT_ID` 与 `OSU_CLIENT_SECRET`。

## [0.5.x]

### [0.5.2] - 2026-10-17

- 新增 `core_env`，直接配置核心环境变量，每次渲染前读取并传入，默认预置空的 osu! 客户端凭据。
- 修复插件重载时复用旧 `service` 模块缓存导致的导入失败，内部模块改用包内相对导入。
- Python 调用核心的超时时间延长至一小时，核心配置保持不变。
- 新增 `/v-custom`，直接转发命令行参数，不校验参数或附加默认配置。

### [0.5.1] - 2026-10-13

- 核心更新先核对最新 Release tag 与本地版本，相同版本跳过下载，避免刷新核心修改时间导致预览缓存失效。
- 普通请求不再等待下载锁；等待核心替换期间仍允许新请求使用旧核心。
- 新增 `core_update_users`，限制 `/v update` 使用人员，默认所有人可用。
- 核心下载移至 AstrBot 的插件数据目录，兼容读取旧插件 `bin/`。

### [0.5.0] - 2026-10-13

- 插件初始化时后台更新核心，AstrBot 日志记录版本及耗时。
- 核心与插件版本解耦，缺核心时后台只下载当前平台；新增 `/v update` 手动更新。
- 官方来源重试和多镜像兜底；下载验证后原子替换，失败保留旧核心，并等待运行中的渲染结束再替换。
- 删除随仓库分发的核心，并清理本地 Git 历史中的 `bin/` 产物。
- 拆分命令解析、下载管理、配置加载与核心调用。
- 参数合法性统一由核心判断，移除按错误文案触发的 PNG 区间重试兜底；原生三模式 PNG 区间请显式使用转换别名。
- README 增加自动下载、手动放置核心和独立更新说明。

## [0.4.x]

### [0.4.1] - 2026-10-11

同步上游 osu-beatmap-preview [v1.4.1](https://github.com/2710165659/osu-beatmap-preview/releases/tag/v1.4.1)，更新四个平台的 CLI 二进制文件。

#### 新增

- Standard 新增 `AT`（Autoplay），使用 `+at` 可显示自动光标。

#### 变更

- Standard 转盘改为 Argon 样式，移除休息段文字提示。
- 优化极端滑条谱面、背景视频和故事板的渲染性能。
- 清理 Git 历史中的旧 CLI 二进制文件，仅保留 v1.4.1，减小仓库体积。

#### 修复

- 修复部分滑条形状和滑条中途停顿效果错误。
- 修复 Aspire 谱面的音频混合与音画不同步问题。
- 修复 Taiko `HD` / `FL` 下音符颜色变灰，以及 `HD` 跳过滑条和转盘的问题。

### [0.4.0] - 2026-10-04

同步上游 osu-beatmap-preview [v1.4.0](https://github.com/2710165659/osu-beatmap-preview/releases/tag/v1.4.0)（含 v1.3.4）。

#### 新增

- 新增 `--bg` 命令后缀，在 MP4 中渲染背景视频与故事板。
- Mod 支持同步上游：新增 `FL`、`HD`（Taiko / Catch / Mania）、`NC`、`DC`。
- `default_json` 可覆盖 `ENABLE_BACKGROUND_VIDEO`、`ENABLE_STORYBOARD` 等 v1.4.0 新字段。

#### 变更

- 默认配置调整：Standard 改为 20 FPS，Taiko GIF 时长改为 10 秒。
- `DT`/`HT` 改为保调变速。
- `NC`/`DC` 音乐固定按 `1.5x`/`0.75x` 变调，`NC` 叠加节拍鼓点。

## [0.3.x]

### [0.3.0] - 2026-09-27

同步上游 osu-beatmap-preview [v1.3.3](https://github.com/2710165659/osu-beatmap-preview/releases/tag/v1.3.3)。

#### 新增

- Taiko / Catch / Mania 的 PNG 支持 `t=起点+终点` 区间渲染（对应上游 v1.3.3 的区间段 PNG）：转谱（`:t`/`:c`/`:m`）时直接生效；原生三模式谱面先按两个时间点渲染，核心判定为区间段输出时自动改按 `[起点, 终点]` 区间重试，标准 PNG 的多时间点行为不变。

## [0.2.x]

### [0.2.9] - 2026-09-18

同步上游 osu-beatmap-preview [v1.3.2](https://github.com/2710165659/osu-beatmap-preview/releases/tag/v1.3.2)（自 v1.1.1 起跨过 v1.2.x / v1.3.x 的重构）。

#### 破坏性变更

- 上游自 v1.2.0 起改为 Cargo workspace，CLI 产物名由 `osu-beatmap-preview-<平台>-<架构>` 变为 `osu-beatmap-preview-<平台>-<架构>-cli`。`bin/` 下的核心文件需要按新命名放置（`update_core.bat` 已同步），插件同时兼容两种文件名。
- 上游 v1.2.0 起输出目录按配置差异追加 6 位哈希子目录，同一个谱面的不同配置会落在不同目录下；旧版本的输出缓存不再命中。

#### 变更

- `update_core.bat`：下载地址改为上游新的 `-cli` 产物名。
- 核心错误改为写入 stderr、成功结果仍为 stdout JSON，插件沿用既有的 stdout/stderr 解析逻辑，无需改动。

#### 说明

- `--bid`/`--convert`/`--mod`/`--fmt`/`--time-points`/`--duration-time`/`--no-cache`/`--config` 参数与 `render.<模式>.<格式>.structure/style`、`timeout` 配置结构自 v1.1.1 起未变，插件调用方式保持不变。
- 上游 v1.3.0 起 MP4 支持打击音（`ENABLE_HITSOUND`、`ENABLE_BEATMAP_HITSOUND`、`HITSOUND_VOLUME`），默认开启，可在 `default_json` 中关闭或调整音量。
- 用户配置页中的 `timeout.MP4_TIMEOUT` 默认值仍为 120 秒，低于上游新默认值 600 秒，长视频如需完整渲染时间可自行调大。

### [0.2.8] - 2026-09-05

#### 破坏性变更

- 同步上游 osu-beatmap-preview v1.1.1 的配置结构，`default_json` 改用 `timeout` 和 `render.*.*.structure/style` 字段。
- 移除旧版配置、队列和参数兼容逻辑；参数合法性统一交给 Rust 核心校验，核心错误直接返回插件。
- 新版不迁移旧版输出缓存或下载缓存。升级后请清理 osu-beatmap-preview 缓存，再使用新版插件。

#### 修复

- 修复 `/vgc` 和 `/vgcl` 的 Mania GIF 仍显示 SV 标签的问题。

### [0.2.6] - 2026-08-30

- 同步上游 osu-beatmap-preview [v1.0.8](https://github.com/2710165659/osu-beatmap-preview/releases/tag/v1.0.8)，适配新的 `--mod`、`--time-points`、`--duration-time` 和 `--config` 命令行接口。
- 保留现有聊天命令语法：复合 Mod 和多时间点会转换为可重复的上游参数，`/vv` 时间范围会转换为起点与时长。
- Taiko 和 Mania 的 GIF/MP4 默认使用 30 FPS。
- `/vgc` 改为通过配置生成四模式无时间标签的单屏 GIF；`/vgcl` 在同一布局上开启时间标签。
- Taiko PNG 的 `gap=` 保持兼容，改为动态覆盖 `layout.taiko.png.SPACING_PER_BPM`。
- 核心 PNG/GIF/MP4 默认超时设为 55/55/115 秒，比 Python 外层默认的图片 60 秒和视频 120 秒各少 5 秒。

### [0.2.5] - 2026-08-02

- `/vv <BID>` 默认使用 `--preview-30s` 渲染 `PreviewTime` 附近约 30 秒；追加 `--full` 可渲染完整视频，`t=<起点>+<终点>` 仍可指定视频范围。
- 新增 `/vgc <BID>` 无时间标签和 `/vgcl <BID>` 带时间标签的单屏连续 GIF 命令，对应核心的 `--gif-clip` 与 `--gif-clip-label`。
- 默认视频和指定范围视频完成后只发送最终视频；完整视频保留入队提示。

### [0.2.4] - 2026-07-31

- 同步上游 osu-beatmap-preview [v1.0.6](https://github.com/2710165659/osu-beatmap-preview/releases/tag/v1.0.6)。
- 新增 `/vv <BID>` MP4 视频渲染，视频包含谱面原始音频；可用 `t=<起点>+<终点>` 指定两个时间点，省略时渲染整张谱面。
- 新增视频渲染队列长度配置，默认最多容纳 3 个等待中或渲染中的视频任务；入队和队满时均会立即反馈。
- Taiko PNG 的 `gap=` 参数改为调用上游 `--gap`，匹配上游参数重命名。
- 更新帮助文档。

### [0.2.3] - 2026-06-23

- 同步上游 osu-beatmap-preview [v1.0.3](https://github.com/2710165659/osu-beatmap-preview/releases/tag/v1.0.3)。
- 新增 taiko PNG `gap=` 参数支持，可自定义 BPM 间距（对应上游 `--bpm`）。
- 新增 `--no-cache` 后缀支持，强制重新下载 .osu 文件并跳过输出缓存（对应上游 `--no-cache`）。
- Standard 模式新增 TC (Traceable) mod 支持（GIF / PNG）。
- 更新 help 文档。

### [0.2.2]

- 修复windows环境因编码问题导致的渲染失败问题。
- 增加日志输出。

### [0.2.1] - 2026-06-14

修复错误提示信息。

### [0.2.0] - 2026-06-14

#### 破坏性变更

- **核心迁移至 Rust**：底层渲染引擎由 Python 重写为 Rust 单可执行文件，皮肤资源编译期嵌入，零运行时依赖。
- 旧的 `osu-beatmap-preview/` Python core 目录已移除，不再通过 `import` 调用，改为通过 `subprocess` 调用平台对应的二进制文件。

#### 新增

- `bin/` 目录：存放各平台二进制文件，由 `update_core.bat` 从 [osu-beatmap-preview](https://github.com/2710165659/osu-beatmap-preview) 最新 release 自动下载。
- 多平台支持：Windows (amd64)、Linux (amd64)、macOS (amd64 / arm64)，服务层自动检测平台选择对应二进制。
- 非 Windows 平台自动 `chmod +x` 赋予二进制执行权限。

#### 变更

- `update_core.bat`：不再从 `osu-agent-skills` 仓库 clone Python 代码，改为从 GitHub API 拉取最新 tag 并下载四个平台的二进制文件。
- `service/service_beatmap_preview.py`：移除所有 Python import 逻辑，改用 `subprocess.run` 调用 Rust 二进制，解析 stdout JSON。非 Windows 平台自动 `chmod +x`，捕获 `PermissionError` 并给出修复提示。
- `requirements.txt`：移除 `Pillow>=10.0.0`，插件不再需要任何 Python 第三方依赖。
- `metadata.yaml`、`main.py`、`README.md`：更新描述文案，指向新 Rust core 仓库。

#### 移除

- `osu-beatmap-preview/`（Python 版 core 全部代码）。

## [0.1.x]

### 0.1.8
- 同步上游修复：taiko 谱面渲染问题。

### 0.1.7
- 修复首次运行报错。

### 0.1.6
- 增加 mania / ctb / taiko GIF 预览。
- 全模式 mod 支持。
- 指定时间点、转谱等大量功能。

### 0.1.5 及更早
- osu! 四模式谱面预览基础功能。
- 同步上游渲染与内存优化更新。
- `update_core.sh` 改为 `update_core.bat`。
