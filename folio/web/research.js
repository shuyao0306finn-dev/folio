/* 本机研究工作台。历史在服务端按文献库隔离，浏览器只保留当前草稿。 */
const studio = (() => {
  const labels = {home:'研究工作台',dashboard:'文献库',qa:'论文问答',compare:'横向对比',history:'研究历史',usage:'API 用量'};
  const kinds = {qa:'论文问答',compare:'横向对比',summary:'论文摘要',translation:'全文翻译'};
  const paths = ['M3 4h7v7H3zM14 4h7v7h-7zM3 15h7v6H3zM14 15h7v6h-7z','M4 4v16m5-16v16m5-16 6 16','M20 14a4 4 0 0 1-4 4H8l-5 3V7a4 4 0 0 1 4-4h9a4 4 0 0 1 4 4zM8 9h8m-8 4h4','M4 6h6v13H4zM14 4h6v13h-6z','M3 11a9 9 0 1 1 2 7M3 5v6h6m3-4v5l3 2','M3 19h18M6 15v-4m6 4V5m6 10V9'];
  const call = (op,data={}) => apiPost('/api/research/'+op,{...data,library:S.state.root});
  const icons = i => `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[i]}"/></svg>`;
  const action = (act,label,val='',cls='r-btn') => `<button type="button" data-studio="${act}" data-value="${esc(val)}" class="${cls}">${label}</button>`;
  const go = (v,label,cls='r-link') => action('go',label,v,cls);
  const date = s => (s||'').slice(0,16).replace('T',' ');
  const title = v => `<div class="r-top"><span class="r-k">FOLIO　/　0${Object.keys(labels).indexOf(v)+1}</span><h1>${labels[v]}</h1></div>`;
  let picked=[], current=null, detail=null, draft='', sending=false, root='', seq=0, search='', kind='', timer;
  const bySlug = s => papers().find(p=>p.slug===s);
  const err = e => toast(e.message||'操作失败','bad');
  const modelLabel = name => /^ep-[0-9]+-/.test(name||'')?'自定义端点':name;
  const display = r => `<span class="r-meta">${kinds[r.kind]}　·　${date(r.updated)}　·　${esc(modelLabel(r.model))}</span>`;
  function reset(){
    workspace.reset();
    picked=[]; current=null; detail=null; draft=''; search=''; kind=''; seq++;
    S.compareSel=[]; S.compareResult=null; S.compareFor=''; S.selected=null; S.detail=null;
    for (const id of ['rHome','rHistory','rQa','rUsage']) $(id).replaceChildren();
  }
  function libraryChanged(){
    if (root && root!==S.state.root) reset();
    root=S.state.root;
    picked=picked.filter(s=>bySlug(s)?.has_md);
  }
  function mount(){
    document.body.classList.add('studio');
    const nav=Object.keys(labels).map((v,i)=>`<button type="button" data-view="${v}" aria-label="${labels[v]}">${icons(i)}<span>${labels[v]}</span></button>`);
    const old=$('navMain');
    old.querySelector('[data-view="dashboard"]').remove();
    old.hidden=true; old.removeAttribute('id');
    const bar=document.createElement('nav'); bar.id='navMain'; bar.className='nav';
    bar.setAttribute('aria-label','主导航');
    const main=[nav[0],nav[1],nav[3],nav[4]].join('');
    bar.innerHTML=main;
    old.before(bar);
    $('bottomNav').innerHTML=main;
    bar.querySelector('[data-view=history]').addEventListener('click',()=>{workspace.clearFilter();detail=null;kind=search='';});
    $('bottomNav').querySelector('[data-view=history]').addEventListener('click',()=>{workspace.clearFilter();detail=null;kind=search='';});
    $('setSub').insertAdjacentHTML('afterend','<div class="r-flex r-wrap r-help">'+go('guide','使用指南')+action('onboard','五步清单','','r-link')+'</div>');
    $('rSave').onclick=async()=>{ $('rSave').disabled=true; try{await saveSettings();}finally{$('rSave').disabled=false;} };
    $('rAgain').onclick=async()=>{if(await askConfirm({title:'重新分析',body:'将保留原记录并再次调用模型，可能产生费用。',okText:'继续分析'})) runCompare(true);};
    $('askSelected').onclick=()=>{
      if(sending)return toast('请等待本轮回答完成','warn');
      if(S.compareSel.length>20 || S.compareSel.some(slug=>!bySlug(slug)?.has_md))
        return toast('请选择最多 20 篇已转换正文的文献','warn');
      current=null;draft='';picked=[...S.compareSel];workspace.folder='';setView('qa');
    };
    $('rAskReader').onclick=()=>startPaper(S.selected);
    $('rApi').insertAdjacentHTML('afterbegin','<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M4 7h16M4 17h16M9 4v6m6 4v6"/></svg>');
    $('setSave').textContent='保存所有设置';
    $('rSave').className='btn primary sm';
    document.querySelector('.sidebar [data-view=settings] span').textContent='偏好设置';
    $('setSub').textContent='填写自己的模型信息，保存后可测试连接。密钥保存在本机，调用模型时用于向所填服务认证。';
    document.addEventListener('click',e=>{
      const b=e.target.closest('[data-studio]');
      if(b) handle(b.dataset.studio,b.dataset.value,b).catch(err);
    });
    document.addEventListener('input',e=>{
      if(e.target.matches('.r-question')) draft=e.target.value;
      if(e.target.id==='rFind'){search=e.target.value; clearTimeout(timer); timer=setTimeout(()=>list().catch(err),180);}
    });
    document.addEventListener('keydown',e=>{
      if(e.target.matches('.r-question') && workspace.shouldSend(e)) {
        e.preventDefault(); ask().catch(err);
      }
    });
  }
  function paperRow(p,i){
    return action('paper',`<span aria-hidden="true" class="r-book b${i%3}">F</span><span><b>${esc(p.title)}</b><span class="r-meta">${esc([p.author,p.date,p.has_md?'已提取正文':'缺正文'].filter(Boolean).join(' · '))}</span></span>`,p.slug,'r-row');
  }
  function row(r,i){
    return action('open',`<span class="r-no">${pad2(i+1)}</span><span><b>${esc(r.title)}</b>${display(r)}</span>`,r.id,'r-row');
  }
  async function begin(id){
    if(sending)return toast('请等待本轮回答完成','warn');
    current=null;draft='';picked=[];workspace.folder=id;
    await setView('home');
    $('rHome').querySelector('textarea')?.focus({preventScroll:true});
  }
  function browse(){
    detail=null;kind=search='';
    return setView('history');
  }
  function compose(){
    const count=current?current.papers.length:picked.length;
    const label=current?'本轮 '+count+' 篇':count?'已选 '+count+' 篇':'选择文献';
    const refs=current?current.papers:picked.map(bySlug).filter(Boolean);
    const chips=refs.map(p=>action('pick',esc(p.title),p.slug,'sourceChip')).join('');
    return `<div class="r-box">${chips?'<div class="sourceLine">'+chips+'</div>':''}<textarea class="r-question" maxlength="2000" aria-label="研究问题" placeholder="${current?'继续追问…':'基于所选论文，提出一个研究问题…'}" ${sending?'disabled':''}>${esc(draft)}</textarea>
      <div class="r-flex r-wrap">${action('pick',icons(1)+label)}${action('lookup','全库检索','','r-link')}<span class="r-grow"></span>
      ${action('scope',current?'正文片段与最近 4 轮':'发送范围 · 所选正文片段','','r-link r-muted')}
      <button type="button" data-studio="ask" class="r-primary" ${sending?'disabled':''}>${sending?'回答中…':'提问　→'}</button></div></div>`;
  }
  const suggestions=()=>`<div class="r-flex r-wrap r-suggest">${['对比研究方法','梳理核心观点','寻找研究空白'].map(t=>action('suggest',t,t,'r-pill')).join('')}</div>`;
  async function home(){
    const token=++seq;
    const docs=papers().slice().reverse().slice(0,3);
    $('rHome').innerHTML=`<div class="r-hero"><span class="r-k">RESEARCH　/　01</span><h1>今天，想研究什么<span>？</span></h1></div>
      ${compose()}${suggestions()}<div class="r-cols"><div><div class="r-head"><h2>最近文献</h2>${go('dashboard','文献库　→')}</div>
      ${docs.map(paperRow).join('')||'<p>导入 PDF 或从学术网站获取文献，转换正文后即可开始提问。</p>'+go('dashboard','添加文献　→','r-btn')}</div>
      <div><div class="r-head"><h2>继续研究</h2>${go('history','全部记录　→')}</div><div id="rRecent">正在加载…</div></div></div>`;
    const data=await call('list');
    if(token!==seq)return;
    workspace.syncFolders(data.folders,data.items);
    if(workspace.folder){
      $('rHome').querySelector('h1').textContent=workspace.name;
      $('rHome').querySelector('.r-k').textContent='研究文件夹';
    }
    $('rRecent').innerHTML=data.items.filter(r=>!workspace.folder||r.folder===workspace.folder).slice(0,3).map(row).join('')||'<p>完成问答、摘要、翻译或对比后，可在这里继续。</p>';
  }
  function picker(){
    const body=document.createElement('div');
    body.innerHTML=`<p>最多选择 20 篇已转换的文献。此次选择仅用于新问答。</p><input class="input" type="search" placeholder="搜索文献" aria-label="搜索文献">
      ${papers().map(p=>`<div class="r-pick"><label><input type="checkbox" value="${esc(p.slug)}" ${picked.includes(p.slug)?'checked':''} ${p.has_md?'':'disabled'}> ${esc(p.title)}</label>
      ${p.has_md?'':p.pdf_path?action('convert','缺正文 · 去转换',p.slug,'r-link'):go('dashboard','缺 PDF · 去导入')}</div>`).join('')||'<p>文献库为空，请先导入文献。</p>'}`;
    body.querySelector('input').oninput=e=>body.querySelectorAll('.r-pick').forEach(row=>row.hidden=!row.textContent.toLowerCase().includes(e.target.value.toLowerCase()));
    openModal({title:'选择文献',body,foot:[{label:'打开文献库',onClick:()=>{closeModal();setView('dashboard');}},
      {label:'确认选择',kind:'primary',onClick:()=>{
        const ids=[...body.querySelectorAll('input:checked')].map(el=>el.value);
        if(ids.length>20) return toast('最多选择 20 篇','warn');
        closeModal();
        if(current && ids.length===picked.length && ids.every(id=>picked.includes(id)))return;
        picked=ids; current=null; enter(S.view);
      }}]});
  }
  function lookup(){
    const body=document.createElement('div');
    body.className='lookupBox';
    body.innerHTML='<p>仅检索本机正文。确认后替换所选文献，提问时才发送给模型。</p>'+
      '<form class="r-flex"><input type="search" aria-label="检索关键词" class="input" maxlength="2000" required placeholder="关键词或问题"><button class="btn ghost sm">检索</button></form><div aria-live="polite"></div>';
    const form=body.querySelector('form'),query=form.querySelector('input'),results=form.nextElementSibling;
    query.value=draft;
    const start=root;
    let serial=0;
    form.onsubmit=async e=>{
      e.preventDefault();
      const run=++serial;
      results.textContent='正在检索…';
      try{
        const data=await call('search',{question:query.value});
        if(run!==serial||start!==root)return;
        results.innerHTML='<p>检索 '+data.scanned+' 篇 · 跳过 '+data.skipped+' 篇 · 匹配 '+data.matched+' 篇'+(data.matched>20?'，显示前 20 篇':'')+'</p>'+
          data.items.map(p=>'<label class="lookupHit"><input type="checkbox" value="'+esc(p.slug)+'"><span><b>'+esc(p.title)+'</b>'+
            '<span class="r-meta">'+(p.page?'第 '+Number(p.page)+' 页 · ':'')+esc(p.snippet)+'</span></span></label>').join('');
      }catch(error){if(run===serial)results.textContent=error.message}
    };
    query.oninput=()=>{serial++;results.replaceChildren()};
    openModal({title:'全库检索',body,foot:[{label:'取消',onClick:closeModal},{label:'使用勾选文献',kind:'primary',onClick:()=>{
      const ids=Array.from(results.querySelectorAll('input:checked'),b=>b.value);
      if(!ids.length)return toast('请先勾选文献','warn');
      if(start!==root)return closeModal();
      picked=ids;current=null;closeModal();enter(S.view);
    }}]});
    query.focus();
    if(draft.trim())form.requestSubmit();
  }
  function scope(){
    const titles=current?current.papers:picked.map(bySlug).filter(Boolean);
    openModal({title:'发送给模型的内容',body:`<p>${esc(S.state.model||'当前模型')} · ${titles.length} 篇文献</p>${titles.map(p=>'<p>· '+esc(p.title)+'</p>').join('')}
      <br><p>提交时发送问题、题名、文献标识及提取的原文，合计最多 36,000 个正文字符。长文优先选取与问题关键词匹配的片段。追问会附最近 4 轮问答的节选。</p><p>不会附加个人笔记或 PDF 文件。结果保存在本机文献库，模型服务可能收费。</p>`,foot:[{label:'知道了',onClick:closeModal}]});
  }
  function actions(r){
    return `<div class="r-flex r-wrap r-actions">${action('export','导出 Markdown',r.id)}${action('vault','存入 Obsidian',r.id)}
      ${action('rename','重命名',r.id,'r-link')}${action('delete','删除',r.id,'r-link')}</div>`;
  }
  function turnHtml(t,r){
    const answer=mdToHtml(t.answer).replace(/【([0-9]+)】/g,(text,n)=>
      !r.changed && t.evidence.some(e=>e.index===Number(n)&&e.match_kind==='exact') ?
        action('cite',n,n,'citation') : text);
    return `<section class="turn"><div class="r-q">${esc(t.question)}</div><div class="r-k">FOLIO　/　${esc(modelLabel(t.model))}</div>
      <div class="r-meta">${date(t.at)} · ${t.partial?'选取部分原文片段':'已纳入所选正文'}</div>
      <div class="r-text">${answer}</div>
      ${t.citation_changes?.length?'<p class="r-meta">已根据原文匹配调整引用编号，无法确认的引文已标记。</p>':''}
      ${t.evidence.map(e=>{
        const name=r.papers.find(p=>p.slug===e.slug)?.title||e.slug;
        const label=e.match_kind==='exact'?'原文匹配 · 待人工确认':e.match_kind==='similar'?'相似候选 · 待核对':'未定位 · 待核对';
        return `<div class="r-quote" tabindex="-1" data-quote="${Number(e.index)}">“${esc(e.quote)}”<div>${r.changed?esc(name)+' · 历史版本':action('pdf',esc(name)+(e.page?' · 第 '+Number(e.page)+' 页':'')+' ↗',JSON.stringify([e.slug,e.page]),'r-link')}</div><span class="r-meta">${r.changed?'原文已变化':label}</span></div>`;
      }).join('')||'<p class="r-warn">未提供可定位引文，请核对原文。</p>'}
      ${t.inference?'<div class="r-infer"><b>推断</b>　'+esc(t.inference)+'</div>':''}</section>`;
  }
  function qa(){
    const refs=current?current.papers:picked.map(bySlug).filter(Boolean);
    $('rQa').innerHTML=`<div class="r-flex">${go('home','← 研究首页')}${go('history','继续其他研究')}<span class="r-grow"></span>${action('new','新问答 ＋')}</div>
      <div class="r-cols r-answer"><div>${current?(current.title===current.body.turns[0].question?'':'<h2>'+esc(current.title)+'</h2>')+current.body.turns.map(t=>turnHtml(t,current)).join(''):''}
      ${current?.changed?'<p class="r-warn">原文已变化或被移除。历史引文对应旧版，请新建问答。</p>':compose()}
      ${current?'':suggestions()}</div>
      <div class="r-side"><h2>所选文献</h2>${refs.map(p=>bySlug(p.slug)?paperRow(bySlug(p.slug),0):'<p>'+esc(p.title)+' · 已移除</p>').join('')||'<p>选择一篇或多篇，基于正文提问。</p>'}
      ${current?actions(current):''}${go('history','研究历史　→')}</div></div>`;
  }
  async function ask(){
    if(sending) return;
    if(!current && !picked.length) return picker();
    if(!draft.trim()) return toast('先写下你的问题','warn');
    if(!S.state.key_ok) {toast('请先填写并保存模型配置，问题会保留','warn');return setView('settings');}
    const start=root, id=current?.id;
    const force = Boolean(current && current.body.turns.at(-1)?.question===draft.trim());
    if(force && !await askConfirm({title:'上次已经问过这个问题',body:'可以直接阅读上一条回答，或再调用一次模型生成新回答。',okText:'再次调用',cancelText:'查看原回答'})) return;
    const payload={question:draft.trim(),slugs:picked,folder:workspace.folder,id,updated:current?.updated,force};
    sending=true;
    document.querySelectorAll('.r-question,[data-studio=ask]').forEach(b=>b.disabled=true);
    const send=document.querySelector('.active [data-studio=ask]');
    if(send) send.textContent='回答中…';
    try{
      const result=await call('ask',payload);
      if(start!==root) return;
      workspace.remember(result.id);
      workspace.refreshFolders().catch(err);
      if(payload.question===draft.trim()) draft='';
      toast(result.cached?'已打开上次问答，未调用模型':'回答已保存至研究历史','ok');
      if(['qa','home'].includes(S.view)&&current?.id===id) { current=result; await setView('qa'); }
    } finally {
      sending=false;
      document.querySelectorAll('.r-question,[data-studio=ask]').forEach(b=>b.disabled=false);
      document.querySelectorAll('[data-studio=ask]').forEach(b=>b.textContent='提问　→');
      if(S.view==='qa'&&current) {qa(); const q=$('rQa').querySelectorAll('.r-q');if(q.length>1) q[q.length-1].scrollIntoView({block:'start'});}
    }
  }
  async function list(){
    const token=++seq;
    const data=await call('list',{q:search,kind});
    if(token!==seq||!$('rList')) return;
    workspace.syncFolders(data.folders,search||kind?undefined:data.items);
    workspace.historyHeading();
    const items=data.items.filter(r=>!workspace.filter||workspace.filter===r.folder);
    if(workspace.byName) items.sort((a,b)=>a.title.localeCompare(b.title,'zh'));
    $('rList').innerHTML=items.map((r,i)=>'<div class="historyRow">'+row(r,i)+'<button type="button" class="moveRecord" title="移动到文件夹">移动</button></div>').join('')||'<p>没有符合条件的记录。</p>';
    $('rList').querySelectorAll('.moveRecord').forEach((b,i)=>b.onclick=()=>workspace.moveDialog(items[i]));
  }
  async function archive(){
    if(!detail){
      $('rHistory').innerHTML=`<div id="folderHeading"></div><input id="rFind" type="search" aria-label="搜索研究历史" class="input" placeholder="搜索标题、论文、问答内容或模型…" value="${esc(search)}"><div class="r-flex r-wrap r-suggest">${Object.entries({'':'全部',...kinds}).map(([k,v])=>action('filter',v,k,'r-pill '+(kind===k?'selected':''))).join('')}</div><div id="rList"></div>`;
      return list();
    }
    const r=detail;
    $('rHistory').innerHTML=`<div class="r-top">${action('back','← 研究历史','','r-link')}<h1>${esc(r.title)}</h1>${display(r)}${actions(r)}</div>
      ${r.changed?'<div class="r-warn">当前原文、摘要或修订已变化，以下为保存时的版本。</div>':''}
      ${r.kind==='compare'?matrixHtml(r.body.matrix)+'<div class="analysis-grid">'+analysisHtml(r.body.analysis,r.body.matrix)+'</div>':'<div class="r-text">'+mdToHtml(r.body.text)+'</div>'}
      <div class="r-flex r-wrap r-actions">${r.papers.map(p=>bySlug(p.slug)?action('paper','阅读 · '+esc(p.title),p.slug):'').join('')}</div>`;
    $('rHistory').querySelectorAll('[data-open-slug]').forEach(el=>{
      el.onclick=()=>openReader(el.dataset.openSlug,el.dataset.quote);
      el.onkeydown=e=>{if(e.key==='Enter') el.click();};
    });
  }
  async function usage(){
    const token=++seq;
    const data=await call('usage');
    if(token!==seq) return;
    const s=data.summary;
    const num=n=>n==null?'未报告':n.toLocaleString();
    const money=n=>n==null?'未估算':'¥ '+n.toFixed(6);
    $('rUsage').innerHTML=title('usage')+`<div class="r-stats">
      <div><b>${s.attempts}</b>调用尝试 · 含重试</div><div><b>${num(s.tokens)}</b>Token · ${s.measured} 次有报告</div><div><b>${money(s.cost)}</b>估算费用 · ${s.priced} 次可估算</div></div>
      <details class="r-rates"><summary>设置单价 · ${esc(data.model)}</summary>
        <p>每百万 Token 的人民币价格，仅用于之后此模型的调用。未返回用量时不计入合计，实际费用以服务商账单为准。</p>
        <div class="r-flex r-wrap"><label>输入 <input type="number" min="0" step="any" class="input" id="rIn" value="${data.rate?.input??''}"></label><label>输出 <input type="number" min="0" step="any" class="input" id="rOut" value="${data.rate?.output??''}"></label>${action('rate','保存单价')}</div></details>
      <div class="r-head"><h2>最近调用</h2>${action('refresh','刷新','','r-link')}</div>
      ${data.items.map(x=>`<div class="r-row"><span class="r-grow"><b>${esc(x.task)}　${esc(x.subject)}</b><span class="r-meta">${date(x.stamp)} · ${esc(modelLabel(x.model))} · ${esc(x.status)}</span></span>
      <span>${num(x.total)} ${x.total==null?'':'Token'}<span class="r-meta">输入 ${num(x.input)} / 输出 ${num(x.output)} · ${money(x.cost)}</span></span></div>`).join('')||'<p>尚无调用记录。</p>'}<p class="r-meta">本页汇总当前文献库全部调用，明细最多显示最近 300 条。</p>`;
  }
  async function openRecord(id){
    const start=root;
    const r=await call('read',{id});
    if(start!==root) return;
    if(r.kind==='qa'){
      workspace.folder=r.folder; workspace.remember(r.id);
      current=r; picked=r.papers.map(p=>p.slug); draft=''; await setView('qa');
    }else{
      detail=r; await setView('history');
    }
  }
  async function startPaper(slug){
    if(sending) return toast('请先等本轮回答结束','warn');
    if(!bySlug(slug)?.has_md) return toast('请先在文献库将论文转为 Markdown','warn');
    workspace.folder='';current=null; picked=[slug]; draft=''; await setView('qa');
  }
  async function handle(act,val,button){
    if(sending && ['new','open','pick','suggest','delete','rename'].includes(act)) return toast('请先等本轮回答结束','warn');
    if(act==='go'){
      if(button.closest('#modal')) closeModal();
      if(val==='history'){workspace.clearFilter();detail=null;search=kind='';}
      return setView(val);
    }
    if(act==='onboard') return openOnboard();
    if(act==='paper') return openReader(val);
    if(act==='lookup')return sending?toast('请等待本轮回答完成','warn'):lookup();
    if(act==='scope') return scope();
    if(act==='cite'){
      const quote=button.closest('.r-text').parentNode.querySelector('[data-quote="'+Number(val)+'"]');
      if(quote){quote.scrollIntoView({block:'center'});quote.focus({preventScroll:true});}
      return;
    }
    if(act==='pick') return picker();
    if(act==='ask') return ask();
    if(act==='new'){current=null;draft='';picked=picked.filter(s=>bySlug(s)?.has_md);return qa();}
    if(act==='suggest'){
      draft=val+'，请逐篇给出原文依据，并标明推断。';
      const input=document.querySelector('.view.active .r-question'); input.value=draft; input.focus();return;
    }
    if(act==='convert'){closeModal();await setView('dashboard');return startStage('convert',{slugs:[val]});}
    if(act==='open') return openRecord(val);
    if(act==='back'){detail=null;return archive();}
    if(act==='filter'){kind=val;return archive();}
    if(act==='refresh') return usage();
    if(act==='rate'){
      if(!$('rIn').value||!$('rOut').value) return toast('请填写输入和输出两项单价','warn');
      await call('rate',{input:Number($('rIn').value),output:Number($('rOut').value)});
      toast('已保存，之后的调用将按此估算','ok');return usage();
    }
    if(act==='pdf'){
      const [slug,page]=JSON.parse(val);
      if(!bySlug(slug)) return toast('当前文献库中未找到原文','warn');
      if(bySlug(slug).pdf_path) window.open(S.backend.pdfUrl(slug)+(page?'#page='+Number(page):''),'_blank','noopener');
      else await openReader(slug);
      return;
    }
    const r=current?.id===val?current:detail;
    if(act==='export'){
      const response=await call('export',{id:val});
      return downloadText('Folio-'+kinds[r.kind]+'-'+val.slice(0,8)+'.md',response.markdown);
    }
    if(act==='vault'){
      if(!S.state.obsidian||!S.state.vault){toast('请先配置并启用 Obsidian','warn');return workspace.openPreferences('connect');}
      const result=await call('vault',{id:val});return toast('已保存到 '+result.path,'ok');
    }
    if(act==='rename'){
      const input=document.createElement('input');input.className='input';input.maxLength=180;input.value=r.title;input.setAttribute('aria-label','记录标题');
      openModal({title:'重命名记录',body:input,foot:[{label:'取消',onClick:closeModal},{label:'保存',kind:'primary',onClick:async()=>{
        try{await call('rename',{id:val,title:input.value});closeModal();await openRecord(val);await workspace.refreshFolders();}catch(e){err(e);}
      }}]});input.select();return;
    }
    if(act==='delete' && await askConfirm({title:'删除这条研究历史？',body:'删除后无法找回。已导出的文件、当前论文与用量统计保留。',okText:'删除记录'})){
      await call('delete',{id:val});detail=null;
      if(current?.id===val) current=null;
      if(S.compareResult?.record_id===val){S.compareResult=null;S.compareFor='';}
      await setView('history');
      if(search||kind)await workspace.refreshFolders();
    }
  }
  async function enter(view){
    seq++;
    $('rCrumb').textContent=S.state.topic+'　 /　 '+(labels[view]||{settings:'偏好设置',reader:'阅读',guide:'使用指南'}[view]||'');
    workspace.updateSidebar();
    if(view==='home'||view==='qa') $('rCrumb').textContent='研究工作台'+(workspace.name?'　 /　 '+workspace.name:'')+(view==='qa'?'　 /　 当前对话':'');
    $('rApi').title=S.state.key_ok?'模型已配置，打开偏好设置':'填写接口地址、模型名和密钥';
    try {
      if(view==='home'){if(current) draft='';current=null;await home();}
      if(view==='qa') { if(current) current=await call('read',{id:current.id}); qa(); }
      if(view==='history') await archive();
      if(view==='usage') await usage();
    } catch(e){err(e);}
  }
  return {mount,enter,reset,libraryChanged,begin,browse,call,openRecord,list,
    get activeRecord(){return S.view==='qa'?current?.id:S.view==='history'?detail?.id:null}
  };
})();
