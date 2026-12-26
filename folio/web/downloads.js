'use strict';

const downloadSites = { cnki: '知网', scholar: 'Google 学术', wos: 'Web of Science' };
const downloadHelp = {
  scholar: '打开 Google 学术并自行检索。读取当前页后，在 Folio 勾选文章，也可导入 BibTeX。',
  wos: '通过学校图书馆或官网进入 Web of Science。先在结果页勾选文章，再读取已加载的条目。'
};
const downloadHint = '仅下载公开 PDF。遇付费、登录或验证会跳过并记录。';
let downloadSource = 'cnki';

function setupDownloads() {
  $('sourcePicker').hidden = false;
  $('cnkiTitle').hidden = true;
  const tabs = Array.from(document.querySelectorAll('#sourcePicker [data-source]'));
  for (const tab of tabs) tab.onclick = () => {
    downloadSource = tab.dataset.source;
    tabs.forEach(t => t.setAttribute('aria-pressed', String(t === tab)));
    $('originalSource').hidden = downloadSource !== 'cnki';
    $('otherSource').hidden = downloadSource === 'cnki';
    $('srcHelp').textContent = downloadHelp[downloadSource] || '';
    $('srcOpen').textContent = downloadSource === 'wos' ? '打开 WoS' : '打开学术';
    $('srcStatus').textContent = downloadHint;
  };
  $('srcOpen').onclick = () => readSource('open');
  $('srcRead').onclick = () => readSource('preview');
  $('srcPaste').onclick = () => pasteDialog(downloadSource);
  $('dlHistory').onclick = showDownloads;
}

async function readSource(action) {
  const site = downloadSource;
  const buttons = document.querySelectorAll('#cnkiPanel button');
  const previous = Array.from(buttons, b => b.disabled);
  buttons.forEach(b => b.disabled = true);
  $('srcStatus').textContent = action === 'open' ? '正在打开浏览器…' : '正在读取结果页…';
  try {
    const result = await apiPost('/api/downloads/' + action, {site});
    $('srcStatus').textContent = action === 'open' ? '请在浏览器里检索，再回到这里读取当前页。' : downloadHint;
    if (action === 'preview') previewDownloads(site, result.rows);
  } catch (e) {
    $('srcStatus').textContent = e.message;
  } finally {
    buttons.forEach((b, i) => b.disabled = previous[i]);
  }
}

function pasteDialog(site) {
  openModal({
    title: downloadSites[site] + ' · 导入题录',
    body: '<p class="src-help">粘贴 DOI 或公开链接，每行一条。也可选择 BibTeX、RIS 或 WoS 全记录文件，每批最多 100 篇。</p>' +
      '<input type="file" id="dlFile" accept=".ris,.bib,.bibtex,.txt,.tsv" aria-label="选择题录文件">' +
      '<textarea id="dlText" rows="6" aria-label="题录或链接" placeholder="10.… 或 https://…"></textarea>' +
      '<div class="src-note" id="dlError" role="alert"></div>',
    foot: [{label:'取消', onClick:closeModal}, {label:'预览题录', kind:'primary', onClick:async () => {
      const box = $('dlText'), error = $('dlError');
      try {
        if (!box.value.trim()) throw new Error('请先选择文件或粘贴内容');
        const res = await apiPost('/api/downloads/preview', {site, text:box.value});
        if (box.isConnected && !$('modal').hidden) previewDownloads(site, res.rows);
      } catch (e) { error.textContent = e.message; }
    }}]
  });
  $('dlFile').onchange = async e => {
    const file = e.target.files[0], box = $('dlText'), error = $('dlError');
    if (!file) return;
    box.value = '';
    try {
      if (file.size > 4000000) throw new Error('文件超过 4 MB，请分批导入');
      const raw = new Uint8Array(await file.arrayBuffer());
      const enc = raw[0] === 255 && raw[1] === 254 ? 'utf-16le' : raw[0] === 254 && raw[1] === 255 ? 'utf-16be' : 'utf-8';
      box.value = new TextDecoder(enc, {fatal:true}).decode(raw);
      error.textContent = '';
    } catch (err) { error.textContent = err.message + '。请使用 UTF-8 或带 BOM 的 UTF-16 文件。'; }
  };
  $('dlText').focus();
}

function previewDownloads(site, rows) {
  const box = document.createElement('div');
  box.className = 'src-preview';
  box.innerHTML = '<p class="src-help">只下载勾选的公开 PDF。必要时会向 Crossref 发送题名与第一作者姓氏、向 OpenAlex 发送 DOI。请在下载后核对原文。</p>' +
    '<label class="src-all"><input id="dlAll" type="checkbox">全选可下载项</label>';
  const amount = rows.filter(r => r.selected).length;
  if (site === 'wos') {
    const hint = document.createElement('p');
    hint.className = 'src-note';
    hint.textContent = amount ? '已识别 WoS 勾选 ' + amount + ' 篇。只显示已加载的条目，若有漏项请滚动原页面后重新读取。' : '未识别到勾选项，请在下方选择需要下载的文章。';
    box.prepend(hint);
  }
  const checks = [];
  rows.forEach(row => {
    const label = document.createElement('label');
    label.className = 'src-item';
    const hint = row.duplicate ? '已入库' : row.pdf ? '有 PDF 链接' : row.doi ? '按 DOI 查找' : row.url ? '查找公开全文' : '按题名匹配';
    label.innerHTML = '<input type="checkbox"><span><b>' + esc(row.title) + '</b><small>' +
      esc([row.author, row.date, row.source, row.doi].filter(Boolean).join(' · ')) + '</small></span><em class="pill">' + hint + '</em>';
    const input = label.querySelector('input');
    input.disabled = !!row.duplicate;
    input.checked = !row.duplicate && row.selected;
    checks.push(input);
    box.appendChild(label);
  });
  const chosen = () => rows.filter((_, i) => checks[i].checked);
  openModal({ title:downloadSites[site] + ' · ' + rows.length + ' 篇', body:box,
    foot:[{label:'取消',onClick:closeModal}, {label:'下载',kind:'primary',onClick:() => beginDownload(site,chosen())}]});
  $('modalBody').scrollTop = 0;
  const all = $('dlAll'), send = $('modalFoot').lastElementChild;
  const update = () => {
    const count = chosen().length, total = checks.filter(i => !i.disabled).length;
    send.textContent = '下载勾选（' + count + '）';
    send.disabled = !count;
    all.checked = count > 0 && count === total;
    all.indeterminate = count > 0 && count < total;
    all.disabled = total === 0;
  };
  all.onchange = () => checks.forEach(i => { if (!i.disabled) i.checked = all.checked; });
  box.onchange = update;
  update();
}

async function beginDownload(site, rows) {
  if (!rows.length || isRunning()) { toast('请先选择条目并等待当前任务结束', 'warn'); return; }
  try {
    const result = await apiPost('/api/downloads/start', {site,rows});
    if (!result.started) throw new Error('已有任务在运行');
    closeModal();
    S.downloadBatch = true;
    S.job = {running:true, name:downloadSites[site] + ' · 下载', total:rows.length, done:0, percent:0, lines:[]};
    S.lastLogs = [];
    $('srcStatus').textContent = '正在下载，可在运行日志查看进度。';
    renderJob();
    startJobWatch();
  } catch (e) { toast(e.message, 'bad'); }
}

function downloadFinished(snap) {
  const msg = snap.cancel_requested ? '已取消，已完成的下载已保留。' : (snap.lines || []).at(-1) || '请查看下载记录';
  $('srcStatus').textContent = msg;
  if (!snap.cancel_requested) toast(msg, msg.includes('未下载 0 篇') ? 'ok' : 'warn');
}

function downloadCSV(items) {
  const cell = val => {
    let s = String(val || '').replace(/[\n\r\t]/g, ' ');
    if (/^\s*[=+@-]/.test(s)) s = "'" + s;
    return '"' + s.replace(/"/g,'""') + '"';
  };
  const lines = [['时间','来源','题名','DOI','结果','原因'], ...items.map(i =>
    [i.time,downloadSites[i.site],i.row.title,i.row.doi,i.code,i.reason])];
  downloadText('Folio-下载记录.csv','\uFEFF' + lines.map(line => line.map(cell).join(',')).join('\r\n'),'text/csv;charset=utf-8');
}

async function showDownloads() {
  let items;
  try { items = (await apiGet('/api/downloads/history')).items; }
  catch (e) { toast(e.message,'bad'); return; }
  const failed = i => !['ok','duplicate'].includes(i.code);
  const box = document.createElement('div');
  box.innerHTML = '<div class="src-filter"><select aria-label="记录筛选"><option value="all">全部记录</option>' +
    '<option value="fail">未下载</option><option value="paid">付费跳过</option><option value="retry">可重试</option></select>' +
    '<input aria-label="搜索下载记录" placeholder="题名、来源或 DOI"></div><div class="src-note"></div><div class="src-log"></div>';
  let shown = [], count = 50;
  const select = box.querySelector('select'), search = box.querySelector('input'), list = box.querySelector('.src-log');
  const seen = new Set();
  for (const i of items) {
    const key = i.row.doi || [i.site,i.row.title,i.row.author].join('|');
    i.retry = i.retry && !seen.has(key);
    seen.add(key);
  }
  const draw = () => {
    const q = search.value.trim().toLowerCase();
    shown = items.filter(i => (select.value === 'fail' ? failed(i) : select.value === 'retry' ? i.retry :
      select.value === 'all' || i.code === select.value) &&
      [downloadSites[i.site],i.row.title,i.row.doi].join(' ').toLowerCase().includes(q));
    box.querySelector('.src-note').textContent = shown.length + ' 条 · ' + shown.filter(failed).length + ' 条未下载。记录保存在当前文献库。';
    list.replaceChildren();
    for (const item of shown.slice(0,count)) {
      const row = document.createElement('div');
      row.className = 'src-item';
      row.innerHTML = '<span><small>' + esc(downloadSites[item.site]) + ' · ' + esc(item.time.slice(0,19).replace('T',' ')) +
        '</small><b>' + esc(item.row.title) + '</b><small class="' + (failed(item) ? 'src-warn' : '') + '">' +
        esc([item.reason,item.row.doi].filter(Boolean).join(' · ')) + '</small></span>';
      if (failed(item) && /^10\.\d{4,9}\//i.test(item.row.doi || '')) {
        const link = document.createElement('a');
        link.className = 'btn ghost xs';
        link.textContent = '查看出处';
        link.href = 'https://doi.org/' + item.row.doi.split('/').map(encodeURIComponent).join('/');
        link.rel = 'noopener noreferrer';
        link.target = '_blank';
        row.appendChild(link);
      }
      if (item.retry) {
        const b = document.createElement('button');
        b.className = 'btn ghost sm'; b.textContent = '重试'; b.onclick = () => beginDownload(item.site,[item.row]);
        row.appendChild(b);
      }
      list.appendChild(row);
    }
    if (shown.length > count) {
      const more = document.createElement('button');
      more.className = 'btn ghost sm block'; more.textContent = '加载更多'; more.onclick = () => { count += 50; draw(); };
      list.appendChild(more);
    }
    $('modalFoot').lastElementChild.disabled = !shown.length;
  };
  openModal({title:'下载记录',body:box,foot:[{label:'关闭',onClick:closeModal},
    {label:'导出当前筛选 CSV',kind:'primary',onClick:() => downloadCSV(shown)}]});
  search.oninput = select.onchange = () => { count = 50; draw(); };
  draw();
}
