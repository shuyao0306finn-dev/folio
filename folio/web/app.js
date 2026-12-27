/* Folio 0.3 前端：同一套界面同时服务真实模式（本地服务）与示例模式（demo.js）。
 * 真实模式下所有状态来自后端真实结果；示例模式全程明确标注「示例模式 · 示例数据」。
 */
'use strict';

/* ---------- 常量 ---------- */
const STAGES = [
  { key: 'download', num: '01', name: '下载', hint: 'PDF / 知网 / 学术 / WoS' },
  { key: 'convert', num: '02', name: '转 Markdown', hint: '版面还原 + 扫描件 OCR' },
  { key: 'translate', num: '03', name: '译中文', hint: '可选 · 默认跳过' },
  { key: 'summarize', num: '04', name: '摘要', hint: '模板化摘要 + 原文证据核对' },
  { key: 'archive', num: '05', name: '归档', hint: 'Zotero + Obsidian' },
];
const STAGE_MAP = Object.fromEntries(STAGES.map((s) => [s.key, s]));
const STATUS_LABEL = { ok: '可用', bad: '不可用', warn: '需处理', unconfigured: '未配置', unverified: '已配置未验证', off: '已关闭', checking: '检测中' };
const EVIDENCE_LABEL = { verified: '已核对', pending: '待核对', doubt: '存疑' };
const TPL_FALLBACK = [{ id: 'general', label: '通用' }, { id: 'humanities', label: '人文社科' }, { id: 'stem', label: '理工科' }];

const GUIDE = [
  {
    title: '认识 Folio',
    lead: '在本机管理文献，从阅读原文到整理笔记。',
    html: `<p>先在「文献库」导入 PDF 或获取有权访问的论文。转换正文后，即可检索、阅读和写笔记。配置模型后，还可以选文提问、生成摘要和对比多篇研究。</p>
      <h3>使用提醒</h3>
      <ul class="guide-list">
        <li>请自行登录学术网站并选择文献。遇到付费或权限限制，请通过正规渠道获取全文。</li>
        <li>模型可能出错。引用前请打开原文，核对页码、数据和上下文。</li>
      </ul>`,
  },
  {
    title: '功能与使用路径',
    lead: '五段流水线 + 阅读、对比、导出。每一步都能单独重跑。',
    html: `<div class="guide-flow"><span>① 导入 PDF / 知网勾选 / RIS</span><i>→</i><span>② 转 Markdown</span><i>→</i><span>③ 译中文（可选）</span><i>→</i><span>④ 摘要 + 证据核对</span><i>→</i><span>⑤ 归档 / 导出</span></div>
      <h3>最短路径（不碰知网）</h3>
      <ol class="guide-list">
        <li>文献库点「导入 PDF」或把 PDF 拖进虚线框（一次可多篇，自动查重）。</li>
        <li>点「全流程一键跑」，或逐段点 02 → 04 → 05。</li>
        <li>在阅读页看摘要：每条引文有页码与核对状态，可「查看原文」「加入笔记」。</li>
        <li>在「对比」页勾 2 篇以上，生成对比矩阵与分析，导出 Markdown / CSV。</li>
      </ol>
      <h3>关键能力</h3>
      <table class="guide-table abilities"><thead><tr><th>功能</th><th>入口</th><th>说明</th></tr></thead><tbody>
        <tr><td>全文检索</td><td>研究工作台</td><td>查找正文片段，勾选后可向模型提问。</td></tr>
        <tr><td>证据核对</td><td>阅读页 · 摘要与证据</td><td>打开引文所在页，确认原文是否支持结论。</td></tr>
        <tr><td>摘要模板</td><td>偏好设置 · 文献与翻译</td><td>可选择通用、人文社科或理工科。</td></tr>
        <tr><td>横向对比</td><td>横向对比</td><td>选择至少两篇有摘要的文献，比较研究方法与结论。</td></tr>
        <tr><td>个人笔记</td><td>阅读页 · 摘要与证据</td><td>在底部记录想法，手动修订与生成稿分开保存。</td></tr>
        <tr><td>文件导出</td><td>阅读页或数据管理</td><td>导出单篇笔记，或批量下载 Markdown 和题录。</td></tr>
      </tbody></table>`,
  },
  {
    title: '配置与数据边界',
    lead: '密钥只写本机 .env，不回传页面；哪些数据发到哪里，写清楚。',
    html: `<ul class="guide-list">
        <li><b>模型</b>（摘要、翻译、对比需要）：DeepSeek 或任何 OpenAI 兼容端点；本机 Ollama 填 <code>http://127.0.0.1:11434/v1</code>，key 留空。没配 key 时其余功能照常可用，对比只展示矩阵。</li>
        <li><b>Zotero</b>（可选）：<code>zotero.org/settings/keys</code> 新建 key，勾读 / 写 / 文件；User ID 在同一页。</li>
        <li><b>Obsidian</b>（可选）：填 vault 路径与库内目录（默认 文献库），默认按「主题 / 分类」组织笔记，可在「偏好设置 → 命名与归档」调整。同步只替换 <code>&lt;!-- folio:managed:start/end --&gt;</code> 之间的受管区域（当前选用的摘要修订、证据状态、个人笔记），区域外手写内容保留；检测到外部修改会先显示差异，可合并保留、备份后覆盖或取消（取消不改动原文件）。</li>
      </ul>
      <h3>数据边界</h3>
      <ul class="guide-list">
        <li><b>留在本机</b>：PDF、Markdown、摘要 JSON、个人笔记层、状态清单、配置与密钥。</li>
        <li><b>发给模型端点</b>：论文正文文本（生成摘要 / 翻译时）、摘要字段（对比时）。PDF 文件本身不上传模型。</li>
        <li><b>发给 Zotero</b>：题录字段、标签、PDF 附件（仅在你启用并点归档时）。</li>
        <li><b>写入 Obsidian</b>：摘要笔记文件（仅在你启用并点归档时）。</li>
      </ul>
      <p>设置页底部可「导出全部 Markdown / RIS / BibTeX」或「清理本地生成数据」（需输入 DELETE；只删生成物，PDF 与 Obsidian / Zotero 里的内容不动）。</p>`,
  },
  {
    title: '获取文献与下载记录',
    lead: '在工作台选择来源，或直接导入本机文件。',
    html: `<h3>① 从知网取</h3>
      <ol class="guide-list">
        <li>右侧「获取文献 → 知网」点「打开」：在浏览器打开知网，你自己登录、检索、勾选。</li>
        <li>回到 Folio 点「读取」：只读你打勾的那几篇；已入库的会标出并默认不勾。</li>
        <li>点「下载勾选」：逐篇打开详情页下载 PDF，被挡住的写明原因并继续下一篇。</li>
      </ol>
      <h3>Google 学术 / Web of Science</h3>
      <p>选择来源并打开，在浏览器中自行检索。点击「读取当前页」，在 Folio 勾选需要的文章并确认下载。WoS 支持回读页面上可识别的勾选项。多标签页时请优先保留一个检索结果页。页面读取失败可导入导出的 BibTeX、RIS、WoS 全记录纯文本或制表符文件，也可每行粘贴一个 DOI 或公开 PDF 链接。每批最多 100 篇。</p>
      <p>仅尝试公开全文，不传递登录凭据。找不到直链时，可能用题名与第一作者姓氏查询 Crossref、用 DOI 查询 OpenAlex。明确付费或登录要求会跳过。打开「下载记录」可筛选、重试临时故障或导出 CSV。下载后请核对题名与 PDF。</p>
      <h3>② 导入 PDF</h3>
      <p>点导入框或把文件拖进去：校验 PDF 头、大小上限 80 MB、重复检测（来源 / DOI / 文件指纹 / 题名+第一作者）；DOI 不同、文件不同、作者不同 / 作者子串 / 缺作者都不会被静默判重，允许并存并标「疑似重复，请核对」。同名同作者但还没有 PDF 的题录（如 RIS 导入的待补 PDF）会自动补上 PDF 并保留原 DOI、来源与笔记；有多条候选时让你选择关联哪一条。</p>
      <h3>③ 导入 RIS / BibTeX 题录</h3>
      <p>知网 / Web of Science / EndNote 导出的 <code>.ris</code> 或 Google Scholar / Zotero / CNKI 导出的 <code>.bib</code>：解析成题录后登记为「待补 PDF」，之后把 PDF 拖进来或放进 <code>pdf/</code> 再扫描即可补上（同名同作者且无附件的题录会自动补件并保留原 DOI、来源与笔记；多条候选时让你选择）。同一 DOI / 同一文件自动跳过；DOI 不同或作者不同只标疑似重复并允许并存。题录文件也可以直接拖进导入框。</p>
      <h3>④ 扫描 pdf/ 目录</h3>
      <p>手工把 PDF 放进 <code>pdf/{分类}/题名_第一作者.pdf</code>，点「扫描 pdf/ 目录」登记。</p>`,
  },
  {
    title: '读界面：摘要、证据、笔记',
    lead: '工作台看进度，阅读页做精读；证据能回到原文。',
    html: `<h3>工作台</h3>
      <ul class="guide-list">
        <li><b>下一步</b>：只推荐当前真正该做的事；全部完成时给「查看成果 / 导入更多 / 对比」，不会让你空跑一遍。</li>
        <li><b>五段流程</b>：点任意一段单独跑；前置没完成会提示先补哪一步。运行中可随时取消，已完成的部分保留。</li>
        <li><b>文献清单</b>：勾选可带去对比；每行显示五段状态、失败原因、仅 PDF 入库、笔记待同步、疑似重复等标记。</li>
      </ul>
      <h3>阅读页</h3>
      <ul class="guide-list">
        <li><b>摘要与证据</b>：正文下方是证据卡片——引文、页码（PDF 文件页序）、状态（原文匹配（自动）/ 人工确认 / 待核对·相似候选 / 待核对 / 存疑）。自动逐字匹配不等于人工核对通过；相似候选会给出原文相近句与差异提示（否定词、数值、方向词）。「查看原文」弹出该页提取正文并高亮匹配句；「加入笔记」把引文和页码追加到个人笔记。人工标记按引文正文 + 页码 + 命中句绑定，摘要换了引文旧确认自动失效。</li>
        <li><b>修订摘要</b>：手改版本单独保存，不覆盖生成版本；可随时「恢复生成版本」。</li>
        <li><b>学科模板</b>：在阅读页切换模板后点「重新生成」才会调用模型；旧摘要与手改保留。</li>
        <li><b>笔记待同步</b>：重新生成摘要后，若已归档过，会出现「Obsidian 笔记待同步」提示，点「重新归档」更新。</li>
        <li><b>打开与定位</b>：归档后信息栏会在目标存在时给出「打开 Obsidian」「打开 Zotero」「在访达中显示」；浏览器只发起打开请求，文案统一写「已请求打开」；失败会给出路径 / key 供复制或重试。</li>
        <li><b>原文 / 译文 / PDF</b>：原文按 PDF 页序分页；译文可选；本地版可直接查看 PDF。</li>
      </ul>`,
  },
  {
    title: '横向对比',
    lead: '两篇起步：先看矩阵，再看共同观点、冲突与空白。',
    html: `<ol class="guide-list">
        <li>在工作台勾选文献（或在「对比」页点标签），至少 2 篇已生成摘要的文献。</li>
        <li>点「开始对比分析」：先得到矩阵（研究问题 / 方法 / 材料或样本 / 主要结论 / 局限），缺摘要的写「缺少摘要」，摘要里没有的写「原文未说明」。</li>
        <li>模型可用时继续生成：共同观点、观点冲突、潜在研究空白。每条判断带论文与证据；证据回原文核对，对不上标「待核对」；空白类判断一律标「推断」；证据不足会明确说明。</li>
        <li>点任意证据可跳到对应论文的阅读页；可导出 Markdown 或 CSV。</li>
      </ol>
      <p>没配置模型 key 时只展示矩阵并提示去配置，不会伪造分析。改变选择后旧分析会清空，避免张冠李戴。</p>`,
  },
  {
    title: '排错与限制',
    lead: '出问题先看「环境体检」的下一步提示。',
    html: `<table class="guide-table"><thead><tr><th>现象</th><th>原因与处理</th></tr></thead><tbody>
        <tr><td>模型端点显示未配置 / 不可用</td><td>到设置填 key；点「测试模型连接」发一条真实消息验证；key 被拒换 key，连不上查网络或地址。</td></tr>
        <tr><td>摘要失败「模型返回空摘要」</td><td>程序已自动重试一次；仍失败会写明原因，可单篇重新生成。空摘要不会写入库里。</td></tr>
        <tr><td>引文标「待核对」</td><td>模型转述或 PDF 提取缺字导致原文找不到；打开 PDF 对应页人工确认，可手动标已核对或存疑。</td></tr>
        <tr><td>归档提示「先跑摘要」</td><td>要写 Obsidian 笔记必须有有效摘要；如果只想把 PDF 存进 Zotero，用阅读页的「仅 PDF 入库」。</td></tr>
        <tr><td>归档「部分目标失败」</td><td>每个目标单独记结果；再点归档只补失败的目标，不重复写已成功的笔记和条目。</td></tr>
        <tr><td>知网读取不到勾选</td><td>确认浏览器通道可用（体检项「浏览器通道」）；也可直接用导入 PDF / RIS，不依赖知网。</td></tr>
        <tr><td>扫描件没有文字</td><td>转 Markdown 时正文过少会自动 OCR（使用本地 RapidOCR）；OCR 结果仍可能有错字，证据可能标待核对。</td></tr>
      </tbody></table>
      <p>限制：页码均为 PDF 文件页序，不保证与印刷页码一致；模型摘要仅供定位与复习，引用前请以原文为准。</p>`,
  },
];

/* ---------- 小工具 ---------- */
const $ = (id) => document.getElementById(id);
const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const pad2 = (n) => String(n).padStart(2, '0');

function toast(msg, kind = '') {
  const el = document.createElement('div');
  el.className = 'toast' + (kind ? ' ' + kind : '');
  el.textContent = msg;
  $('toasts').appendChild(el);
  setTimeout(() => { el.style.transition = 'opacity .2s, transform .2s'; el.style.opacity = '0'; el.style.transform = 'translateY(5px)'; }, 3600);
  setTimeout(() => el.remove(), 3900);
}

function downloadText(name, text, mime = 'text/markdown;charset=utf-8') {
  const blob = new Blob([text], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

function inlineMd(text) {
  return esc(text)
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>');
}

function mdToHtml(md) {
  const lines = String(md || '').replace(/\r/g, '').split('\n');
  const out = [];
  let inList = false;
  const closeList = () => { if (inList) { out.push('</ul>'); inList = false; } };
  for (const raw of lines) {
    const line = raw.trimEnd();
    if (!line.trim()) { closeList(); continue; }
    if (/^---+$/.test(line.trim())) { closeList(); out.push('<hr>'); continue; }
    const h = line.match(/^(#{1,3})\s+(.*)$/);
    if (h) { closeList(); out.push(`<h${h[1].length}>${inlineMd(h[2])}</h${h[1].length}>`); continue; }
    if (/^>\s?/.test(line)) { closeList(); out.push(`<blockquote>${inlineMd(line.replace(/^>\s?/, ''))}</blockquote>`); continue; }
    const li = line.match(/^\s*[-*]\s+(.*)$/);
    if (li) { if (!inList) { out.push('<ul>'); inList = true; } out.push(`<li>${inlineMd(li[1])}</li>`); continue; }
    closeList();
    out.push(`<p>${inlineMd(line)}</p>`);
  }
  closeList();
  return out.join('\n');
}

function fileToBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => { const s = String(reader.result || ''); resolve(s.slice(s.indexOf(',') + 1)); };
    reader.onerror = () => reject(new Error('读取文件失败'));
    reader.readAsDataURL(file);
  });
}

/* ---------- 真实后端 ---------- */
async function apiGet(path) {
  const r = await fetch(path, { cache: 'no-store' });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || `HTTP ${r.status}`);
  return data;
}
async function apiPost(path, body) {
  const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });
  const data = await r.json().catch(() => ({ error: '返回不是 JSON' }));
  if (!r.ok) throw new Error(data.error || `HTTP ${r.status}`);
  return data;
}

const realBackend = {
  isDemo: false,
  state: () => apiGet('/api/state'),
  job: () => apiGet('/api/job'),
  health: () => apiGet('/api/health'),
  settings: () => apiGet('/api/settings'),
  saveSettings: (d) => apiPost('/api/settings', d),
  testModel: () => apiPost('/api/test-model', {}),
  async runStage(stage, opts = {}) {
    const map = { convert: '/api/convert', translate: '/api/translate', summarize: '/api/summarize', archive: '/api/archive', scan: '/api/scan' };
    return apiPost(map[stage], opts);
  },
  runAll: (opts = {}) => apiPost('/api/run', opts),
  cancel: () => apiPost('/api/cancel', {}),
  async importPdf(file, opts = {}) {
    const data = await fileToBase64(file);
    return apiPost('/api/import/pdf', { filename: file.name, data, attach_to: opts.attach_to || '', force_new: !!opts.force_new });
  },
  importRis: (text) => apiPost('/api/import/ris', { text }),
  importBibtex: (text) => apiPost('/api/import/bibtex', { text }),
  scan: () => apiPost('/api/scan', {}),
  cnkiOpen: () => apiPost('/api/cnki/open', {}),
  cnkiCollect: () => apiPost('/api/cnki/collect', {}),
  cnkiPick: (titles) => apiPost('/api/cnki/pick', { titles }),
  compare: (slugs, force) => apiPost('/api/compare', { slugs, force }),
  merge: (keep, drop) => apiPost('/api/duplicates/merge', { keep, drop }),
  clearData: (confirm) => apiPost('/api/data/clear', { confirm }),
  paperDetail: (slug) => apiGet('/api/paper/' + encodeURIComponent(slug)),
  saveNotes: (slug, notes) => apiPost(`/api/paper/${encodeURIComponent(slug)}/notes`, { notes }),
  saveSummaryEdit: (slug, markdown) => apiPost(`/api/paper/${encodeURIComponent(slug)}/summary`, { markdown }),
  restoreSummary: (slug) => apiPost(`/api/paper/${encodeURIComponent(slug)}/summary/restore`, {}),
  setEvidence: (slug, key, status) => apiPost(`/api/paper/${encodeURIComponent(slug)}/evidence`, { key, status }),
  setTemplate: (slug, template) => apiPost(`/api/paper/${encodeURIComponent(slug)}/template`, { template }),
  noteCheck: (slug) => apiGet('/api/note-check?slug=' + encodeURIComponent(slug)),
  async zh(slug) {
    try {
      const r = await fetch(`/api/note?slug=${encodeURIComponent(slug)}&type=zh`, { cache: 'no-store' });
      if (!r.ok || r.headers.get('X-Folio-Missing')) return null;
      return await r.text();
    } catch (e) { return null; }
  },
  exportMarkdown(slug) { window.location.href = `/api/export?slug=${encodeURIComponent(slug)}`; },
  exportAll() { window.location.href = '/api/export?all=1'; },
  exportRis(slug) { window.location.href = `/api/export?format=ris&slug=${encodeURIComponent(slug)}`; },
  exportBibtex(slug) { window.location.href = `/api/export?format=bibtex&slug=${encodeURIComponent(slug)}`; },
  exportAllRis() { window.location.href = '/api/export?all=1&format=ris'; },
  exportAllBibtex() { window.location.href = '/api/export?all=1&format=bibtex'; },
  pdfUrl(slug) { return `/api/pdf/${encodeURIComponent(slug)}`; },
  reveal(path) { return apiPost('/api/reveal', { path }); },
  openTarget(target, slug, path = '') { return apiPost('/api/open', { target, slug, path }); },
};

/* ---------- 全局状态 ---------- */
const S = {
  backend: null,
  demo: false,
  view: 'dashboard',
  state: null,
  health: null,
  healthChecking: false,
  settings: null,
  settingsBase: '',
  settingsDirty: false,
  job: null,
  jobTimer: null,
  lastLogs: [],
  selected: null,
  detail: null,
  tab: 'summary',
  readerEdit: false,
  notesDraft: null,
  notesDirty: false,
  zhText: undefined,
  evidenceFocus: null,
  filter: '',
  failedOnly: false,
  compareSel: [],
  compareResult: null,
  compareFor: '',
  compareLoading: false,
  guideIndex: 0,
  exportedOnce: false,
  onboardSeen: false,
};

/* ---------- 模式检测 ---------- */
async function detectBackend() {
  const params = new URLSearchParams(location.search);
  const forceDemo = params.get('demo') === '1' || window.__FOLIO_FORCE_DEMO__ === true;
  if (!forceDemo && location.protocol !== 'file:') {
    let backendError = '';
    try {
      const r = await fetch('/api/state', { cache: 'no-store' });
      if (r.ok) {
        const data = await r.json();
        if (data && Array.isArray(data.papers) && data.app_mode === 'real') {
          S.backend = realBackend;
          S.demo = false;
          S.state = data;
          return;
        }
      }
      if (!r.ok) backendError = 'HTTP ' + r.status;
    } catch (e) { backendError = e.message; }
    if (backendError && ['localhost','127.0.0.1','[::1]'].includes(location.hostname)) {
      throw new Error('本地文献库未能加载（' + backendError + '）。请确认 Folio 正在运行且文献库可读，再刷新重试。');
    }
  }
  S.backend = demo;
  S.demo = true;
  demo.loadScenario(params.get('scenario') || 'done');
  S.state = demo.state();
}

function setupModeUI() {
  const badge = $('modeBadge');
  badge.hidden = !S.demo;
  const note = $('demoNote');
  const seg = $('demoSeg');
  if (S.demo) {
    badge.classList.add('demo');
    $('modeText').textContent = '示例模式 · 示例数据';
    note.hidden = false;
    seg.hidden = false;
    document.title = 'Folio · 对开本（示例模式）';
    $('setSub').textContent = '示例模式：这里的修改只存在浏览器内存里，不会写入任何配置文件。';
    $('dropTitle').textContent = '示例模式：点一下添加一篇示例文献';
    $('dropSub').textContent = '不会读取真实文件；真实模式请启动本地 Folio 程序';
    $('btnScan').textContent = '扫描 pdf/（示例不可用）';
    $('cnkiTitle').textContent = '从知网取文献（示例）';
    $('gateText').textContent = '示例模式不会真的打开知网；点「读取」看样例勾选清单';
    $('btnOpenCnki').textContent = '体验示例';
    $('stepOpenTitle').textContent = '打开知网（示例）';
    $('stepOpenSub').textContent = '不会真的打开知网或浏览器';
    $('pickNote').textContent = '示例演示：把勾选的样例文献登记为「已下载」，不会访问知网。';
    $('railHint').textContent = '示例演示：点一段体验对应步骤；结果只在浏览器内存里';
    $('btnRun').textContent = '全流程一键跑（示例）';
  } else {
    badge.classList.remove('demo');
    $('modeText').textContent = '';
    note.hidden = true;
    seg.hidden = true;
  }
  seg.querySelectorAll('button').forEach((b) => b.classList.toggle('on', b.dataset.state === demo.scenario));
}

/* ---------- 数据访问 ---------- */
function papers() { return (S.state && S.state.papers) || []; }
function translateEnabled() { return !!(S.state && S.state.translate_enabled); }
function translateBackfill() { return !!(S.state && S.state.translate_backfill); }
function templates() { return (S.state && S.state.templates) || TPL_FALLBACK; }
function tplLabel(id) { const t = templates().find((x) => x.id === id); return t ? t.label : id; }
function hasSummary(p) { return !!(p && p.has_summary && p.marks && p.marks.summarize); }
// 示例模式：任意文件名导入的文献只有占位正文，没有教学材料，不应假装能生成摘要
function demoNoMaterial(p) {
  if (!S.demo || !p) return false;
  const seed = p._seed || {};
  const meta = seed.meta || {};
  return !String(meta.one_sentence || '').trim();
}
function hasDownload(p) { return !!(p && p.marks && p.marks.download); }
function needsConvert(p) { return hasDownload(p) && !p.has_md; }
function isUntranslated(p) { return !!(p && p.has_md && !p.has_zh && !(p.stages.translate && p.stages.translate.ok)); }
function needsTranslate(p) {
  if (!translateEnabled() || !isUntranslated(p)) return false;
  return translateBackfill() || !(p.marks && p.marks.summarize);
}
function needsSummarize(p) { return !!(p && p.has_md && !hasSummary(p)); }
function needsArchive(p) { return !!(hasSummary(p) && !(p.marks && p.marks.archive)); }
function realFailed(p) {
  if (!p) return false;
  if (p.archive_partial) return true;
  const st = p.stages || {};
  return Object.keys(st).some((k) => st[k] && st[k].ok === false && !st[k].skipped && !(k === 'download' && !(p.marks && p.marks.download)));
}

function pendingCounts() {
  const list = papers();
  return {
    total: list.length,
    download: list.filter((p) => !hasDownload(p)).length,
    convert: list.filter(needsConvert).length,
    translate: list.filter(needsTranslate).length,
    summarize: list.filter(needsSummarize).length,
    archive: list.filter(needsArchive).length,
    failed: list.filter(realFailed).length,
    archived: list.filter((p) => p.marks && p.marks.archive).length,
    summarized: list.filter(hasSummary).length,
    skippedArchive: list.filter((p) => p.archive_skipped).length,
  };
}
function isRunning() { return !!(S.job && S.job.running) || !!(S.state && S.state.busy); }

async function refreshState() {
  try {
    S.state = await S.backend.state();
  } catch (e) {
    toast('读取状态失败：' + (e && e.message ? e.message : e), 'bad');
  }
  if (S.demo) S.state = demo.state();
  else studio.libraryChanged();
}

/* ---------- 任务轮询 ---------- */
function stopJobWatch() {
  if (S.jobTimer) { clearInterval(S.jobTimer); S.jobTimer = null; }
}

function startJobWatch() {
  stopJobWatch();
  const tick = async () => {
    let snap;
    try { snap = await S.backend.job(); } catch (e) { return; }
    if (S.demo) { S.state = demo.state(); S.job = demo.job(); } else { S.job = snap; }
    renderJob();
    if (S.demo) { renderHero(); renderStages(); renderLibrary(); }
    if (!snap.running) {
      stopJobWatch();
      S.lastLogs = (snap.lines || []).slice(-200);
      await refreshState();
      if (!S.demo && S.downloadBatch) { S.downloadBatch = false; downloadFinished(snap); }
      if (snap.cancel_requested) toast('任务已取消，已完成的部分保留', 'warn');
      else if (snap.name) toast(`任务结束：${snap.name}`, 'ok');
      renderAll();
      if (S.view === 'reader' && S.selected) await openReader(S.selected, null, true);
      if (S.view === 'compare') renderCompare();
      if (!S.demo && ['home', 'history', 'usage'].includes(S.view)) await studio.enter(S.view);
    }
  };
  tick();
  S.jobTimer = setInterval(tick, 600);
}

async function startStage(stage, opts = {}) {
  if (isRunning()) { toast('有任务在跑，先等它结束或点「取消」', 'warn'); return false; }
  try {
    const res = await S.backend.runStage(stage, opts);
    if (res && res.error) { toast(res.error, 'bad'); return false; }
    if (res && res.started === false) { toast('已有任务在跑', 'warn'); return false; }
    if (!res || res.started === false) return false;
    S.lastLogs = [];
    S.job = { running: true, name: STAGE_MAP[stage] ? STAGE_MAP[stage].name : stage, lines: [], done: 0, total: 0, percent: 0, label: '', cancel_requested: false };
    renderJob();
    startJobWatch();
    return true;
  } catch (e) {
    toast('启动失败：' + (e && e.message ? e.message : e), 'bad');
    return false;
  }
}

async function startRunAll(opts = {}) {
  if (isRunning()) { toast('有任务在跑，先等它结束或点「取消」', 'warn'); return false; }
  try {
    const res = await S.backend.runAll(opts);
    if (res && res.error) { toast(res.error, 'bad'); return false; }
    if (res && res.started === false) { toast('已有任务在跑', 'warn'); return false; }
    if (!res || res.started === false) return false;
    S.lastLogs = [];
    S.job = { running: true, name: '全流程', lines: [], done: 0, total: 0, percent: 0, label: '', cancel_requested: false };
    renderJob();
    startJobWatch();
    return true;
  } catch (e) {
    toast('启动失败：' + (e && e.message ? e.message : e), 'bad');
    return false;
  }
}

async function cancelJob() {
  if (!isRunning()) return;
  try {
    const res = await S.backend.cancel();
    if (res && res.cancelled) toast('正在取消当前任务…', 'warn');
    else toast('任务已结束，无需取消');
  } catch (e) { toast('取消失败：' + (e && e.message ? e.message : e), 'bad'); }
}

function currentLogs() {
  if (S.job && S.job.lines && S.job.lines.length) return S.job.lines;
  if (S.lastLogs && S.lastLogs.length) return S.lastLogs;
  return [];
}

/* ---------- 渲染：标题栏任务状态 ---------- */
function renderJob() {
  const job = S.job || (S.state && S.state.job_id ? { running: !!S.state.busy, name: '', percent: 0 } : null);
  const running = isRunning();
  const pill = $('jobPill');
  const text = $('jobText');
  pill.classList.toggle('running', running);
  pill.classList.toggle('done', !running && !!(S.job && S.job.name));
  if (running) {
    const name = (S.job && S.job.name) || '处理中';
    const pct = S.job && S.job.total ? ` ${S.job.percent}%` : '';
    text.textContent = name + pct;
  } else {
    text.textContent = '待命';
  }
  $('btnCancelJob').hidden = !running;
  const strip = $('runStrip');
  strip.hidden = !running;
  if (running) {
    $('runBar').style.width = ((S.job && S.job.percent) || 0) + '%';
    const j = S.job || {};
    $('runMeta').textContent = `${j.label || j.name || '处理中'} · ${j.done || 0}/${j.total || 0}${j.elapsed ? ` · ${j.elapsed}s` : ''}`;
  }
  $('logState').textContent = running ? '运行中' : (S.job && S.job.cancel_requested ? '已取消' : '待命');
  $('logTag').classList.toggle('running', running);
  renderLog();
}

function renderLog() {
  const box = $('log');
  const lines = currentLogs();
  if (!lines.length) {
    box.innerHTML = `<div class="log-line"><span class="log-tag"></span><span class="log-text">${S.demo ? '示例模式：等待操作。' : '还没有日志。导入 PDF 或点任意一步，这里会显示真实执行记录。'}</span></div>`;
    return;
  }
  box.innerHTML = lines.map((line) => {
    const text = String(line);
    const m = text.match(/^\[([^\]]+)\]\s*(.*)$/);
    const tag = m ? m[1] : '';
    const body = m ? m[2] : text;
    const kind = /失败|错误|警告/.test(text) ? 'bad' : /跳过/.test(text) ? 'warn' : /完成|已存|成功|已就绪|导入|笔记 →/.test(text) ? 'ok' : '';
    return `<div class="log-line ${kind}"><span class="log-tag">${esc(tag)}</span><span class="log-text">${esc(body)}</span></div>`;
  }).join('');
  box.scrollTop = box.scrollHeight;
}

/* ---------- 渲染：工作台 hero ---------- */
function heroModel() {
  const c = pendingCounts();
  const tpl = (S.state && S.state.template_default) || 'general';
  if (isRunning()) {
    const j = S.job || {};
    return { kicker: '运行中 · Running', title: j.name ? `正在处理：${j.name}` : '正在处理…', desc: '可以随时点「取消」：已完成的部分会保留，未开始的步骤不会继续。', actions: [] };
  }
  if (c.total === 0) {
    return {
      kicker: '开始 · Start',
      title: '把第一篇文献放进来',
      desc: '导入本机 PDF，或从知网、Google 学术、WoS 获取文献。文献库保存在本机，生成摘要时会把文本发给你配置的模型。',
      actions: [
        { label: '导入 PDF', kind: 'primary', act: 'import' },
        { label: S.demo ? '体验知网勾选（示例）' : '打开知网', kind: 'ghost', act: 'cnki-open' },
        ...(S.demo ? [] : [{ label: '先看示例', kind: 'ghost', act: 'open-demo' }]),
      ],
    };
  }
  const failedHint = c.failed ? `有 ${c.failed} 篇失败，点「只看失败」看原因。` : '';
  if (c.convert > 0) {
    return { kicker: '下一步 · 转 Markdown', title: `还有 ${c.convert} 篇 PDF 没转成 Markdown`, desc: `版面还原 + 扫描件自动 OCR。转完就能生成摘要。${failedHint}`, actions: [{ label: '开始转换', kind: 'primary', act: 'run-convert' }, { label: '导入更多 PDF', kind: 'ghost', act: 'import' }, ...(c.failed ? [{ label: '只看失败', kind: 'ghost', act: 'toggle-failed' }] : [])] };
  }
  if (c.summarize > 0) {
    const noKey = !S.demo && !S.state.key_ok;
    if (noKey) {
      return { kicker: '下一步 · 配置模型', title: `还有 ${c.summarize} 篇等着生成摘要`, desc: '摘要需要调用模型：到设置里填模型 key（或本机 Ollama 地址），保存后回来点「生成摘要」。', actions: [{ label: '去设置填 key', kind: 'primary', act: 'goto-settings' }, { label: '导入更多 PDF', kind: 'ghost', act: 'import' }] };
    }
    return { kicker: '下一步 · 生成摘要', title: `还有 ${c.summarize} 篇没生成摘要`, desc: `按「${tplLabel(tpl)}」模板生成结构化摘要；每条引文都会回原文核对，找不到标「待核对」。${failedHint}`, actions: [{ label: '生成摘要', kind: 'primary', act: 'run-summarize' }, { label: '切换模板', kind: 'ghost', act: 'goto-settings' }, ...(c.failed ? [{ label: '只看失败', kind: 'ghost', act: 'toggle-failed' }] : [])] };
  }
  const wantNotes = S.state.obsidian;
  const wantZotero = S.state.zotero;
  if (c.archive > 0) {
    if (!wantNotes && !wantZotero) {
      return { kicker: '下一步 · 归档', title: `还有 ${c.archive} 篇没归档，但归档目标都关着`, desc: '到设置里开启 Obsidian 或 Zotero 后再归档；也可以直接导出 Markdown 拿走。', actions: [{ label: '去设置开启', kind: 'primary', act: 'goto-settings' }, { label: '导出全部 Markdown', kind: 'ghost', act: 'export-all' }] };
    }
    const targets = [wantNotes ? 'Obsidian 笔记' : '', wantZotero ? 'Zotero 条目 + PDF' : ''].filter(Boolean).join(' 与 ');
    return { kicker: '下一步 · 归档', title: `还有 ${c.archive} 篇没归档`, desc: `把摘要与 PDF 归档到 ${targets}。每个目标单独记结果；部分失败时再点一次只补失败的目标。${failedHint}`, actions: [{ label: '开始归档', kind: 'primary', act: 'run-archive' }, { label: '导出全部 Markdown', kind: 'ghost', act: 'export-all' }, ...(c.failed ? [{ label: '只看失败', kind: 'ghost', act: 'toggle-failed' }] : [])] };
  }
  if (c.translate > 0) {
    return { kicker: '可选 · 翻译', title: `还有 ${c.translate} 篇可以补译中文`, desc: '翻译是可选项，会消耗较多 token；不译也能看摘要（摘要直接读原文）。', actions: [{ label: '补译旧文献', kind: 'primary', act: 'run-translate' }, { label: '查看成果', kind: 'ghost', act: 'open-first' }] };
  }
  const skippedNote = c.skippedArchive ? '归档被跳过（归档目标关闭），可在阅读页导出 Markdown。' : '';
  return {
    kicker: '完成 · Done',
    title: '这一批都处理完了',
    desc: `${c.total} 篇里 ${c.summarized} 篇有摘要，${c.archived} 篇已归档。${skippedNote}${failedHint} 接下来可以查看成果、导入更多，或把已读文献放在一起对比。`,
    actions: [
      { label: '查看成果', kind: 'primary', act: 'open-first' },
      { label: '导入更多 PDF', kind: 'ghost', act: 'import' },
      { label: '对比已读文献', kind: 'ghost', act: 'goto-compare' },
      ...(c.failed ? [{ label: '只看失败', kind: 'ghost', act: 'toggle-failed' }] : []),
    ],
  };
}

function renderHero() {
  const m = heroModel();
  $('heroKicker').textContent = m.kicker;
  $('heroTitle').textContent = m.title;
  $('heroDesc').textContent = m.desc;
  const box = $('heroActions');
  box.innerHTML = '';
  m.actions.forEach((a) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'btn ' + (a.kind === 'primary' ? 'primary' : 'ghost') + ' sm';
    b.textContent = a.label;
    b.dataset.act = a.act;
    box.appendChild(b);
  });
  const c = pendingCounts();
  $('heroNumValue').textContent = pad2(c.total);
  $('heroNumLabel').textContent = c.total ? `篇 · ${c.archived} 篇已归档` : '篇 · 文献';
  const done = c.total > 0 && !c.convert && !c.summarize && !c.archive;
  $('heroSeal').innerHTML = c.total === 0 ? '待<br>开始' : done ? (c.skippedArchive ? '已<br>整理' : '已<br>归档') : '进<br>行中';
  const seg = $('demoSeg');
  if (S.demo) seg.querySelectorAll('button').forEach((b) => b.classList.toggle('on', b.dataset.state === demo.scenario));
}

/* ---------- 渲染：五段流程 ---------- */
function stageStats(stage) {
  const list = papers();
  const total = list.length;
  let done = 0, pending = 0, failed = 0, skipped = 0;
  for (const p of list) {
    const st = p.stages[stage] || {};
    if (stage === 'translate') {
      if (p.has_zh || st.ok) done += 1;
      if (needsTranslate(p)) pending += 1;
      if (st.ok === false) failed += 1;
    } else {
      if (p.marks && p.marks[stage]) done += 1;
      if (stage === 'convert' && needsConvert(p)) pending += 1;
      if (stage === 'summarize' && needsSummarize(p)) pending += 1;
      if (stage === 'archive' && needsArchive(p)) pending += 1;
      if (stage === 'download' && !hasDownload(p)) pending += 1;
      if (st.ok === false) { if (st.skipped) skipped += 1; else failed += 1; }
    }
  }
  return { total, done, pending, failed, skipped };
}

function renderStages() {
  const box = $('stages');
  const running = isRunning();
  const activeStage = running && S.job ? stageFromJobName(S.job.name) : '';
  box.innerHTML = '';
  STAGES.forEach((s) => {
    const stat = stageStats(s.key);
    const el = document.createElement('div');
    let cls = 'stage';
    if (running && activeStage === s.key) cls += ' running';
    else if (stat.failed > 0) cls += ' failed';
    else if (stat.pending > 0 && stat.done > 0) cls += ' partial';
    else if (stat.total > 0 && stat.pending === 0 && stat.done >= stat.total) cls += ' done';
    else if (stat.done > 0) cls += ' done';
    if (s.key === 'translate' && !translateEnabled()) cls += ' off';
    el.className = cls;
    el.setAttribute('role', 'button');
    el.tabIndex = 0;
    el.dataset.stage = s.key;
    el.setAttribute('aria-label', `${s.name}：${stat.done}/${stat.total} 完成${stat.pending ? `，${stat.pending} 篇待处理` : ''}${stat.failed ? `，${stat.failed} 篇失败` : ''}`);
    const mark = stat.failed > 0 ? '!' : stat.pending === 0 && stat.total > 0 && stat.done >= stat.total ? '✓' : stat.done > 0 ? '◐' : '';
    let hint = s.hint;
    if (s.key === 'translate' && !translateEnabled()) hint = '可选 · 未启用（设置里开启）';
    else if (s.key === 'translate' && translateEnabled() && !translateBackfill() && stat.done === 0 && stat.pending === 0) hint = '只译新增（已摘要旧文献不补译）';
    const pct = stat.total ? Math.round((stat.done / stat.total) * 100) : 0;
    el.title = hint;
    const shortHint = {download:'导入或下载',convert:'提取正文',translate:translateEnabled()?'已开启':'可选',summarize:'核对证据',archive:'同步资料'}[s.key];
    el.innerHTML = `
      <div class="stage-top"><span class="stage-num">${s.num}</span><span class="stage-mark" aria-hidden="true">${mark}</span></div>
      <div class="stage-name">${s.name}</div>
      <div class="stage-hint"><span class="hintFull">${esc(hint)}</span><span class="hintShort">${shortHint}</span></div>
      <div class="stage-foot"><span class="stage-bar"><i style="width:${pct}%"></i></span><span class="stage-count">${stat.done}/${stat.total}</span></div>
      `;
    el.addEventListener('click', () => onStageClick(s.key));
    el.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onStageClick(s.key); } });
    box.appendChild(el);
  });
}

function stageFromJobName(name) {
  if (!name) return '';
  if (/转换|Markdown/.test(name)) return 'convert';
  if (/译/.test(name)) return 'translate';
  if (/摘要/.test(name)) return 'summarize';
  if (/归档/.test(name)) return 'archive';
  if (/下载|知网/.test(name)) return 'download';
  return '';
}

async function onStageClick(stage) {
  if (isRunning()) { toast('有任务在跑，先等它结束或点「取消」', 'warn'); return; }
  const list = papers();
  const c = pendingCounts();
  if (stage === 'download') {
    if (S.demo) { await doCnkiCollect(); return; }
    $('cnkiPanel').scrollIntoView({ behavior: 'smooth', block: 'center' });
    toast('在右侧「获取文献 → 知网」打开知网勾选，或直接导入 PDF');
    return;
  }
  if (stage === 'convert') {
    const slugs = list.filter(needsConvert).map((p) => p.slug);
    if (!slugs.length) { toast(c.total ? '没有待转换的 PDF（都已转好）' : '清单是空的：先导入 PDF', 'warn'); return; }
    await startStage('convert', { slugs });
    return;
  }
  if (stage === 'translate') {
    if (!translateEnabled()) { toast('翻译未启用：到设置里勾选「生成全文中文对照」', 'warn'); return; }
    const slugs = list.filter(needsTranslate).map((p) => p.slug);
    if (!slugs.length) {
      const old = list.filter(isUntranslated).length;
      toast(old ? `还有 ${old} 篇旧文献未译：到设置勾选「补译旧文献」，或在阅读页单篇补译` : '没有需要翻译的文献', 'warn');
      return;
    }
    await startStage('translate', { slugs });
    return;
  }
  if (stage === 'summarize') {
    if (!S.demo && !S.state.key_ok) { toast('还没配置模型 key：先到设置里填', 'warn'); setView('settings'); return; }
    const slugs = list.filter(needsSummarize).map((p) => p.slug);
    if (!slugs.length) { toast(c.total ? '没有待生成摘要的文献' : '清单是空的：先导入 PDF', 'warn'); return; }
    await startStage('summarize', { slugs, template: S.state.template_default || 'general' });
    return;
  }
  if (stage === 'archive') {
    if (!S.state.obsidian && !S.state.zotero) { toast('归档目标都已关闭：到设置里开启 Obsidian / Zotero，或直接导出 Markdown', 'warn'); return; }
    const pending = list.filter(needsArchive);
    const noSummary = list.filter((p) => hasDownload(p) && !hasSummary(p) && !(p.marks && p.marks.archive));
    if (!pending.length) {
      toast(noSummary.length ? `有 ${noSummary.length} 篇还没有摘要：先跑摘要再归档` : '没有待归档的文献', 'warn');
      return;
    }
    if (S.state.obsidian && noSummary.length) {
      toast(`注意：${noSummary.length} 篇没有摘要不会归档，本次只归档有摘要的 ${pending.length} 篇`, 'warn');
    }
    await startStage('archive', { slugs: pending.map((p) => p.slug) });
  }
}

/* ---------- 渲染：文献清单 ---------- */
function rowStatus(p) {
  const badges = [];
  if (p.possible_duplicates && p.possible_duplicates.length) {
    const reasonMap = { doi_conflict: 'DOI 不同', file_diff: '文件不同', missing_author: '缺作者', author_partial: '作者部分匹配', author_mismatch: '作者不同', doi_unverified: 'DOI 未核对' };
    const rs = (p.possible_reasons || []).map((r) => reasonMap[r] || r).filter(Boolean);
    badges.push(['warn', '疑似重复 · 请核对' + (rs.length ? `（${rs.join(' / ')}）` : '')]);
  }
  if (p.archive_partial) badges.push(['bad', '部分归档失败']);
  if (p.archive_mode === 'pdf_only' && p.marks.archive) badges.push(['info', '仅 PDF 已入库']);
  if (p.note_stale) badges.push(['warn', '笔记待同步']);
  if (p.has_summary_edit) badges.push(['info', '摘要含手改']);
  if (p.has_user_notes) badges.push(['info', '有笔记']);
  if (p.archive_skipped) badges.push(['warn', '归档已跳过']);
  if (p.stages && p.stages.download && p.stages.download.ok === false && !p.marks.download) badges.push(['warn', '待补 PDF']);
  if (realFailed(p) && !p.archive_partial) badges.push(['bad', '失败']);
  return badges;
}

function renderLibrary() {
  const box = $('rows');
  const list = papers();
  const keyword = S.filter.trim().toLowerCase();
  let visible = list.filter((p) => {
    if (S.failedOnly && !realFailed(p)) return false;
    if (!keyword) return true;
    return [p.title, p.author, p.category, p.source, p.date].join(' ').toLowerCase().includes(keyword);
  });
  $('tableHint').textContent = `${visible.length} / ${list.length} 篇`;
  const c = pendingCounts();
  $('btnFailed').hidden = !c.failed;
  $('btnFailed').classList.toggle('primary', S.failedOnly);
  $('btnFailed').textContent = S.failedOnly ? `只看失败 (${c.failed}) ✓` : `只看失败 (${c.failed})`;
  $('askSelected').hidden = S.demo || !S.compareSel.length;
  $('askSelected').textContent = '提问所选 ('+S.compareSel.length+')';
  const cmpBtn = $('btnCompareSelected');
  cmpBtn.hidden = S.compareSel.length < 2;
  cmpBtn.disabled = S.compareSel.some(slug=>!hasSummary(list.find(p=>p.slug===slug)));
  cmpBtn.title = cmpBtn.disabled ? '对比前请先为所选文献生成摘要' : '';
  cmpBtn.textContent = cmpBtn.disabled ? '对比需先生成摘要' : `对比所选 (${S.compareSel.length})`;
  $('navReader').textContent = String(c.total);
  $('navCompare').textContent = String(S.compareSel.length);

  if (!list.length) {
    box.innerHTML = '';
    $('empty').hidden = false;
    $('emptyTitle').textContent = S.demo ? '示例库是空的' : '清单还是空的';
    $('emptyDesc').textContent = S.demo ? '点一下导入示例 PDF，或从「从知网取文献（示例）」读取样例勾选清单。' : '导入一篇 PDF，或从知网勾选下载；也可以先用示例体验一遍。';
    const actions = $('emptyActions');
    actions.innerHTML = '';
    const mk = (label, act, kind) => { const b = document.createElement('button'); b.type = 'button'; b.className = 'btn ' + kind + ' sm'; b.textContent = label; b.dataset.act = act; actions.appendChild(b); };
    mk(S.demo ? '导入示例 PDF' : '导入 PDF', 'import', 'primary');
    mk(S.demo ? '读取示例勾选' : '打开知网', 'cnki-open', 'ghost');
    if (!S.demo) mk('先看示例', 'open-demo', 'ghost');
    return;
  }
  $('empty').hidden = true;
  if (!visible.length) {
    box.innerHTML = `<div class="empty"><b>没有匹配的文献</b><span>试试更短的关键词，或点「只看失败」取消筛选。</span></div>`;
    return;
  }
  box.innerHTML = '';
  visible.forEach((p, idx) => {
    const row = document.createElement('div');
    row.className = 'row' + (S.selected === p.slug ? ' selected' : '');
    row.tabIndex = 0;
    row.setAttribute('role', 'button');
    row.setAttribute('aria-label', `打开阅读：${p.title}`);
    row.dataset.slug = p.slug;
    const checked = S.compareSel.includes(p.slug);
    const dots = STAGES.map((s) => {
      const st = p.stages[s.key] || {};
      let cls = '', sym = '·', label = '未开始';
      if (s.key === 'translate') {
        if (p.has_zh || st.ok) { cls = 'ok'; sym = '✓'; label = '已有译文'; }
        else if (!translateEnabled()) { cls = 'skip'; sym = '–'; label = '未启用'; }
        else if (st.ok === false) { cls = 'bad'; sym = '!'; label = '失败'; }
        else { label = '未翻译'; }
      } else if (p.marks[s.key]) { cls = 'ok'; sym = '✓'; label = '完成'; }
      else if (st.ok === false) { if (st.skipped) { cls = 'skip'; sym = '–'; label = '已跳过'; } else { cls = 'bad'; sym = '!'; label = '失败'; } }
      return `<span class="dot-st ${cls}" title="${esc(s.name)}：${label}" aria-label="${esc(s.name)}：${label}">${sym}</span>`;
    }).join('');
    const badges = rowStatus(p).map(([k, t]) => `<span class="pill ${k}">${esc(t)}</span>`).join('');
    const errText = realFailed(p) ? `<span class="row-err" style="font-size:11px;color:var(--red)">${esc(String(p.error || '').slice(0, 60))}</span>` : '';
    row.innerHTML = `
      <span class="row-check"><input type="checkbox" ${checked ? 'checked' : ''} aria-label="选择文献：${esc(p.title)}" ${hasSummary(p) || (!S.demo && p.has_md) ? '' : 'disabled title="请先转换正文"'}></span>
      <span class="row-idx">${pad2(idx + 1)}</span>
      <div class="row-main">
        <div class="row-title">${esc(p.title)}</div>
        <div class="row-meta"><span>${esc(p.author || '作者未知')}</span><span class="dot"></span><span class="cat">${esc(p.category || '其他')}</span>${p.source ? `<span class="dot"></span><span>${esc(p.source)}</span>` : ''}${p.date ? `<span class="dot"></span><span>${esc(p.date)}</span>` : ''}${p.has_summary ? `<span class="dot"></span><span>${esc(tplLabel(p.template))}模板</span>` : ''}</div>
        ${(badges || errText) ? `<div class="row-badges">${badges}${errText}</div>` : ''}
      </div>
      <span class="dots" title="五段状态">${dots}</span>
      <span class="row-actions"></span>
      <span class="row-time">${p.marks.archive ? '已归档' : p.has_summary ? '有摘要' : p.has_md ? '已转 MD' : '有 PDF'}</span>`;
    const check = row.querySelector('input[type=checkbox]');
    check.addEventListener('click', (e) => { e.stopPropagation(); toggleCompare(p.slug, check.checked); });
    row.addEventListener('click', () => openReader(p.slug));
    row.addEventListener('keydown', (e) => { if (e.target === row && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); openReader(p.slug); } });
    box.appendChild(row);
  });
}

function toggleCompare(slug, on) {
  if (on) { if (!S.compareSel.includes(slug)) S.compareSel.push(slug); }
  else S.compareSel = S.compareSel.filter((s) => s !== slug);
  if (compareKey() !== S.compareFor) { S.compareResult = null; S.compareFor = ''; }
  renderLibrary();
  if (S.view === 'compare') renderCompare();
}

function compareKey() { return S.compareSel.slice().sort().join(','); }

/* ---------- 渲染：环境体检 ---------- */
function renderChips() {
  const box = $('chips');
  const items = S.health ? S.health.items : [
    { id: 'library', label: '文献库', status: 'checking' }, { id: 'endpoint', label: '模型', status: 'checking' },
    { id: 'browser', label: '浏览器', status: 'checking' }, { id: 'zotero', label: 'Zotero', status: 'checking' }, { id: 'obsidian', label: 'Obsidian', status: 'checking' },
  ];
  const short = { library: '文献库', endpoint: '模型', browser: '浏览器', zotero: 'Zotero', obsidian: 'Obsidian', pdf: 'PDF' };
  box.innerHTML = items.map((it) => {
    const cls = it.status === 'ok' ? '' : it.status === 'off' ? 'off' : (it.status === 'bad' ? 'bad' : 'warn');
    return `<button type="button" class="chip ${cls}" data-health="${esc(it.id)}" title="${esc(it.label + '：' + STATUS_LABEL[it.status] + ' · ' + (it.detail || ''))}"><i></i>${esc(short[it.id] || it.label)} · ${esc(STATUS_LABEL[it.status] || it.status)}</button>`;
  }).join('');
  box.querySelectorAll('.chip').forEach((b) => b.addEventListener('click', () => setView('settings')));
}

async function loadHealth() {
  if (!S.health) { renderChips(); renderHealth(); }
  try {
    S.health = await S.backend.health();
  } catch (e) {
    S.health = { at: '', items: [{ id: 'error', label: '体检', status: 'bad', detail: '体检失败：' + (e && e.message ? e.message : e), next: '检查本地服务是否在运行' }] };
  }
  renderChips();
  renderHealth();
}

function renderHealth() {
  const box = $('setHealth');
  if (!box) return;
  if (!S.health) { box.innerHTML = `<div class="health-row"><div class="health-main"><b>正在检测…</b><span class="sub">真实探测各项服务，请稍候</span></div><span class="health-status">检测中</span></div>`; return; }
  box.innerHTML = S.health.items.map((it) => {
    const cls = it.status === 'ok' ? 'ok' : it.status === 'off' ? 'off' : (it.status === 'bad' ? 'bad' : 'warn');
    return `<div class="health-row ${cls}">
      <span class="health-dot" aria-hidden="true"></span>
      <div class="health-main"><b>${esc(it.label)}</b><span class="sub">${esc(it.detail || '')}${it.next ? `<span class="next">下一步：${esc(it.next)}</span>` : ''}</span></div>
      <span class="health-status">${esc(STATUS_LABEL[it.status] || it.status)}${it.checked_at ? `<span class="at">${esc(it.checked_at)}</span>` : ''}</span>
    </div>`;
  }).join('');
}

/* ---------- 渲染：重复提示 ---------- */
function renderDupBanner() {
  const groups = (S.state && S.state.duplicates) || [];
  const banner = $('dupBanner');
  if (!groups.length) { banner.hidden = true; return; }
  banner.hidden = false;
  $('dupText').textContent = `发现 ${groups.length} 组题名相同的文献（历史重复）。不会自动删除：打开后可预览并手动合并。`;
}

async function openDuplicatesModal() {
  const groups = (S.state && S.state.duplicates) || [];
  if (!groups.length) return;
  const body = document.createElement('div');
  groups.forEach((g) => {
    const div = document.createElement('div');
    div.className = 'dup-group';
    div.innerHTML = `<b>${esc(g.titles[0] || g.slugs[0])}</b>` + g.slugs.map((slug, i) => `<div>· ${esc(g.titles[i] || slug)} <span class="mono" style="color:var(--faint)">${esc(slug)}</span></div>`).join('') + `<button class="btn ghost sm" type="button">合并到第一篇（保留两份 PDF，不删文件）</button>`;
    div.querySelector('button').addEventListener('click', async () => {
      const keep = g.slugs[0];
      const drops = g.slugs.slice(1);
      const ok = await askConfirm({ title: '合并重复文献？', body: `将把 ${drops.length} 篇的元数据并入《${g.titles[0]}》，两份 PDF 文件都保留、不删除。`, okText: '确认合并' });
      if (!ok) return;
      for (const drop of drops) {
        try { const r = await S.backend.merge(keep, drop); if (r && r.error) throw new Error(r.error); } catch (e) { toast('合并失败：' + (e && e.message ? e.message : e), 'bad'); return; }
      }
      toast('已合并，可在阅读页查看', 'ok');
      closeModal();
      await refreshState();
      renderAll();
    });
    body.appendChild(div);
  });
  openModal({ title: '历史重复文献（手动合并）', body, foot: [{ label: '关闭', kind: 'ghost', onClick: closeModal }] });
}

/* ---------- 导入：PDF / RIS / 扫描 ---------- */
function handleImportAct() {
  if (S.demo) { demoImportSample(); return; }
  $('fileInput').click();
}

async function demoImportSample() {
  try {
    const res = await S.backend.importPdf('生成式人工智能时代的学术阅读：工具、能力与边界_张敏.pdf');
    if (res && res.error) { toast(res.error, 'bad'); return; }
    if (res && res.duplicate) { toast('这篇示例文献已经在清单里，跳过（不会重复登记）', 'warn'); return; }
    await refreshState();
    renderAll();
    toast('已添加 1 篇示例文献（仅下载了 PDF，等待转 Markdown）', 'ok');
  } catch (e) { toast('导入失败：' + (e && e.message ? e.message : e), 'bad'); }
}

async function handleFiles(files) {
  const list = Array.from(files || []);
  if (!list.length) return;
  if (isRunning()) { toast('有任务在跑，先等它结束或点取消', 'warn'); return; }
  let added = 0, dup = 0, failed = 0, possible = 0, attached = 0, records = 0;
  for (const f of list) {
    if (/\.(ris|bib|bibtex|txt)$/i.test(f.name)) {
      const ok = await handleRisFile(f, true);
      if (ok) records += 1; else failed += 1;
      continue;
    }
    if (!/\.pdf$/i.test(f.name)) { failed += 1; toast(`${f.name}：只支持 PDF 或 RIS / BibTeX 题录文件`, 'bad'); continue; }
    try {
      let res = await S.backend.importPdf(f);
      if (res && res.needs_choice && res.candidates && res.candidates.length) {
        const choice = await chooseAttachTarget(f.name, res.candidates);
        if (choice === null) { toast(`${f.name}：已取消导入`, 'warn'); continue; }
        res = await S.backend.importPdf(f, choice === '__new__' ? { force_new: true } : { attach_to: choice });
      }
      if (res && res.error) { failed += 1; toast(`${f.name}：${res.error}`, 'bad'); }
      else if (res && res.duplicate) { dup += 1; toast(`${f.name}：已在清单里，跳过`, 'warn'); }
      else if (res && res.attached) { attached += 1; }
      else { added += 1; if (res && res.possible && res.possible.length) possible += 1; }
    } catch (e) { failed += 1; toast(`${f.name}：${e && e.message ? e.message : e}`, 'bad'); }
  }
  await refreshState();
  renderAll();
  const parts = [];
  if (added) parts.push(`新增 ${added} 篇`);
  if (records) parts.push(`导入题录 ${records} 个文件`);
  if (attached) parts.push(`为 ${attached} 条已有题录补上 PDF`);
  if (dup) parts.push(`重复跳过 ${dup} 篇`);
  if (failed) parts.push(`失败 ${failed} 个`);
  if (possible) parts.push(`${possible} 篇题名相同但作者 / DOI / 文件不同，已并存并标「疑似重复」请人工核对`);
  toast(parts.join('，') || '没有导入任何文件', (added || attached) ? 'ok' : 'warn');
}

function chooseAttachTarget(filename, candidates) {
  return new Promise((resolve) => {
    let done = false;
    const finish = (v) => {
      if (done) return;
      done = true;
      modalCloser = null;
      $('modal').hidden = true;
      resolve(v);
    };
    modalCloser = () => finish(null);
    const body = document.createElement('div');
    const rows = candidates.map((c) => `<div style="display:flex;gap:8px;align-items:center;justify-content:space-between;padding:8px 0;border-bottom:1px solid var(--line)">
        <span style="min-width:0"><b style="display:block;font-size:12.5px">${esc(c.title)}</b><span style="font-size:11px;color:var(--muted)">${esc([c.author, c.date, c.source, c.doi ? 'DOI ' + c.doi : ''].filter(Boolean).join(' · '))}</span></span>
        <button class="btn ghost sm" type="button" data-attach="${esc(c.slug)}">关联到这篇</button>
      </div>`).join('');
    body.innerHTML = `<div class="ev-modal-meta" style="margin-bottom:8px">「${esc(filename)}」与 ${candidates.length} 条没有 PDF 的题录同名同作者。请选择要关联的题录，或作为新文献导入（不会自动覆盖任何一条）。</div>${rows}`;
    const buttons = Array.from(body.querySelectorAll('[data-attach]'));
    buttons.forEach((b) => b.addEventListener('click', () => finish(b.dataset.attach)));
    const foot = [
      { label: '取消', kind: 'ghost', onClick: () => finish(null) },
      { label: '作为新文献导入', kind: 'primary', onClick: () => finish('__new__') },
    ];
    openModal({ title: '这篇 PDF 要关联到哪条题录？', body, foot });
  });
}

async function handleRisFile(file, quiet = false) {
  if (!file) return false;
  const isBib = /\.(bib|bibtex)$/i.test(file.name);
  try {
    const text = await file.text();
    const bib = isBib || /^\s*@[A-Za-z]+\s*\{/m.test(text);
    const res = bib ? await S.backend.importBibtex(text) : await S.backend.importRis(text);
    const label = bib ? 'BibTeX' : 'RIS';
    if (res && res.error) { toast(res.error, 'bad'); return false; }
    if (res.demo) { toast(`示例模式：解析到 ${res.parsed} 条 ${label}（不写入真实库）`, 'ok'); return true; }
    await refreshState();
    renderAll();
    if (!quiet) {
      const bits = [`${label} 解析 ${res.parsed} 条`, `新增 ${res.added} 条待补 PDF`, `跳过重复 ${res.skipped} 条`];
      if (res.possible && res.possible.length) bits.push(`${res.possible.length} 条疑似重复请核对`);
      toast(bits.join('，'), res.added ? 'ok' : 'warn');
    }
    return true;
  } catch (e) { toast(`导入 ${isBib ? 'BibTeX' : 'RIS'} 失败：` + (e && e.message ? e.message : e), 'bad'); return false; }
}

/* ---------- 知网两步（真实：本机浏览器；示例：样例清单） ---------- */
let collectedRows = [];

async function doCnkiOpen() {
  if (S.demo) { await doCnkiCollect(); return; }
  try {
    const res = await S.backend.cnkiOpen();
    toast((res && (res.note || res.message)) || '已在浏览器打开知网：请自行登录、检索并勾选，完成后回来点「读取」', 'ok');
  } catch (e) { toast('打开知网失败：' + (e && e.message ? e.message : e), 'bad'); }
}

async function doCnkiCollect() {
  if (isRunning()) { toast('有任务在跑，先等它结束', 'warn'); return; }
  try {
    const res = await S.backend.cnkiCollect();
    if (res && res.error) { toast(res.error, 'bad'); return; }
    const rows = (res && (res.rows || res.items || res.papers)) || (Array.isArray(res) ? res : []);
    if (!rows.length) { toast('没有读取到勾选条目：确认已在知网页勾选文献', 'warn'); return; }
    const existingTitles = new Set(papers().map((p) => p.title));
    collectedRows = rows.map((r) => ({ ...r, duplicate: r.href ? papers().some(p => p.source_id === r.href && hasDownload(p)) : existingTitles.has(r.title) }));
    renderCollected();
    toast(`已读取 ${collectedRows.length} 条勾选${S.demo ? '（示例数据）' : ''}`, 'ok');
  } catch (e) { toast('读取勾选失败：' + (e && e.message ? e.message : e), 'bad'); }
}

function renderCollected() {
  const wrap = $('collected');
  if (!collectedRows.length) { wrap.hidden = true; return; }
  wrap.hidden = false;
  $('collectedCount').textContent = `${collectedRows.length} 篇`;
  const box = $('cnkiList');
  box.innerHTML = '';
  collectedRows.forEach((r, i) => {
    const row = document.createElement('div');
    row.className = 'cnki-row' + (r.duplicate ? ' dup' : '');
    row.innerHTML = `<label style="display:flex;gap:8px;align-items:flex-start;cursor:pointer"><input type="checkbox" ${r.duplicate ? '' : 'checked'} ${r.duplicate ? 'disabled' : ''} data-i="${i}" style="margin-top:3px;accent-color:var(--accent)"><span style="min-width:0"><b style="display:block;font-size:12px;font-weight:600;line-height:1.5">${esc(r.title)}</b><span style="font-size:10.5px;color:var(--muted)">${esc([r.database || r.category, r.author, r.date].filter(Boolean).join(' · '))}</span>${r.duplicate ? '<span class="pill warn" style="margin-left:6px">已入库 · 跳过</span>' : ''}</span></label>`;
    box.appendChild(row);
  });
  $('btnPick').disabled = !collectedRows.some((r) => !r.duplicate);
}

async function doCnkiPick() {
  if (isRunning()) { toast('有任务在跑，先等它结束', 'warn'); return; }
  const checks = Array.from($('cnkiList').querySelectorAll('input[type=checkbox]'));
  const titles = checks.filter((c) => c.checked).map((c) => collectedRows[Number(c.dataset.i)].title);
  if (!titles.length) { toast('先勾选要下载的条目（已入库的会自动跳过）', 'warn'); return; }
  try {
    const res = await S.backend.cnkiPick(titles);
    if (res && res.error) { toast(res.error, 'bad'); return; }
    if (res && res.started === false) { toast('已有任务在跑', 'warn'); return; }
    S.lastLogs = [];
    S.job = { running: true, name: `下载勾选 ${titles.length} 篇`, lines: [], done: 0, total: 0, percent: 0, label: '', cancel_requested: false };
    collectedRows = [];
    renderCollected();
    renderJob();
    startJobWatch();
  } catch (e) { toast('启动下载失败：' + (e && e.message ? e.message : e), 'bad'); }
}

/* ---------- 阅读页 ---------- */
async function flushNotes() {
  if (!S.notesDirty || !S.selected) return;
  const slug = S.selected;
  const text = S.notesDraft ?? '';
  try {
    await S.backend.saveNotes(slug, text);
    S.notesDirty = false;
    if (S.detail && S.detail.slug === slug) S.detail.user.notes = text;
    toast('个人笔记已自动保存', 'ok');
  } catch (e) { toast('笔记保存失败：' + (e && e.message ? e.message : e), 'bad'); }
}

async function openReader(slug, focusQuote = null, silent = false) {
  if (!silent) {
    if (S.selected && S.selected !== slug) await flushNotes();
    S.selected = slug;
    S.tab = 'summary';
    S.readerEdit = false;
    S.notesDraft = null;
    S.notesDirty = false;
    S.zhText = undefined;
  }
  S.evidenceFocus = focusQuote || null;
  try {
    S.detail = await S.backend.paperDetail(slug);
  } catch (e) { toast('读取文献失败：' + (e && e.message ? e.message : e), 'bad'); return; }
  if (S.notesDraft === null || !S.notesDirty) S.notesDraft = S.detail.user.notes || '';
  S.notesDirty = false;
  if (!silent) setView('reader', true);
  renderReader();
  if (S.evidenceFocus) {
    const card = document.querySelector('.ev-card.focus') || document.querySelector('.ev-card');
    if (card) card.scrollIntoView({ behavior: 'smooth', block: 'center' });
    S.evidenceFocus = null;
  }
}

function stageMiniHtml(p) {
  const stages = (p && p.stages) || {};
  const marks = (p && p.marks) || {};
  return STAGES.map((s) => {
    const st = stages[s.key] || {};
    let mark = '·', cls = '', text = '未开始';
    if (s.key === 'translate') {
      if (p.has_zh || st.ok) { mark = '✓'; cls = 'ok'; text = '已有译文'; }
      else if (!translateEnabled()) { mark = '–'; cls = 'skip'; text = '未启用'; }
      else if (st.ok === false) { mark = '!'; cls = 'bad'; text = '失败：' + (st.error || ''); }
      else { text = '未翻译'; }
    } else if (marks[s.key]) { mark = '✓'; cls = 'ok'; text = st.mode === 'pdf_only' ? '仅 PDF 已入库' : '完成'; }
    else if (st.ok === false) { mark = st.skipped ? '–' : '!'; cls = st.skipped ? 'skip' : 'bad'; text = st.error || '失败'; }
    return `<div class="stage-mini-row"><span class="stage-mini-mark ${cls}">${mark}</span><span class="stage-mini-name">${s.name}</span><span class="stage-mini-text">${esc(String(text).slice(0, 42))}</span></div>`;
  }).join('');
}

function readerActions(d) {
  const p = papers().find((x) => x.slug === d.slug) || {};
  const acts = [];
  const keyMissing = !S.demo && !S.state.key_ok;
  if (!d.has_summary) {
    if (d.has_md) acts.push(keyMissing ? { act: 'rc-goto-settings', label: '去设置填 key', kind: 'primary' } : { act: 'rc-summarize', label: '生成摘要', kind: 'primary' });
    if (S.state.zotero && (S.state.obsidian || S.demo)) acts.push({ act: 'rc-pdf-only', label: '仅 PDF 入库', kind: 'ghost' });
  } else if (!p.marks || !p.marks.archive) {
    acts.push({ act: 'rc-archive', label: '归档', kind: 'primary' });
  } else {
    acts.push({ act: 'rc-archive', label: '重新归档', kind: 'ghost' });
  }
  if (d.has_summary) acts.push({ act: 'rc-regen', label: '重新生成摘要', kind: 'ghost' });
  acts.push({ act: 'rc-export', label: '导出 Markdown', kind: 'ghost' });
  acts.push({ act: 'rc-export-ris', label: '导出 RIS', kind: 'ghost' });
  acts.push({ act: 'rc-export-bibtex', label: '导出 BibTeX', kind: 'ghost' });
  if (d.has_pdf) acts.push({ act: 'rc-pdf', label: '打开 PDF', kind: 'ghost' });
  return acts.map((a) => `<button class="btn ${a.kind === 'primary' ? 'primary' : 'ghost'} sm" type="button" data-ract="${a.act}">${a.label}</button>`).join('');
}

function renderReader() {
  if (!S.selected || !S.detail) {
    $('readerEmpty').hidden = false;
    $('readerMain').hidden = true;
    return;
  }
  $('readerEmpty').hidden = true;
  $('readerMain').hidden = false;
  const d = S.detail;
  const tabLabel = { summary: '摘要与证据', orig: '原文 Markdown', zh: '中文译文', pdf: 'PDF' }[S.tab];
  $('rcKicker').textContent = '阅读 · ' + tabLabel;
  $('rcTitle').textContent = d.title;
  $('rcMeta').innerHTML = [
    d.author ? `<span>${esc(d.author)}</span>` : '',
    d.source ? `<span>${esc(d.source)}</span>` : '',
    d.date ? `<span>${esc(d.date)}</span>` : '',
    `<span class="cat">${esc(d.category)}</span>`,
    d.has_summary ? `<span class="pill info">${esc(tplLabel(d.template))}模板</span>` : '<span class="pill warn">未生成摘要</span>',
    d.summary_edited ? '<span class="pill info">含手工修订</span>' : '',
    d.note_stale ? '<span class="pill warn">笔记待同步</span>' : '',
  ].filter(Boolean).map((x) => `<span style="display:inline-flex;align-items:center;gap:5px">${x}</span>`).join('<span style="color:var(--faint)">·</span>');

  $('rcTabs').querySelectorAll('button').forEach((b) => b.classList.toggle('on', b.dataset.tab === S.tab));
  const paperRow = papers().find((x) => x.slug === d.slug) || { stages: {}, marks: {}, has_zh: d.has_zh };
  $('rcStages').innerHTML = stageMiniHtml(paperRow);
  $('rcActions').innerHTML = readerActions(d);
  const arch = d.archive || {};
  const targets = arch.targets || {};
  const info = [];
  info.push(['摘要模板', tplLabel(d.template)]);
  if (d.meta && d.meta.generated_at) info.push(['摘要生成时间', d.meta.generated_at]);
  if (d.meta && d.meta.confidence) info.push(['模型置信度', d.meta.confidence]);
  if (d.evidence && d.evidence.length) {
    const manual = d.evidence.filter((e) => e.user_status === 'verified').length;
    const doubt = d.evidence.filter((e) => e.status === 'doubt' || e.user_status === 'doubt').length;
    const pending = d.evidence.filter((e) => e.status === 'pending').length;
    const auto = d.evidence.filter((e) => e.user_status !== 'verified' && e.status === 'verified').length;
    info.push(['证据核对', `原文匹配 ${auto}（自动）· 人工确认 ${manual} · 待核对 ${pending} · 存疑 ${doubt}`]);
  }
  const pdfFile = d.pdf_path || paperRow.pdf_path || '';
  if (d.note_path) info.push(['Obsidian 笔记', d.note_path, (S.state.obsidian || S.demo) ? `<button class="btn ghost xs" type="button" data-open="obsidian">打开 Obsidian</button>` : '']);
  if (d.zotero_key) info.push(['Zotero 条目', d.zotero_key, (S.state.zotero || S.demo) ? `<button class="btn ghost xs" type="button" data-open="zotero">打开 Zotero</button>` : '']);
  if (pdfFile) info.push(['PDF 文件', pdfFile, !S.demo ? `<button class="btn ghost xs" type="button" data-reveal="${esc(pdfFile)}">在访达中显示</button>` : '']);
  if (targets.pdf) info.push(['PDF 附件', targets.pdf.ok ? '已上传' : (targets.pdf.error || '未上传')]);
  if (d.user && d.user.updated_at) info.push(['用户层更新', d.user.updated_at]);
  $('rcInfo').innerHTML = info.map(([k, v, act]) => `<div><span class="k">${esc(k)}</span><span class="v mono">${esc(v)}${act ? ' ' + act : ''}</span></div>`).join('') || '<div><span class="k">—</span><span class="v">暂无归档信息</span></div>';

  const body = $('rcBody');
  body.className = 'reader-body' + (S.tab === 'pdf' ? ' pdf-frame' : '');
  if (S.tab === 'summary') renderReaderSummary(body, d);
  else if (S.tab === 'orig') renderReaderOrig(body, d);
  else if (S.tab === 'zh') renderReaderZh(body, d);
  else renderReaderPdf(body, d);
}

function renderReaderSummary(body, d) {
  const tpls = (d.templates || templates()).map((t) => `<option value="${t.id}" ${t.id === (S.tplChoice || d.template) ? 'selected' : ''}>${esc(t.label)}</option>`).join('');
  let html = `<div class="reader-toolbar">
      <label style="display:inline-flex;align-items:center;gap:6px;font-size:11.5px;color:var(--muted)">摘要模板 <select id="rcTpl" class="tpl-select">${tpls}</select></label>
      <button class="btn ghost sm" id="rcEditBtn" type="button">${S.readerEdit ? '退出修订' : '修订摘要'}</button>
      <span class="spacer"></span>
      <button class="btn ghost sm" id="rcExportBtn" type="button">导出 Markdown</button>
    </div>`;
  if (d.note_stale) {
    html += `<div class="stale-banner"><span>摘要已更新，Obsidian 笔记还是旧的。</span><button class="btn primary xs" type="button" data-ract="rc-archive">重新归档同步笔记</button></div>`;
  }
  if (!d.has_summary) {
    const pRow = papers().find((x) => x.slug === d.slug) || {};
    if (demoNoMaterial(pRow)) {
      html += `<div class="empty" style="padding:26px 16px"><b>这篇还没有摘要</b><span>示例模式只为内置样例准备了完整教学材料；这篇是按文件名登记的示例文献，不会假装生成摘要。真实模式会调用模型生成。</span>${d.has_md ? '' : '<div class="hero-actions" style="justify-content:center"><button class="btn primary sm" type="button" data-ract="rc-convert">转 Markdown</button></div>'}</div>`;
      body.innerHTML = html;
      return;
    }
    const primary = !d.has_md
      ? `<button class="btn primary sm" type="button" data-ract="rc-convert">转 Markdown</button>`
      : `<button class="btn primary sm" type="button" data-ract="${(!S.demo && !S.state.key_ok) ? 'rc-goto-settings' : 'rc-summarize'}">${(!S.demo && !S.state.key_ok) ? '去设置填 key' : '生成摘要'}</button>`;
    html += `<div class="empty" style="padding:26px 16px"><b>这篇还没有摘要</b><span>${d.has_md ? '选好模板后点「生成摘要」：会调用模型，并把每条引文回原文核对。' : '先完成「转 Markdown」，再生成摘要。'}</span><div class="hero-actions" style="justify-content:center">${primary}</div></div>`;
    renderNotesBox(body,d,html);
    const edit=body.querySelector('#rcEditBtn');
    if(edit)edit.hidden=true;
    return;
  }
  if (S.readerEdit) {
    html += `<div class="edit-box"><h3>修订摘要（手改版本单独保存，不覆盖生成版本）</h3>
        <textarea class="input" id="rcEditArea" style="min-height:240px">${esc(S.detail.summary_effective || '')}</textarea>
        <div class="edit-actions">
          <button class="btn primary sm" id="rcEditSave" type="button">保存修订</button>
          <button class="btn ghost sm" id="rcEditCancel" type="button">取消</button>
          ${d.summary_edited ? '<button class="btn ghost sm danger" id="rcEditRestore" type="button">恢复生成版本</button>' : ''}
          <span class="note" style="margin:0">保存后导出会带上修订版，并附生成版本作对照。</span>
        </div></div>`;
  } else {
    html += `<div class="md-body">${mdToHtml(d.summary_effective || '')}</div>`;
    if (d.summary_edited) html += `<div class="edit-actions"><span class="pill info">当前显示的是你的手工修订版</span><button class="btn ghost xs" type="button" data-ract="rc-restore">恢复生成版本</button></div>`;
  }
  html += evidenceHtml(d);
  renderNotesBox(body,d,html);
}

function renderNotesBox(body,d,html){
  const stateText = S.notesDirty ? '<span class="dirty-mark">有未保存修改</span>' : (d.user && d.user.updated_at ? `已保存于 ${esc(d.user.updated_at)}` : '还没有笔记');
  html += `<div class="notes-box">
      <h3>个人笔记</h3>
      <p class="hint">只保存在本机；导出 Markdown 时附在摘要后面。手改摘要与个人笔记都不会被重新生成覆盖。</p>
      <textarea class="input" id="rcNotes" placeholder="写批注、疑问，或把上面的引文「加入笔记」…">${esc(S.notesDraft ?? '')}</textarea>
      <div class="edit-actions"><button class="btn primary sm" id="rcSaveNotes" type="button">保存笔记</button><span class="note" id="rcNotesState" style="margin:0">${stateText}</span></div>
    </div>`;
  body.innerHTML = html;
  bindSummaryEvents(body, d);
}

function evidenceHtml(d) {
  const ev = d.evidence || [];
  if (!ev.length) return `<div class="ev-summary"><b>证据核对</b><span>这篇摘要没有给出可核对引文。</span></div>`;
  const counts = { auto: 0, manual: 0, pending: 0, doubt: 0 };
  ev.forEach((e) => {
    if (e.status === 'doubt' || e.user_status === 'doubt') counts.doubt += 1;
    else if (e.user_status === 'verified') counts.manual += 1;
    else if (e.status === 'verified') counts.auto += 1;
    else counts.pending += 1;
  });
  const cards = ev.map((e) => {
    const focus = S.evidenceFocus && (S.evidenceFocus === e.text || S.evidenceFocus === e.sentence);
    const pageText = e.page ? `PDF 第 ${e.page} 页（文件页序）` : '未在正文中定位';
    const label = e.label || EVIDENCE_LABEL[e.status] || '待核对';
    const kind = e.match_kind || (e.status === 'verified' ? 'exact' : 'none');
    const pillCls = e.status === 'verified' ? 'ok' : e.status === 'doubt' ? 'bad' : 'warn';
    const corrected = e.claimed_page && e.page && e.claimed_page !== e.page ? `<span>模型声称第 ${e.claimed_page} 页，已按原文更正</span>` : '';
    let extra = '';
    if (kind === 'similar' && e.status !== 'verified' && e.status !== 'doubt') {
      const warns = (e.warnings || []).map((w) => esc(w)).join('；');
      extra = `<div class="ev-warn"><b>相似候选，待人工核对</b>${e.sentence ? `<span>原文相近句：“${esc(e.sentence)}”</span>` : ''}${warns ? `<span>${warns}</span>` : ''}</div>`;
    } else if (kind === 'exact' && e.status === 'verified' && e.user_status !== 'verified') {
      extra = '<div class="ev-hint">原文逐字匹配（自动核对，不等同于人工确认；引用前建议点「查看原文」复核）</div>';
    }
    return `<div class="ev-card ${e.status}${focus ? ' focus' : ''}" data-ev="${e.index}" data-ev-key="${esc(e.key || '')}">
        <div class="ev-quote">“${esc(e.text)}”</div>
        <div class="ev-meta"><span class="page">${pageText}</span><span class="pill ${pillCls}">${esc(label)}</span>${corrected}</div>
        ${extra}
        <div class="ev-actions">
          <button class="btn ghost xs" type="button" data-ev-act="view" data-idx="${e.index}" data-ev-key="${esc(e.key || '')}">查看原文</button>
          <button class="btn ghost xs" type="button" data-ev-act="note" data-idx="${e.index}" data-ev-key="${esc(e.key || '')}">加入笔记</button>
          <button class="btn ghost xs" type="button" data-ev-act="verified" data-idx="${e.index}" data-ev-key="${esc(e.key || '')}">人工确认</button>
          <button class="btn ghost xs" type="button" data-ev-act="doubt" data-idx="${e.index}" data-ev-key="${esc(e.key || '')}">存疑</button>
          ${e.user_status ? `<button class="btn ghost xs" type="button" data-ev-act="reset" data-idx="${e.index}" data-ev-key="${esc(e.key || '')}">恢复自动判定</button>` : ''}
        </div>
      </div>`;
  }).join('');
  return `<div class="ev-summary"><b>证据核对</b><span>共 ${ev.length} 条：原文匹配 ${counts.auto}（自动）· 人工确认 ${counts.manual} · 待核对 ${counts.pending} · 存疑 ${counts.doubt}</span><span>· 页码为 PDF 文件页序</span></div>
    <div class="ev-legend">自动匹配只说明引文在提取正文中逐字出现，不等于人工核对通过；相似候选与未定位一律标「待核对」。</div>
    <div class="ev-list">${cards}</div>`;
}

function bindSummaryEvents(body, d) {
  const tplSel = body.querySelector('#rcTpl');
  if (tplSel) tplSel.addEventListener('change', () => { S.tplChoice = tplSel.value; if (S.tplChoice !== d.template) toast(`已选「${tplLabel(S.tplChoice)}」模板：点「重新生成摘要」才会调用模型，旧摘要与手改保留`, 'warn'); });
  const editBtn = body.querySelector('#rcEditBtn');
  if (editBtn) editBtn.addEventListener('click', () => { S.readerEdit = !S.readerEdit; renderReader(); });
  const expBtn = body.querySelector('#rcExportBtn');
  if (expBtn) expBtn.addEventListener('click', () => exportPaper(d.slug));
  const saveBtn = body.querySelector('#rcEditSave');
  if (saveBtn) saveBtn.addEventListener('click', async () => {
    const text = body.querySelector('#rcEditArea').value;
    if (!text.trim()) { toast('摘要不能为空；要恢复生成版本请点「恢复生成版本」', 'bad'); return; }
    try {
      await S.backend.saveSummaryEdit(d.slug, text);
      toast('摘要修订已保存（生成版本未被覆盖）', 'ok');
      S.readerEdit = false;
      S.detail = await S.backend.paperDetail(d.slug);
      await refreshState();
      renderReader(); renderLibrary();
    } catch (e) { toast('保存失败：' + (e && e.message ? e.message : e), 'bad'); }
  });
  const cancelBtn = body.querySelector('#rcEditCancel');
  if (cancelBtn) cancelBtn.addEventListener('click', () => { S.readerEdit = false; renderReader(); });
  const restoreBtn = body.querySelector('#rcEditRestore');
  if (restoreBtn) restoreBtn.addEventListener('click', () => doRestoreSummary());
  const notes = body.querySelector('#rcNotes');
  const stateEl = body.querySelector('#rcNotesState');
  if (notes) notes.addEventListener('input', () => { S.notesDraft = notes.value; S.notesDirty = true; if (stateEl) stateEl.innerHTML = '<span class="dirty-mark">有未保存修改</span>'; });
  const saveNotes = body.querySelector('#rcSaveNotes');
  if (saveNotes) saveNotes.addEventListener('click', async () => {
    const text = notes.value;
    try {
      const res = await S.backend.saveNotes(d.slug, text);
      S.notesDirty = false; S.notesDraft = text; d.user.notes = text; d.user.updated_at = res.updated_at || '';
      if (stateEl) stateEl.textContent = `已保存 ${res.updated_at || ''}`;
      toast('个人笔记已保存', 'ok');
      await refreshState(); renderLibrary();
    } catch (e) { toast('保存笔记失败：' + (e && e.message ? e.message : e), 'bad'); }
  });
  body.querySelectorAll('[data-ev-act]').forEach((btn) => btn.addEventListener('click', () => onEvidenceAct(btn.dataset.evAct, Number(btn.dataset.idx), btn.dataset.evKey || '')));
}

async function doRestoreSummary() {
  const d = S.detail;
  if (!d || !d.summary_edited) return;
  const ok = await askConfirm({ title: '恢复生成版本？', body: '将丢弃你的手工修订摘要，恢复为模型生成的版本。个人笔记不受影响。', okText: '恢复生成版本' });
  if (!ok) return;
  try {
    await S.backend.restoreSummary(d.slug);
    S.detail = await S.backend.paperDetail(d.slug);
    S.readerEdit = false;
    await refreshState();
    renderReader(); renderLibrary();
    toast('已恢复生成版本', 'ok');
  } catch (e) { toast('恢复失败：' + (e && e.message ? e.message : e), 'bad'); }
}

async function onEvidenceAct(act, index, key = '') {
  const d = S.detail;
  if (!d) return;
  const e = (d.evidence || []).find((x) => x.index === index);
  if (!e) return;
  if (act === 'view') { openEvidenceModal(index); return; }
  if (act === 'note') {
    const line = `\n> ${e.text}（${e.page ? `PDF 第 ${e.page} 页` : '未在正文中定位'}）\n`;
    S.notesDraft = (S.notesDraft ?? '') + line;
    S.notesDirty = true;
    const area = $('rcNotes');
    if (area) { area.value = S.notesDraft; area.focus(); }
    const stateEl = $('rcNotesState');
    if (stateEl) stateEl.innerHTML = '<span class="dirty-mark">有未保存修改</span>';
    toast('已加入笔记草稿，记得点「保存笔记」', 'ok');
    return;
  }
  try {
    await S.backend.setEvidence(d.slug, key || e.key || String(index), act);
    S.detail = await S.backend.paperDetail(d.slug);
    await refreshState();
    renderReader();
    renderLibrary();
    toast(act === 'reset' ? '已恢复自动判定' : act === 'verified' ? '已标记为人工确认' : '已标记为存疑', 'ok');
  } catch (err) { toast('标记失败：' + (err && err.message ? err.message : err), 'bad'); }
}

function highlightText(pageText, sentence, quote) {
  const safe = esc(pageText);
  for (const needle of [sentence, quote].filter(Boolean)) {
    const pos = pageText.indexOf(needle);
    if (pos !== -1) {
      const before = esc(pageText.slice(0, pos));
      const mid = esc(pageText.slice(pos, pos + needle.length));
      const after = esc(pageText.slice(pos + needle.length));
      return before + '<mark>' + mid + '</mark>' + after;
    }
  }
  return safe;
}

function openEvidenceModal(index) {
  const d = S.detail;
  if (!d) return;
  const e = (d.evidence || []).find((x) => x.index === index);
  if (!e) return;
  const pageObj = e.page ? (d.pages || []).find((p) => p.page === e.page) : null;
  const kind = e.match_kind || (e.status === 'verified' ? 'exact' : 'none');
  const label = e.label || EVIDENCE_LABEL[e.status] || '待核对';
  let statusText;
  if (e.status === 'doubt') statusText = '存疑（人工标记）';
  else if (e.user_status === 'verified') statusText = '人工确认（你已核对过这条引文）';
  else if (e.status === 'verified') statusText = '原文匹配（自动逐字核对，尚未人工确认）';
  else if (kind === 'similar') statusText = '待核对（只找到相似候选，与引文存在差异）';
  else statusText = '待核对（未在提取正文中找到）';
  let note;
  if (e.status === 'doubt') note = '你已把这条引文标记为存疑：引用前请回到 PDF 复核。';
  else if (kind === 'exact' && e.status === 'verified') note = '页码来自 PDF 文件页序（不是印刷页码）；提取文本可能有 OCR 错字，引用前建议打开 PDF 复核。自动匹配不等同于人工确认。';
  else if (kind === 'similar') note = '原文里有相近句子，但措辞 / 否定词 / 数值不一致，不能当作已核对；请对照下方候选句与差异提示人工确认。';
  else note = '模型给出的这句引文在提取正文中没有找到（可能是转述、合并或提取缺字），已标「待核对」，请打开 PDF 人工确认。';
  const warnHtml = kind === 'similar' && (e.warnings || []).length
    ? `<div class="ev-warn">${e.warnings.map((w) => `<span>${esc(w)}</span>`).join('')}</div>` : '';
  const candHtml = kind === 'similar' && e.sentence
    ? `<div class="ev-modal-meta" style="margin-bottom:6px"><b>原文相近句：</b>“${esc(e.sentence)}”</div>` : '';
  const body = document.createElement('div');
  body.innerHTML = `<div class="ev-modal-meta"><span class="pill ${e.status === 'verified' ? 'ok' : e.status === 'doubt' ? 'bad' : 'warn'}">${esc(label)}</span> ${esc(statusText)}${e.page ? ` · PDF 第 ${e.page} 页（文件页序）` : ''}<br>${esc(note)}</div>
    <div class="ev-quote" style="margin-bottom:8px">引文：“${esc(e.text)}”</div>${warnHtml}${candHtml}
    ${pageObj ? `<div class="ev-page-text">${highlightText(pageObj.text, kind === 'similar' ? (e.sentence || e.text) : e.sentence, e.text)}</div>` : `<div class="ev-page-text">${d.has_md ? '未定位到具体页码，无法展示该页正文。' : '这篇还没有提取正文（先转 Markdown）。'}</div>`}`;
  const foot = [];
  if (d.has_pdf) foot.push({ label: e.page ? `打开 PDF 第 ${e.page} 页` : '打开 PDF', kind: 'primary', onClick: () => { window.open(`${S.backend.pdfUrl(d.slug)}${e.page ? '#page=' + e.page : ''}`, '_blank'); } });
  foot.push({ label: '关闭', kind: 'ghost', onClick: closeModal });
  openModal({ title: '原文核对', body, foot });
}

function renderReaderOrig(body, d) {
  if (!d.has_md || !d.pages || !d.pages.length) {
    body.innerHTML = `<div class="empty"><b>还没有提取正文</b><span>先完成「转 Markdown」，原文会按 PDF 页序显示在这里。</span><div class="hero-actions" style="justify-content:center"><button class="btn primary sm" type="button" data-ract="rc-convert">转 Markdown</button></div></div>`;
    return;
  }
  body.innerHTML = d.pages.map((p) => `<div class="page-sep">PDF 第 ${p.page} 页</div><div class="orig-text">${esc(p.text)}</div>`).join('');
}

function renderReaderZh(body, d) {
  if (S.zhText === undefined) {
    body.innerHTML = '<div class="empty"><b>正在读取译文…</b></div>';
    S.backend.zh(d.slug).then((text) => { S.zhText = text; if (S.view === 'reader' && S.tab === 'zh') renderReader(); });
    return;
  }
  if (!S.zhText) {
    body.innerHTML = `<div class="empty"><b>这篇还没有中文译文</b><span>${translateEnabled() ? '翻译是可选项：可以只给这一篇补译。' : '翻译默认关闭（省 token）；也可以在设置里开启全文翻译。'}</span><div class="hero-actions" style="justify-content:center"><button class="btn primary sm" type="button" data-ract="rc-translate-one">补译这一篇</button></div></div>`;
    return;
  }
  body.innerHTML = `<div class="orig-text">${esc(S.zhText)}</div>`;
}

function renderReaderPdf(body, d) {
  if (!d.has_pdf || S.demo) {
    body.innerHTML = `<div class="empty"><b>${S.demo ? '示例模式不含真实 PDF 文件' : '这篇没有可打开的 PDF'}</b><span>${S.demo ? '真实模式下会在这里内嵌打开 PDF，并按证据页码跳转。' : '把 PDF 拖进工作台或放进 pdf/ 后扫描，就能在这里打开。'}</span></div>`;
    return;
  }
  body.innerHTML = `<iframe src="${S.backend.pdfUrl(d.slug)}#page=1" title="PDF 原文"></iframe>`;
}

async function exportPaper(slug) {
  if (S.demo) {
    const text = S.backend.exportMarkdown(slug);
    const d = S.detail || {};
    downloadText(`${(d.title || slug).replace(/[\\/:*?"<>|]/g, '-').slice(0, 60)}.md`, text);
    S.exportedOnce = true;
    toast('已导出 Markdown（示例数据）', 'ok');
    renderOnboard();
    return;
  }
  S.backend.exportMarkdown(slug);
  guideFlag('export',true);
  S.exportedOnce = true;
  toast('已开始下载 Markdown', 'ok');
  renderOnboard();
}

async function exportAll() {
  if (S.demo) { downloadText('Folio-示例导出.md', S.backend.exportAll()); S.exportedOnce = true; toast('已导出全部示例 Markdown', 'ok'); renderOnboard(); return; }
  S.backend.exportAll();
  guideFlag('export',true);
  S.exportedOnce = true;
  toast('已开始下载全部 Markdown（zip）', 'ok');
  renderOnboard();
}

function exportPaperFormat(slug, fmt) {
  const d = S.detail || {};
  const label = fmt === 'ris' ? 'RIS' : 'BibTeX';
  const ext = fmt === 'ris' ? 'ris' : 'bib';
  const base = String(d.title || slug).replace(/[\\/:*?"<>|]/g, '-').slice(0, 60);
  if (S.demo) {
    const text = fmt === 'ris' ? S.backend.exportRis(slug) : S.backend.exportBibtex(slug);
    downloadText(`${base}.${ext}`, text, 'text/plain;charset=utf-8');
    S.exportedOnce = true;
    toast(`已导出 ${label} 题录（示例数据）`, 'ok');
    renderOnboard();
    return;
  }
  if (fmt === 'ris') S.backend.exportRis(slug); else S.backend.exportBibtex(slug);
  S.exportedOnce = true;
  toast(`已开始下载 ${label} 题录`, 'ok');
  renderOnboard();
}

function exportAllFormat(fmt) {
  const label = fmt === 'ris' ? 'RIS' : 'BibTeX';
  if (S.demo) {
    const text = fmt === 'ris' ? S.backend.exportAllRis() : S.backend.exportAllBibtex();
    downloadText(`Folio-示例题录.${fmt === 'ris' ? 'ris' : 'bib'}`, text, 'text/plain;charset=utf-8');
    toast(`已导出全部示例 ${label} 题录`, 'ok');
    return;
  }
  if (fmt === 'ris') S.backend.exportAllRis(); else S.backend.exportAllBibtex();
  toast(`已开始下载全部 ${label} 题录`, 'ok');
}

function copyText(text) {
  const value = String(text || '');
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(value).then(() => toast('已复制到剪贴板', 'ok')).catch(() => fallbackCopy(value));
  } else fallbackCopy(value);
}
function fallbackCopy(value) {
  try {
    const ta = document.createElement('textarea');
    ta.value = value;
    ta.style.position = 'fixed'; ta.style.opacity = '0';
    document.body.appendChild(ta); ta.select();
    document.execCommand('copy');
    ta.remove();
    toast('已复制到剪贴板', 'ok');
  } catch (e) { toast('复制失败，请手动选择文本复制', 'warn'); }
}

function openHelpModal(title, detail, copyValue, retry) {
  return new Promise((resolve) => {
    let done = false;
    const finish = (v) => {
      if (done) return;
      done = true;
      modalCloser = null;
      $('modal').hidden = true;
      resolve(v);
    };
    modalCloser = () => finish(false);
    const body = document.createElement('div');
    body.innerHTML = `<div class="ev-modal-meta" style="margin-bottom:8px">${esc(detail)}</div>
      <div class="ev-page-text" style="max-height:160px">${esc(copyValue || '（没有可复制的路径）')}</div>
      <p class="hint" style="margin-top:8px">浏览器只能发起打开请求；如果应用没有切到前台，可以复制上面的路径或 key 手动打开。</p>`;
    openModal({
      title,
      body,
      foot: [
        ...(retry ? [{ label: '重试', kind: 'primary', onClick: () => finish('retry') }] : []),
        { label: '复制路径 / key', kind: retry ? 'ghost' : 'primary', onClick: () => { copyText(copyValue); } },
        { label: '关闭', kind: 'ghost', onClick: () => finish(false) },
      ],
    });
  });
}

async function openExternal(kind) {
  const d = S.detail;
  if (!d) return;
  const label = kind === 'obsidian' ? 'Obsidian' : 'Zotero';
  if (S.demo) { toast(`示例模式：不会打开本机 ${label}（真实模式才会发起打开请求）`, 'warn'); return; }
  const copyValue = kind === 'obsidian' ? (d.note_path || '') : (d.zotero_key || '');
  try {
    const res = await S.backend.openTarget(kind, d.slug);
    if (res && res.error) throw new Error(res.error);
    toast((res && res.message) || `已请求打开 ${label}`, 'ok');
  } catch (e) {
    const msg = e && e.message ? e.message : String(e);
    const again = await openHelpModal(`未能打开 ${label}`, msg, copyValue, true);
    if (again === 'retry') await openExternal(kind);
  }
}

async function revealPath(path) {
  if (S.demo) { toast('示例模式没有本机文件可定位', 'warn'); return; }
  try {
    const res = await S.backend.reveal(path);
    if (res && res.error) throw new Error(res.error);
    toast((res && res.message) || '已请求在访达中显示', 'ok');
  } catch (e) {
    const msg = e && e.message ? e.message : String(e);
    const again = await openHelpModal('未能在访达中显示', msg, path, true);
    if (again === 'retry') await revealPath(path);
  }
}

async function onReaderAction(act) {
  const d = S.detail;
  if (!d) return;
  if (isRunning() && !['rc-export', 'rc-export-ris', 'rc-export-bibtex', 'rc-pdf'].includes(act)) { toast('有任务在跑，先等它结束或点取消', 'warn'); return; }
  if (act === 'rc-export') { exportPaper(d.slug); return; }
  if (act === 'rc-export-ris') { exportPaperFormat(d.slug, 'ris'); return; }
  if (act === 'rc-export-bibtex') { exportPaperFormat(d.slug, 'bibtex'); return; }
  if (act === 'rc-pdf') { if (d.has_pdf && !S.demo) window.open(S.backend.pdfUrl(d.slug), '_blank'); else toast(S.demo ? '示例模式不含真实 PDF 文件' : '这篇没有可打开的 PDF', 'warn'); return; }
  if (act === 'rc-goto-settings') { setView('settings'); return; }
  if (act === 'rc-restore') { doRestoreSummary(); return; }
  if (act === 'rc-convert') { startStage('convert', { slugs: [d.slug] }); return; }
  if (act === 'rc-summarize') {
    const tpl = S.tplChoice || d.template || (S.state.template_default || 'general');
    await startStage('summarize', { slugs: [d.slug], template: tpl, force: false });
    return;
  }
  if (act === 'rc-regen') {
    const tpl = S.tplChoice || d.template || 'general';
    const changed = tpl !== d.template;
    const ok = await askConfirm({
      title: changed ? `切换为「${tplLabel(tpl)}」模板并重新生成？` : '重新生成摘要？',
      body: `会调用模型重新生成这篇摘要${changed ? `（模板：${tplLabel(d.template)} → ${tplLabel(tpl)}）` : ''}。旧摘要会保留、你的手改与个人笔记不会被删除；如果已归档，Obsidian 笔记会标为「待同步」，需要再点「重新归档」。`,
      okText: '调用模型并重新生成',
    });
    if (!ok) return;
    try { if (changed) await S.backend.setTemplate(d.slug, tpl); } catch (e) { toast('保存模板失败：' + (e && e.message ? e.message : e), 'bad'); return; }
    await startStage('summarize', { slugs: [d.slug], template: tpl, force: true });
    return;
  }
  if (act === 'rc-archive') {
    const policy = await noteConflictPolicy(d.slug);
    if (policy === null) { toast('已取消：Obsidian 原文件未改动', 'warn'); return; }
    await startStage('archive', { slugs: [d.slug], force: true, conflict_policy: policy });
    return;
  }
  if (act === 'rc-pdf-only') {
    const ok = await askConfirm({ title: '仅 PDF 入库？', body: '这篇还没有摘要：将只在 Zotero 建条目并上传 PDF，不写 Obsidian 阅读笔记（结果会标注「仅 PDF 已入库」）。', okText: '仅 PDF 入库' });
    if (!ok) return;
    await startStage('archive', { slugs: [d.slug], pdf_only: true, force: true });
    return;
  }
  if (act === 'rc-translate-one') { await startStage('translate', { slugs: [d.slug], force: true }); return; }
}

/* ---------- Obsidian 笔记冲突确认 ---------- */
async function noteConflictPolicy(slug) {
  if (S.demo || !S.state.obsidian) return 'merge';
  let check = null;
  try { check = await S.backend.noteCheck(slug); } catch (e) { check = null; }
  if (!check || !check.external_edit) return 'merge';
  return await new Promise((resolve) => {
    let done = false;
    const finish = (v) => {
      if (done) return;
      done = true;
      modalCloser = null;
      $('modal').hidden = true;
      resolve(v);
    };
    modalCloser = () => finish(null);
    const body = document.createElement('div');
    const reason = check.legacy
      ? '同名笔记不是 Folio 最近一次同步的版本（旧版笔记或手写文件）。'
      : '同名笔记在 Folio 上次同步后被修改（检测到外部修改）。';
    body.innerHTML = `<div class="ev-modal-meta" style="margin-bottom:8px">${esc(reason)}<br>路径：<span class="mono">${esc(check.path || '')}</span><br>请选择处理方式：选「取消」不会改动原文件。</div>
      <div class="ev-page-text" style="max-height:260px">${esc(check.diff || '（没有可显示的差异）')}</div>`;
    openModal({
      title: 'Obsidian 笔记有外部修改',
      body,
      foot: [
        { label: '合并并保留外部修改（推荐）', kind: 'primary', onClick: () => finish('merge') },
        { label: '备份旧文件后覆盖', kind: 'ghost', onClick: () => finish('overwrite') },
        { label: '取消（不改动原文件）', kind: 'ghost', onClick: () => finish(null) },
      ],
    });
  });
}

/* ---------- 横向对比 ---------- */
function renderCompare() {
  const eligible = papers().filter(hasSummary);
  S.compareSel = S.compareSel.filter((slug) => eligible.some((p) => p.slug === slug));
  $('navCompare').textContent = String(S.compareSel.length);
  if (eligible.length < 2) {
    $('cmpEmpty').hidden = false;
    $('cmpMain').hidden = true;
    $('cmpEmpty').querySelector('span').textContent = eligible.length === 0 ? '还没有已生成摘要的文献：先在文献库生成至少 2 篇摘要，再回来对比。' : `目前只有 ${eligible.length} 篇有摘要，至少需要 2 篇才能对比。`;
    return;
  }
  $('cmpEmpty').hidden = true;
  $('cmpMain').hidden = false;
  $('cmpSelectedCount').textContent = `已选 ${S.compareSel.length} 篇 / 可对比 ${eligible.length} 篇`;
  const picks = $('cmpPicks');
  picks.innerHTML = '';
  eligible.forEach((p) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'cmp-chip' + (S.compareSel.includes(p.slug) ? ' on' : '');
    b.setAttribute('aria-pressed', S.compareSel.includes(p.slug) ? 'true' : 'false');
    b.innerHTML = `<b>${S.compareSel.includes(p.slug) ? '✓' : '+'}</b>${esc(p.title.length > 26 ? p.title.slice(0, 26) + '…' : p.title)}`;
    b.addEventListener('click', () => {
      toggleCompare(p.slug, !S.compareSel.includes(p.slug));
    });
    picks.appendChild(b);
  });
  $('cmpRun').disabled = S.compareSel.length < 2 || S.compareLoading;
  $('cmpRun').textContent = S.compareLoading ? '分析中…' : '开始对比分析';
  const notice = $('cmpNotice');
  const res = S.compareResult;
  const valid = res && S.compareFor === compareKey();
  $('rAgain').hidden = !(valid && res.record_id);
  $('rViewSaved').hidden = $('rAgain').hidden;
  $('rViewSaved').dataset.value = valid ? res.record_id||'' : '';
  $('rAgain').disabled = S.compareLoading;
  if (valid && res.error) {
    notice.hidden = false;
    notice.className = 'cmp-notice warn';
    notice.innerHTML = `<span>${esc(res.error)}</span>${res.need_model ? '<button class="btn ghost sm" type="button" data-goto="settings">去设置</button>' : ''}`;
  } else if (valid && res.sample) {
    notice.hidden = false;
    notice.className = 'cmp-notice';
    notice.textContent = '示例模式：矩阵来自示例摘要；分析是内置教学样例（非模型实时生成），用来展示证据回溯与推断标注。';
  } else if (valid && res.analysis && !res.error) {
    notice.hidden = false;
    notice.className = 'cmp-notice';
    notice.textContent = `${res.cached ? "已恢复上次分析，未调用模型" : "已保存至研究历史"} · ${res.model || '模型'} · ${res.generated_at || ''} · 引文自动匹配仍需人工确认。`;
  } else { notice.hidden = true; notice.innerHTML = ''; }
  $('cmpMatrix').innerHTML = valid ? matrixHtml(res.matrix) : '';
  $('cmpAnalysis').innerHTML = valid && res.analysis ? analysisHtml(res.analysis, res.matrix) : '';
  $('cmpExportMd').disabled = !valid;
  $('cmpExportCsv').disabled = !valid;
  $('cmpAnalysis').querySelectorAll('[data-open-slug]').forEach((el) => el.addEventListener('click', () => {
    openReader(el.dataset.openSlug, el.dataset.quote || null);
  }));
}

function matrixHtml(matrix) {
  if (!matrix || !matrix.rows) return '';
  const fields = matrix.fields || [];
  const head = `<tr><th>论文</th>${fields.map((f) => `<th>${esc(f.label)}</th>`).join('')}</tr>`;
  const rows = matrix.rows.map((r) => {
    const cells = fields.map((f) => {
      const v = r.fields[f.key] || '原文未说明';
      const missing = v === '缺少摘要' || v === '原文未说明';
      return `<td class="${missing ? 'missing' : ''}">${esc(v)}</td>`;
    }).join('');
    return `<tr><td class="col-paper">${esc(r.title)}${r.has_summary ? '' : '<br><span class="pill warn" style="margin-top:4px">缺少摘要</span>'}<br><span style="font-size:10.5px;color:var(--muted);font-weight:400">${esc([r.author, r.date].filter(Boolean).join(' · '))}</span></td>${cells}</tr>`;
  }).join('');
  const small = fields.map((f,i)=>`<details ${i===0?'open':''}><summary>${esc(f.label)}</summary>${matrix.rows.map((r,j)=>`<div><b>${pad2(j+1)}　${esc(r.title)}</b><p>${esc(r.fields[f.key]||'原文未说明')}</p></div>`).join('')}</details>`).join('');
  return `<div class="r-mobile-matrix">${small}</div><div class="matrix-wrap"><table class="matrix"><thead>${head}</thead><tbody>${rows}</tbody></table></div>`;
}

function analysisHtml(analysis, matrix) {
  const titleOf = {};
  (matrix.rows || []).forEach((r) => { titleOf[r.slug] = r.title; });
  const sections = [['common', '共同观点', '多篇论文一致的地方'], ['conflicts', '观点冲突', '结论、方法或立场上的分歧'], ['gaps', '潜在研究空白（推断）', '未被现有研究覆盖的问题，属于推断']];
  return sections.map(([key, title, sub]) => {
    const items = analysis[key] || [];
    const inner = items.length ? items.map((item) => {
      const tags = [];
      if (item.inference) tags.push('<span class="pill info">推断</span>');
      tags.push(item.grounded ? '<span class="pill ok">有引文匹配</span>' : '<span class="pill warn">证据待核对</span>');
      if (!item.evidence || !item.evidence.length) tags.push('<span class="pill warn">未给出证据</span>');
      const ev = (item.evidence || []).map((e) => {
        const loc = e.page ? `PDF 第 ${e.page} 页` : '未在正文中定位';
        const kind = e.match_kind || (e.status === 'verified' ? 'exact' : 'none');
        const mark = kind === 'exact' ? '原文匹配（自动，待人工确认）' : kind === 'similar' ? '相似候选，待核对' : '待核对';
        const title = titleOf[e.slug] || e.slug;
        const warn = kind === 'similar' && (e.warnings || []).length ? `<div class="an-ev" style="cursor:default">　差异提示：${e.warnings.map((w) => esc(w)).join('；')}</div>` : '';
        return `<div class="an-ev" data-open-slug="${esc(e.slug)}" data-quote="${esc(e.quote)}" role="button" tabindex="0" title="点击跳到这篇论文的摘要与证据">· ${esc(title)}：<span class="q">“${esc(e.quote)}”</span>（${loc} · ${mark}）</div>${warn}`;
      }).join('');
      const papersLine = (item.papers || []).map((s) => esc(titleOf[s] || s)).join('、');
      return `<div class="an-item"><div class="an-stmt">${esc(item.statement)}</div><div class="an-tags">${tags.join('')}</div>${papersLine ? `<div class="an-ev" style="cursor:default">涉及：${papersLine}</div>` : ''}${ev}</div>`;
    }).join('') : '<div class="an-item"><div class="an-ev" style="cursor:default">证据不足，未发现可列出的内容。</div></div>';
    return `<section class="an-card"><h3>${title}</h3><p class="sub">${sub}</p>${inner}</section>`;
  }).join('') + (analysis.note ? `<div class="cmp-notice"><span>${esc(analysis.note)}</span></div>` : '');
}

async function runCompare(force = false) {
  if (S.compareSel.length < 2) { toast('至少选择 2 篇文献', 'warn'); return; }
  if (S.compareLoading) return;
  S.compareLoading = true;
  S.compareResult = null;
  S.compareFor = '';
  renderCompare();
  const key = compareKey();
  try {
    const res = await S.backend.compare(S.compareSel.slice(), force === true);
    if (compareKey() !== key) { S.compareLoading=false; renderCompare(); return; }
    S.compareResult = res;
    S.compareFor = key;
  } catch (e) {
    S.compareResult = { error: '对比失败：' + (e && e.message ? e.message : e), matrix: null, analysis: null };
    S.compareFor = key;
  }
  S.compareLoading = false;
  renderCompare();
}

function compareMarkdown(res) {
  const m = res.matrix;
  const lines = ['# 文献横向对比', ''];
  if (res.sample) lines.push('> 示例模式：矩阵来自示例数据；分析为内置教学样例（非模型实时生成）。', '');
  if (res.model && !res.sample) lines.push(`> 分析模型：${res.model} · ${res.generated_at || ''}`, '');
  if (m) {
    const labels = m.fields.map((f) => f.label);
    lines.push('## 对比矩阵', '', '| 论文 | ' + labels.join(' | ') + ' |', '| --- | ' + labels.map(() => '---').join(' | ') + ' |');
    m.rows.forEach((r) => {
      const cells = m.fields.map((f) => String(r.fields[f.key] || '').replace(/\|/g, '\\|').replace(/\n/g, ' '));
      lines.push('| ' + String(r.title).replace(/\|/g, '\\|') + ' | ' + cells.join(' | ') + ' |');
    });
    lines.push('');
  }
  const titleOf = {};
  (m && m.rows || []).forEach((r) => { titleOf[r.slug] = r.title; });
  const a = res.analysis;
  if (a) {
    [['common', '共同观点'], ['conflicts', '观点冲突'], ['gaps', '潜在研究空白（推断）']].forEach(([key, label]) => {
      lines.push(`## ${label}`, '');
      const items = a[key] || [];
      if (!items.length) { lines.push('证据不足，未发现可列出的内容。', ''); return; }
      items.forEach((item) => {
        const tags = [];
        if (item.inference) tags.push('推断');
        if (!item.grounded) tags.push('证据待核对');
        lines.push(`- ${item.statement}${tags.length ? `（${tags.join('，')}）` : ''}`);
        (item.evidence || []).forEach((e) => {
          const loc = e.page ? `PDF 第 ${e.page} 页` : '待核对';
          lines.push(`  - ${titleOf[e.slug] || e.slug}：${e.quote}（${loc} · ${e.matched ? '原文匹配，待人工确认' : '待核对'}）`);
        });
      });
      lines.push('');
    });
    if (a.note) lines.push(`> ${a.note}`, '');
  }
  if (res.error) lines.push(`> 注意：${res.error}`, '');
  lines.push('---', '', '由 Folio 生成；矩阵字段只来自已生成的摘要，缺失字段未补造。', '');
  return lines.join('\n');
}

function compareCsv(res) {
  const m = res.matrix;
  if (!m) return '';
  const q = (v) => {
    const text = String(v ?? '');
    return '"' + (/^\s*[=+@-]/.test(text) ? "'" : '') + text.replace(/"/g,'""') + '"';
  };
  const rows = [['论文', ...m.fields.map((f) => f.label)].map(q).join(',')];
  m.rows.forEach((r) => rows.push([r.title, ...m.fields.map((f) => r.fields[f.key] || '')].map(q).join(',')));
  return '\ufeff' + rows.join('\n') + '\n';
}

/* ---------- 设置 ---------- */
function serializeSettingsForm() {
  return JSON.stringify({
    rules: workspace.readRules(),
    root: $('setRoot').value.trim(), topic: $('setTopic').value.trim(), baseUrl: $('setBaseUrl').value.trim(), model: $('setModel').value.trim(),
    apiKey: $('setApiKey').value, zoteroOn: $('setZoteroOn').checked, zoteroUser: $('setZoteroUser').value.trim(), zoteroKey: $('setZoteroKey').value,
    obsidianOn: $('setObsidianOn').checked, vault: $('setVault').value.trim(), obsRoot: $('setObsRoot').value.trim(),
    translateOn: $('setTranslateOn').checked, translateBackfill: $('setTranslateBackfill').checked, template: $('setTemplate').value,
  });
}

function updateSettingsDirty() {
  S.settingsDirty = serializeSettingsForm() !== S.settingsBase;
  $('setStatus').textContent = S.settingsDirty ? '有未保存的修改' : '没有未保存的修改';
  $('setStatus').style.color = S.settingsDirty ? 'var(--amber)' : '';
}

async function loadSettings(force = false) {
  if (S.settings && !force) { renderSettings(); return; }
  try {
    S.settings = await S.backend.settings();
  } catch (e) { toast('读取设置失败：' + (e && e.message ? e.message : e), 'bad'); return; }
  renderSettings();
}

function renderSettings() {
  const s = S.settings || {};
  $('setRoot').value = s.library_root || '';
  $('setTopic').value = s.topic || '';
  $('setBaseUrl').value = s.base_url || '';
  $('setModel').value = s.model || '';
  $('setApiKey').value = '';
  $('setApiKey').placeholder = s.has_api_key ? '已保存，留空表示不修改' : '未配置：填入模型 key';
  $('setApiKeyHint').textContent = s.has_api_key ? `已保存` : '未配置';
  $('setTemplate').value = s.summary_template || 'general';
  $('setZoteroOn').checked = !!s.zotero_enabled;
  $('setZoteroUser').value = s.zotero_user_id || '';
  $('setZoteroKey').value = '';
  $('setZoteroKey').placeholder = s.has_zotero_key ? '已保存，留空表示不修改' : '未配置：填入 Zotero key';
  $('setZoteroKeyHint').textContent = s.has_zotero_key ? `已保存` : '未配置';
  $('setObsidianOn').checked = s.obsidian_enabled !== false;
  $('setVault').value = s.obsidian_vault || '';
  $('setObsRoot').value = s.obsidian_root || '文献库';
  if(!S.demo) workspace.fillRules(s.rules);
  $('setTranslateOn').checked = !!s.translate_enabled;
  $('setTranslateBackfill').checked = !!s.translate_backfill;
  $('setTranslateBackfill').disabled = !s.translate_enabled;
  $('setTestResult').textContent = '';
  $('setTestResult').className = 'test-result';
  S.settingsBase = serializeSettingsForm();
  S.settingsDirty = false;
  $('setStatus').textContent = '没有未保存的修改';
  $('setStatus').style.color = '';
  renderBoundary();
  renderHealth();
}

function renderBoundary() {
  const b = (S.state && S.state.data_boundary) || {};
  const rows = [
    ['文献库', b.library_root], ['PDF', b.pdf_dir], ['Markdown', b.md_dir], ['摘要 / 元数据', b.meta_dir], ['个人笔记层', b.notes_dir],
    ['状态清单', b.state_path], ['模型端点', `${b.model_endpoint || '—'}（${b.model || '—'}）`],
    ['Obsidian', b.obsidian_enabled ? (b.obsidian_vault || '未填路径') : '已关闭'], ['Zotero', b.zotero_enabled ? '已启用（官方 API）' : '已关闭'],
  ];
  $('setBoundary').innerHTML = rows.map(([k, v]) => `<div><span class="k">${esc(k)}</span><span class="v">${esc(v || '—')}</span></div>`).join('') +
    `<p class="set-note" style="margin-top:8px">留在本机：PDF、Markdown、摘要、笔记、配置与密钥。发给模型端点：论文正文（摘要 / 翻译时）、摘要字段（对比时）、所选文献片段与问题及最近四轮对话节选（问答时），不上传 PDF 文件。${S.demo ? ' 当前是示例模式，以上路径只是示例。' : ''}</p>`;
}

function collectSettingsForm() {
  const out = {
    library_root: $('setRoot').value.trim(), topic: $('setTopic').value.trim(), base_url: $('setBaseUrl').value.trim(), model: $('setModel').value.trim(),
    zotero_enabled: $('setZoteroOn').checked, obsidian_enabled: $('setObsidianOn').checked,
    obsidian_root: $('setObsRoot').value.trim(), translate_enabled: $('setTranslateOn').checked,
    translate_backfill: $('setTranslateBackfill').checked, summary_template: $('setTemplate').value,
  };
  if(!S.demo) out.rules=workspace.readRules();
  if ($('setApiKey').value.trim()) out.api_key = $('setApiKey').value.trim();
  if ($('setZoteroUser').value.trim()) out.zotero_user_id = $('setZoteroUser').value.trim();
  if ($('setZoteroKey').value.trim()) out.zotero_key = $('setZoteroKey').value.trim();
  if ($('setVault').value.trim()) out.obsidian_vault = $('setVault').value.trim();
  return out;
}

async function saveSettings() {
  const data = collectSettingsForm();
  if (data.translate_backfill && !data.translate_enabled) { toast('勾选「补译旧文献」前先开启「生成全文中文对照」', 'warn'); return; }
  $('setSave').disabled = true;
  try {
    const prior = S.state.root;
    if (!S.demo && S.view === 'reader') await flushNotes();
    const res = await S.backend.saveSettings(data);
    S.settingsDirty = false;
    S.settings = res.settings || (await S.backend.settings());
    renderSettings();
    await refreshState();
    renderAll();
    if (!S.demo && prior !== S.state.root) {
      S.readOnce=S.exportedOnce=false;
      await setView('home');
    }
    loadHealth();
    toast(S.demo ? `示例设置已更新（仅内存）：${(res.saved || []).join('、') || '无变化'}` : `已保存：${(res.saved || []).join('、') || '无变化'}`, 'ok');
  } catch (e) { toast('保存失败：' + (e && e.message ? e.message : e), 'bad'); }
  $('setSave').disabled = false;
}

async function testModel() {
  if (S.settingsDirty) { toast('请先保存配置再测试连接', 'warn'); return; }
  const el = $('setTestResult');
  el.className = 'test-result';
  el.textContent = '正在发送一条真实消息测试…';
  $('setTestModel').disabled = true;
  try {
    const res = await S.backend.testModel();
    if (res.ok) { el.className = 'test-result ok'; el.textContent = `可用 · ${res.ms} ms · 模型 ${res.model || ''} · 回复「${res.reply || ''}」`; }
    else { el.className = 'test-result bad'; el.textContent = `不可用：${res.error || '未知错误'}`; }
  } catch (e) { el.className = 'test-result bad'; el.textContent = '测试失败：' + (e && e.message ? e.message : e); }
  $('setTestModel').disabled = false;
}

async function clearLocalData() {
  const body = document.createElement('div');
  body.innerHTML = `<p style="font-size:13px;line-height:1.75;color:var(--ink-2)">将删除本机生成的 Markdown、摘要、译文、个人笔记层、下载记录与状态清单（<code>_work/</code> 与 state.json）。<b>PDF 文件、Obsidian 笔记与 Zotero 条目不会被删除。</b>操作不可撤销，建议先点「导出全部 Markdown」。</p>
    <p style="font-size:12px;color:var(--muted);margin-top:8px">研究历史、研究文件夹、下载记录与用量也会被删除。请输入 <code>DELETE</code> 确认：</p>`;
  const input = document.createElement('input');
  input.className = 'input mono confirm-input';
  input.placeholder = 'DELETE';
  input.autocomplete = 'off';
  body.appendChild(input);
  let confirmBtn;
  openModal({
    title: '清理本地生成数据',
    body,
    foot: [
      { label: '取消', kind: 'ghost', onClick: closeModal },
      { label: '确认清理', kind: 'primary', onClick: async () => {
        if (input.value.trim() !== 'DELETE') { toast('请输入 DELETE 再确认', 'warn'); return; }
        try {
          const res = await S.backend.clearData('DELETE');
          if (!S.demo) {
            studio.reset();S.readOnce=S.exportedOnce=false;
            try{for(const key of ['read','export'])localStorage.removeItem('folio.guide.'+S.state.root+'.'+key)}catch{}
          }
          if (res && res.error) { toast(res.error, 'bad'); return; }
          closeModal();
          S.selected = null; S.detail = null; S.compareSel = []; S.compareResult = null; S.compareFor = '';
          if (S.demo) { S.state = demo.state(); }
          await refreshState();
          renderAll();
          if (!S.demo) await setView('home');
          toast(`已清理：${JSON.stringify(res.counts || {})}；PDF 与 Obsidian / Zotero 内容未动`, 'ok');
        } catch (e) { toast('清理失败：' + (e && e.message ? e.message : e), 'bad'); }
      } },
    ],
  });
  setTimeout(() => input.focus(), 30);
  input.addEventListener('input', () => {});
}

/* ---------- 指南 ---------- */
function renderGuide() {
  const nav = $('guideSteps');
  nav.innerHTML = GUIDE.map((g, i) => `<li><button type="button" class="${i === S.guideIndex ? 'on' : ''}" data-gi="${i}"><span class="mono">${pad2(i + 1)}</span>${esc(g.title)}</button></li>`).join('');
  nav.querySelectorAll('button').forEach((b) => b.addEventListener('click', () => { S.guideIndex = Number(b.dataset.gi); renderGuide(); }));
  const g = GUIDE[S.guideIndex];
  $('guideBody').innerHTML = `<span class="kicker">第 ${S.guideIndex + 1} / ${GUIDE.length} 页</span><h2 style="font-family:var(--serif);font-size:24px;margin:8px 0 6px">${esc(g.title)}</h2><p style="font-size:12.5px;color:var(--muted);margin-bottom:14px">${esc(g.lead)}</p>${g.html}`;
  $('guidePrev').disabled = S.guideIndex === 0;
  $('guideNext').disabled = S.guideIndex === GUIDE.length - 1;
}

function guideMove(delta) {
  const next = Math.max(0, Math.min(GUIDE.length - 1, S.guideIndex + delta));
  if (next === S.guideIndex) return;
  S.guideIndex = next;
  renderGuide();
}

/* ---------- 模态 ---------- */
let modalCloser = null;
function openModal({ title, body, foot }) {
  $('modalTitle').textContent = title;
  const b = $('modalBody');
  b.innerHTML = '';
  if (typeof body === 'string') b.innerHTML = body;
  else if (body) b.appendChild(body);
  const f = $('modalFoot');
  f.innerHTML = '';
  (foot || []).forEach((x) => {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'btn ' + (x.kind === 'primary' ? 'primary' : x.kind === 'danger' ? 'danger' : 'ghost') + ' sm';
    btn.textContent = x.label;
    btn.disabled = !!x.disabled;
    btn.addEventListener('click', x.onClick);
    f.appendChild(btn);
  });
  $('modal').hidden = false;
}

function closeModal() {
  $('modal').hidden = true;
  const fn = modalCloser;
  modalCloser = null;
  if (fn) fn();
}

function askConfirm({ title, body, okText = '确定', cancelText = '取消' }) {
  return new Promise((resolve) => {
    let done = false;
    const finish = (v) => { if (done) return; done = true; modalCloser = null; $('modal').hidden = true; resolve(v); };
    modalCloser = () => finish(false);
    openModal({
      title,
      body: `<p style="font-size:13px;line-height:1.8;color:var(--ink-2)">${esc(body)}</p>`,
      foot: [{ label: cancelText, kind: 'ghost', onClick: () => finish(false) }, { label: okText, kind: 'primary', onClick: () => finish(true) }],
    });
  });
}

/* ---------- 五步引导 ---------- */
function guideFlag(name,mark=false){
  if(S.demo || !S.state?.root)return false;
  try{
    const key='folio.guide.'+S.state.root+'.'+name;
    if(mark)localStorage.setItem(key,'1');
    return localStorage.getItem(key)==='1'
  }catch{return false}
}
function onboardSteps() {
  const list=papers(), written=list.some(p=>p.has_user_notes || p.has_summary_edit);
  return [
    [list.some(hasDownload),'导入 PDF','把一篇论文拖进文献库。','去导入'],
    [list.some(p=>p.has_md),'提取正文','点「转 Markdown」，扫描件也能识别。','去转换'],
    [S.readOnce || written || (list.length && guideFlag('read')),'阅读原文','打开论文，切到「原文 Markdown」。','去阅读'],
    [written,'记下想法','在「摘要与证据」底部写笔记并保存。','写笔记'],
    [S.exportedOnce || (list.length && guideFlag('export')) || list.some(p=>p.marks?.archive),'导出笔记','点「导出 Markdown」，保存到电脑。','去导出'],
  ];
}

function renderOnboard() {
  const steps=onboardSteps(),done=steps.filter(step=>step[0]).length;
  $('navOnboard').textContent=done+'/5';
  $('obCount').textContent=done+' / 5';
  $('obFill').style.width=done*20+'%';
  $('obKicker').textContent=S.demo?'示例模式':'FOLIO　/　五步指南';
  $('obLead').textContent=S.demo?'使用示例数据熟悉阅读流程。':'无需配置 API。稍后可从个人菜单重新打开。';
  $('obList').innerHTML=steps.map(([ok,title,desc],i)=>
    '<li class="ob-item '+(ok?'done':'')+'"><span class="ob-mark">'+(ok?'✓':pad2(i+1))+'</span><div class="ob-text"><b>'+title+'</b><span>'+desc+'</span></div></li>').join('');
  const next=steps.findIndex(step=>!step[0]);
  $('obFinish').textContent=next<0?'完成':steps[next][3];
  $('obFinish').dataset.next=String(next);
}

async function continueGuide(){
  const step=Number($('obFinish').dataset.next);
  closeOnboard();
  if(step<0)return;
  const ready=papers().filter(p=>p.has_md);
  const paper=ready.find(p=>p.slug===S.selected)||ready.find(p=>p.has_user_notes)||ready[0];
  if(step<2||!paper){
    await setView('dashboard');
    const el=step===0?$('dropzone'):document.querySelector('[data-stage="convert"]');
    el.scrollIntoView({block:'center'});el.focus();
    return;
  }
  await flushNotes();
  await openReader(paper.slug);
  if(S.detail?.slug!==paper.slug)return;
  if(step===2){document.querySelector('#rcTabs [data-tab="orig"]').click();return}
  const el=step===3?$('rcNotes'):$('rcExportBtn');
  if(el){el.scrollIntoView({block:'center'});el.focus()}
}

function openOnboard() {
  renderOnboard();
  $('onboard').hidden = false;
  document.querySelector('.desktop').inert=true;
  $('obFinish').focus({preventScroll:true});
  S.onboardSeen = true;
  try { localStorage.setItem(S.demo?'folio_demo_guide':'folio_onboard_seen_v3', '1'); } catch (e) { /* 忽略隐私模式 */ }
}

function closeOnboard() {
  $('onboard').hidden = true;
  document.querySelector('.desktop').inert=false;
  S.onboardSeen = true;
  try { localStorage.setItem(S.demo?'folio_demo_guide':'folio_onboard_seen_v3', '1'); } catch (e) { /* 忽略 */ }
}

/* ---------- 视图切换与总渲染 ---------- */
async function setView(view, force = false) {
  if (!S.demo && view === 'settings') return workspace.openPreferences('model');
  if (view === 'settings' && S.view === 'settings' && !force) { $('setBaseUrl').focus(); return; }
  if (!force) {
    if (S.view === 'settings' && view !== 'settings' && S.settingsDirty) {
      const ok = await askConfirm({ title: '设置有未保存的修改', body: '离开后这些修改会丢失。要先保存吗？点「放弃修改并离开」将不保存。', okText: '放弃修改并离开', cancelText: '留在设置' });
      if (!ok) return;
      S.settingsDirty = false;
    }
    if (S.view === 'reader' && view !== 'reader') await flushNotes();
  }
  S.view = view;
  document.querySelectorAll('.view').forEach((v) => v.classList.toggle('active', v.dataset.view === view));
  document.querySelectorAll('#navMain button, #bottomNav button, .nav button[data-view]').forEach((b) => b.classList.toggle('on', b.dataset.view === (!S.demo && view === 'qa' ? 'home' : view)));
  document.querySelectorAll('#navMain button').forEach((b) => b.classList.toggle('active', b.dataset.view === (!S.demo && view === 'qa' ? 'home' : view)));
  $('content').scrollTop = 0;
  window.scrollTo(0, 0);
  if (!S.demo) await studio.enter(view);
  if (view === 'dashboard') renderDashboard();
  if (view === 'reader') {
    if (!S.selected) { $('readerEmpty').hidden = false; $('readerMain').hidden = true; }
    else if (S.detail && S.detail.slug === S.selected) renderReader();
    else if (!force) await openReader(S.selected, null, true);
  }
  if (view === 'compare') {
    if (!S.demo && S.compareResult?.record_id) {
      try {
        const last = await apiPost('/api/research/read', {id:S.compareResult.record_id});
        if (last.changed) S.compareResult = null;
      } catch { S.compareResult = null; }
    }
    renderCompare();
  }
  if (view === 'settings') { await loadSettings(); renderHealth(); if (!S.health) loadHealth(); }
  if (view === 'guide') renderGuide();
}

function renderDashboard() {
  renderHero();
  renderStages();
  renderLibrary();
  renderDupBanner();
  renderChips();
  renderLog();
}

function renderAll() {
  const st = S.state || {};
  $('sideTopic').textContent = st.topic || '—';
  $('sidePath').textContent = st.root || '—';
  $('sidePath').title = st.root || '';
  renderDashboard();
  renderOnboard();
  if (S.view === 'reader' && S.selected) {
    const p = papers().find((x) => x.slug === S.selected);
    if (!p) { S.selected = null; S.detail = null; renderReader(); }
  }
  if (S.view === 'compare') renderCompare();
  if (S.view === 'settings') renderBoundary();
  renderJob();
}

/* ---------- 事件绑定 ---------- */
function bindEvents() {
  document.querySelectorAll('#navMain button[data-view], .nav button[data-view], #bottomNav button[data-view]').forEach((b) => {
    b.addEventListener('click', () => setView(b.dataset.view));
  });
  document.querySelectorAll('[data-goto]').forEach((b) => b.addEventListener('click', () => setView(b.dataset.goto)));
  $('btnOnboard').addEventListener('click', openOnboard);

  document.addEventListener('click', (e) => {
    const actEl = e.target.closest('[data-act]');
    if (actEl) { e.preventDefault(); onAction(actEl.dataset.act); }
    const ract = e.target.closest('[data-ract]');
    if (ract) { e.preventDefault(); onReaderAction(ract.dataset.ract); }
    const openEl = e.target.closest('[data-open]');
    if (openEl) { e.preventDefault(); openExternal(openEl.dataset.open); }
    const revealEl = e.target.closest('[data-reveal]');
    if (revealEl) { e.preventDefault(); revealPath(revealEl.dataset.reveal); }
  });

  $('btnTheme').addEventListener('click', toggleTheme);
  $('btnCancelJob').addEventListener('click', cancelJob);
  $('btnCancelJob2').addEventListener('click', cancelJob);

  // 导入
  $('dropzone').addEventListener('click', handleImportAct);
  $('dropzone').addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); handleImportAct(); } });
  ['dragenter', 'dragover'].forEach((ev) => $('dropzone').addEventListener(ev, (e) => { e.preventDefault(); $('dropzone').classList.add('over'); }));
  ['dragleave', 'drop'].forEach((ev) => $('dropzone').addEventListener(ev, (e) => { e.preventDefault(); $('dropzone').classList.remove('over'); }));
  $('dropzone').addEventListener('drop', (e) => { if (S.demo) { handleImportAct(); return; } handleFiles(e.dataTransfer.files); });
  window.addEventListener('dragover', (e) => e.preventDefault());
  window.addEventListener('drop', (e) => e.preventDefault());
  $('fileInput').addEventListener('change', (e) => { handleFiles(e.target.files); e.target.value = ''; });
  $('risInput').addEventListener('change', (e) => { handleRisFile(e.target.files[0]); e.target.value = ''; });
  $('btnPickRis').addEventListener('click', () => {
    if (S.demo) { toast('示例模式：RIS 导入只演示解析条数，不写入真实库', 'warn'); return; }
    $('risInput').click();
  });
  $('btnScan').addEventListener('click', async () => {
    if (isRunning()) { toast('有任务在跑，先等它结束', 'warn'); return; }
    const res = await startStage('scan', {});
    if (res === false && S.demo) toast('示例模式没有可扫描的真实 pdf/ 目录', 'warn');
  });

  // 五段
  $('btnRun').addEventListener('click', async () => {
    if (isRunning()) { toast('有任务在跑，先等它结束或点取消', 'warn'); return; }
    const c = pendingCounts();
    if (c.total === 0) { toast('清单是空的：先导入 PDF 或从知网勾选', 'warn'); return; }
    if (!c.convert && !c.summarize && !c.archive && !c.translate) {
      const ok = await askConfirm({ title: '当前没有待处理的步骤', body: '所有文献都已处理完。仍要对全部文献强制重跑一遍吗？（已有摘要会重新调用模型，手改与笔记保留）', okText: '强制重跑全部' });
      if (!ok) return;
      await startRunAll({ force: true, template: S.state.template_default || 'general' });
      return;
    }
    await startRunAll({ template: S.state.template_default || 'general' });
  });

  // 清单工具
  $('filter').addEventListener('input', (e) => { S.filter = e.target.value; renderLibrary(); });
  $('btnFailed').addEventListener('click', () => { S.failedOnly = !S.failedOnly; renderLibrary(); });
  $('btnCompareSelected').addEventListener('click', () => setView('compare'));
  $('btnDupView').addEventListener('click', openDuplicatesModal);

  // 知网
  $('btnOpenCnki').addEventListener('click', doCnkiOpen);
  $('btnCollect').addEventListener('click', doCnkiCollect);
  $('btnPick').addEventListener('click', doCnkiPick);

  // 日志折叠
  $('btnLogToggle').addEventListener('click', () => {
    const panel = $('logPanel');
    const collapsed = panel.classList.toggle('collapsed');
    $('btnLogToggle').textContent = collapsed ? '展开' : '收起';
    $('btnLogToggle').setAttribute('aria-expanded', collapsed ? 'false' : 'true');
  });

  // 阅读页
  $('rcBack').addEventListener('click', () => setView('dashboard'));
  $('rcTabs').querySelectorAll('button').forEach((b) => b.addEventListener('click', async () => {
    if (S.tab === b.dataset.tab) return;
    await flushNotes();
    S.tab = b.dataset.tab;
    if(S.tab==='orig' && S.detail?.has_md){S.readOnce=true;guideFlag('read',true)}
    S.readerEdit = false;
    renderReader();
  }));

  // 对比
  $('cmpRun').addEventListener('click', runCompare);
  $('cmpClear').addEventListener('click', () => { S.compareSel = []; S.compareResult = null; S.compareFor = ''; renderCompare(); renderLibrary(); });
  $('cmpExportMd').addEventListener('click', () => {
    if (!S.compareResult || !S.compareResult.matrix) return;
    downloadText(`Folio-对比-${new Date().toISOString().slice(0, 10)}.md`, compareMarkdown(S.compareResult));
    toast('已导出对比 Markdown', 'ok');
  });
  $('cmpExportCsv').addEventListener('click', () => {
    if (!S.compareResult || !S.compareResult.matrix) return;
    downloadText(`Folio-对比-${new Date().toISOString().slice(0, 10)}.csv`, compareCsv(S.compareResult), 'text/csv;charset=utf-8');
    toast('已导出对比 CSV', 'ok');
  });
  $('cmpAnalysis').addEventListener('keydown', (e) => { if ((e.key === 'Enter' || e.key === ' ') && e.target.matches('[data-open-slug]')) { e.preventDefault(); openReader(e.target.dataset.openSlug, e.target.dataset.quote || null); } });

  // 设置
  ['setRoot', 'setTopic', 'setBaseUrl', 'setModel', 'setApiKey', 'setTemplate', 'setZoteroOn', 'setZoteroUser', 'setZoteroKey', 'setObsidianOn', 'setVault', 'setObsRoot', 'setTranslateOn', 'setTranslateBackfill'].forEach((id) => {
    $(id).addEventListener('input', updateSettingsDirty);
    $(id).addEventListener('change', updateSettingsDirty);
  });
  $('setTranslateOn').addEventListener('change', () => { $('setTranslateBackfill').disabled = !$('setTranslateOn').checked; if (!$('setTranslateOn').checked) $('setTranslateBackfill').checked = false; updateSettingsDirty(); });
  $('setSave').addEventListener('click', saveSettings);
  $('setDetect').addEventListener('click', () => { S.health = null; renderHealth(); renderChips(); loadHealth(); toast('正在重新体检…'); });
  $('setTestModel').addEventListener('click', testModel);
  $('btnExportAll').addEventListener('click', exportAll);
  if ($('btnExportRis')) $('btnExportRis').addEventListener('click', () => exportAllFormat('ris'));
  if ($('btnExportBibtex')) $('btnExportBibtex').addEventListener('click', () => exportAllFormat('bibtex'));
  $('btnClearData').addEventListener('click', clearLocalData);

  // 指南
  $('guidePrev').addEventListener('click', () => guideMove(-1));
  $('guideNext').addEventListener('click', () => guideMove(1));

  // 五步引导
  $('onboard').querySelectorAll('[data-close]').forEach((el) => el.addEventListener('click', closeOnboard));
  $('obFinish').addEventListener('click', continueGuide);

  // 模态关闭
  $('modal').querySelectorAll('[data-modal-close]').forEach((el) => el.addEventListener('click', closeModal));

  // 示例场景切换
  $('demoSeg').querySelectorAll('button').forEach((b) => b.addEventListener('click', async () => {
    if (!S.demo) return;
    if (isRunning()) {
      const ok = await askConfirm({ title: '示例任务正在运行', body: '切换场景会取消当前示例任务并重置示例数据，继续吗？', okText: '取消任务并切换' });
      if (!ok) return;
      await S.backend.cancel();
      if (S.backend.waitIdle) await S.backend.waitIdle();
      stopJobWatch();
      S.job = null;
    }
    demo.loadScenario(b.dataset.state);
    S.state = demo.state();
    S.selected = null; S.detail = null; S.compareSel = []; S.compareResult = null; S.compareFor = ''; S.notesDirty = false; S.notesDraft = null;
    S.lastLogs = [];
    collectedRows = []; renderCollected();
    S.job = demo.job();
    renderAll();
    if (S.view === 'reader') { S.detail = null; renderReader(); }
    toast(`已切换示例场景：${b.textContent}`, 'ok');
  }));

  // 键盘
  document.addEventListener('keydown', (e) => {
    if (!S.demo && $('identity').open) return;
    if (e.key === 'Escape') {
      if (!$('modal').hidden) { closeModal(); return; }
      if (!$('onboard').hidden) { closeOnboard(); return; }
      if (S.view === 'guide') setView('dashboard');
      return;
    }
    if (!S.demo && !$('prefsLayer').hidden) return;
    if (S.view === 'guide' && $('modal').hidden && $('onboard').hidden && (e.key === 'ArrowRight' || e.key === 'ArrowLeft')) {
      if (e.target && /INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) return;
      e.preventDefault();
      guideMove(e.key === 'ArrowRight' ? 1 : -1);
    }
  });
}

async function onAction(act) {
  if (act === 'import') handleImportAct();
  else if (act === 'cnki-open') doCnkiOpen();
  else if (act === 'open-demo') { location.href = location.pathname + '?demo=1'; }
  else if (act === 'run-convert') onStageClick('convert');
  else if (act === 'run-summarize') onStageClick('summarize');
  else if (act === 'run-archive') onStageClick('archive');
  else if (act === 'run-translate') onStageClick('translate');
  else if (act === 'toggle-failed') { S.failedOnly = !S.failedOnly; renderLibrary(); if (S.view !== 'dashboard') setView('dashboard'); }
  else if (act === 'goto-settings') setView('settings');
  else if (act === 'goto-compare') setView('compare');
  else if (act === 'export-all') exportAll();
  else if (act === 'open-first') {
    const list = papers();
    const target = list.find(hasSummary) || list[0];
    if (target) openReader(target.slug); else toast('清单是空的', 'warn');
  }
}

/* ---------- 主题 ---------- */
function applyTheme() {
  let theme = 'light';
  try { theme = localStorage.getItem('folio_theme') || (window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'); } catch (e) { /* 忽略 */ }
  document.documentElement.dataset.theme = theme;
}

function toggleTheme() {
  const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
  document.documentElement.dataset.theme = next;
  try { localStorage.setItem('folio_theme', next); } catch (e) { /* 忽略 */ }
}

/* ---------- 启动 ---------- */
(async function init() {
  applyTheme();
  try { await detectBackend(); }
  catch (e) {
    openModal({title:'本机服务连接失败', body:'<p class="src-help">' + esc(e.message) + '</p>',
      foot:[{label:'重新连接',kind:'primary',onClick:()=>location.reload()}]});
    return;
  }
  if (!S.demo) { setupDownloads(); studio.mount(); workspace.mount(); }
  setupModeUI();
  bindEvents();
  if (!S.demo) await refreshState();
  renderAll();
  if (!S.demo) await workspace.initialPage();
  if (S.state && S.state.busy) {
    try { S.job = await S.backend.job(); startJobWatch(); } catch (e) { /* 忽略 */ }
  }
  loadHealth();
  let seen = false;
  try { seen = !!localStorage.getItem(S.demo?'folio_demo_guide':'folio_onboard_seen_v3'); } catch (e) { seen = false; }
  if (!seen && (S.demo || !papers().length)) openOnboard();
})();
