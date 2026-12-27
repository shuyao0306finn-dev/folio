/* 本机个人偏好与文献库目录。研究内容仅由本地服务保存。 */
const workspace = (() => {
function readLocal(key,fallback){
 try{return JSON.parse(localStorage.getItem('folio.workspace.'+key))??fallback}catch{return fallback}
}
function saveLocal(key,val){
 try{localStorage.setItem('folio.workspace.'+key,JSON.stringify(val));return true}catch{toast('浏览器未能保存，变更只在本次使用有效','warn');return false}
}
function dialogHead(title){
 return '<button type="button" class="ap-close" aria-label="关闭" onclick="this.closest(\'dialog\').close()">✕</button><h2 id="apTitle">'+title+'</h2>'
}
const basePrefs={side:false,first:'home',size:'16',send:'mod',sort:'recent',motion:'auto'};

let preferences={...basePrefs,...readLocal('options',{})},projects=[],selectedHistory='',nowProject='';
const expandedFolders=new Set();
let folderRows=null,folderRequest=0;
const folderName=id=>projects.find(f=>f.id===id)?.name||'';
const folIcon='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linejoin="round" aria-hidden="true"><path d="M3 7V5a1 1 0 0 1 1-1h5l2.5 3h8.5a1 1 0 0 1 1 1v11a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1Z"/></svg>';
function openProjectDialog(mode,id=''){
 const d=$('identity'),rename=mode==='rename',begin=mode==='begin';
 d.innerHTML=dialogHead(rename?'重命名文件夹':begin?'新建研究':'新建文件夹')+
 '<p>'+(rename?'原有问答和文献关联会保留。':'文件夹保存在「研究历史」里，可随时从那里继续问答。')+'</p><form id="projectCreate"><label class="ap-label" for="folderTitle">文件夹名称</label><div class="ap-input"><input id="folderTitle" autocomplete="off" maxlength="42" placeholder="例如，跨媒介美术教学" required></div><div id="folderError" role="alert" class="ap-error"></div>'+
 (rename?'':'<label class="switchNote"><input id="folderShow" type="checkbox" '+(preferences.side?'checked':'')+'> 在侧栏的研究历史下方显示文件夹</label>')+
 '<button class="ap-primary">'+(rename?'保存名称':begin?'创建并开始研究':'创建文件夹')+'</button></form>'+
 (begin?'<button id="bareStudy" class="ap-link">直接提问，不建文件夹</button>':'');
 if(begin)$('bareStudy').onclick=()=>{d.close();beginIn('')};
 if(rename)$('folderTitle').value=folderName(id);

 $('projectCreate').onsubmit=async e=>{
  e.preventDefault();
  const button=e.target.querySelector('.ap-primary');
  if(button.disabled)return;
  const name=$('folderTitle').value.trim(),side=$('folderShow')?.checked;
  button.disabled=true;
  try{
    const saved=await studio.call(rename?'rename_folder':'create_folder',{name,id});
    if(!rename){preferences.side=side;applyOptions(true)}
    await refreshFolders();
    if(!button.isConnected||!d.open)return;
    d.close();
    if(begin)beginIn(saved.id);else browseDir(saved.id)
  }catch(err){if(button.isConnected)$('folderError').textContent=err.message}
  finally{button.disabled=false}
 };
 d.showModal();$('folderTitle').select()
}
function beginIn(id){return studio.begin(id)}
function reset(){
 folderRequest++;expandedFolders.clear();folderRows=null;
 projects=[];selectedHistory=nowProject='';renderFolders()
}
async function refreshFolders(){
 const root=S.state.root,request=++folderRequest;
 try{
   const data=await studio.call(expandedFolders.size?'list':'folders');
   if(S.state.root===root&&request===folderRequest)syncFolders(data.folders,data.items)
 }catch(err){
   if(S.state.root!==root||request!==folderRequest)return;
   if(!folderRows){expandedFolders.clear();renderFolders()}
   throw err
 }
}
function syncFolders(items,records){
 if(records)folderRequest++;
 projects=items;
 for(const id of expandedFolders)if(!folderName(id))expandedFolders.delete(id);
 // History searches must not filter the independent sidebar tree.
 if(records){
   folderRows=new Map();
   for(const {folder,id,title} of records){
     if(!folder)continue;
     if(!folderRows.has(folder))folderRows.set(folder,[]);
     folderRows.get(folder).push({id,title})
   }
 }else if(!expandedFolders.size)folderRows=null;
 if(!folderName(selectedHistory))selectedHistory='';
 if(!folderName(nowProject))nowProject='';
 renderFolders()
}
function browseDir(id){
 selectedHistory=id;
 return studio.browse()
}
function folderContents(f){
 const rows=[...(folderRows?.get(f.id)||[])];
 if(preferences.sort==='name')rows.sort((a,b)=>a.title.localeCompare(b.title,'zh'));
 const links=rows.map(r=>'<button type="button" class="folderRecord" data-studio="open" data-value="'+esc(r.id)+'" title="'+esc(r.title)+'"'+(studio.activeRecord===r.id?' aria-current="page"':'')+'>'+esc(r.title)+'</button>').join('');
 return (links||'<span class="folderEmpty">'+(f.count?'正在加载…':'暂无研究记录')+'</span>')+
  '<button type="button" class="folderBrowse" data-browse="'+f.id+'">进入文件夹 →</button>'
}
function renderFolders(){
 const box=$('projectBar');if(!box)return;
 box.hidden=!preferences.side;
 const on=S.view==='history'?selectedHistory:['home','qa'].includes(S.view)?nowProject:'';
 const scroll=box.scrollTop,focus=box.contains(document.activeElement)?document.activeElement.dataset.folder:null;
 box.innerHTML='<div class="dirTitle">文件夹<button aria-label="新建文件夹" id="newFolderSide">＋</button></div>'+
 projects.map(f=>{
   const open=expandedFolders.has(f.id),panel='records-'+f.id;
   return '<button type="button" aria-expanded="'+open+'" aria-controls="'+panel+'" class="folderNav '+(on===f.id?'chosen':'')+'" data-folder="'+f.id+'" title="'+esc(f.name)+'">'+
    '<svg class="folderCaret" viewBox="0 0 16 16" aria-hidden="true"><path d="M6 3.5 10.5 8 6 12.5" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>'+
    folIcon+'<span>'+esc(f.name)+'</span><small>'+f.count+'</small></button>'+
    '<div id="'+panel+'" class="folderChildren"'+(open?'':' hidden')+'>'+(open?folderContents(f):'')+'</div>'
 }).join('');
 $('newFolderSide').onclick=()=>openProjectDialog('create');
 box.querySelectorAll('[data-folder]').forEach(b=>{
   const id=b.dataset.folder;
   if(id===focus)b.focus({preventScroll:true});
   b.onclick=async()=>{
     const opening=!expandedFolders.has(id);
     if(opening)expandedFolders.add(id);else expandedFolders.delete(id);
     const panel=b.nextElementSibling;
     b.setAttribute('aria-expanded',String(opening));
     panel.hidden=!opening;
     panel.innerHTML=opening?folderContents(projects.find(f=>f.id===id)):'';
     if(opening&&!folderRows){
       try{await refreshFolders()}catch(err){toast(err.message,'bad')}
     }
   }
 });
 box.onclick=e=>{
   const browse=e.target.closest('[data-browse]');
   if(browse)browseDir(browse.dataset.browse)
 };
 box.scrollTop=scroll
}

function historyHeading(){
 const el=$('folderHeading');
 if(!el)return;
 el.innerHTML='<div class="r-top"><div class="r-k">FOLIO　 /　 HISTORY</div><div class="histHead"><h1>研究历史</h1><button class="r-primary" id="addDir">＋ 新建文件夹</button></div></div>'+
 '<div class="histSub"><h2>文件夹</h2><label class="toggleBox">在侧栏显示<input id="showDir" role="switch" type="checkbox" '+(preferences.side?'checked':'')+'></label></div>'+
 '<div class="dirGrid">'+projects.map(f=>'<div class="dirCard '+(f.id===selectedHistory?'chosen':'')+'"><button class="dirMain" data-dir="'+f.id+'">'+folIcon+'<span class="recWords"><b>'+esc(f.name)+'</b><small>'+f.count+' 条记录</small></span></button><button class="renameDir" aria-label="重命名'+esc(f.name)+'" data-rename="'+f.id+'" title="重命名">···</button></div>').join('')+'</div>'+
 '<div class="histSub"><div class="dirHeading">'+(selectedHistory?'<button class="r-link" id="allHistory">全部记录</button> / ':'')+'<h2>'+esc(folderName(selectedHistory)||'全部记录')+'</h2></div><button id="newTopic" class="r-btn">＋ '+(selectedHistory?'在此提问':'新问答')+'</button></div>';
 $('showDir').onchange=e=>{preferences.side=e.target.checked;applyOptions(true)};
 $('addDir').onclick=()=>openProjectDialog('create');
 $('newTopic').onclick=()=>beginIn(selectedHistory);
 if($('allHistory'))$('allHistory').onclick=()=>browseDir('');
 el.querySelectorAll('[data-dir]').forEach(b=>b.onclick=()=>browseDir(b.dataset.dir===selectedHistory?'':b.dataset.dir));
 el.querySelectorAll('[data-rename]').forEach(b=>b.onclick=()=>openProjectDialog('rename',b.dataset.rename));

}
function moveDialog(record){
 const select=document.createElement('select');
 select.className='input';select.setAttribute('aria-label','目标文件夹');
 select.add(new Option('未归档',''));
 for(const f of projects)select.add(new Option(f.name,f.id));
 select.value=record.folder;
 openModal({title:'移动到文件夹',body:select,foot:[
  {label:'取消',onClick:closeModal},
  {label:'移动',kind:'primary',onClick:async()=>{
    try{
      await studio.call('move',{id:record.id,folder:select.value});
      closeModal();await studio.enter('history');if(expandedFolders.size)await refreshFolders()
    }catch(err){toast(err.message,'bad')}
  }}
 ]})
}
function shouldSend(e){
 return e.key==='Enter'&&!e.isComposing&&e.keyCode!==229&&!e.shiftKey&&!e.altKey&&(e.metaKey||e.ctrlKey||preferences.send==='enter')
}
function applyOptions(write=false){
 if(write){
   saveLocal('options',preferences);
   if(S.view==='history' && $('rList'))studio.list().catch(err=>toast(err.message,'bad'));
 }
 const size=Number(preferences.size);
 document.documentElement.style.setProperty('--readSize',size+'px');
 document.body.classList.toggle('still',preferences.motion==='off');
 for(const item of document.querySelectorAll('[data-pref]')){
   if(item.type==='checkbox')item.checked=preferences[item.dataset.pref];else item.value=preferences[item.dataset.pref]
 }
 renderFolders()
}
function mountSpace(){
 const opts=[
  ['first','启动时打开','按习惯进入工作区，或回到上次讨论。',{home:'研究工作台',dashboard:'文献库',history:'研究历史',last:'上一次问答'}],
  ['side','在侧栏显示文件夹','关闭后仍可在研究历史里管理。'],
  ['sort','历史记录排序','用于全部记录和文件夹内的对话。',{recent:'最近更新优先',name:'按标题排序'}],
  ['size','阅读字号','应用于问答、引文和阅读页正文。',{'14':'小 · 14 px','16':'标准 · 16 px','18':'大 · 18 px','20':'特大 · 20 px'}],
  ['send','发送快捷键','Shift + Enter 始终换行。',{mod:'⌘ / Ctrl + Enter',enter:'Enter 直接发送'}],
  ['motion','页面动效','减少切换研究页时的移动。',{auto:'跟随系统',off:'减少动效'}]
 ];
 const nav=$('navMain');
 nav.insertAdjacentHTML('afterend','<div id="projectBar" hidden></div>');

 nav.insertAdjacentHTML('beforebegin','<button type="button" id="begin"><span>＋</span>新建研究</button>');
 $('begin').onclick=()=>openProjectDialog('begin');
 const wrap=document.querySelector('.set-wrap');
 wrap.insertAdjacentHTML('beforebegin','<section class="localOptions" id="localOptions"><div class="histSub"><h3>使用习惯</h3><button id="resetLocalOptions" class="r-link">恢复默认</button></div><p class="prefCaption">下列偏好会自动保存到此浏览器。</p>'+opts.map(([key,label,note,choices])=>'<label class="prefLine"><span><b>'+label+'</b><small>'+note+'</small></span>'+(choices?'<select aria-label="'+label+'" data-pref="'+key+'">'+Object.entries(choices).map(([k,v])=>'<option value="'+k+'">'+v+'</option>').join('')+'</select>':'<input aria-label="'+label+'" role="switch" type="checkbox" data-pref="'+key+'">')+'</label>').join('')+'</section>');
 $('localOptions').onchange=e=>{const i=e.target;preferences[i.dataset.pref]=i.type==='checkbox'?i.checked:i.value;applyOptions(true)};
 $('resetLocalOptions').onclick=()=>{preferences={...basePrefs};applyOptions(true);toast('已恢复使用习惯，不影响文献和对话','ok')};

 applyOptions()
}
async function initialPage(){
 try{
  await refreshFolders();
  if(preferences.first==='last'){
    const last=readLocal('lastQuestion','');
    const {items}=await studio.call('list',{kind:'qa'});
    const record=items.find(r=>r.id===last)||items[0];
    if(record)return await studio.openRecord(record.id)
  }
 }catch(err){toast(err.message,'warn')}
 return setView(['home','dashboard','history'].includes(preferences.first)?preferences.first:'home')
}
function mountAccount(){
 const shapes={
  settings:'M4 7h16M8 4v6M4 17h16m-5-3v6',
  guide:'M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14',
  todo:'M3 6l2 2 4-4M3 16l2 2 4-4M12 6h9M12 16h9',
  health:'M2 12h5l3-8 4 16 3-8h5',
  usage:'M4 19v-6m5 6V5m5 14v-9m5 9V3',
  user:'M16 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0M4 21a8 7 0 0 1 16 0',
  close:'M6 6l12 12M6 18 18 6',
  shield:'M12 2 4 5v6q0 7 8 11 8-4 8-11V5L12 2M8 12l3 3 5-6'
 };
 const glyph=key=>'<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="'+shapes[key]+'"/></svg>';
 const side=document.querySelector('.sidebar'),head=document.querySelector('.titlebar');
 side.insertAdjacentHTML('beforeend','<div class="profileSpot"><button id="profileToggle" aria-label="个人菜单" aria-expanded="false" aria-controls="accountPanel"></button></div>');
 head.insertAdjacentHTML('beforeend','<button id="smallProfile" aria-expanded="false" aria-label="个人菜单" aria-controls="accountPanel"></button>');
 document.body.insertAdjacentHTML('beforeend','<section hidden id="accountPanel" aria-label="个人菜单选项"></section><dialog id="identity" aria-labelledby="apTitle"></dialog>');
 const panel=$('accountPanel'),dlg=$('identity'),triggers=[$('profileToggle'),$('smallProfile')];
 let trigger=triggers[0],person=readLocal('profile',{name:'本机用户',photo:''});
 const icon=(p=person)=>'<span class="ap-avatar">'+(p.photo?.startsWith('data:image/jpeg;base64,')?'<img alt="" src="'+esc(p.photo)+'">':'<span class="avatarLetter">'+esc(Array.from(p.name.trim().toUpperCase())[0]||'F')+'</span>')+'</span>';
 const info=()=>'<div class="ap-info"><strong>'+esc(person.name)+'</strong></div>';
 const item=(id,t,extra='')=>'<button type="button" class="ap-row" data-action="'+id+'">'+glyph(id)+t+extra+'</button>';
 const rule='<div class="ap-rule"></div>';
 function draw(){
  triggers[0].innerHTML=icon()+info()+'<span class="ap-dots">···</span>';
  triggers[1].innerHTML=icon();
  panel.innerHTML='<button class="ap-row ap-edit" data-action="profile" aria-label="编辑个人资料">'+icon()+info()+'<small>编辑资料</small></button>'+rule+
    item('settings','偏好设置')+item('usage','API 用量')+item('health','环境体检')+rule+
    item('guide','使用指南')+item('todo','五步指南','<small>'+$('navOnboard').textContent+'</small>');
 }
 function place(){
   if(panel.hidden)return;
   const r=trigger.getBoundingClientRect(),m=trigger===triggers[1];
   panel.style.left=(m?Math.max(12,r.right-panel.offsetWidth):Math.max(12,r.left-1))+'px';
   panel.style.top=(m?r.bottom+10:Math.max(8,r.top-panel.offsetHeight-10))+'px'
 }
 function close(focus=false){
   panel.hidden=true;triggers.forEach(b=>b.setAttribute('aria-expanded','false'));
   if(focus)trigger.focus()
 }
 function toggle(b){
   if(!panel.hidden)return close(true);
   trigger=b;draw();panel.hidden=false;trigger.setAttribute('aria-expanded','true');place()
 }
 triggers.forEach(b=>b.addEventListener('click',()=>toggle(b)));
 window.addEventListener('resize',()=>close());
 window.addEventListener('blur',()=>{if(document.activeElement?.tagName==='IFRAME')close()});
 document.addEventListener('pointerdown',e=>{
   if(!panel.hidden&&!panel.contains(e.target)&&!triggers.some(b=>b.contains(e.target)))close()
 });
 document.addEventListener('keydown',e=>{
   if(panel.hidden)return;
   if(e.key==='Escape'){e.preventDefault();close(true)}
   if(['ArrowDown','ArrowUp','Tab'].includes(e.key)){
    e.preventDefault();const opts=[...panel.querySelectorAll('button')];
    const i=opts.indexOf(document.activeElement),step=e.key==='ArrowUp'||e.shiftKey?-1:1;
    opts[(i<0?(step>0?0:opts.length-1):(i+step+opts.length)%opts.length)].focus()
   }
 });
 function edit(){
   const next={...person};
   dlg.innerHTML=dialogHead('个人资料')+'<form id="profileForm"><div class="photoRow"><div id="avatarPrev"></div><div><input type="file" hidden id="photoSelect" accept="image/png,image/jpeg,image/webp"><button class="r-btn" type="button" id="choosePhoto">上传头像</button> <button type="button" id="dropPhoto" class="r-link">移除</button><p>JPG、PNG 或 WebP，最多 5 MB</p></div></div><label class="ap-label" for="nickname">姓名</label><div class="ap-input"><input id="nickname" required maxlength="30" autocomplete="off"></div><div id="photoError" class="ap-error" role="alert"></div><button class="ap-primary" id="saveMe">保存资料</button><div class="ap-disclaimer">'+glyph('shield')+'仅保存在当前浏览器，不上传头像和姓名。</div></form>';
   $('nickname').value=next.name;
   const update=()=>{$('avatarPrev').innerHTML=icon(next);$('dropPhoto').hidden=!next.photo};
   update();
   $('nickname').oninput=e=>{next.name=e.target.value.trim();update()};
   $('choosePhoto').onclick=()=>$('photoSelect').click();
   $('dropPhoto').onclick=()=>{next.photo='';update()};
   $('photoSelect').onchange=async e=>{
    const f=e.target.files[0];if(!f)return;e.target.value='';
    const error=$('photoError'),save=$('saveMe'),choose=$('choosePhoto');
    error.textContent='';
    if(!['image/jpeg','image/png','image/webp'].includes(f.type)||f.size>5242880){error.textContent='请选择 5 MB 以内的 JPG、PNG 或 WebP 图片。';return}
    const url=URL.createObjectURL(f);
    save.disabled=choose.disabled=true;
    try{
     const im=new Image();im.src=url;await im.decode();
     if(!dlg.open||!save.isConnected)return;
     const cv=document.createElement('canvas');cv.width=cv.height=224;
     const ctx=cv.getContext('2d'),n=Math.min(im.naturalWidth,im.naturalHeight);
     ctx.fillStyle='#faf9f5';ctx.fillRect(0,0,224,224);
     ctx.drawImage(im,(im.naturalWidth-n)/2,(im.naturalHeight-n)/2,n,n,0,0,224,224);
     next.photo=cv.toDataURL('image/jpeg',.90);update()
    }catch{error.textContent='无法读取这张图片，请重新选择。'}
    finally{URL.revokeObjectURL(url);save.disabled=choose.disabled=false}
   };
   $('profileForm').onsubmit=e=>{
     e.preventDefault();next.name=$('nickname').value.trim();
     if(!next.name){$('photoError').textContent='请输入姓名';return}
     if($('saveMe').disabled)return;
     person=next;const ok=saveLocal('profile',person);draw();dlg.close();
     if(ok)toast('资料已保存在此浏览器','ok')
   };
   dlg.showModal();$('nickname').focus()
 }
 panel.onclick=async e=>{
   const act=e.target.closest('[data-action]')?.dataset.action;if(!act)return;
   close();
   if(act==='profile')return edit();
   if(act==='todo')return openOnboard();
   if(act==='health'||act==='settings')return openPreferences(act==='health'?'health':'general');
   await setView(act)
 };
 dlg.addEventListener('click',e=>{
   const b=dlg.getBoundingClientRect();
   if(e.target===dlg&&(e.clientX<b.left||e.clientX>b.right||e.clientY<b.top||e.clientY>b.bottom))dlg.close()
 });
 draw();
}
const levels={topic_category:'主题 / 分类',category_topic:'分类 / 主题',topic:'仅主题',category:'仅分类'};
const ruleOptions={
 filename:['文件名',{title_author:'题名在前',author_title:'第一作者在前',title:'仅题名'}],
 separator:['分隔符',{'_':'下划线  _',' - ':'短横线  –',' ':'空格','·':'间隔号  ·'}],
 obsidian:['Obsidian 目录',{...levels,flat:'直接存入指定目录'}],
 zotero:['Zotero 分类',levels],
 tags:['Zotero 标签',{both:'主题和分类',topic:'仅主题',category:'仅分类',none:'不加标签'}]
};
function readRules(){
 return Object.fromEntries(Array.from(document.querySelectorAll('[data-rule]'),el=>[el.dataset.rule,el.value]))
}
function fillRules(values={}){
 for(const el of document.querySelectorAll('[data-rule]')){
  el.value=values[el.dataset.rule]??el.options[0].value;
  if(el.selectedIndex<0)el.selectedIndex=0
 }
 previewRules()
}
function previewRules(){
 const r=readRules();
 document.querySelector('[data-rule=separator]').disabled=r.filename==='title';
 const topic=$('setTopic').value.trim()||'研究主题',category='期刊',title='学习动机研究',author='林安';
 const file=r.filename==='title'?title:(r.filename==='title_author'?[title,author]:[author,title]).join(r.separator);
 function path(key){
   const root=key==='zotero'&&S.settings?.collection_root||topic;
   return r[key]==='flat'?[]:r[key].split('_').map(part=>part==='topic'?root:category)
 }
 const tags={both:topic+'、'+category,topic,category,none:'无'}[r.tags];
 const rows=[['PDF',file+'.pdf'],['Obsidian',[$('setObsRoot').value.trim()||'文献库',...path('obsidian'),file+'.md'].join(' / ')],['Zotero',path('zotero').join(' / ')+'　·　标签 '+tags]];
 $('rulePreview').innerHTML=rows.map(([key,value])=>'<div><span>'+key+'</span><span>'+esc(value)+'</span></div>').join('')
}
const prefTabs=[
 ['general','通用','M4 7h16M9 4v6M4 17h16m-5-3v6'],
 ['model','模型与 API','M7 3v4m10-4v4M6 7h12v4a6 6 0 0 1-12 0ZM12 17v4'],
 ['library','文献与翻译','M4 5v14M8 5v14M12 5v14m3-14 5 14'],
 ['connect','归档与同步','M10 14a5 5 0 0 0 7 .2l3-3a5 5 0 0 0-7-7l-1.7 1.7M14 10a5 5 0 0 0-7-.2l-3 3a5 5 0 0 0 7 7l1.7-1.7'],
 ['rules','命名与归档','M3 6h9l9 9-6 6-12-12zM7 9h.1'],
 ['data','数据管理','M4 6c0-4 16-4 16 0s-16 4-16 0v12c0 4 16 4 16 0V6M4 12c0 4 16 4 16 0'],
 ['health','环境体检','M2 12h5l3-8 4 16 3-8h5']
];
let prefsOrigin,preferencesClosing=false;
let pickerSession=0;
function mountFolderChooser(id,label){
 const field=$(id),group=field.closest('label'),row=document.createElement('div');
 row.className='set-field pathField';
 row.innerHTML='<label for="'+id+'">'+label+'</label><div class="pathLine"><button type="button" class="btn ghost sm" title="'+label+'">选择文件夹</button></div>';
 group.replaceWith(row);row.lastElementChild.prepend(field);
 const button=row.querySelector('button');
 button.onclick=async()=>{
   const session=pickerSession,original=field.value,vault=$('setVault').value;
   button.disabled=true;button.textContent='选择中…';
   try{
     const result=await apiPost('/api/choose-folder',{field:id,current:original,vault});
     if(result.cancelled||session!==pickerSession||$('prefsLayer').hidden)return;
     if(field.value!==original||(id==='setObsRoot'&&vault!==$('setVault').value))return;
     field.value=result.path;
     field.dispatchEvent(new Event('input',{bubbles:true}));
     field.focus();field.setSelectionRange(field.value.length,field.value.length);
   }catch(e){if(session===pickerSession)toast(e.message,'warn')}
   finally{button.disabled=false;button.textContent='选择文件夹'}
 }
}
function buildPreferences(){
 const prefs=document.querySelector('.view[data-view="settings"]');
 const general=$('localOptions');const wrap=prefs.querySelector('.set-wrap'),card=wrap.querySelector('.set-card'),foot=card.querySelector('.set-foot');
 const panels=Array.from(wrap.querySelectorAll('.set-side>.panel'));
 const groups={},blocks={}; let group;
 for(const item of Array.from(card.children)){
   if(item===foot)continue;
   if(item.matches('.set-h3')){
     const name=item.firstChild.textContent.trim();
     group=document.createElement('section');group.className='prefGroup';groups[name]=group;
   }
   group.append(item);
 }
 const oldHead=prefs.querySelector('.view-head');
 prefs.id='prefsLayer';prefs.className='prefsLayer';prefs.hidden=true;
 prefs.innerHTML='<div id="prefsBox" role="dialog" aria-label="偏好设置" aria-modal="true"><div class="prefNav"><h2>偏好设置</h2><div id="prefTabs" role="tablist" aria-label="设置分类"></div></div><div class="prefMain"><div id="prefPanes"></div></div><button type="button" id="exitPrefs" aria-label="关闭偏好设置"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><path d="M6 6l12 12M18 6 6 18"/></svg></button></div>';
 document.body.append(prefs);
 oldHead.hidden=true;prefs.append(oldHead);
 for(const [id,label,icon] of prefTabs){
  $('prefTabs').insertAdjacentHTML('beforeend','<button type="button" id="tab-'+id+'" data-tab="'+id+'" aria-controls="pane-'+id+'" role="tab"><svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="'+icon+'"/></svg><span>'+label+'</span></button>');
  const p=document.createElement('section');p.id='pane-'+id;p.hidden=true;p.setAttribute('role','tabpanel');p.setAttribute('aria-labelledby','tab-'+id);
  p.innerHTML='<h2>'+label+'</h2>';blocks[id]=p;$('prefPanes').append(p);
 }
 general.querySelector('h3').remove();general.querySelector('.prefCaption').textContent='这些偏好会自动保存到当前浏览器。';
 general.querySelector('.histSub').prepend(general.querySelector('.prefCaption'));
 blocks.general.append(general);
 blocks.model.append(groups['模型与 API']);
 blocks.library.append(groups['文献库'],groups['摘要模板'],groups['翻译']);
 blocks.connect.append(groups.Zotero,groups.Obsidian);
 mountFolderChooser('setRoot','文献库目录');
 mountFolderChooser('setVault','Obsidian 库路径');
 mountFolderChooser('setObsRoot','库内目录（相对路径）');
 blocks.rules.append(panels[2]);
 panels[2].innerHTML='<div class="histSub"><p class="prefCaption">仅影响新文件和新归档，已有文件不会搬移。</p><button type="button" class="r-link" id="resetRules">恢复默认</button></div>'+
  '<div class="set-grid ruleGrid">'+Object.entries(ruleOptions).map(([key,[label,choices]])=>
   '<label class="set-field"><span>'+label+'</span><select class="field-select" data-rule="'+key+'">'+
   Object.entries(choices).map(([value,text])=>'<option value="'+value+'">'+text+'</option>').join('')+'</select></label>').join('')+
   '</div><div class="ruleExample"><b>归档预览</b><div id="rulePreview" aria-live="polite"></div></div><p class="set-note">适用于新入库的 PDF、导出的文件和新笔记。题名最多 80 字，缺少作者时只用题名。系统会处理非法字符和超长文件名。</p>';
 $('resetRules').onclick=()=>{fillRules();updateSettingsDirty()};
 for(const field of [...panels[2].querySelectorAll('select'),$('setTopic'),$('setObsRoot')]){
   field.addEventListener('input',previewRules);
   field.addEventListener('change',()=>{previewRules();updateSettingsDirty()})
 }
 blocks.data.append(panels[1]);blocks.health.append(panels[0]);
 $('setTemplate').parentElement.querySelector('span').textContent='默认模板 · 适用于新生成的摘要';
 $('setTemplate').options[0].textContent='通用（问题、方法、结论、局限）';
 $('setTemplate').options[1].textContent='人文社科（理论框架、史料对象、学术争议）';
 $('setTemplate').options[2].textContent='理工科（研究目标、实验设计、关键结果）';
 groups['模型与 API'].querySelector('.set-h3').remove();
 for(const panel of [panels[0],panels[1]])panel.querySelector('h3').remove();
 panels[1].querySelector('.sub').textContent='查看数据的存放位置和发送范围。';
 const hiddenSave=$('rSave'); hiddenSave.hidden=true;
 $('prefPanes').after(foot);
 $('setSave').textContent='保存配置';$('setDetect').textContent='重新体检';
 blocks.health.append($('setDetect'));
 $('prefTabs').onclick=e=>{const b=e.target.closest('button');if(b)showPrefPage(b.dataset.tab)};
 $('prefTabs').onkeydown=e=>{
   const step={ArrowUp:-1,ArrowLeft:-1,ArrowRight:1,ArrowDown:1}[e.key];
   if(!step)return;
   e.preventDefault();const index=prefTabs.findIndex(t=>t[0]===e.target.dataset.tab);
   showPrefPage(prefTabs[(index+step+prefTabs.length)%prefTabs.length][0])
 };
 $('exitPrefs').onclick=exitPreferences;
 prefs.addEventListener('click',e=>{if(e.target===prefs)exitPreferences()});
 document.addEventListener('keydown',e=>{
   if(prefs.hidden||!$('modal').hidden||!$('onboard').hidden)return;
   if(e.key==='Escape'){
    e.preventDefault();e.stopImmediatePropagation();exitPreferences()
   }
   if(e.key==='Tab'){
    const controls=Array.from($('prefsBox').querySelectorAll('button:not([disabled]),input:not([disabled]),select:not([disabled]),a[href]')).filter(b=>b.tabIndex>=0&&b.getClientRects().length);
    const target=controls[e.shiftKey?0:controls.length-1];
    if(document.activeElement===target){e.preventDefault();controls[e.shiftKey?controls.length-1:0].focus()}
   }
 },true)
}
function showPrefPage(tab){
 if(!prefTabs.some(t=>t[0]===tab))tab='general';
 for(const [id] of prefTabs){
    const active=id===tab;
    $('tab-'+id).setAttribute('aria-selected',String(active));$('tab-'+id).tabIndex=active?0:-1;
    $('pane-'+id).hidden=!active;
 }
 document.querySelector('#prefsBox .set-foot').hidden=!['model','library','connect','rules'].includes(tab);
 $('prefPanes').scrollTop=0;$('tab-'+tab).focus({preventScroll:true});
}
async function openPreferences(tab='general'){
 if(!$('prefsLayer').hidden){showPrefPage(tab);return}
 prefsOrigin=document.activeElement;
 $('prefsLayer').hidden=false;
 document.querySelector('.desktop').inert=true;
 document.body.classList.add('prefsOpen');
 showPrefPage(tab);
 $('prefPanes').inert=true;
 try{await loadSettings();renderHealth();if(!S.health)loadHealth()}
 finally{$('prefPanes').inert=false}
}
async function exitPreferences(){
 if(preferencesClosing)return;
 preferencesClosing=true;
 try{
  if(S.settingsDirty){
    const ok=await askConfirm({title:'有未保存的配置',body:'关闭后将放弃本次修改。通用偏好已经自动保存。',okText:'放弃修改',cancelText:'继续编辑'});
    if(!ok){$('exitPrefs').focus();return}
    renderSettings()
  }
  pickerSession++;$('prefsLayer').hidden=true;document.body.classList.remove('prefsOpen');
  document.querySelector('.desktop').inert=false;
  const back=prefsOrigin?.getClientRects().length?prefsOrigin:$(innerWidth>900?'profileToggle':'smallProfile');
  back.focus({preventScroll:true});
 }finally{preferencesClosing=false}
}
function mount(){
 mountAccount();mountSpace();buildPreferences();
}
return {mount,reset,fillRules,readRules,updateSidebar:renderFolders,openPreferences,initialPage,shouldSend,syncFolders,refreshFolders,historyHeading,moveDialog,
  get folder(){return nowProject},set folder(id){nowProject=id;renderFolders()},
  get name(){return folderName(nowProject)}, get filter(){return selectedHistory},
  clearFilter(){selectedHistory='';renderFolders()},
  remember(id){saveLocal('lastQuestion',id)},
  get byName(){return preferences.sort==='name'}
};
})();
