/* Folio 界面逻辑：只做取值、渲染和发请求，所有阶段都在后端跑。 */

'use strict';

const STAGES = [
  { key: 'download', label: '下载', hint: '知网下载或手动放进 pdf/', num: '01' },
  { key: 'convert', label: '转 Markdown', hint: '还原版面与段落', num: '02' },
  { key: 'translate', label: '译中文', hint: '模型 + 术语表', num: '03' },
  { key: 'summarize', label: '摘要', hint: '结构化阅读笔记', num: '04' },
  { key: 'archive', label: '归档', hint: 'Zotero / Obsidian', num: '05' },
];
const STAGE_LABEL = Object.fromEntries(STAGES.map((s) => [s.key, s.label]));
const RUNNABLE = ['convert', 'translate', 'summarize', 'archive'];

const S = {
  papers: [],
  busy: false,
  topic: '',
  root: '',
  vault: '',
  keyOk: true,
  zotero: false,
  obsidian: true,
  model: '',
  endpoint: '',
  cnki: { databases: [], interval: 10, max_pages: 3 },
  databases: [],
  job: { running: false, name: '', lines: [], done: 0, total: 0, label: '', percent: 0 },
  cnkiLast: null,
  picked: new Set(),
  health: null,
  filter: '',
  failedOnly: false,
  selected: null,
  drawerTab: 'summary',
  loaded: false,
  lastRunning: false,
  gate: 'unknown',
  translateEnabled: false,
};

const $ = (id) => document.getElementById(id);

function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, (c) => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
  ));
}

/* ---------------- 提示 ---------------- */

function toast(message, kind) {
  const el = document.createElement('div');
  el.className = 'toast' + (kind ? ' ' + kind : '');
  el.textContent = message;
  $('toasts').appendChild(el);
  setTimeout(() => {
    el.style.transition = 'opacity .2s, transform .2s';
    el.style.opacity = '0';
    el.style.transform = 'translateY(4px)';
    setTimeout(() => el.remove(), 220);
  }, 3200);
}

/* ---------------- 请求 ---------------- */

async function loadState() {
  try {
    const data = await (await fetch('/api/state')).json();
    if (data.error) {
      $('nextTitle').textContent = '读不到状态';
      $('nextDesc').textContent = data.error;
      return;
    }
    S.papers = data.papers || [];
    S.busy = !!data.busy;
    S.topic = data.topic || '';
    S.root = data.root || '';
    S.vault = data.vault || '';
    S.keyOk = data.key_ok !== false;
    S.translateEnabled = !!data.translate_enabled;
    const translateStep = STAGES.find((s) => s.key === 'translate');
    if (translateStep) translateStep.hint = S.translateEnabled ? '模型 + 术语表' : '可选 · 默认跳过，省 token';
    S.zotero = !!data.zotero;
    S.obsidian = data.obsidian !== false;
    S.model = data.model || '';
    S.endpoint = data.endpoint || '';
    S.cnki = data.cnki || S.cnki;
    if (!S.dbTouched) S.databases = (S.cnki.databases || []).slice();
    S.loaded = true;
    document.title = S.topic ? 'Folio · ' + S.topic : 'Folio';
    renderHeader();
    renderNext();
    renderStages();
    renderTable();
    renderFooter();
    renderCnkiConfig();
    if (!$('onboard').hidden) renderOnboard();
    if (S.selected) renderDrawer();
  } catch (err) {
    $('nextTitle').textContent = '连不上本地服务';
    $('nextDesc').textContent = '确认终端里 folio ui 还在运行，然后刷新页面。';
  }
}

async function loadJob() {
  try {
    const data = await (await fetch('/api/job')).json();
    S.job = data;
    S.busy = !!data.running;
    renderJob();
    renderLog(data.lines || []);
    if (S.lastRunning && !S.busy) {
      loadState();
      loadCnkiLast();
      toast('任务结束', 'ok');
    }
    S.lastRunning = S.busy;
  } catch (err) { /* 下次轮询再试 */ }
}

async function loadCnkiLast() {
  try {
    const data = await (await fetch('/api/cnki/last')).json();
    S.cnkiLast = data && data.rows ? data : null;
    renderCnkiResult();
  } catch (err) { /* 忽略 */ }
}

async function act(path, body, okText) {
  try {
    const res = await fetch(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {}),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok || data.error) {
      toast(data.error || '请求失败', 'error');
      return false;
    }
    if (data.started === false) {
      toast('已有任务在跑，等它结束再试', 'warn');
      return false;
    }
    S.busy = true;
    S.lastRunning = true;
    renderJob();
    renderNext();
    if (okText) toast(okText, 'ok');
    loadJob();
    return true;
  } catch (err) {
    toast('请求没发出去：' + err.message, 'error');
    return false;
  }
}

/* 等当前任务跑完再发下一个，用于「整篇重跑」这种多段接力 */
async function runQueue(steps, label) {
  for (const step of steps) {
    const ok = await act(step.path, step.body, '');
    if (!ok) return;
    await waitIdle();
  }
  toast(label + '完成', 'ok');
  loadState();
}

function waitIdle() {
  return new Promise((resolve) => {
    const tick = async () => {
      const data = await (await fetch('/api/job')).json().catch(() => ({}));
      if (!data.running) return resolve();
      setTimeout(tick, 900);
    };
    setTimeout(tick, 700);
  });
}

/* ---------------- 顶部 ---------------- */

function renderHeader() {
  $('topic').textContent = S.topic || '未设置主题';
  $('root').textContent = S.root;
  $('root').title = S.root;

  const notice = $('notice');
  if (!S.keyOk) {
    notice.hidden = false;
    notice.innerHTML = '<b>翻译和摘要还缺可用的模型端点。</b>当前端点 <code>' + esc(S.endpoint || '未设置')
      + '</code> 需要 key：在 <code>.env</code> 填 <code>DEEPSEEK_API_KEY</code>，'
      + '或把 <code>config.toml</code> 的 <code>[deepseek] base_url</code> 指向你自己部署的 OpenAI 兼容服务，本机端点不用 key。';
  } else {
    notice.hidden = true;
  }
  renderJob();
}

function renderJob() {
  const running = !!S.job.running;
  const pill = $('jobPill');
  pill.classList.toggle('running', running);
  const text = running
    ? (S.job.total ? `${S.job.done}/${S.job.total} · ${S.job.name}` : S.job.name || '运行中')
    : '待命';
  $('jobPillText').textContent = text.length > 34 ? text.slice(0, 33) + '…' : text;
  $('jobstate').textContent = running ? '运行中' : '待命';
  $('jobstate').classList.toggle('running', running);

  const strip = $('runStrip');
  strip.hidden = !running;
  if (running) {
    $('runBar').style.width = (S.job.total ? Math.min(100, S.job.percent) : 8) + '%';
    const parts = [];
    if (S.job.total) parts.push(`${S.job.done}/${S.job.total}`);
    if (S.job.elapsed) parts.push(S.job.elapsed + 's');
    if (S.job.label) parts.push(S.job.label.slice(0, 26));
    $('runMeta').textContent = parts.join(' · ') || '准备中';
  }

  ['btn-run', 'btn-scan', 'btn-open-cnki', 'btn-collect'].forEach((id) => {
    const el = $(id);
    if (el) el.disabled = running;
  });
  updatePickButton();
  renderGate();
}

const GATE_COPY = {
  unknown: ['还没打开知网', '点 ① 在新标签页打开知网，登录后自己检索、勾选'],
  opened: ['知网已打开', '在那个标签页登录、检索、勾选文献，勾完回来点 ② 读取勾选'],
  collected: ['清单已读到', '核对一下条目，去掉不想要的，再点下面的「下载勾选」'],
};

function renderGate() {
  const box = $('cnkiGate');
  if (!box) return;
  const [title, desc] = GATE_COPY[S.gate] || GATE_COPY.unknown;
  box.dataset.state = S.gate === 'collected' ? 'ready' : (S.gate === 'opened' ? 'opened' : 'unknown');
  $('gateText').textContent = desc ? `${title} · ${desc}` : title;
  const open = $('stepOpen');
  const collect = $('stepCollect');
  if (open && collect) {
    open.classList.toggle('done', S.gate !== 'unknown');
    open.classList.toggle('active', S.gate === 'unknown');
    collect.classList.toggle('active', S.gate === 'opened');
    collect.classList.toggle('done', S.gate === 'collected');
  }
}

function renderFooter() {
  const parts = ['本机运行'];
  if (S.model) parts.push('模型 ' + S.model);
  if (S.endpoint) parts.push('端点 ' + S.endpoint);
  parts.push('论文文字只在本机与这个端点之间流动');
  $('footer').textContent = parts.join(' · ');
}

/* ---------------- 下一步 ---------------- */

function counts() {
  const total = S.papers.length;
  const out = {};
  for (const stage of STAGES) {
    const done = S.papers.filter((p) => p.marks[stage.key] === true).length;
    const failed = S.papers.filter((p) => p.marks[stage.key] === false).length;
    out[stage.key] = { done, failed, pending: total - done };
  }
  return out;
}

function pickNext(c) {
  for (const stage of RUNNABLE) {
    if (stage === 'translate' && !S.translateEnabled) continue;
    if (c[stage].pending > 0) return stage;
  }
  return null;
}

const NEXT_COPY = {
  convert: {
    title: (n) => `还有 ${n} 篇没转成 Markdown`,
    desc: '转换把 PDF 按版面还原成带页码标记的 Markdown，后面三步都靠它。',
    label: '开始转换',
  },
  translate: {
    title: (n) => `${n} 篇等着译成中文`,
    desc: '按术语表分块翻译，原文保留对照，中文另存一份。原文本来就是中文的会自动跳过。',
    label: '继续翻译',
  },
  summarize: {
    title: (n) => `${n} 篇还没生成摘要`,
    desc: '生成一句话结论、方法、主要结论和可引用观点，带页码。',
    label: '生成摘要',
  },
  archive: {
    title: (n) => `${n} 篇还没归档`,
    desc: '写进 Obsidian 笔记；Zotero 开着的话同时建条目和 PDF 附件。',
    label: '开始归档',
  },
};

function updateHeroStamp() {
  const num = $('heroNumValue');
  const label = $('heroNumLabel');
  const seal = $('heroSeal');
  if (!num || !label || !seal || !S.loaded) return;
  const total = S.papers.length;
  if (S.job.running) {
    num.textContent = String(total).padStart(2, '0');
    label.textContent = '篇 · 处理中';
    seal.hidden = true;
    return;
  }
  if (!total) {
    num.textContent = '00';
    label.textContent = '篇 · 等待放入';
    seal.hidden = true;
    return;
  }
  const c = counts();
  const next = pickNext(c);
  if (!next) {
    num.textContent = String(total).padStart(2, '0');
    label.textContent = '篇 · 全部归档';
    seal.hidden = false;
    return;
  }
  const archived = S.papers.filter((p) => (p.marks || {}).archive === true).length;
  num.textContent = String(archived).padStart(2, '0');
  label.textContent = '篇 · 已完成';
  seal.hidden = true;
}

function renderNext() {
  const title = $('nextTitle');
  const desc = $('nextDesc');
  const actions = $('nextActions');
  actions.innerHTML = '';
  if (!S.loaded) return;
  updateHeroStamp();

  if (S.job.running) {
    title.textContent = '正在运行：' + (S.job.name || '任务');
    desc.textContent = S.job.total
      ? `进度 ${S.job.done}/${S.job.total}，当前：${S.job.label || '准备中'}。跑完会自动刷新清单。`
      : '任务结束前按钮会置灰，进度和原因都写在右侧日志里。';
    return;
  }

  if (!S.papers.length) {
    title.textContent = '清单还是空的';
    desc.textContent = '两条路：右边点「打开知网」自己检索勾选，或者把已有的 PDF 放进 pdf/ 目录后点「扫描 PDF」。';
    actions.innerHTML = '<button class="btn primary" data-act="open-cnki" type="button">去开知网</button>'
      + '<button class="btn ghost" data-act="scan" type="button">扫描 PDF</button>';
    return;
  }

  const c = counts();
  const next = pickNext(c);
  if (!next) {
    title.textContent = '五段都走完了';
    desc.textContent = `${S.papers.length} 篇都有笔记，已写进 Obsidian`
      + (S.zotero ? ' 和 Zotero' : '') + '。要继续收新文献，右边随时可以打开知网勾选。';
    actions.innerHTML = '<button class="btn primary" data-act="run" type="button">再跑一遍全流程</button>'
      + `<button class="btn ghost" data-act="reveal-root" type="button">打开库目录</button>`;
    return;
  }

  const copy = NEXT_COPY[next];
  title.textContent = copy.title(c[next].pending);
  let text = copy.desc;
  const failedSlugs = S.papers.filter((p) => p.marks[next] === false).map((p) => p.slug);
  if (failedSlugs.length) text += ` 有 ${failedSlugs.length} 篇上次失败了，可以只重跑这些。`;
  if (next === 'archive' && !S.zotero && S.obsidian === false) text += ' Zotero 和 Obsidian 都没启用，归档这步会跳过。';
  else if (next === 'archive' && !S.zotero) text += ' Zotero 未启用，这次只写 Obsidian。';
  else if (next === 'archive' && S.obsidian === false) text += ' Obsidian 未启用，这次只写 Zotero。';
  desc.textContent = text;

  actions.innerHTML = `<button class="btn primary" data-act="${next}" type="button">${copy.label} <span class="arrow">→</span></button>`
    + (failedSlugs.length
      ? `<button class="btn ghost" data-act="retry-failed" data-stage="${next}" type="button">只重跑失败 ${failedSlugs.length} 篇</button>`
      : '');
}

/* ---------------- 五段流程 ---------------- */

function renderStages() {
  const c = counts();
  const total = S.papers.length;
  $('stages').innerHTML = STAGES.map((stage) => {
    const item = c[stage.key];
    const finished = total > 0 && item.done === total;
    const failed = item.failed > 0;
    const optional = stage.key === 'translate' && !S.translateEnabled && !finished;
    const width = total ? Math.round((item.done / total) * 100) : 0;
    const countText = total ? (optional ? `${item.done}/${total} · 可选` : `${item.done}/${total}`) : '—';
    const cls = finished ? ' done' : (failed ? ' failed' : '');
    const staticAttr = stage.key === 'download' ? ' data-static="true"' : '';
    const mark = finished ? '✓' : (failed ? '!' : (optional ? '–' : '·'));
    const runHint = stage.key === 'download' ? '' : '<span class="stage-go">运行 →</span>';
    return `<li class="stage${cls}" data-stage="${stage.key}"${staticAttr}>
      <div class="stage-top"><span class="stage-num">${stage.num}</span><span class="stage-mark">${mark}</span>${runHint}</div>
      <div class="stage-name">${stage.label}</div>
      <div class="stage-hint">${stage.hint}</div>
      <div class="stage-foot"><span class="stage-bar"><i style="width:${width}%"></i></span><span class="stage-count">${countText}</span></div>
    </li>`;
  }).join('');
}

/* ---------------- 文献清单 ---------------- */

function confBadge(value) {
  const map = { high: ['high', '高'], medium: ['medium', '中'], low: ['low', '低'] };
  const hit = map[String(value || '').toLowerCase()];
  if (!hit) return '<span class="badge">—</span>';
  return `<span class="badge ${hit[0]}">${hit[1]}</span>`;
}

function dots(marks) {
  return STAGES.map((stage) => {
    const value = marks[stage.key];
    const cls = value === true ? 'ok' : (value === false ? 'bad' : 'skip');
    const label = value === true ? '完成' : (value === false ? '失败' : '未开始');
    return `<span class="dot-st ${cls}" title="${stage.label}：${label}"></span>`;
  }).join('');
}

function lastStamp(paper) {
  const stamps = Object.values(paper.stages || {}).map((info) => info && info.at).filter(Boolean).sort();
  const value = stamps[stamps.length - 1];
  return value ? value.slice(5, 16) : '—';
}

function visiblePapers() {
  const keyword = S.filter.trim().toLowerCase();
  return S.papers.filter((p) => {
    if (S.failedOnly && !Object.values(p.marks || {}).some((m) => m === false)) return false;
    if (!keyword) return true;
    return [p.title, p.category, p.author].join(' ').toLowerCase().includes(keyword);
  });
}

function renderTable() {
  const papers = visiblePapers();
  const tbody = $('rows');
  tbody.innerHTML = papers.map((p, i) => {
    const selected = S.selected === p.slug ? ' selected' : '';
    const meta = [
      p.category ? `<span class="cat">${esc(p.category)}</span>` : '',
      p.author ? `<span>${esc(p.author)}</span>` : '',
      p.date ? `<span>${esc(p.date)}</span>` : '',
    ].filter(Boolean).join('<i>·</i>');
    const err = p.error ? `<span class="t-err">${esc(String(p.error).slice(0, 90))}</span>` : '';
    return `<div class="row${selected}" data-slug="${esc(p.slug)}">
      <span class="row-idx">${String(i + 1).padStart(2, '0')}</span>
      <div>
        <div class="row-title">${esc(p.title)}</div>
        ${meta ? `<div class="row-meta">${meta}</div>` : ''}
        ${err}
      </div>
      <span class="dots">${dots(p.marks || {})}</span>
      <span>${confBadge(p.confidence)}</span>
      <span class="row-time">${lastStamp(p)}</span>
    </div>`;
  }).join('');

  const empty = $('empty');
  empty.hidden = papers.length > 0;
  if (!papers.length) {
    if (S.papers.length) {
      empty.querySelector('strong').textContent = '没有匹配的文献';
      empty.querySelector('p').textContent = '换个关键词，或关掉「只看失败」。';
    } else {
      empty.querySelector('strong').textContent = '清单还是空的';
      empty.querySelector('p').innerHTML = '在右侧打开知网自己勾选，或把 PDF 放进 <code>pdf/</code> 后点「扫描 PDF」。';
    }
  }

  const failedCount = S.papers.filter((p) => Object.values(p.marks || {}).some((m) => m === false)).length;
  const failedBtn = $('btn-failed');
  failedBtn.hidden = !failedCount;
  failedBtn.textContent = `只看失败 ${failedCount}`;
  failedBtn.classList.toggle('primary', S.failedOnly);

  $('tableHint').textContent = S.papers.length
    ? `共 ${S.papers.length} 篇 · 点一行看细节与摘要`
    : '还没有登记文献';
}

/* ---------------- 日志 ---------------- */

function renderLog(lines) {
  const box = $('log');
  if (!lines.length) {
    box.innerHTML = '<p class="log-empty">还没有任务。点上面的按钮开始。</p>';
    return;
  }
  const atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
  box.innerHTML = lines.map((line) => {
    let cls = '';
    if (/^\[?(错误|失败)\]?/.test(line) || line.startsWith('   失败') || line.includes('[错误]')) cls = 'l-err';
    else if (/^(开始|登记|完成)/.test(line) || line.includes('✓')) cls = 'l-ok';
    else if (line.trim().startsWith('!') || /警告/.test(line)) cls = 'l-warn';
    return `<p class="${cls}">${esc(line)}</p>`;
  }).join('');
  if (atBottom) box.scrollTop = box.scrollHeight;
}

/* ---------------- 知网 ---------------- */

function renderCnkiConfig() {
  if ($('interval') && !$('interval').dataset.touched) $('interval').value = S.cnki.interval ?? 10;
  if ($('advSum')) $('advSum').textContent = S.cnki.driver ? `· ${S.cnki.driver}` : '';
}

function statusPill(row) {
  const map = {
    '成功': ['st-ok', '成功'],
    '失败': ['st-bad', '失败'],
    '待下载': ['st-ready', '待下载'],
    '跳过': ['st-skip', '跳过'],
  };
  const hit = map[row.status] || ['st-skip', row.status || '—'];
  const title = row.reason ? ` title="${esc(row.reason)}"` : '';
  return `<span class="st ${hit[0]}"${title}>${esc(hit[1])}</span>`;
}

function renderCnkiResult() {
  const box = $('cnkiResult');
  const last = S.cnkiLast;
  if (!last || !last.rows || !last.rows.length) {
    box.hidden = true;
    return;
  }
  const rows = last.rows;
  const checked = last.mode === 'checked';
  const head = `<div class="collected-head">
    <span>${checked ? '已读取' : '清单'}</span>
    <em>${rows.length} 篇${checked ? '' : ` · 符合 ${last.wanted || 0}`} · 已下 ${last.downloaded || 0}${last.dry_run ? ' · 预检' : ''}</em>
  </div>`;
  const list = rows.map((row) => {
    const picked = S.picked.has(row.title) ? ' checked' : '';
    const disabled = row.status === '成功' ? ' disabled' : '';
    const meta = [row.category, (row.author || '').split(';')[0], row.date].filter(Boolean).join(' · ');
    const reason = row.status === '失败' && row.reason
      ? `<small>${esc(String(row.reason).slice(0, 40))}</small>`
      : '';
    return `<li class="cnki-row">
      <input type="checkbox" data-title="${esc(row.title)}"${picked}${disabled} aria-label="选择 ${esc(row.title)}">
      <span class="pick-body"><span class="pick-title">${esc(row.title)}${reason}</span>${meta ? `<span class="pick-meta">${esc(meta)}</span>` : ''}</span>
      ${statusPill(row)}
    </li>`;
  }).join('');
  box.hidden = false;
  box.innerHTML = head + `<ul class="cnki-list">${list}</ul>`
    + `<div class="cnki-foot">
        <button class="btn primary block" id="btn-pick" type="button" disabled>下载勾选 0 篇 <span class="arrow">→</span></button>
        <p class="note">${checked ? '这些是你在知网里勾选的条目：去掉不想要的，再点上面下载' : '失败的可以勾起来重试'}${last.csv ? ` · 清单已存 <a href="#" data-reveal="${esc(last.csv)}">${esc(last.csv.split('/').pop())}</a>` : ''}</p>
      </div>`;
  updatePickButton();
}

function updatePickButton() {
  const button = $('btn-pick');
  if (!button) return;
  const n = S.picked.size;
  button.innerHTML = `下载勾选 ${n} 篇 <span class="arrow">→</span>`;
  button.disabled = !n || !!S.job.running;
}

/* ---------------- 设置 ---------------- */

let settingsLoaded = false;

function fillSettings(d) {  $('setPaths').textContent = `${d.config_path}　·　${d.env_path}`;
  $('setRoot').value = d.library_root || '';
  $('setTopic').value = d.topic || '';
  $('setBaseUrl').value = d.base_url || '';
  $('setModel').value = d.model || '';
  $('setApiKey').value = '';
  $('setApiKeyHint').textContent = d.has_api_key ? d.api_key_hint : '未填';
  $('setApiKey').placeholder = d.has_api_key ? '已保存，留空不改' : '粘贴你的 key';
  $('setZoteroOn').checked = !!d.zotero_enabled;
  $('setZoteroUser').value = d.zotero_user_id || '';
  $('setZoteroKey').value = '';
  $('setZoteroKeyHint').textContent = d.has_zotero_key ? d.zotero_key_hint : '未填';
  $('setZoteroKey').placeholder = d.has_zotero_key ? '已保存，留空不改' : '粘贴 Zotero key';
  $('setObsidianOn').checked = d.obsidian_enabled !== false;
  $('setVault').value = d.obsidian_vault || '';
  $('setVault').placeholder = d.detected_vault ? '检测到：' + d.detected_vault : '/Users/你/Documents/Obsidian';
  $('setObsRoot').value = d.obsidian_root || '';
  $('setTranslateOn').checked = !!d.translate_enabled;
  settingsLoaded = true;
}

async function openSettings(firstRun) {
  $('settings').hidden = false;
  $('setLead').textContent = firstRun
    ? '第一次用，先填模型 key（必需）和文献库目录，其余可以之后再补。'
    : '填完点保存，立刻生效。';
  $('setStatus').textContent = '';
  $('setStatus').className = 'set-status';
  try {
    const data = await (await fetch('/api/settings')).json();
    if (data.error) throw new Error(data.error);
    fillSettings(data);
    if (!data.has_api_key && firstRun) $('setApiKey').focus();
  } catch (err) {
    $('setStatus').textContent = '读不到设置：' + err.message;
    $('setStatus').className = 'set-status bad';
  }
}

function closeSettings() {
  $('settings').hidden = true;
}

async function saveSettings(detect) {
  const body = {
    library_root: $('setRoot').value.trim(),
    topic: $('setTopic').value.trim(),
    base_url: $('setBaseUrl').value.trim(),
    model: $('setModel').value.trim(),
    api_key: $('setApiKey').value.trim(),
    zotero_enabled: $('setZoteroOn').checked,
    zotero_user_id: $('setZoteroUser').value.trim(),
    zotero_key: $('setZoteroKey').value.trim(),
    obsidian_enabled: $('setObsidianOn').checked,
    obsidian_vault: $('setVault').value.trim(),
    obsidian_root: $('setObsRoot').value.trim(),
    translate_enabled: $('setTranslateOn').checked,
  };
  $('setSave').disabled = true;
  $('setDetect').disabled = true;
  $('setStatus').textContent = '保存中…';
  $('setStatus').className = 'set-status';
  try {
    const res = await fetch('/api/settings', { method: 'POST', body: JSON.stringify(body) });
    const data = await res.json().catch(() => ({}));
    if (!res.ok || data.error) throw new Error(data.error || '保存失败');
    fillSettings(data.settings);
    $('setStatus').textContent = (data.saved || []).length
      ? '已保存：' + data.saved.join('、')
      : '没有改动';
    $('setStatus').className = 'set-status ok';
    await loadState();
    if (detect) {
      await runHealth();
      const bad = ((S.health || {}).items || []).filter((i) => i.status === 'bad' || i.status === 'warn');
      if (bad.length) {
        $('setStatus').textContent = '还差：' + bad.map((i) => `${i.label}（${i.detail}）`).join('；');
        $('setStatus').className = 'set-status bad';
      } else {
        $('setStatus').textContent = '全部检查通过';
        $('setStatus').className = 'set-status ok';
      }
    } else {
      toast('设置已保存', 'ok');
    }
  } catch (err) {
    $('setStatus').textContent = err.message;
    $('setStatus').className = 'set-status bad';
  } finally {
    $('setSave').disabled = false;
    $('setDetect').disabled = false;
  }
}

/* ---------------- 体检 ---------------- */

async function runHealth() {
  const list = $('health');
  list.innerHTML = '<li class="health-empty">正在检查…</li>';
  try {
    const data = await (await fetch('/api/health')).json();
    if (data.error) throw new Error(data.error);
    S.health = data;
    list.innerHTML = (data.items || []).map((item) => {
      const cls = item.status === 'ok' ? '' : (item.status === 'warn' ? ' warn' : (item.status === 'off' ? ' off' : ' bad'));
      return `<li class="chip${cls}" title="${esc(item.detail)}"><i></i>${esc(item.label)}</li>`;
    }).join('');
  } catch (err) {
    list.innerHTML = `<li class="health-empty">体检失败：${esc(err.message)}</li>`;
  }
}

/* ---------------- 抽屉 ---------------- */

function currentPaper() {
  return S.papers.find((p) => p.slug === S.selected) || null;
}

function openDrawer(slug) {
  S.selected = slug;
  S.drawerTab = 'summary';
  $('drawer').hidden = false;
  document.body.style.overflow = 'hidden';
  document.querySelectorAll('#rows .row').forEach((row) => {
    row.classList.toggle('selected', row.dataset.slug === slug);
  });
  renderDrawer();
  loadDrawerText();
}

function closeDrawer() {
  S.selected = null;
  $('drawer').hidden = true;
  document.body.style.overflow = '';
  document.querySelectorAll('#rows .row').forEach((row) => row.classList.remove('selected'));
}

function renderDrawer() {
  const paper = currentPaper();
  if (!paper) return closeDrawer();
  $('dwTitle').textContent = paper.title;

  const meta = [
    paper.category,
    paper.author,
    paper.source,
    paper.date,
  ].filter(Boolean).map((x) => `<span>${esc(x)}</span>`).join('');
  const pdf = paper.pdf_path
    ? `<a href="#" class="mono" data-reveal="${esc(paper.pdf_path)}" title="${esc(paper.pdf_path)}">打开 PDF</a>`
    : '<span class="mono">没有 PDF 记录</span>';
  $('dwMeta').innerHTML = meta + pdf;

  $('dwStages').innerHTML = STAGES.map((stage, i) => {
    const info = (paper.stages || {})[stage.key] || {};
    const ok = info.ok === true;
    const bad = info.ok === false;
    const cls = ok ? ' ok' : (bad ? ' bad' : '');
    const lines = [];
    if (info.at) lines.push(`<small>${esc(info.at.slice(5, 16))}</small>`);
    if (info.error) lines.push(`<small class="err">${esc(info.error)}</small>`);
    if (info.reason) lines.push(`<small>${esc(info.reason)}</small>`);
    if (info.pages) lines.push(`<small>${info.pages} 页</small>`);
    if (info.chunks) lines.push(`<small>${info.chunks} 块</small>`);
    if ((info.warnings || []).length) {
      lines.push(`<small class="warnline">${esc(info.warnings[0])}${info.warnings.length > 1 ? ` 等 ${info.warnings.length} 条` : ''}</small>`);
    }
    if (info.artifact) {
      lines.push(`<small class="dw-path">${esc(String(info.artifact).split('/').slice(-2).join('/'))}</small>`);
    }
    if (info.note) lines.push(`<small class="dw-path">${esc(String(info.note).split('/').slice(-2).join('/'))}</small>`);
    if (!info.at && !bad) lines.push('<small>还没跑</small>');

    const acts = [];
    if (info.artifact) {
      acts.push(`<button class="btn ghost xsmall" data-reveal="${esc(info.artifact)}" type="button">定位</button>`);
    }
    if (RUNNABLE.includes(stage.key)) {
      acts.push(`<button class="btn ghost xsmall" data-act="rerun" data-stage="${stage.key}" type="button">${info.at ? '重跑' : '跑这段'}</button>`);
    }
    return `<li class="dw-stage${cls}">
      <span class="num">${ok ? '✓' : stage.num}</span>
      <span class="dw-stage-main"><b>${stage.label}</b>${lines.join('')}</span>
      <span class="dw-stage-acts">${acts.join('')}</span>
    </li>`;
  }).join('');

  const next = RUNNABLE.find((key) => (paper.marks || {})[key] !== true);
  $('dwNext').textContent = next ? `跑「${STAGE_LABEL[next]}」` : '全部已完成';
  $('dwNext').disabled = !next;

  document.querySelectorAll('#dwTabs .tab').forEach((tab) => {
    tab.classList.toggle('active', tab.dataset.tab === S.drawerTab);
  });
}

async function loadDrawerText() {
  const paper = currentPaper();
  if (!paper) return;
  const box = $('dwText');
  box.innerHTML = '<p class="muted">正在读取…</p>';
  const type = S.drawerTab;
  try {
    const res = await fetch(`/api/file?slug=${encodeURIComponent(paper.slug)}&type=${type}`);
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      const names = { summary: '摘要', md: 'Markdown 原文', zh: '中文译文' };
      box.innerHTML = `<p class="muted">${esc(data.error || `这篇还没有${names[type]}`)}</p>`;
      return;
    }
    const text = await res.text();
    const clipped = text.length > 120000;
    box.innerHTML = renderMarkdown(clipped ? text.slice(0, 120000) : text)
      + (clipped ? '<p class="muted">文件太长，只显示前 12 万字，完整内容用「定位」打开原文件。</p>' : '');
  } catch (err) {
    box.innerHTML = `<p class="muted">读取失败：${esc(err.message)}</p>`;
  }
}

function inlineMd(text) {
  return esc(text)
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/`([^`]+)`/g, '<code>$1</code>');
}

function renderMarkdown(raw) {
  let text = raw.replace(/^\uFEFF/, '');
  text = text.replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n?/, '');
  const lines = text.split(/\r?\n/);
  let html = '';
  let inList = false;
  let inCode = false;
  let buffer = [];
  const closeList = () => { if (inList) { html += '</ul>'; inList = false; } };

  for (const line of lines) {
    if (inCode) {
      if (/^```/.test(line.trim())) {
        html += '<pre><code>' + esc(buffer.join('\n')) + '</code></pre>';
        buffer = [];
        inCode = false;
      } else {
        buffer.push(line);
      }
      continue;
    }
    if (/^```/.test(line.trim())) { closeList(); inCode = true; continue; }
    const t = line.trim();
    if (!t) { closeList(); continue; }
    if (/^#{1,4}\s+/.test(t)) {
      closeList();
      const level = Math.min(t.match(/^#+/)[0].length, 4);
      html += `<h${level}>${inlineMd(t.replace(/^#{1,4}\s+/, ''))}</h${level}>`;
      continue;
    }
    if (/^(-{3,}|\*{3,})$/.test(t)) { closeList(); html += '<hr>'; continue; }
    if (/^[-*+]\s+/.test(t)) {
      if (!inList) { html += '<ul>'; inList = true; }
      html += `<li>${inlineMd(t.replace(/^[-*+]\s+/, ''))}</li>`;
      continue;
    }
    closeList();
    if (/^>\s?/.test(t)) {
      html += `<blockquote>${inlineMd(t.replace(/^>\s?/, ''))}</blockquote>`;
      continue;
    }
    html += `<p>${inlineMd(t)}</p>`;
  }
  closeList();
  if (inCode && buffer.length) html += '<pre><code>' + esc(buffer.join('\n')) + '</code></pre>';
  return html || '<p class="muted">这个文件是空的。</p>';
}

/* ---------------- 使用指南 ---------------- */

const GUIDE = [
  {
    title: '是什么 · 面向谁',
    html: `<h4>把一篇论文从「下到」到「读懂」，收进一个本机工具</h4>
      <p>Folio（对开本）是一个跑在你自己电脑上的学术文献工作台：在知网勾几篇论文，它自动下载 PDF、还原成 Markdown、生成带页码的结构化摘要，再归档进 Zotero 和 Obsidian。</p>
      <div class="guide-flow">
        <span>① 下载</span><i>→</i><span>② 转 Markdown</span><i>→</i><span>③ 译中文</span><i>→</i><span>④ 摘要</span><i>→</i><span>⑤ 归档</span>
      </div>
      <p style="margin-top:14px"><b>它解决的四个痛点：</b></p>
      <table class="guide-table">
        <tr><td>下 PDF 要来回切浏览器，一篇篇点详情页</td><td>在知网自己勾选，回来点一下，逐篇下载并登记清单</td></tr>
        <tr><td>PDF 读得慢，扫描件搜不到，重点散在几十页里</td><td>还原成带页码的 Markdown，扫描件自动 OCR，摘要带页码出处</td></tr>
        <tr><td>读完就忘，笔记和文献库各管各的</td><td>摘要直接写成 Obsidian 笔记，PDF 挂到 Zotero 条目下</td></tr>
        <tr><td>英文文献读得慢，整篇翻译又费钱</td><td>按术语表分块翻译（可选），默认只生成中文摘要</td></tr>
      </table>
      <p style="margin-top:14px"><b>面向谁：</b>要批量读文献的研究生、青年学者、课题组，以及写文献综述、开题报告、系统综述的人。</p>
      <div class="guide-box"><b>典型场景：</b>开题前在知网检索几十篇，勾选后交给 Folio 跑完；第二天在 Obsidian 里按主题翻摘要，用 Zotero 管引文。<br><b>数据边界：</b>文件和产物全部留在本机的文献库目录。只有翻译和摘要会把论文文字发给你配置的模型服务（默认 DeepSeek，也可以换成本机 Ollama），其余步骤不联网。</div>`,
  },
  {
    title: '功能 · 使用路径',
    html: `<h4>五步路径，一条流水线走完</h4>
      <ol class="guide-list">
        <li><b>1</b><span><b>取文献：</b>知网勾选下载，或把自己的 PDF 放进 <code>pdf/</code> 后扫描。</span></li>
        <li><b>2</b><span><b>转 Markdown：</b>按版面还原成带页码标记的 Markdown，扫描件走 OCR。</span></li>
        <li><b>3</b><span><b>译中文（可选）：</b>按术语表分块翻译，原文保留对照；中文原文自动跳过。</span></li>
        <li><b>4</b><span><b>摘要：</b>一句话结论、研究问题、方法、结论、可引用观点，全部带页码。</span></li>
        <li><b>5</b><span><b>归档：</b>写 Obsidian 笔记；Zotero 建条目并上传 PDF 附件。</span></li>
      </ol>
      <p style="margin-top:14px"><b>完整功能清单：</b></p>
      <table class="guide-table">
        <tr><td>知网取文献</td><td>新标签页打开知网，你自己登录、检索、勾选；程序只读勾中的那几篇并逐篇下载；付费 / 无入口 / 验证会写明原因并继续下一篇</td></tr>
        <tr><td>扫描本地 PDF</td><td>放进 <code>{库}/pdf/{分类}/</code>，文件名「题名_作者.pdf」自动拆出题名与作者</td></tr>
        <tr><td>转换与 OCR</td><td>PDF → 带页码标记的 Markdown；扫描件自动识别文字</td></tr>
        <tr><td>翻译</td><td>术语表 + 分块翻译，原文与中文对照，可关（省 token）</td></tr>
        <tr><td>结构化摘要</td><td>结论 / 研究问题 / 方法 / 可引用观点，带页码与置信度</td></tr>
        <tr><td>归档</td><td>Obsidian 按「{主题}/{分类}」归档，笔记名 = 题名_第一作者；Zotero 建条目、附 PDF，多作者自动拆开</td></tr>
        <tr><td>断点续跑</td><td>五段可单独跑；单篇失败不卡整批，可以只重跑失败篇目</td></tr>
        <tr><td>界面与命令</td><td>本地网页界面 + CLI（<code>folio run / scan / convert / summarize / archive / cnki / doctor</code>）+ 本地 API</td></tr>
      </table>`,
  },
  {
    title: '先配一次',
    html: `<h4>设置 + 模型端点，各配一次</h4>
      <p>点右上角「设置」填完保存就生效，至少要有模型 key 和文献库目录：</p>
      <table class="guide-table">
        <tr><td>文献库目录</td><td>PDF、中间产物、笔记都从这里长出来</td></tr>
        <tr><td>主题名</td><td>这批文献的主题，会成为 Zotero 父分类和 Obsidian 文件夹</td></tr>
      </table>
      <p style="margin-top:14px">模型端点也是你自己的，二选一：</p>
      <div class="guide-code"># A. 用官方 DeepSeek：在设置里填 key
<em>DEEPSEEK_API_KEY=sk-...</em>

# B. 用自己部署的 OpenAI 兼容服务（Ollama / vLLM / one-api）
[deepseek]
base_url = "http://127.0.0.1:11434/v1"
model    = "qwen2.5:7b"
api_key  = ""                             <em># 本机端点不用 key</em></div>
      <p class="muted">配完点「保存并体检」，右侧环境一排胶囊会告诉你每一项通没通。</p>`,
  },
  {
    title: '取文献',
    html: `<h4>知网这条路：你勾，它下</h4>
      <ol class="guide-list">
        <li><b>A</b><span><b>打开知网：</b>点「① 打开知网」，程序会在浏览器里新开一个知网标签页，你正在看的页面不受影响。</span></li>
        <li><b>B</b><span><b>自己检索勾选：</b>在那个标签页登录、检索、翻页、在文献前面的小方框里打勾。程序不会自动检索，也不会自动翻页。</span></li>
        <li><b>C</b><span><b>读回来再下载：</b>回到 Folio 点「② 读取勾选」，清单里就是刚勾中的那几篇；去掉不想要的，点「下载勾选」开始逐篇下载。</span></li>
      </ol>
      <p>不想用界面也行：<code>folio cnki --open</code> 开首页，勾完 <code>folio cnki --checked</code> 读清单并下载。</p>
      <div class="guide-box"><b>自己的 PDF：</b>把文件放进 <code>{库}/pdf/{分类}/</code>，点「扫描 PDF」。文件名写成 <code>题名_作者.pdf</code>，题名和作者会被自动拆出来。</div>
      <div class="guide-box"><b>被挡住是正常的：</b>付费墙、没有 PDF 入口、知网安全验证都会写进清单的「状态」和原因里，鼠标停在标签上能看到。遇到验证就去浏览器窗口里手动过一次，再把下载间隔调大。</div>`,
  },
  {
    title: '怎么读界面',
    html: `<h4>四块区域，各管一件事</h4>
      <ol class="guide-list">
        <li><b>1</b><span><b>下一步：</b>顶部大卡片，程序自己算出现在该做什么；有失败篇目时，可以只重跑失败的那些。</span></li>
        <li><b>2</b><span><b>五段流程：</b>一排五段进度轨，每段显示完成数与进度线，点一段单独跑；已完成的会跳过。</span></li>
        <li><b>3</b><span><b>文献清单：</b>五个小方块是五段状态（实心 = 完成，红色 = 失败，虚线 = 未开始）；点任意一行打开右侧详情——每段的时间、失败原因、页数、产物路径都在，还能就地重跑单段或整篇强制重跑。</span></li>
        <li><b>4</b><span><b>右侧：</b>知网取文献（两步走：打开 → 读取勾选）、运行日志、底部一排环境状态。</span></li>
        <li><b>5</b><span><b>右上角：</b>深浅色切换、五步清单、设置、使用指南。主题会记住，默认跟随系统。</span></li>
      </ol>
      <p class="muted">同一时间只跑一个任务，运行期间按钮会置灰。</p>`,
  },
  {
    title: '命令行 · 接入 App',
    html: `<h4>界面本身就是个本地 API</h4>
      <p>默认只监听 <code>127.0.0.1:8788</code>，只有本机能访问。要让手机 App 或局域网里的设备连过来，把监听地址放开：</p>
      <div class="guide-code">uv run folio ui --host 0.0.0.0 --port 8787

<em># 或者写死在 config.toml
[ui]
host = "0.0.0.0"
port = 8787</em></div>
      <p>同一个 Wi-Fi 下，手机打开 <code>http://电脑的局域网IP:8787/</code> 就能用界面；App 直接调同源接口：<code>GET /api/state</code>、<code>GET /api/job</code>、<code>GET /api/health</code>、<code>POST /api/run</code>、<code>POST /api/cnki</code>、<code>GET /api/note?slug=</code>。</p>
      <div class="guide-code"><em># 命令行也能单独跑任意一段
uv run folio scan
uv run folio convert
uv run folio summarize
uv run folio archive
uv run folio doctor</em></div>
      <div class="guide-box"><b>注意：</b>这个端口没有账号鉴权，只在家里 / 办公室这种可信网络里开，不要把端口映射到公网。</div>`,
  },
  {
    title: '卡住看这里',
    html: `<h4>五个最常见的卡点</h4>
      <table class="guide-table">
        <tr><td>知网出现安全验证</td><td>在那个浏览器窗口里手动过验证再重跑；把「下载间隔」调到 15 秒以上，别连续猛拉。</td></tr>
        <tr><td>报「需要 API key」或 401</td><td>用官方端点就在设置里填 key；用自建端点就改 <code>[deepseek] base_url</code> 和 <code>model</code>，本机端点不用 key。</td></tr>
        <tr><td>Zotero 没反应</td><td>在设置里勾上「归档时创建条目并上传 PDF」，填 <code>Zotero User ID</code> 和 <code>API Key</code>。Obsidian 不受影响。</td></tr>
        <tr><td>转换结果有点乱</td><td>扫描件会走 OCR，公式和复杂表格本来就难还原，摘要会标「低」置信度，回原文核对即可。</td></tr>
        <tr><td>不知道哪一步坏了</td><td>点那一行看详情，每段的失败原因、产物路径都在；不放心就点右侧「重新体检」。</td></tr>
      </table>
      <div class="guide-box"><b>别忘了回头：</b>顶部「使用指南」按钮随时能再打开这个窗口。</div>`,
  },
];

const GUIDE_KEY = 'folio.guide.seen.v1';
let guideIndex = 0;

function renderGuide() {
  $('guideSteps').innerHTML = GUIDE.map((item, i) => {
    const cls = i === guideIndex ? 'active' : (i < guideIndex ? 'seen' : '');
    return `<li class="${cls}" data-i="${i}"><i>${i < guideIndex ? '✓' : i + 1}</i>${esc(item.title)}</li>`;
  }).join('');
  $('guideBody').innerHTML = GUIDE[guideIndex].html;
  $('guideBody').scrollTop = 0;
  $('guidePrev').disabled = guideIndex === 0;
  $('guideNext').textContent = guideIndex === GUIDE.length - 1 ? '开始使用' : '下一步';
  $('guideSteps').querySelectorAll('li').forEach((li) => {
    li.addEventListener('click', () => { guideIndex = Number(li.dataset.i); renderGuide(); });
  });
}

function openGuide() {
  guideIndex = 0;
  renderGuide();
  $('guide').hidden = false;
  document.body.style.overflow = 'hidden';
}

function closeGuide() {
  $('guide').hidden = true;
  document.body.style.overflow = '';
  try { localStorage.setItem(GUIDE_KEY, '1'); } catch (err) { /* 隐私模式忽略 */ }
}

function stepGuide(delta) {
  const next = guideIndex + delta;
  if (next < 0) return;
  if (next >= GUIDE.length) return closeGuide();
  guideIndex = next;
  renderGuide();
}

/* ---------------- 第一次使用的五步引导 ---------------- */

const ONBOARD_KEY = 'folio.onboard.seen.v1';

/* 每一步都可以就地动手：按钮直接把对应动作跑起来，打勾来自真实状态而不是点过就算 */
const ONBOARD = [
  {
    title: '填好自己的 key 和文献库',
    desc: '模型 key 是必填的（摘要那一步要用）；Zotero key、Obsidian vault 可以之后再补。',
    button: '打开设置',
    run: () => openSettings(true),
    done: () => S.loaded && S.keyOk && !!S.root,
  },
  {
    title: '在知网里自己检索、勾选',
    desc: '点「打开知网」会新开一个标签页，不动你正在看的页面。登录后自己检索、翻页，在文献前面的方框里打勾。',
    button: '打开知网',
    run: () => openCnki(),
    done: () => !!S.cnkiLast && S.cnkiLast.mode === 'checked' && (S.cnkiLast.rows || []).length > 0,
  },
  {
    title: '回来读取勾选，开始下载',
    desc: '点「读取勾选」把那一页勾中的文献读进清单；确认后点「下载勾选」，程序逐篇打开详情页点 PDF 下载。',
    button: '读取勾选',
    run: () => collectCnki(),
    done: () => stageCount('download') > 0,
  },
  {
    title: '转 Markdown、生成摘要',
    desc: '点「跑全流程」：转换、摘要、归档依次跑。单篇失败只记原因，不会卡住整批。',
    button: '跑全流程',
    run: () => act('/api/run', {}, '全流程已开始'),
    done: () => stageCount('summarize') > 0,
  },
  {
    title: '去 Obsidian / Zotero 看笔记',
    desc: '摘要会写成 Obsidian 笔记，PDF 挂到 Zotero 条目下。以后每收一篇都走同样这五步。',
    button: '打开库目录',
    run: () => revealPath(S.root),
    done: () => stageCount('archive') > 0,
  },
];

function stageCount(key) {
  return S.papers.filter((paper) => (paper.marks || {})[key] === true).length;
}

function revealPath(path) {
  if (!path) return toast('还没有库目录', 'warn');
  fetch('/api/reveal', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ path }),
  }).then(async (res) => {
    if (!res.ok) toast('打不开：' + ((await res.json().catch(() => ({}))).error || res.status), 'error');
  });
}

function onboardDone(item) {
  try {
    return !!item.done();
  } catch (err) {
    return false;
  }
}

function renderOnboard() {
  const list = $('obList');
  if (!list) return;
  let done = 0;
  list.innerHTML = ONBOARD.map((item, i) => {
    const ok = onboardDone(item);
    if (ok) done += 1;
    return `<li class="ob-item${ok ? ' done' : ''}" data-i="${i}">
      <span class="ob-mark">${ok ? '✓' : i + 1}</span>
      <span class="ob-text"><b>${esc(item.title)}</b><span>${esc(item.desc)}</span></span>
      <button class="btn ghost sm" data-ob-act="${i}" type="button">${esc(item.button)}</button>
    </li>`;
  }).join('');
  $('obProgress').textContent = `${done} / ${ONBOARD.length}`;
  $('obFill').style.width = (done / ONBOARD.length * 100) + '%';
  const next = ONBOARD.findIndex((item) => !onboardDone(item));
  $('obStart').textContent = next < 0 ? '五步都跑过了，收工' : `开始第 ${next + 1} 步`;
  $('obStart').disabled = false;
}

function openOnboard() {
  $('onboard').hidden = false;
  document.body.style.overflow = 'hidden';
  renderOnboard();
}

function closeOnboard() {
  $('onboard').hidden = true;
  document.body.style.overflow = '';
  try { localStorage.setItem(ONBOARD_KEY, '1'); } catch (err) { /* 隐私模式忽略 */ }
}

function onboardNext() {
  const index = ONBOARD.findIndex((item) => !onboardDone(item));
  if (index < 0) return closeOnboard();
  closeOnboard();
  ONBOARD[index].run();
  toast(`第 ${index + 1} 步：${ONBOARD[index].title}`, 'ok');
}

/* ---------------- 主题 ---------------- */

function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  try { localStorage.setItem('folio.theme', theme); } catch (err) { /* 忽略 */ }
}

/* ---------------- 绑定 ---------------- */

document.addEventListener('click', (event) => {
  const reveal = event.target.closest('[data-reveal]');
  if (reveal) {
    event.preventDefault();
    const path = reveal.dataset.reveal;
    if (!path) return toast('这个产物还没有路径', 'warn');
    fetch('/api/reveal', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path }),
    }).then(async (res) => {
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        toast(data.error || '打不开', 'error');
      }
    });
    return;
  }

  const pick = event.target.closest('#btn-pick');
  if (pick) {
    const titles = Array.from(S.picked);
    if (!titles.length) return toast('先勾选要下载的条目', 'warn');
    const interval = Number($('interval').value) || 10;
    act('/api/cnki/pick', { titles, interval }, `开始下载 ${titles.length} 篇`).then((ok) => {
      if (ok) { S.picked.clear(); renderCnkiResult(); }
    });
    return;
  }

  const action = event.target.closest('[data-act]');
  if (action) {
    const kind = action.dataset.act;
    const stage = action.dataset.stage;
    if (kind === 'open-cnki') return openCnki();
    if (kind === 'scan') return act('/api/scan', {}, '正在扫描 pdf/ 目录');
    if (kind === 'run') return act('/api/run', {}, '全流程已开始');
    if (kind === 'reveal-root') {
      const path = S.root || '';
      if (!path) return toast('不知道文献库在哪', 'warn');
      fetch('/api/reveal', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path }),
      }).then(async (res) => {
        if (!res.ok) {
          const data = await res.json().catch(() => ({}));
          toast(data.error || '打不开', 'error');
        }
      });
      return;
    }
    if (kind === 'stage') return act('/api/' + stage, {}, '已开始，日志会实时滚动');
    if (kind === 'retry-failed') {
      const slugs = S.papers.filter((p) => p.marks[stage] === false).map((p) => p.slug);
      if (!slugs.length) return toast('这个阶段没有失败篇目', 'warn');
      return act('/api/' + stage, { slugs, force: true }, `重跑失败的 ${slugs.length} 篇`);
    }
    if (kind === 'rerun' && S.selected) {
      return act('/api/' + stage, { slugs: [S.selected], force: true }, '已开始重跑这一段');
    }
  }

  const row = event.target.closest('#rows .row');
  if (row) return openDrawer(row.dataset.slug);

  const stageRow = event.target.closest('.stage');
  if (stageRow && stageRow.dataset.static !== 'true') {
    return act('/api/' + stageRow.dataset.stage, {}, '已开始，日志会实时滚动');
  }

  const tab = event.target.closest('#dwTabs .tab');
  if (tab) {
    S.drawerTab = tab.dataset.tab;
    renderDrawer();
    return loadDrawerText();
  }

  if (event.target.closest('[data-close]')) return closeDrawer();
});

$('btn-run').addEventListener('click', () => act('/api/run', {}, '全流程已开始'));
$('btn-scan').addEventListener('click', () => act('/api/scan', {}, '正在扫描 pdf/ 目录'));
$('btn-failed').addEventListener('click', () => {
  S.failedOnly = !S.failedOnly;
  renderTable();
});

$('btn-open-cnki').addEventListener('click', openCnki);
$('btn-collect').addEventListener('click', collectCnki);

async function openCnki() {
  toast('正在新标签页打开知网…');
  try {
    const res = await fetch('/api/cnki/open', { method: 'POST', body: '{}' });
    const data = await res.json().catch(() => ({}));
    if (!res.ok || data.error) return toast(data.error || '打不开浏览器', 'error');
    S.gate = 'opened';
    renderGate();
    toast('已用' + (data.label || '浏览器') + '新开一个知网标签：去登录、检索、勾选，勾完回来点 ②', 'ok');
  } catch (err) {
    toast('打不开浏览器：' + err.message, 'error');
  }
}

async function collectCnki() {
  toast('正在读那个知网标签页里打勾的条目…');
  try {
    const res = await fetch('/api/cnki/collect', { method: 'POST', body: '{}' });
    const data = await res.json().catch(() => ({}));
    if (!res.ok || data.error) {
      S.gate = 'opened';
      renderGate();
      return toast(data.error || '读不到勾选条目', 'error');
    }
    S.cnkiLast = data;
    S.picked = new Set((data.rows || []).map((row) => row.title));
    renderCnkiResult();
    if (!data.rows || !data.rows.length) {
      S.gate = 'opened';
      renderGate();
      return toast(data.note || '这一页没有勾选任何条目', 'warn');
    }
    S.gate = 'collected';
    renderGate();
    toast(`读到 ${data.rows.length} 篇勾选条目`, 'ok');
  } catch (err) {
    toast('读取失败：' + err.message, 'error');
  }
}

$('btn-preflight').addEventListener('click', async () => {
  toast('正在检查浏览器通道…');
  try {
    const data = await (await fetch('/api/cnki/preflight', { method: 'POST', body: '{}' })).json();
    const channel = data.label ? data.label + '｜' : '';
    if (data.safari === 'bad') return toast(channel + (data.note || '通道不可用，检查设置'), 'error');
    const login = { in: '已登录知网', out: '未登录知网', unknown: '登录状态未知' }[data.login] || '';
    toast(channel + ([login, data.note].filter(Boolean).join(' · ') || '通道可用'), data.login === 'out' ? 'warn' : 'ok');
  } catch (err) {
    toast('检查失败：' + err.message, 'error');
  }
});

$('interval').addEventListener('input', (e) => { e.target.dataset.touched = '1'; });
$('filter').addEventListener('input', (e) => { S.filter = e.target.value; renderTable(); });
$('btn-health').addEventListener('click', runHealth);
$('btn-theme').addEventListener('click', () => {
  applyTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark');
});
$('btn-guide').addEventListener('click', openGuide);
$('guideClose').addEventListener('click', closeGuide);
$('guideSkip').addEventListener('click', closeGuide);
$('guidePrev').addEventListener('click', () => stepGuide(-1));
$('guideNext').addEventListener('click', () => stepGuide(1));
document.querySelectorAll('#guide [data-close]').forEach((el) => el.addEventListener('click', closeGuide));

$('btn-onboard').addEventListener('click', openOnboard);
$('obClose').addEventListener('click', closeOnboard);
$('obLater').addEventListener('click', closeOnboard);
$('obStart').addEventListener('click', onboardNext);
document.querySelectorAll('#onboard [data-ob-close]').forEach((el) => el.addEventListener('click', closeOnboard));
$('obList').addEventListener('click', (event) => {
  const button = event.target.closest('[data-ob-act]');
  if (!button) return;
  const item = ONBOARD[Number(button.dataset.obAct)];
  if (!item) return;
  closeOnboard();
  item.run();
  toast('引导里的操作已开始，做完回来看清单打勾', 'ok');
});

document.addEventListener('change', (event) => {
  const box = event.target.closest('.cnki-row input[type="checkbox"]');
  if (!box) return;
  const title = box.dataset.title;
  if (box.checked) S.picked.add(title);
  else S.picked.delete(title);
  updatePickButton();
});

$('dwNext').addEventListener('click', () => {
  const paper = currentPaper();
  if (!paper) return;
  const next = RUNNABLE.find((key) => (paper.marks || {})[key] !== true);
  if (!next) return;
  act('/api/' + next, { slugs: [paper.slug] }, `开始${STAGE_LABEL[next]}`);
});

$('dwForce').addEventListener('click', () => {
  const paper = currentPaper();
  if (!paper) return;
  if (!confirm('整篇强制重跑会覆盖这篇的 Markdown、译文、摘要与笔记，继续？')) return;
  const steps = RUNNABLE.map((key) => ({ path: '/api/' + key, body: { slugs: [paper.slug], force: true } }));
  runQueue(steps, '整篇重跑');
});

$('btn-settings').addEventListener('click', () => openSettings(false));
$('setClose').addEventListener('click', closeSettings);
$('setSave').addEventListener('click', () => saveSettings(false));
$('setDetect').addEventListener('click', () => saveSettings(true));
document.querySelectorAll('#settings [data-close]').forEach((el) => el.addEventListener('click', closeSettings));

document.addEventListener('keydown', (e) => {
  if (!$('settings').hidden) {
    if (e.key === 'Escape') return closeSettings();
    return;
  }
  if (!$('drawer').hidden) {
    if (e.key === 'Escape') return closeDrawer();
    return;
  }
  if (!$('onboard').hidden) {
    if (e.key === 'Escape') return closeOnboard();
    return;
  }
  if ($('guide').hidden) return;
  if (e.key === 'Escape') return closeGuide();
  if (e.key === 'ArrowRight') return stepGuide(1);
  if (e.key === 'ArrowLeft') return stepGuide(-1);
});

/* ---------------- 启动 ---------------- */

loadState().then(() => {
  loadCnkiLast();
  runHealth();
  const params = new URLSearchParams(location.search);
  const skip = params.get('guide') === '0';
  const askSettings = params.get('settings');
  let onboarded = null;
  let guided = null;
  try {
    onboarded = localStorage.getItem(ONBOARD_KEY);
    guided = localStorage.getItem(GUIDE_KEY);
  } catch (err) { /* 隐私模式忽略 */ }
  // 第一次打开：先给五步引导（它就是能直接动手的清单），再谈别的
  if (askSettings === '1') {
    setTimeout(() => openSettings(true), 380);
    return;
  }
  if (!onboarded && !skip) {
    setTimeout(openOnboard, 320);
    return;
  }
  if (!S.keyOk) {
    setTimeout(() => openSettings(true), 380);
    return;
  }
  if (!guided && !skip) setTimeout(openGuide, 420);
});
loadJob();
setInterval(loadState, 2500);
setInterval(loadJob, 1000);
