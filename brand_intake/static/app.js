'use strict';
const $ = (sel,root=document)=>root.querySelector(sel);
const $$ = (sel,root=document)=>Array.from(root.querySelectorAll(sel));
const app = $('#app'), modal = $('#modal');
const h = val => String(val??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const paths = {
  plus:'M12 5v14M5 12h14', x:'M6 6l12 12M6 18 18 6',check:'m4 12 5 5L20 6',
  cloud:'M6 18a4.5 4.5 0 0 1-.7-8.9 7 7 0 0 1 13.2.2A4.5 4.5 0 0 1 18 18M9 15l2 2 4-5',
  help:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 1 1 4 2.8c-1 .4-1 1.2-1 2M12 17h.01',
  arrow:'M4 12h16m-6-6 6 6-6 6',back:'M20 12H4m6-6-6 6 6 6',chev:'m9 6 6 6-6 6',down:'m6 9 6 6 6-6',
  edit:'m13.5 6.5 4 4M4 20l5-1L21 7l-4-4L5 15zM4 20h16',
  tag:'M3 4h10l8 8-9 9-9-9zM8 9a1 1 0 1 1 0-2 1 1 0 1 1 0 2',
  store:'M4 11v10h16V11M2 10l2-7h16l2 7a3.3 3.3 0 0 1-6.6 0 3.4 3.4 0 0 1-6.8 0A3.3 3.3 0 0 1 2 10ZM9 21v-5h6v5',
  pin:'M20 10c0 5-8 12-8 12s-8-7-8-12a8 8 0 1 1 16 0M15 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
  phone:'M4 3h5l2 5-3 2c1 3 3 5 6 6l2-3 5 2v4c0 2-1 3-3 2C9 20 4 15 3 6c0-2 0-3 1-3Z',
  file:'M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zM14 2v6h6M8 12h8m-8 4h6',
  layers:'M3 7l9-5 9 5-9 5zM3 12l9 5 9-5M3 17l9 5 9-5',
  save:'M12 3v12m-5-5 5 5 5-5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4',
  folder:'M3 19V5q0-2 2-2h5l3 3h6q2 0 2 2v11q0 2-2 2H5q-2 0-2-2ZM3 10h18',
  bulb:'M9 17c0-3-4-4-4-9a7 7 0 0 1 14 0c0 5-4 6-4 9H9Zm1 4h4M12 17v-5',
  cycle:'M3 11a9 9 0 0 1 15-6l3 3M21 3v5h-5M21 13a9 9 0 0 1-15 6l-3-3M3 21v-5h5',
  lock:'M6 10h12q2 0 2 2v7q0 2-2 2H6q-2 0-2-2v-7q0-2 2-2ZM7 10V7a5 5 0 0 1 10 0v3M12 14v3',
  shield:'m12 2 8 3v6c0 5-3 8-8 11-5-3-8-6-8-11V5zM8.5 11.5l2.5 2.5 4.5-5',
  clock:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 6v6l4 2',
  chat:'M5 4h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-9l-6 4v-4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2ZM7 9h9M7 13h6',
  trash:'M3 6h18M6 6l1 15h10l1-15M9 6V3h6v3M10 10v7m4-7v7'
};
function icon(k,n=18){
  if(k==='spark')return `<svg aria-hidden="true" width="${n}" height="${n}" viewBox="0 0 24 24" fill="currentColor"><path d="M9.4 3C11 10 12 11 19 13c-7 2-8 3-9.6 10C8 16 7 15 0 13c7-2 8-3 9.4-10ZM19 0c.8 3.7 1.5 4.4 5 5.2C20.5 6 19.8 7 19 10c-.9-3-1.5-4-5-4.8C17.5 4.4 18 3.7 19 0Z"/></svg>`;
  return `<svg aria-hidden="true" width="${n}" height="${n}" viewBox="0 0 24 24" stroke="currentColor" fill="none" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8"><path d="${paths[k]}"/></svg>`;
}
const kinds={other:"经营信息",usual_practice:"日常做法",rule:"明确规则",case:"单次案例",requirement:"要求或目标",result:"实测结果",customer_question:"顾客提问"};
let info={}, s=null, panel="intake", draft={}, timer, working=false, fetching=false, turn=0;
let err="",guideError="", library=[], modalState=null;
const P=()=>s?.profile, id=()=>P()?.id;
const entries=()=>[...P().facts,...P().questions];
const current=()=>entries().filter(f=>['pending','disputed','confirmed'].includes(f.status));
const ordinary=()=>current().filter(f=>!Object.values(s.basic).includes(f.id));
const find=k=>entries().find(i=>i.id===k);
const businesses=()=>P().businesses.filter(b=>b.status!=='rejected');
const scopeName=k=> k==='brand'?'品牌通用':businesses().find(b=>b.id===k)?.name||'归属待定';
const isPublic=f=>f.status==='confirmed'&&f.visibility==='public'&&!P().hold_ids.includes(f.id);
const read=(key,def)=>{try{return JSON.parse(localStorage.getItem('bi2.'+key))??def}catch{return def}};
const write=(key,v)=>{try{localStorage.setItem('bi2.'+key,JSON.stringify(v))}catch{}};
const activeGuide=()=>draft.guide?.question?draft.guide:null;
const defaults=()=>({name:P()?.brand.name||'',area:find(s?.basic?.area)?.value||'',contact:find(s?.basic?.contact)?.value||''});
function notify(text){clearTimeout(timer);$('#toast').textContent=text;$('#toast').classList.add('on');timer=setTimeout(()=>$('#toast').classList.remove('on'),3100)}
function locked(val){working=val;document.body.classList.toggle('busy',val);$$('button,input,textarea,select').forEach(el=>{
 if(val&&!el.disabled){el.disabled=true;el.dataset.busy='1'}
 if(!val&&el.dataset.busy){el.disabled=false;delete el.dataset.busy}
})}
async function api(action,params={}){
 const r=await fetch('/api/'+action,{method:'POST',headers:{'Content-Type':'application/json','X-Brand-Intake':'1'},
 body:JSON.stringify({id:id(),version:s?.version,...params})});
 const data=await r.json();if(!r.ok)throw new Error(data.message||'未能完成，请重试。');
 if(action==='open'&&data.busy){
  const loading=$('.loading');if(loading)loading.textContent='上次提交还在整理，完成后将自动打开…';
  await new Promise(done=>setTimeout(done,700));return api('open',params)
 }
 return data
}
function snapshot(){
 if(!s||panel!=='intake')return;
 for(const k of ['name','area','contact','text','scope'])if($('#'+k))draft[k]=$('#'+k).value;
 write(id(),draft)
}
function setSession(data){
 turn++;fetching=false;err=guideError='';s=data;
 const old=read(id(),{});
 draft={...defaults(),text:'',scope:'',skipped:[],...old};
 if(old.version!==s.version){
  Object.assign(draft,defaults());draft.guide=null;draft.scope='';
  const last=P().inputs.at(-1);
  if(last?.source==='merchant'&&last.status==='applied'&&last.text===draft.text.trim()&&last.business_id===(old.scope||null))draft.text=''
 }
 draft.version=s.version;
 if(P().inputs.some(u=>u.source==='merchant'&&u.status==='applied')||businesses().length||ordinary().length)draft.started=true;
 if(!draft.guide&&P().clarifications.length&&!draft.finished)draft.guide={question:P().clarifications[0],necessary:true};
 write('last',id());write(id(),draft);panel='intake';render()
}
function accept(data){
 s=data;draft.version=s.version;
 if(draft.scope&&draft.scope!=='brand'&&!businesses().some(b=>b.id===draft.scope)){draft.scope='';draft.guide=null}
 write(id(),draft);
}
function stateLabel(f){
 return f.status==='pending'?(f.issue||!f.scope?'待澄清':'待确认'):f.status==='disputed'?'已暂停':isPublic(f)?'可写作':f.visibility==='private'?'仅内部':'已确认';
}
function option(k,v,sel){return `<option value="${h(k)}" ${k===sel?'selected':''}>${h(v)}</option>`}
function scopeOptions(sel,auto=true){
 return (auto?option('','自动识别业务',sel):'')+option('brand','品牌通用',sel)+businesses().map(b=>option(b.id,b.name,sel)).join('')
}
function input(k,title,value,place,extra=''){
 return `<label class="field">${title}<input id="${k}" value="${h(value)}" placeholder="${h(place)}" maxlength="240" autocomplete="off" ${extra}></label>`
}
function spin(){return '<span class="spinner"></span>'}
function heading(){
 return `<div class="pagehead"><h1>${panel==='library'?'我的档案':'品牌资料'}</h1><div class="tools">${panel!=='library'?`<span id="sync">${icon('cloud',17)}${savedText()}</span>`:''}<button class="btn small" data-a="new">${icon('plus',17)}新建档案</button></div></div>`
}
function savedText(){return draft.text||!s||draft.name!==defaults().name||draft.area!==defaults().area||draft.contact!==defaults().contact?'草稿已保存在本机':'已保存到本机'}
function hero(){
 if(info.mode==='manual')return `<div class="hero"><div class="eyebrow">${icon('edit')} 手动填写</div><h2>先认识一下你的品牌</h2><p>当前未启用模型。你可以添加业务，自己整理和授权资料。</p><img src="/storefront.svg" alt=""></div>`;
 return `<div class="hero"><div><div class="eyebrow">${icon('spark',17)} AI 填写助手</div><h2>先认识一下你的品牌</h2>
 <p>简单说几句，我会根据你的业务帮你完善资料。</p></div><img src="/storefront.svg" alt=""></div>`
}
function intro(){
 return `${hero()}<div class="content">
 ${input('name','品牌名称 <small>选填</small>',draft.name,'店名、公司名或你平时使用的称呼')}
 <div class="field"><div class="between"><label for="text">你主要提供什么产品或服务？</label>
 ${info.mode==='manual'?'':`<button class="link hint" data-a="ideas">${icon('bulb',16)}不知道怎么写</button>`}</div>
 ${editor('像和顾客聊天一样，简单说说你做什么、卖什么，或最近接了什么单。')}</div>
 <details id="optional" ${draft.expanded?'open':''}><summary>${icon('plus',16)} 补充经营地区和联系方式 <small>选填</small></summary>
 <div class="pair">${input('area','经营地区',draft.area,'城市、街区或服务范围')+input('contact','联系方式',draft.contact,'电话、邮箱等')}</div>
 <p class="muted">默认仅内部可见，联系方式无需交给模型。</p></details>
 ${warning()}
 <div class="foot"><button class="link secondary" data-a="manual">直接手动填写</button>
 <button data-a="submit" id="submit" class="btn primary">${info.mode==='manual'?'手动记录':'开始整理'} ${icon('arrow',19)}</button></div></div>`
}
function warning(){
 if(!err)return '';
 return `<div class="notice error">原话已保留，这次没能可靠地整理。可补充说明后再试，或直接核对原话。
 <button class="link" data-a="use-text">用这段原话手动保存 ${icon('chev',14)}</button>
 <details><summary>查看原因</summary>${h(err)}</details></div>`
}
function editor(placeholder){
 return `<div class="editor"><textarea id="text" maxlength="2500" placeholder="${h(placeholder)}" aria-label="经营情况">${h(draft.text)}</textarea><div><span id="count">${draft.text?.length||0}</span> / 2500</div></div>`
}

function conversation(){
 const g=activeGuide(), q=fetching?'正在想一个适合你的问题…':g?.question||'还有什么想让顾客知道？';
 const last=P().inputs.filter(u=>u.source==='merchant'&&u.status==='applied').at(-1);
 const n=last?current().filter(f=>f.evidence.at(-1).input_id===last.id).length:0;
 return `<div class="content conversation">
 <div class="between"><div class="eyebrow">${icon('spark')} ${info.mode==='manual'?'手动填写':g?.necessary?'需要澄清':'AI 填写助手'}</div>
 <button class="link secondary" data-a="finish">先到这里 ${icon('chev',15)}</button></div>
 ${last?`<div class="capture"><div><span>${icon('check',16)} ${n?'上次整理了 '+n+' 条资料':'已保留上次输入'}</span>
 <button data-a="history" class="link secondary">查看原话</button></div><p>${h(last.text)}</p></div>`:''}
 ${P().notices.map(x=>`<p class="notice">${h(x)}</p>`).join('')}
 <div class="question"><h2>${fetching?spin():''}${h(q)}</h2>
 ${!fetching&&g?.why?`<p class="muted">${h(g.why)}</p>`:''}
 ${guideError?`<p class="notice">${h(guideError)}</p>`:''}
 ${!fetching&&g?.hints?.length?`<div class="chips"><span>换个角度问我</span>${g.hints.map((x,i)=>`<button data-a="hint" data-k="${i}">${h(x)} ${icon('chev',13)}</button>`).join('')}</div>`:''}</div>
 <div class="between response"><select id="scope" aria-label="这段话属于哪项业务">${scopeOptions(draft.scope)}</select>
 ${info.mode==='manual'?'':`<button class="link" data-a="guide" ${fetching?'disabled':''}>${icon('cycle',15)}${g?'换个问题':'给我一个提示'}</button>`}</div>
 ${editor(g?'用自己的话回答就好。想聊别的业务，可以切换上面的范围。':'可以补充产品、做法、条件或顾客常问的问题。')}
 ${warning()}
 <div class="foot"><div class="row"><button class="link secondary" data-a="manual">${icon('edit',16)}手动添加</button>
 ${g?'<button class="link secondary" data-a="skip">跳过</button>':''}</div>
 <button class="btn primary" id="submit" data-a="submit">${info.mode==='manual'?'手动记录':'整理回答'} ${icon('arrow',18)}</button></div></div>`
}
function finished(){
 const n=current().filter(f=>f.status==='pending').length,m=current().filter(isPublic).length;
 return `<div class="content finished"><div class="eyebrow">${icon('check',19)} 已保存到本机</div>
 <h2>${h(P().brand.name||'你的品牌')} · 档案小结</h2>
 <p>已整理 ${businesses().length} 项业务，${n} 条资料待确认，${m} 条可用于写作。</p>
 <div class="actions"><button class="btn primary" data-a="${n?'review':'export'}">${n?'核对资料':'预览与导出'} ${icon('arrow')}</button><button class="btn" data-a="continue">继续补充</button></div></div>`
}
function itemText(f){return `<div class="value">${h(f.value)}</div>${Object.keys(f.qualifiers).length?`<div class="quals">${Object.entries(f.qualifiers).map(([k,v])=>h(k)+' '+h(v)).join(' · ')}</div>`:''}`}
function factBadge(f){return `<span class="badge ${isPublic(f)?'good':f.status==='pending'?'pending':''}">${stateLabel(f)}</span>`}
function empty(){
 return `<div class="empty"><svg aria-hidden="true" width="74" height="62" viewBox="0 0 90 74">
 <ellipse cx="45" cy="65" rx="32" ry="4" fill="#ede6de"/><path fill="#ffc991" d="M14 52V18q0-5 5-5h19l8 8h23q5 0 5 5v31H17z"/>
 <g transform="rotate(-9 42 33)"><rect x="26" y="9" width="39" height="43" rx="4" fill="#fff8ef" stroke="#efd3b7"/><path d="M34 18h12m-12 6h23" fill="none" stroke="#ecb184" stroke-width="2.5" stroke-linecap="round"/></g>
 <path fill="#ffab6b" d="M15 58l-4-24q0-4 4-4h59q5 0 4 5l-4 23q-1 5-6 5H21q-5 0-6-5"/><path d="M39 40h13" fill="none" stroke="white" stroke-linecap="round" stroke-width="4"/>
 <path fill="#ffac48" d="m76 8 2.1 5.9L84 16l-5.9 2.1L76 24l-2-5.9-6-2.1 6-2.1z"/><path d="m5 17 4 3m-7 4 5 1" stroke="#f3b98a" stroke-width="2" stroke-linecap="round"/></svg>
 <div>还没有产品或服务</div><p>${info.mode==='manual'?'点击上方加号，添加一项业务':'介绍业务后，AI 会在这里分类整理'}</p></div>`
}
function preview(){
 const rows=ordinary(), b=businesses(), n=rows.filter(f=>f.status==='pending').length;
 const line=(key,ic,label,empty)=>`<div class="basic-line">${icon(ic,16)}${label}<span id="pv-${key}" class="${draft[key]?'':'ghost'}">${h(draft[key]||empty)}</span></div>`
 const group=(scope,name)=>{
   const facts=rows.filter(f=>f.scope===scope), isBiz=scope&&scope!=='brand';
   return `<div class="business"><div class="between"><button class="biz-title" data-a="${isBiz?'editbiz':'review'}" data-k="${h(scope||'')}">${icon(isBiz?'layers':'file',16)}${h(name)}${isBiz?icon('edit',14):''}</button>
   ${scope?`<button class="link" data-a="about" data-k="${h(scope)}">补充 ${icon('plus',14)}</button>`:''}</div>
   ${facts.length?facts.map(f=>`<button class="factline" data-a="detail" data-k="${f.id}"><div><div class="tiny">${h(f.kind==='customer_question'?'顾客提问':f.label)}</div>${itemText(f)}</div>${factBadge(f)}</button>`).join(''):'<p class="muted">暂时没有具体资料</p>'}</div>`
 };
 return `<aside class="card preview"><div class="between preview-title"><h3>${icon('file',21)}档案预览</h3>
 <button data-a="export" class="link secondary" title="预览并导出">${icon('save',17)} 导出</button></div>
 <div class="basic-block"><div class="between"><h4>基础信息</h4><button data-a="base" class="iconbtn" aria-label="编辑基础信息">${icon('edit',16)}</button></div>
 ${line("name","store","品牌名称","待填写") + line("area","pin","经营地区","未填写") + line("contact","phone","联系方式","未填写")}</div>
 <div class="biz-block"><div class="between"><h4>产品与服务${b.length?` <span class="tag">${b.length}</span>`:''}</h4><button data-a="addbiz" class="iconbtn" aria-label="添加业务">${icon('plus',19)}</button></div>
 ${!b.length&&!rows.length?empty():''}
 ${rows.some(f=>!f.scope)?group(null,'归属待定'):''}
 ${rows.some(f=>f.scope==='brand')?group('brand','品牌通用'):''}
 ${b.map(o=>group(o.id,o.name)).join('')}</div>
 ${current().length||b.length?`<button data-a="review" class="btn whole accent">${icon('check')} 核对与授权 ${n?' · '+n+' 条待确认':''}</button>`:''}
 <div class="safe">${icon("shield",16)}只有经你确认并授权的资料才会用于写作</div></aside>`
}
function render(){
 const lib=panel==='library';
 $$('nav button').forEach(b=>b.classList.toggle('current',(b.dataset.a==='library')===lib));
 if(lib){
  app.innerHTML=heading()+`<div class="records">${library.length?library.map(r=>`<button class="card record" data-a="open" data-k="${r.id}"><h3>${icon('folder',21)}${h(r.name||'未命名品牌')}</h3><div>${h(r.businesses.join('、')||'暂无业务')}</div><p>${r.confirmed} 条已确认 · ${r.pending} 条待确认</p><div class="between muted">${new Date(r.updated*1000).toLocaleString('zh-CN')}${icon('chev')}</div></button>`).join(''):'<p class="muted">还没有保存的档案。</p>'}</div>`;
  return
 }
 app.innerHTML=heading()+`<div class="layout"><section><div class="card maincard">${!draft.started?intro():draft.finished?finished():conversation()}</div>
 <div class="under"><span>${icon('lock',14)} 资料保存在本机，可随时回来修改</span>
 ${P().inputs.length?`<button class="link secondary" data-a="history">${icon('clock',15)} 填写记录</button>`:''}</div></section>${preview()}</div>`;
}
function dialog(title,body,actions='',wide=false,permissions=''){
 modal.className=wide?'wide':'';
 modal.innerHTML=`<div class="dlghead"><h2 id="dialog-title">${h(title)}</h2><button class="iconbtn" data-a="close" aria-label="关闭">${icon('x',20)}</button></div>
 <div class="dlgbody">${body}</div>${permissions?`<div class="permissions">${permissions}</div>`:''}
 <div id="dialog-error" role="alert"></div>${actions?`<div class="dlgfoot">${actions}</div>`:''}`;
 if(!modal.open)modal.showModal();
 $('.dlgbody',modal).scrollTop=0;
}
const act=(a,text,pri=true,key='')=>`<button data-a="${a}" data-k="${h(key)}" class="btn ${pri?'primary':''}">${text}</button>`;
const checkbox=(key,title,checked=false)=>`<label class="tick"><input type="checkbox" id="${key}" ${checked?'checked':''}>${title}</label>`;
function baseDialog(){
 const fields=[['name','品牌名称','可以暂时不填'],['area','经营地区','所在地、服务范围或常驻区域'],['contact','联系方式','电话、微信或邮箱']];
 dialog('基础信息','<p class="muted">所有信息均为选填。默认仅内部可见。</p>'+fields.map(([k,t,ph])=>{
 const pub=k==='name'?P().brand.public:(s.basic[k]&&isPublic(find(s.basic[k])));
 return `<div class="setting">${input('basic-'+k,t,draft[k],ph)}${checkbox('share-'+k,'允许用于对外写作',pub&&defaults()[k]===draft[k])}</div>`
 }).join(''),act('close','取消',false)+act('save-base','保存基础信息'));
}
function businessDialog(key){
 const b=businesses().find(x=>x.id===key);
 dialog(b?'修改业务名称':'添加产品或服务',input('biz','业务名称',b?.name||'','填写这项产品、服务或项目的名称')+
 `<p class="muted">${b?'更名会暂停该业务的写作授权，请核对后重新授权。':'具体的经营细节可以稍后再补。'}</p>`,
 (b?.status==='pending'?act('reject-biz','忽略这项业务',false,key):'')+act('save-biz',b?'保存修改':'添加业务',true,key));
}
function evidence(f){
 return `<details class="sources"><summary>${icon('clock',15)} 查看依据与修改记录</summary>${[...f.evidence].reverse().map(e=>{
  const u=P().inputs.find(x=>x.id===e.input_id);
  return `<div><small>${u.source==='manual'?'手动记录':'商家原话'} · ${h(new Date(u.at).toLocaleString('zh-CN'))}</small>
 ${u.question?`<p>当时的问题 · ${h(u.question)}</p>`:''}<blockquote>${h(e.quote)}</blockquote></div>`
 }).join('')}</details>`
}
function factDialog(key='',scope='brand',editing=false){
 const f=find(key);if(f&&Object.values(s.basic).includes(f.id))return baseDialog();
 const disabled=f?.status==='disputed'&&current().some(x=>x.status==='pending'&&x.replaces===key);
 if(f&&!editing){
   const pending=f.status==='pending', allowed=isPublic(f);
   const before=f.replaces?find(f.replaces):null;
   dialog('资料详情',`<div class="between"><strong>${h(scopeName(f.scope))} · ${h(f.label)}</strong>${factBadge(f)}</div>
   <div class="quote">${itemText(f)}<p class="tiny">${kinds[f.kind]}</p></div>
   ${before?`<p class="muted">上一版 · ${h(before.value)}</p>`:''}
   ${f.issue?`<p class="notice">${h(f.issue.replace(/\bS\d+\s*中\s*/g,''))}</p>`:''}
   ${disabled?'<div class="notice">这条说法已暂停，请先核对新版本。</div>':''}
   ${evidence(f)}
   <div class="detailactions">${!disabled?act('edit','修改内容或归属',false,key):''}
   ${act('remove',pending?'拒绝候选':'删除资料',false,key)}</div>
   ${pending&&!f.issue?checkbox("one-share","确认时也允许这条资料及业务名用于写作"):''}`,
   disabled||f.issue?'':pending?act('approve','确认属实',true,key):f.status==='disputed'?act('approve','重新确认旧版',true,key):act(allowed?'private':'public',allowed?'撤回写作许可':'允许这条资料及业务名用于写作',true,key));
   return
 }
 const qualifiers=Object.entries(f?.qualifiers||{});
 dialog(f?'修改资料':'手动添加资料',`<div class="pair">
 <label class="field">适用范围<select id="owner">${f&&!f.scope?'<option value="">请选择归属</option>':''}${scopeOptions(f?f.scope:scope,false)}</select></label>
 <label class="field">信息类型<select id="kind">${Object.entries(kinds).map(([k,n])=>option(k,n,f?.kind||'other')).join('')}</select></label></div>
 ${input('label','资料名称',f?.label,'可以自定义，如预约方式、交付条件')}
 <label class="field">具体内容<textarea id="value" rows="3" maxlength="4000" placeholder="保留对象、数字、时间和适用条件。">${h(f?.value)}</textarea></label>
 <div id="quals">${qualifiers.map(([k,v])=>qual(k,v)).join('')}</div>
 <button data-a="qual" class="link">${icon('plus',16)}添加限定条件</button>
 ${f?evidence(f):''}<hr>
 ${checkbox('one-share','允许这条资料及相关业务名用于写作')}`,act('close','取消',false)+act('save-fact','确认并保存',true,key));
}
function qual(k='',v=''){
 return `<div class="qual"><input placeholder="限定名称" value="${h(k)}"><input placeholder="具体条件" value="${h(v)}"><button data-a="dropqual" class="iconbtn" aria-label="移除条件">${icon('x')}</button></div>`
}
function reviewDialog(){
 const html=[...businesses().map(b=>b.id),'brand',null].map(key=>{
   const rows=ordinary().filter(f=>f.scope===key);
  const pending=businesses().some(b=>b.id===key&&b.status==='pending');
  if(!rows.length&&!pending)return '';
  return `<section class="review-group"><h4>${h(scopeName(key))}${pending?'<small> · 选择下方资料会一并确认业务</small>':''}</h4>
   ${!rows.length?act('approve-biz','确认这项业务',false,key):''}
   ${rows.map(f=>{
     const locked=!!f.issue||!key||f.status==='disputed'||isPublic(f)||f.visibility==='private';
     const checked=!locked&&f.status==='pending'&&!f.replaces&&!f.individual;
     const label=f.replaces?'修订，单独勾选':f.individual&&f.status==='pending'?'请单独核对':kinds[f.kind];
     return `<div class="review-line"><input type="checkbox" aria-label="选择${h(f.label)}" data-select="${f.id}" ${locked?'disabled':''} ${checked?'checked':''}>
     <button class="review-text" data-a="detail" data-k="${f.id}"><div class="tiny">${h(f.label)} · ${label}</div>${itemText(f)}
     ${f.status==='pending'?`<div class="origin">依据 · ${h(f.evidence.at(-1).quote)}</div>`:''}</button>
     <button data-a="detail" data-k="${f.id}">${factBadge(f)}${icon('chev',14)}</button></div>`
   }).join('')}</section>`
 }).join('');
 dialog('核对与授权',`<p class="muted">核对所选内容和归属。点击资料可修改、拒绝或查看原话，未选择的资料保持原状。</p>
 ${html||'<p>暂无业务资料，基础信息可单独设置。</p>'}`,
 act('export','预览导出',false)+act('batch','确认所选'),true,`
 ${P().brand.name&&!P().brand.public?checkbox('share-brand','允许写作时使用品牌名称「'+h(P().brand.name)+'」'):''}
 ${checkbox('share-all','同时允许所选资料和相关业务名用于对外写作')}`);countSelected();
}
function countSelected(){
 const count=$$('[data-select]:checked',modal).length, share=$('#share-all')?.checked;
 const b=$('[data-a="batch"]',modal);
 b.textContent=(share?'确认并授权':'确认所选')+(count?' · '+count:'');
}
function history(){
 dialog('填写记录',[...P().inputs].reverse().map(u=>`<div class="quote"><div class="tiny">${h(new Date(u.at).toLocaleString('zh-CN'))} · ${u.source==='manual'?'手动编辑':u.status==='failed'?'未能整理':'商家输入'}</div>${u.question?`<p>${h(u.question)}</p>`:''}${h(u.text)}</div>`).join('')||'暂无记录')
}
function exportDialog(){
 dialog('预览与导出',`<label class="field">导出范围<select id="exports">
 <option value="*">全部已授权资料</option><option value="brand">仅品牌通用</option>
 ${businesses().filter(b=>b.status==='confirmed').map(b=>option(b.id,b.name+' + 品牌通用','')).join('')}
 <option value="internal">内部完整档案（含原文和私密内容）</option></select></label>
 <div id="pack" class="pack"></div>`,act('review','核对与授权',false)+act('download',icon('save')+' 下载 JSON'),true);
 return loadExport()
}
async function loadExport(){
 const scope=$('#exports').value,internal=scope==='internal';modalState=null;
 const root=$('#pack');root.innerHTML=spin();
 const data=await api('export',internal?{purpose:'internal'}:{scope});
 if(!modal.open||root!==$('#pack')||scope!==$('#exports').value)return;
 const rows=[...data.facts,...data.questions];
 root.innerHTML=internal?'<p class="notice">仅供内部保管，包含全部原话、待确认资料和历史。请勿用于公开内容。</p>':
 `<p class="muted">仅含已授权资料，省略内部原文和修改历史。</p>
 ${data.brand.name?`<h4>${h(data.brand.name)}</h4>`:''}
 ${rows.length?rows.map(f=>`<div class="quote"><div class="tiny">${h(f.business_name||'品牌通用')} · ${h(f.label)} · ${kinds[f.kind]}</div>${itemText(f)}</div>`).join(''):'<div class="notice">当前范围没有可写作的资料。请先核对资料并勾选允许写作。</div>'}`;
 root.innerHTML+=`<details><summary>查看 JSON</summary><pre>${h(JSON.stringify(data,null,2))}</pre></details>`;
 modalState={data,scope};
}
async function persistBasic(){
 const changed={};
 for(const [k,v] of Object.entries(defaults()))if(v!==draft[k].trim())changed[k]=draft[k].trim();
 if(Object.keys(changed).length){accept(await api('basic',changed));Object.assign(draft,defaults());write(id(),draft)}
}
function forgetGuide(){
 turn++;fetching=false;guideError='';
 const old=activeGuide();if(old)draft.skipped=[...(draft.skipped||[]),old.question].slice(-12);
 draft.guide=null;
}
function nextScope(exclude){
 const admissible=businesses().filter(b=>{
  const facts=current().filter(f=>f.scope===b.id);
  return !facts.length||facts.some(f=>f.visibility!=='private'&&!P().hold_ids.includes(f.id))
 });
 const count=b=>ordinary().filter(f=>f.scope===b.id).length;
 const ordered=admissible.sort((a,b)=>count(a)-count(b));
 return (ordered.find(b=>b.id!==exclude)||ordered[0])?.id||'';
}
async function ask(scope='',focus=''){
 forgetGuide();const step=turn;
 err='';draft.scope=scope;draft.started=true;draft.finished=false;
 if(info.mode==='manual'){guideError='当前为手动模式，可直接添加业务和资料。';render();return}
 fetching=true;write(id(),draft);render();
 try{
  const data=await api('guide',{scope:scope||null,skipped:draft.skipped,focus});
  if(step!==turn)return;
  snapshot();if(draft.text.trim())return;
  const g=data.guide;draft.guide=g.question?g:null;draft.scope=g.scope||scope;
  if(!g.question)guideError='已经有一些具体资料了。你可以先核对，也可以继续补充。';
 }catch(e){if(step===turn)guideError=e.message}
 finally{
  if(step===turn){
   fetching=false;snapshot();
   if(panel==='intake'&&!draft.text.trim()){draft.scope=draft.guide?.scope||scope;write(id(),draft);render()}
   else if($('[data-a="guide"]')){$('[data-a="guide"]').disabled=false;$('.question').innerHTML='<h2>继续补充你的业务</h2>'}
  }
 }
}
async function submit(){
 if(!draft.text?.trim()){notify('先说一句你的经营情况，或点「不知道怎么写」。');$('#text').focus();return}
 if(info.mode==='manual'){
  await persistBasic();return command('use-text')
 }
 const g=activeGuide(), prev=draft.scope;
 if(!draft.started)await persistBasic();
 const data=await api('ingest',{text:draft.text.trim(),scope:prev||null,question:g?.question||null});
 accept(data);err=data.error||'';
 if(data.error){render();return}
 forgetGuide();draft.text='';draft.scope='';draft.started=true;
 const status=P().inputs.at(-1).status;
 if(P().stopped)draft.finished=true;
 if(P().clarifications.length)draft.guide={question:P().clarifications[0],necessary:true};
 write(id(),draft);render();
 if(!draft.guide&&!draft.finished&&status==='applied')void ask(nextScope(prev));
 else if(status==='skipped')notify('已跳过，你可以随时换个方向。')
}
async function update(route,data,notice='已保存'){
 const answer=await api(route,data);
 accept(answer);
 if(route==='basic')Object.assign(draft,defaults());
 if(draft.guide?.necessary&&!P().clarifications.length)forgetGuide();
 if(route==='business'||route==='fact')draft.started=true;
 if(route==='fact'&&$('#value')?.dataset.original){
  draft.text='';err='';forgetGuide()
 }
 if(route==='business'&&draft.guide)forgetGuide();
 if(draft.guide?.scope&&draft.guide.scope!=='brand'&&!businesses().some(b=>b.id===draft.guide.scope))forgetGuide();
 write(id(),draft);modal.close();render();notify(notice);
}
async function approve(keys,share,brand=false){
 const operations=[],owners=new Set();
 const op=(action,id)=>operations.push({action,id});
 for(const key of keys){
  const f=find(key);
  if(!f)throw new Error('这条资料已变动，请刷新核对。');
  if(businesses().some(b=>b.id===f.scope&&b.status==='pending')&&!owners.has(f.scope)){
   op('confirm',f.scope);owners.add(f.scope)
  }
  if(f.status!=='confirmed')op('confirm',key);
  if(share)op('public',key)
 }
 if(!operations.length&&!brand)throw new Error('请选择待确认资料，已确认的资料可勾选写作授权。');
 if(operations.length)accept(await api('review',{operations}));
 if(brand)accept(await api('basic',{name_public:true}));
 modal.close();render();notify(share?'已确认并授权，可在导出中查看':'已保存核对结果');
}
async function command(a,k,button){
 if(a==='close'){modal.close();return}
 if(a==='help'){
  dialog('使用帮助',`<h4>从一句话开始</h4><p>说说你提供的产品或服务。可以不填品牌名，先试着描述一件顾客常找你做的事。</p>
  <h4>按业务补充</h4><p>助手会从已知内容里挑一个细节提问。点击回忆角度只会换一种问法。你可以跳过、换业务，也可以直接手动添加。</p>
  <h4>你决定哪些资料可以写进内容</h4><p>点击资料可看原话、改归属或拒绝候选。核对时可同时允许写作。完整内部档案含私人资料，请妥善保管。</p>
  <h4>当前模型</h4><p>${h(info.model||'未启用模型')} · ${info.mode==='local'?'本机运行，原话不发往云端':info.mode==='api'?'输入和必要上下文会发往配置的服务':'请按 README 配置模型后重启'}</p>
  <p class="muted">已整理的档案存放在本机，没提交的草稿留在当前浏览器。此页面由本机服务提供，请在个人设备上使用。</p>`,act('close','明白了'));return
 }
 if(a==='new'||a==='open'||a==='library'||a==='intake'){
  if(panel==='intake'&&s)await persistBasic();
  turn++;fetching=false;
  if(a==='intake'){panel='intake';render();return}
  if(a==='library'){const r=await api('sessions');library=r.sessions;panel='library';render();if(r.unreadable)notify('有档案无法读取，原文件已保留。');return}
  if(a==='new'&&panel==='intake'&&!P().inputs.length&&!draft.text&&!draft.name&&!draft.started){$('#name').focus();return}
  setSession(await api(a==='open'?'open':'create',{id:k||null}));
  window.scrollTo(0,0);return
 }
 if(a==='ideas'){
  await persistBasic();void ask('');return
 }
 if(a==='guide'||a==='hint'||a==='about'){
  if(!draft.started)await persistBasic();
  const focus=a==='hint'?activeGuide()?.hints[Number(k)]:'';
  const scope=a==='about'?k:a==='hint'?draft.scope:nextScope(draft.scope);
  if(draft.text?.trim()&&draft.scope!==scope){notify('请先整理当前输入，或清空后切换业务。');return}
  void ask(scope,focus);return
 }
 if(a==='submit'){await submit();return}
 if(a==='skip'||a==='finish'||a==='continue'){
  if(a==='continue'&&P().stopped)accept(await api('open'));
  forgetGuide();draft.scope='';err='';
  if(a==='skip')accept(await api('skip'));
  draft.finished=a==='finish';write(id(),draft);render();if(a==='finish'&&ordinary().some(f=>f.status==='pending'))reviewDialog();
  return
 }
 if(a==='base')return baseDialog();
 if(a==='save-base'){
  const data={};for(const key of ['name','area','contact']){data[key]=$('#basic-'+key).value;data[key+'_public']=$('#share-'+key).checked}
  return update('basic',data)
 }
 if(a==='addbiz'||a==='editbiz')return businessDialog(k);
 if(a==='save-biz'){
  await persistBasic();return update('business',{name:$('#biz').value,business_id:k||null})
 }
 if(a==='manual'){
  await persistBasic();
  dialog('直接填写',`<p class="muted">可以先建一项业务，也可以直接记录一条品牌通用信息。</p><div class="manual-actions">${act('addbiz',icon('layers')+' 添加产品或服务',false)+act('addfact',icon('file')+' 添加具体资料',false)}</div>`);
  return
 }
 if(a==='use-text'){
  const issues=ordinary().filter(f=>f.status==='pending'&&f.issue);
  const target=activeGuide()?.necessary&&issues.length===1?issues[0].id:'';
  factDialog(target,draft.scope||'brand',true);
  $('#value').value=draft.text.trim();$('#value').dataset.original='1';
  if(!target&&!draft.scope&&businesses().length){
   $('#owner').insertAdjacentHTML('afterbegin','<option value="">请选择归属</option>');$('#owner').value=''
  }
  return
 }
 if(a==='addfact'||a==='edit'||a==='detail')return factDialog(k,draft.scope||'brand',a==='edit');
 if(a==='qual'){$('#quals').insertAdjacentHTML('beforeend',qual());return}
 if(a==='dropqual'){button.closest('.qual').remove();return}
 if(a==='save-fact'){
  const qualifiers=Object.create(null);
  for(const row of $$('.qual',modal)){
    const [key,v]=$$('input',row).map(i=>i.value.trim());
    if(!key&&!v)continue;
    if(!key||!v||key in qualifiers)throw new Error('请填完整限定条件，并避免重名。');
    qualifiers[key]=v
  }
  if(!$('#owner').value)throw new Error('请指定这条资料属于谁。');
  return update('fact',{fact_id:k||null,label:$('#label').value,value:$('#value').value,kind:$('#kind').value,scope:$('#owner').value,qualifiers,confirm:true,public:$('#one-share').checked})
 }
 if(a==='history')return history();
 if(a==='review')return reviewDialog();
 if(a==='approve')return approve([k],$('#one-share')?.checked);
 if(a==='batch')return approve($$('[data-select]:checked',modal).map(x=>x.dataset.select),$('#share-all').checked,$('#share-brand')?.checked);
 if(a==='reject-biz'||a==='remove'){
  const action=a==='reject-biz'||find(k)?.status==='pending'?'reject':'delete';
  dialog('确认移除',`<p>${a==='reject-biz'?'拒绝这项业务也会拒绝其下所有待确认资料。':'此条资料将退出当前档案和后续导出，内部修改记录会保留。'}</p>`,act('close','取消',false)+act(action,'确认移除',true,k));return
 }
 if(['private','public','reject','delete','approve-biz'].includes(a)){
  return update('review',{operations:[{action:a==='approve-biz'?'confirm':a,id:k}]})
 }
 if(a==='export'){await persistBasic();return exportDialog()}
 if(a==='download'&&!modalState)throw new Error('请稍候，正在准备导出。');
 if(a==='download'&&modalState){
  const {data,scope}=modalState,link=document.createElement('a');
  link.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));
  link.download='品牌资料-'+(scope==='internal'?'内部档案':scope==='*'?'写作素材':scopeName(scope))+'.json';
  link.click();setTimeout(()=>URL.revokeObjectURL(link.href),5000);
 }
}
function report(error){
 const msg=error instanceof TypeError?'连接本机服务失败，请检查启动窗口后重试。':error.message;
 if(modal.open)$('#dialog-error').textContent=msg;else notify(msg)
}
document.addEventListener('click',async e=>{
 const b=e.target.closest('button[data-a]');if(!b||working)return;
 snapshot();const a=b.dataset.a;
 if(a==='submit'&&draft.text?.trim())b.innerHTML=spin()+' 正在整理…';
 try{
  locked(true);await command(a,b.dataset.k||'',b);
 }catch(error){report(error)}
 finally{
  locked(false);
  if(a==='submit'&&b.isConnected)b.innerHTML=(info.mode==='manual'?'手动记录':draft.started?'整理回答':'开始整理')+icon('arrow');
 }
});
app.addEventListener('input',e=>{
 snapshot();const key=e.target.id,v=e.target.value;
 if(key==='text')$('#count').textContent=v.length;
 if(['name','area','contact'].includes(key)){
  $('#pv-'+key).textContent=v||(key==='name'?'待填写':'未填写');$('#pv-'+key).classList.toggle('ghost',!v)
 }
 if($('#sync'))$('#sync').textContent=savedText()
});
app.addEventListener('toggle',e=>{if(e.target.id==='optional'){draft.expanded=e.target.open;snapshot()}},true);
app.addEventListener('change',e=>{
 if(e.target.id==='scope'){
  const scope=e.target.value;forgetGuide();draft.scope=scope;
  if(!draft.text.trim()&&scope)void ask(scope);else{snapshot();render()}
 }
});
modal.addEventListener('input',e=>{
 if(e.target.id.startsWith('basic-'))$('#share-'+e.target.id.slice(6)).checked=false;
 if($('#share-all'))countSelected();
});
modal.addEventListener('change',e=>{if(e.target.id==='exports')loadExport().catch(report)});
modal.addEventListener('cancel',e=>{if(working)e.preventDefault()});
document.addEventListener('keydown',e=>{if(e.target.id==='text'&&e.key==='Enter'&&(e.ctrlKey||e.metaKey))$('#submit').click()});
async function boot(){
 try{
  info=await api('sessions');
  $('#model').innerHTML=`<span class="dot ${info.model?'':'off'}"></span>${info.mode==='local'?'本机模型已连接':info.mode==='api'?'已配置模型':'手动模式'}`;
  $('.help').innerHTML=icon('help',17)+'<span>使用帮助</span>';
  const prev=read('last','');
  const existing=info.sessions.find(r=>r.id===prev)||info.sessions[0];
  setSession(existing?await api('open',{id:existing.id}):await api('create'));
 }catch(e){app.innerHTML=`<p class="notice error">${h(e.message)} 请检查本机服务后刷新页面。</p>`}
}
boot();
