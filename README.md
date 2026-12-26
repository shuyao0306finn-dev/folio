<img src="assets/Folio.svg" width="64" alt="Folio">

# Folio · 对开本

在自己的电脑上读论文、核对引文、对比研究结论。Folio 把本地 PDF、知网、Google 学术、Web of Science、Markdown、Zotero 和 Obsidian 串在一个工作台里。

**[下载 macOS 应用 · Apple 芯片](https://github.com/shuyao0306finn-dev/folio/releases/latest/download/Folio-v0.4.0-macOS-arm64.zip)**　·　[版本与校验值](https://github.com/shuyao0306finn-dev/folio/releases/tag/v0.4.0)　·　[浏览器教学示例](https://37rvkszrn32cqovl2r5.traesite.cn/)

## 第一次使用

1. 下载并解压，拖动 **Folio.app** 到「应用程序」，双击打开。程序启动本机服务，在默认浏览器打开工作台，默认地址为 http://127.0.0.1:8788/ 。不需要另装 Python。应用未经 Apple 公证，首次打开可能被系统拦截。确认来源及校验值后，可按系统提示在「隐私与安全性」中批准打开。
2. 拖入自己有权使用的 PDF，点「转 Markdown」。无需模型密钥即可转换、阅读原文、记个人笔记和导出。扫描页使用本地 RapidOCR，识别文字仍需校对。
3. 需要 AI 功能时，在「设置」填入自己的 OpenAI 兼容接口地址、模型 ID 和密钥，保存并测试。点击「摘要」生成阅读笔记。核对证据卡中的原句和页码，再将选中的引文加入笔记。
4. 勾选两篇以上文献进入「对比」，查看方法、结论、局限和潜在研究空白。可导出 Markdown、CSV 或题录。研究空白属于推断。
5. 需要同步时，在设置中按需启用 Zotero 与 Obsidian。建议首次使用新主题，先归档一篇。检查目标文件和附件后再批量处理。

![工作台，截图已隐藏本机路径和实时日志](docs/screenshots/main.png)

## 从 Google 学术和 Web of Science 获取全文

在本地工作台的「获取文献」切换来源。无需模型密钥。可以在浏览器中选择文章，或直接在 Folio 导入题录。

- **Google 学术**　点「打开学术」，自行搜索，保持结果页打开。回到 Folio 点「读取当前页」，在列表里勾选文章，再点「下载勾选」。另可在 Google 学术点「引用」导出 BibTeX。
- **Web of Science（WoS）**　通过学校图书馆或官网登录。在检索结果页勾选文章，再到 Folio 选 WoS 并点「读取当前页」。核对预选数量、题名、作者及年份，最后确认下载。若页面分段加载，请滚动至所选条目再读取。校外代理改写域名、页面结构变化、浏览器未授权等情况可使用文件导入。
- **题录与链接**　选来源后点「导入题录或粘贴 DOI / 链接」，支持 WoS 全记录纯文本及制表符文件、RIS、BibTeX、每行一条 DOI 或公开网址。每批最多 100 篇。原来的「导入 RIS / BibTeX 题录」仍只登记题录。
- **下载记录**　按题名、来源或 DOI 搜索，筛选未下载、付费跳过、可重试等记录，可导出当前筛选结果的 CSV。明确需要付费、登录或验证即跳过，不会代购或自动处理验证。403 和未找到公开 PDF 分别记录。临时网络错误可手动重试。若有机构访问权限，可点「查看出处」核实授权，在原站自行获取后导入。
- **本机数据与外部请求**　网页读取只处理用户触发时已加载的结果，不自动搜索或翻页。Google 学术和 WoS 的公开全文请求不携带登录 Cookie。优先使用可见 PDF 链接，必要时向 Crossref 查询题名和第一作者姓氏、向 OpenAlex 查询 DOI，再向公开站点取 PDF。服务可能限流，PDF 版本可能与正式发表版本有差异，请复核首页。历史记录保存在当前文献库的 `_work/downloads.jsonl`，清理本地生成数据时也会清理这份记录。

## 运行范围

| 功能 | 条件 |
| --- | --- |
| 本地文献库、PDF 转换、个人笔记 | 由自己的电脑处理和保存 |
| 知网勾选下载 | 本机浏览器、本人登录、具有下载权限。遇到验证请自行完成。可直接使用本地 PDF |
| RIS 和 BibTeX | 支持常用格式导入导出，题录需要补齐正文 |
| 摘要、可选翻译、多篇分析 | 自行配置模型服务，可能产生费用。可使用本机兼容服务 |
| Zotero | 个人库数字 User ID 和有相应读写、文件权限的 API Key |
| Obsidian | 选择已存在且可写的 Vault 根目录 |
| 在线示例 | 使用内置教学材料。要处理个人文件，请下载本地版 |

![阅读与证据，截图已隐藏本机路径](docs/screenshots/reader.png)

## 数据与边界

应用默认监听回环地址。每台电脑使用自己的配置、库和账号。**同一系统账号下的默认配置会复用**，多人共用电脑时请分开系统账户。不要将无登录保护的本地端口开放到公网。macOS 配置保存在 `~/Library/Application Support/Folio/`，默认文献库在 `~/Documents/Folio/`。升级前建议备份。

使用外部模型会向配置的服务发送相关正文或摘要，启用 Zotero 会上传题录及附件。Obsidian 若位于同步目录，受该目录同步设置影响。只处理获准使用的材料。自动匹配说明引文与提取文字的关系，论证含义需要人来判断。

## 从源码启动

在项目根目录安装好 uv 后运行以下命令。建议 Python 3.12，保留完整的 prompts、配置模板与网页目录。

```sh
uv sync --locked --no-dev --python 3.12
uv run --locked --no-dev python -m folio ui
```

预构建应用与本轮实际验证平台为 Apple 芯片 Mac。其他系统未做完整联调，浏览器控制及原生应用联动可能受限。

## 测试与打包

```sh
uv run --locked python -m unittest discover -s tests
uv run --locked pyinstaller --noconfirm Folio.spec
```

[用户手册](用户手册.md) · [MIT License](LICENSE)
