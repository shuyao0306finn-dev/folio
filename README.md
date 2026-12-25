# Folio（对开本）

**一条流水线跑完文献全流程：知网取文献 → PDF 转 Markdown → 结构化摘要 → Zotero + Obsidian 归档。**

Folio 是一个本地运行的小程序：你在知网里自己登录、检索、勾选要的文献，它负责把勾中的 PDF 逐篇下下来，转成带版面结构的 Markdown，生成结构化阅读笔记，再同步到 Zotero 和 Obsidian。所有数据都在你自己的电脑上，密钥也只存在本机。

![Folio 界面](docs/screenshots/main.png)

## 它能做什么

| 阶段 | 做什么 |
|---|---|
| 01 下载 | 在浏览器**新标签页**打开知网；你自己登录、检索、勾选；回程序点「读取勾选」→「下载勾选」，逐篇下载并自动分类归档（高水平期刊 / 普通期刊 / 学位论文 / 会议论文 / 报纸 / 图书） |
| 02 转 Markdown | 自研 PDF 版面还原：字符坐标 → 聚行 → 判断分栏 → 还原段落；扫描件自动走本地 OCR（RapidOCR） |
| 03 译中文 | 可选（默认关闭，省 token）：按段落翻译，支持术语表强制替换，摘要可以直接读原文 |
| 04 摘要 | 调任意 OpenAI 兼容模型，生成结构化阅读笔记（研究问题、方法、结论、局限…）并给出置信度 |
| 05 归档 | 写 Zotero 条目并上传 PDF 附件；在 Obsidian 库生成带 frontmatter 的笔记，可选复制 PDF |

- **单篇失败不卡整轮**：付费墙、无 PDF 入口、安全验证都会写明原因后继续下一篇，结尾给汇总。
- **五段可单独运行**：只想转 Markdown、只想重跑摘要，都行。
- **第一次打开有五步引导**：边做边打勾，跑通第一篇；每步打勾来自真实状态，不是点过就算。
- **界面内置设置**：模型 key、Zotero key、Obsidian 库都在界面里填，不用改配置文件。

![首次使用引导](docs/screenshots/onboard.png)

## 下载安装（macOS）

1. 到 [Releases](../../releases) 下载 `Folio-macOS-arm64.zip`，解压得到 `Folio.app`
2. 双击启动。首次会弹出设置页，填好**模型 key**（必需）和**文献库目录**，Zotero / Obsidian 可以稍后再补
3. 程序会在浏览器打开界面（默认 `http://127.0.0.1:8788/`）

> 这个包没有做 Apple 开发者签名。如果双击提示「无法打开」：
> 在 `Folio.app` 上**右键 → 打开**，或执行 `xattr -dr com.apple.quarantine /路径/Folio.app` 后再双击。

**运行环境要求**：macOS 11+（arm64）；知网下载需要本机装有 Safari 或 Chrome，并在里面登录过知网。

## 使用流程（界面）

1. **填设置**：右上角「设置」里填模型端点/key、文献库目录、Zotero、Obsidian vault
2. **打开知网**：右侧「从知网取文献」点「① 打开知网」，浏览器会**新开一个标签页**停在知网首页
3. **自己检索勾选**：在那个标签页登录、检索、翻页，在文献前面的小方框里打勾。程序不会自动检索、不会自动翻页，也不会顶掉你正在看的页面
4. **读回来下载**：回到 Folio 点「② 读取勾选」，清单里就是刚勾中的那几篇；去掉不想要的，点「下载勾选 N 篇」
5. **跑全流程**：点「全流程一键跑」，依次完成转换、摘要、归档
6. **看结果**：摘要笔记在 Obsidian 的主题文件夹里，PDF 挂在 Zotero 条目下

也可以不走知网：把已有的 PDF 放进 `{文献库}/pdf/` 再点「扫描 PDF」。

## 命名与归档规则

- 本地 PDF、Markdown、摘要、Obsidian 笔记统一用 `题名_第一作者`（题名截 80 字，非法字符换 `-`，重名加 `-2`）
- 本地文献库：`pdf/{分类}/` 存 PDF，`_work/md/` 存中间产物，分类由程序按知网数据库自动判定
- Obsidian：`{vault}/{obsidian.root}/{topic}/{分类}/{题名_第一作者}.md`，PDF 复制到同目录 `附件/`
- Zotero：`{topic}/{分类}` 两级分类；作者按 `;` 拆成多个 creator（中文名整串、外文名拆姓/名）；标签是「主题 + 分类」；内部 slug 记在 `extra` 里用于去重

## 配置

第一次运行会在用户目录生成配置：

| 系统 | 位置 |
|---|---|
| macOS | `~/Library/Application Support/Folio/` |
| Windows | `%APPDATA%\Folio\` |
| Linux | `~/.config/folio/` |

- `config.toml`：所有开关，见 [`config.example.toml`](config.example.toml)。常改的几项：

  | 项 | 说明 |
  |---|---|
  | `library_root` | 文献库根目录：PDF、中间产物、清单都在这里 |
  | `topic` | 主题名：Zotero 父分类 + Obsidian 主题文件夹 |
  | `[deepseek] base_url` / `model` | 任意 OpenAI 兼容端点（官方 DeepSeek、火山方舟、Ollama、vLLM…） |
  | `[translate] enabled` | 全文翻译，默认 `false`（摘要直接读原文） |
  | `[zotero] enabled` | 是否写 Zotero |
  | `[obsidian] vault` | Obsidian 库路径 |
  | `[cnki] driver` | `auto` 优先复用已登录的 Safari，其次 Chrome |

- `.env`：密钥。`DEEPSEEK_API_KEY`（或模型端点 key）、`ZOTERO_API_KEY`、`ZOTERO_USER_ID`。用界面里的设置页填最省事。

## 命令行

打包版 `Folio.app/Contents/MacOS/Folio` 和源码版 `uv run folio` 命令完全一致：

```bash
folio doctor                  # 体检：配置 / 模型 key / 浏览器 / Zotero / Obsidian
folio ui                      # 打开本地网页界面（默认 8788）

# 知网（手动勾选流程）
folio cnki --open             # 在新标签页打开知网，你自己登录、检索、勾选
folio cnki --checked --dry-run  # 读勾选，只列清单不下载
folio cnki --checked          # 读勾选并逐篇下载

# 后续各段（可独立运行；省略 slug 表示全部，--force 表示重跑）
folio convert [slug ...] [--force]
folio translate [slug ...] [--force]
folio summarize [slug ...] [--force]
folio archive [slug ...] [--force]
folio run [--force]           # scan → convert → translate → summarize → archive
```

`--config /path/to/config.toml` 可以指定别的配置（或设 `FOLIO_CONFIG`、`FOLIO_HOME`）。

## 从源码运行 / 重新打包

需要 Python 3.12 与 [uv](https://docs.astral.sh/uv/)：

```bash
uv sync
uv run folio ui

# 重新打包 macOS App（产物在 dist/Folio.app）
uv run pyinstaller Folio.spec --noconfirm
```

## 项目结构

```
folio/
  cli.py        命令行入口
  server.py     本地网页界面 + HTTP API（默认 127.0.0.1:8788）
  cnki.py       阶段 1：知网勾选读取与下载
  browser.py    浏览器通道：Safari AppleScript / Safari WebDriver / Chrome CDP
  pdfmd.py      阶段 2：PDF → Markdown（坐标聚行、分栏、OCR）
  translate.py  阶段 3：段落翻译 + 术语表
  summarize.py  阶段 4：结构化摘要
  zotero.py     阶段 5：Zotero 条目与 PDF 附件
  obsidian.py   阶段 5：Obsidian 笔记
  settings.py   界面设置页读写配置
  web/          前端界面（index.html / app.js / style.css）
prompts/        摘要与翻译的提示词模板
assets/         图标
pack_entry.py   打包入口（双击 .app 直接开界面）
Folio.spec      PyInstaller 配置
```

## 本地 API

界面本身就是一套本地 HTTP API，`folio ui --host 0.0.0.0` 放开后可供局域网设备调用：

| 接口 | 作用 |
|---|---|
| `GET /api/state` | 主题、库路径、模型端点、每篇五段进度 |
| `GET /api/job` | 当前任务、进度、最近日志 |
| `GET /api/health` | 库目录 / 端点 / 浏览器 / Zotero / Obsidian 体检 |
| `POST /api/cnki/open` | 在新标签页打开知网首页 |
| `POST /api/cnki/collect` | 读取知网页面里勾选的条目 |
| `POST /api/cnki/pick` | 下载清单里勾选的条目，body `{titles[], interval}` |
| `POST /api/{scan,convert,translate,summarize,archive,run}` | 跑对应阶段，body 可带 `{slugs, force}` |
| `POST /api/settings` | 读写设置页配置 |

同一时间只跑一个任务。没有账号体系也没有鉴权，只在可信网络里开放。

## 边界与合规

- Folio **不是爬虫**：知网的登录、检索、勾选都由你自己在浏览器里完成；程序只读取你勾选的那几页，逐篇打开详情页点「PDF 下载」。
- 不绕过权限、不破解验证码、不碰付费墙；没有权限的文献会写明原因跳过。请遵守知网及相关数据库的使用条款。
- 模型调用会把论文文本发往你配置的端点；如在意隐私，请使用自建/本机模型端点。
- 密钥只保存在本机用户目录，不会上传到任何第三方。

## License

[MIT](LICENSE)
