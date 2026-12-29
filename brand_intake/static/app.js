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
// Nine GEO fields. The three base fields are typed by the merchant; the rest are confirmed card by card.
const BASE_FIELDS=['name','industry','company_address'];
const FIELD_ICONS={name:'store',industry:'tag',company_address:'pin',main_products:'layers',brand_features:'spark',
 feature_details:'file',average_order_value:'tag',target_customers:'store',brand_positioning:'shield'};
let info={}, s=null, panel="intake", draft={}, timer, working=false, fetching=false, turn=0;
let err="", library=[], places=[], storageOK=true;
const P=()=>s?.profile, C=()=>s?.card, id=()=>P()?.id;
const openTurn=(next=s)=>next?.card?.open_turn||null;
const read=(key,def)=>{try{return JSON.parse(localStorage.getItem('bi3.'+key))??def}catch{return def}};
const write=(key,v)=>{try{localStorage.setItem('bi3.'+key,JSON.stringify(v))}catch{storageOK=false}};
function notify(text){clearTimeout(timer);$('#toast').textContent=text;$('#toast').classList.add('on');timer=setTimeout(()=>$('#toast').classList.remove('on'),3100)}
function locked(val){working=val;document.body.classList.toggle('busy',val);$$('button,input,textarea,select').forEach(el=>{
 if(val&&!el.disabled){el.disabled=true;el.dataset.busy='1'}
 if(!val&&el.dataset.busy){el.disabled=false;delete el.dataset.busy}
})}
async function api(action,params={}){
 const r=await fetch('/api/'+action,{method:'POST',headers:{'Content-Type':'application/json','X-Brand-Intake':'1'},
 body:JSON.stringify({id:id(),version:s?.version,card_version:C()?.version??null,...params})});
 const data=await r.json();if(!r.ok)throw new Error(data.message||'未能完成，请重试。');
 if(action==='open'&&data.busy){
  const loading=$('.loading');if(loading)loading.textContent='上次提交还在整理，完成后将自动打开…';
  await new Promise(done=>setTimeout(done,700));return api('open',params)
 }
 return data
}
function option(k,v,sel){return `<option value="${h(k)}" ${k===sel?'selected':''}>${h(v)}</option>`}
function input(k,title,value,place,extra=''){
 return `<label class="field">${title}<input id="${k}" value="${h(value)}" placeholder="${h(place)}" maxlength="240" autocomplete="off" ${extra}></label>`
}
function spin(){return '<span class="spinner"></span>'}

function dialog(title,body,actions='',wide=false){
 modal.className=wide?'wide':'';
 modal.innerHTML=`<div class="dlghead"><h2 id="dialog-title">${h(title)}</h2><button class="iconbtn" data-a="close" aria-label="关闭">${icon('x',20)}</button></div>
 <div class="dlgbody">${body}</div><div id="dialog-error" role="alert"></div>${actions?`<div class="dlgfoot">${actions}</div>`:''}`;
 if(!modal.open)modal.showModal();
 $('.dlgbody',modal).scrollTop=0;
}
const act=(a,text,pri=true,key='')=>`<button data-a="${a}" data-k="${h(key)}" class="btn ${pri?'primary':''}">${text}</button>`;
const agent=title=>`<div class="agent">${icon('spark',22)}${title}</div>`;
const heading=(title,sub='')=>`<h1 tabindex="-1">${h(title)}</h1>${sub?`<p class="sub">${sub}</p>`:''}`;
const quiet=(a,label,i='',key='')=>`<button class="quiet" data-a="${a}" data-k="${h(key)}">${i?icon(i,16):''}${label}</button>`;
const topLine=(back,label)=>`<div class="topline">${quiet(back,label,'back')}<div class="identity row">${icon('store',16)}${h(P().brand.name||'未命名品牌')}</div></div>`;
const meta=(t)=>`<span class="meta">${t}</span>`;
const field=(k,title,value,placeholder,extra='')=>`<div><label class="label" for="${k}">${title}</label><div class="input"><input id="${k}" value="${h(value)}" placeholder="${h(placeholder)}" autocomplete="off" ${extra}></div></div>`;
function baseFields(data,p=''){
 const addr=p+'address',industry=p+'industry';
 return `<div class="fields">
 ${field(p+'name','公司或品牌名称',data.name,'填写门店名或对外使用的名称','required maxlength="100"')}
 <div class="sector"><label class="label" for="${industry}">所属行业</label>
 <div class="input"><input id="${industry}" required maxlength="100" placeholder="选择行业，或直接输入" value="${h(data.industry)}" autocomplete="off" aria-expanded="false" aria-controls="${industry}-menu">
 <button type="button" class="iconbtn" data-browse aria-label="浏览行业">${icon('down')}</button></div>
 <div class="sectors" id="${industry}-menu" hidden></div>${!p&&info.model?quiet('industry-options','AI 帮我确认行业','spark'): ''}</div></div>
 <div class="address"><label class="label" for="${addr}">公司地址</label><div class="input">${icon('pin')}<input id="${addr}" required maxlength="200" placeholder="${info.amap_enabled?'输入详细地址或搜索门店':'填写详细经营地址'}" value="${h(data.address)}" autocomplete="off">
 ${info.amap_enabled?'<div class="line"></div>'+quiet('search','搜索门店','store',p):''}</div><div id="${p}places" aria-live="polite"></div></div>
 `;
}
// The visible input always holds the actual value, including custom text.
function closeIndustry(root){
 if(!root)return;
 $('.sectors',root).hidden=true;
 $('input',root).setAttribute('aria-expanded','false');
}
const industryJobs=new Map();
let industryTimer;
function identifyIndustry(input){
 const value=input.value.trim();
 if(!value||!info.model||industries.some(g=>g.name===value||g.children.includes(value)||g.children.some(c=>g.name+' / '+c===value)))return Promise.resolve(value);
 if(!industryJobs.has(value)){
  const job=api('industry-options',{clue:value}).then(r=>{
   const label=r.choices[0];
   if(!label)throw Error('暂时无法判断行业，请补充经营内容。');
   return label
  }).catch(e=>{industryJobs.delete(value);throw e});
  industryJobs.set(value,job)
 }
 return industryJobs.get(value).then(label=>{
  if(input.isConnected&&input.value.trim()===value){
   input.value=label;
   input.dataset.analyzed=label;
   if(input.id==="industry")draft.businessClue={raw:value,label};
   if(input.id==='industry'){
    closeIndustry(input.closest('.sector'));
    draft.basic=readBasic();snapshot()
   }
  }
  return label
 })
}
async function settleIndustry(){
 clearTimeout(industryTimer);
 const el=$('#industry');
 if(!el||el.dataset.analyzed===el.value.trim())return;
 const value=el.value.trim();
 if(!value||industries.some(g=>g.name.includes(value)||g.children.some(x=>x.includes(value))))return;
 try{await identifyIndustry(el)}catch(e){notify(e.message)}
}

function browseIndustry(root,group,search=false){
 const el=$('input',root),menu=$('.sectors',root),value=el.value.trim();
 menu.dataset.search=search?'1':'0';
 const query=search?value.toLowerCase():'';
 const matches=text=>text.toLowerCase().includes(query);
 const results=industries.map(({name,children},i)=>({name,i,children:matches(name)?children:children.filter(matches)})).filter(g=>g.children.length);
 const current=results.find(g=>g.i===group) || results.find(g=>value.startsWith(g.name+' / ')) || results[0];
 const pick=(text,label=text)=>`<button data-pick="${h(text)}" aria-pressed="${value===text}">${h(label)}</button>`;
 clearTimeout(industryTimer);
 if(!current&&query&&info.model&&el.id==='industry'){
  menu.hidden=false;el.setAttribute('aria-expanded','true');
  menu.innerHTML='<div class="no-match" role="status">'+spin()+' 正在识别所属行业…</div>';
  industryTimer=setTimeout(()=>identifyIndustry(el).catch(e=>{
   if(el.value.trim()===value)menu.textContent=e.message
  }),700);
  return
 }
 menu.hidden=false;el.setAttribute('aria-expanded','true');
 menu.innerHTML=`${value?`<button class="own" data-pick="${h(value)}">${icon('check',15)}使用「${h(value)}」作为行业</button>`:''}
 ${current?`<div class="columns"><div class="categories">${results.map(g=>`<button data-group="${g.i}" aria-pressed="${g===current}">${h(g.name)}${icon('chev',14)}</button>`).join('')}</div>
 <div class="branches">${pick(current.name,'选择整个大类')+current.children.map(n=>pick(current.name+' / '+n,n)).join('')}</div></div>`:
 '<div class="no-match">没有匹配的分类，可直接使用你写的行业。</div>'}`;
 const left=$('.categories',menu),active=$('.categories [aria-pressed=true]',menu);
 if(left&&active)left.scrollTop=active.offsetTop-left.offsetTop-left.clientHeight/3;
}
document.addEventListener('focusin',e=>{
 const root=e.target.closest('.sector');
 $$('.sector').forEach(r=>{if(r!==root)closeIndustry(r)});
 if(root&&e.target.matches('input'))browseIndustry(root);
});
document.addEventListener('click',e=>{
 const root=e.target.closest('.sector');
 if(!root){$$('.sector').forEach(closeIndustry);return}
 if(working)return;
 const el=$('input',root),menu=$('.sectors',root),b=e.target.closest('button');
 if(!b){if(menu.hidden)browseIndustry(root);return}
 if(b.hasAttribute('data-browse')){
  if(menu.hidden)browseIndustry(root);else closeIndustry(root);
 }else if(b.hasAttribute('data-group')){
  const y=$('.categories',root).scrollTop;
  browseIndustry(root,Number(b.dataset.group),menu.dataset.search==='1');
  $('.categories',root).scrollTop=y;
  $('.categories [aria-pressed=true]',root).focus({preventScroll:true});
 }else if(b.hasAttribute('data-pick')){
  el.value=b.dataset.pick;
  el.dispatchEvent(new Event('input',{bubbles:true}));
  el.focus();closeIndustry(root);
 }
});
document.addEventListener('keydown',e=>{
 const root=e.target.closest('.sector');
 if(!root||e.isComposing||working)return;
 const menu=$('.sectors',root);
 if(e.key==='Escape'&&!menu.hidden||e.key==='Enter'&&e.target.matches('input')){
  e.preventDefault();$('input',root).focus();closeIndustry(root)
 }else if(e.key==='ArrowDown'&&e.target.matches('input')){
  e.preventDefault();if(menu.hidden)browseIndustry(root);
  $('.categories [aria-pressed=true],.own',root)?.focus()
 }
});
function textBox(placeholder,rows=3){
 return `<textarea id="text" maxlength="300" rows="${rows}" aria-label="自定义" placeholder="${h(placeholder)}">${h(draft.text)}</textarea>`;
}
const errors=()=>`<div id="error" role="alert">${err?`<div class="notice">${h(err)}</div>`:''}</div>`;
function intro(){
 const manual=!info.model;
 return `<div class="page lead maincard">${heroArt}<div class="heading">${agent('建立品牌档案')+heading('先认识一下你的品牌',manual?'填好基本信息后，可以在编辑页填写品牌资料。':'根据你的行业和回答，逐步完善品牌资料。')}</div>
 ${baseFields(draft.basic||identity())}
  <details class='extra'><summary>已有经营介绍（选填）</summary><textarea id='hints' rows='3' maxlength='3000' placeholder='可以粘贴简短介绍，也可以留空'>${h(draft.hints||'')}</textarea></details>
 <div id="missing" role="alert">${draft.noAddress&&!basicValue('address')?'上次暂时没有适用的地址，补上真实经营地址即可继续。':''}</div>
 <div class="actions">${quiet('library','稍后再填','clock')}${act('begin','下一步'+icon('arrow'))}</div></div>
 <div class="tips">${icon('lock',15)}${manual?'手动模式':info.mode==='local'?'使用本机模型。':'问答内容将发送至已配置的模型。'}请勿在经营介绍中填写隐私信息。</div>`;
}

function choices(g){
 const grid=g.choices.map((choice,i)=>{
  const active=draft.selected.includes(choice);
  return `<button class="choice ${active?'active':''}" data-a="choose" data-k="${i}" aria-pressed="${active}"><em>${active?icon('check',15):''}</em>${h(choice)}</button>`;
 }).join('');
 const more=g.choices.length>20;
 return `<div class="choices ${g.choices.length<4||g.choices.some(c=>c.length>8)?'compact':''}" ${more?'data-short':''}>${grid}${more?quiet('expand','展开其余 '+(g.choices.length-20)+' 项','down'):''}</div>`;
}

function conversation(){
 const g=openTurn();
 if(draft.stage==='finalizing')return `<div class="page q maincard">
 <div class="thinking" role="status">${spin()} 正在整理品牌资料…</div>
 <p class="sub">正在归整自定义回答并生成预览。</p></div>`;
 if(fetching||!g)return `<div class="page q maincard"><div role="status" class="thinking">${spin()} ${g?'正在更新品牌资料…':'正在了解你的业务…'}</div></div>`;
 return `<div class="page q maincard">
 ${agent('品牌助手')}
 ${heading(g.question,g.multiple?'可多选':'单选')}
 ${choices(g)}
 <div class="input choice-input">${icon('edit')}<label for="text">自定义</label>${textBox('填写你的答案',1)}</div>
 ${errors()}
 <div class="actions">${quiet('skip','跳过')}${act('submit','提交回答'+icon('arrow'))}</div></div>`;
}

const baseKey=key=>key==='company_address'?'address':key;
function answerRow(v){
 return `<div class="fact"><div class="linecontent"><div class="value">${h(v.text)}${v.applies_to?`<span class="origin">　适用于 ${h(v.applies_to)}</span>`:''}</div></div>
 <div class="lineedit">${quiet('edit-value','修改','edit',v.id)}${quiet('remove-value','删除','x',v.id)}</div></div>`;
}
function fieldRow(f,editing){
 const base=BASE_FIELDS.includes(f.key);
 const rows=[...f.values,...f.pending];
 const empty=!rows.length&&!f.text;
 const title=empty?(C().state.skipped.includes(f.key)?'已跳过':'未填写'):'';
 let tools='',body='';
 if(base){
  body=`<div class="value">${h(f.text)}</div>`;
  const poi=P().brand.poi;
  if(f.key==='company_address'&&poi){
   body+=`<div class="bound-place">${icon('pin',15)}${h(poi.name)} · ${h([poi.city,poi.district].filter(Boolean).join(' · '))}</div>`;
  }
  if(editing)tools=quiet('edit-basic','修改','edit',f.key)+(f.text?quiet('clear-basic','删除','x',f.key):'');
 }else{
  if(editing)tools=quiet('add-field',empty?'填写':'补充','plus',f.key);
  const separator=['main_products','brand_features','target_customers'].includes(f.key)?'、':'；';
  const text=rows.map(v=>v.applies_to?v.applies_to+'：'+v.text:v.text).join(separator);
  body=editing?rows.map(answerRow).join(''):`<div class="value">${h(text)}</div>`;
 }
 return `<section class="item"><div class="media">${icon(FIELD_ICONS[f.key]||'file',27)}</div>
 <div class="itemmain"><div class="titleline"><h3>${h(f.label)}</h3><span class="meta">${title}</span><div class="row extras">${tools}</div></div>${body}</div></section>`;
}
function summary(editing=false){
 return `<div class="page review maincard">
 <div class="titleline">${agent(editing?'编辑品牌资料':'品牌资料预览')}${editing?act('summary','完成编辑'):quiet('edit-all','编辑全部资料','edit')}</div>
 ${errors()}
 <div class="summary">${C().result.fields.map(f=>fieldRow(f,editing)).join('')}</div>
</div>`;
}
function records(){
 return `<div class="page"><div class="titleline">${heading('我的档案')+act('new',icon('plus')+'新建品牌')}</div>
 <p class="sub">仅保存在当前电脑。点开档案即可接着填写。</p>
 <div class="records">${library.map(r=>`<div class="record"><button class="record-open" data-a="open" data-k="${r.id}"><strong>${h(r.name||'未命名草稿')}</strong><p>${h(r.businesses.join('、')||'还没有填写主营产品')}</p></button><div class="between"><span>${h(new Date(r.updated*1000).toLocaleDateString())}</span>${quiet('delete','删除','trash',r.id)}</div></div>`).join('')}</div></div>`;
}
let cleanupTimer;
function watchCleanup(){
 clearTimeout(cleanupTimer);
 if(panel!=='intake'||draft.stage!=='summary'||!C()?.state.values.some(v=>v.cleaning))return;
 const version=C().version,session=id();
 cleanupTimer=setTimeout(async()=>{
  if(working||modal.open)return watchCleanup();
  if(id()!==session||draft.stage!=='summary'||panel!=='intake')return;
  // Keep writes and auto-collection serialized with the existing card version.
  locked(true);
  try{
   const next=await api('card',{collect:true});
   if(id()===session&&C().version===version){
    accept(next);
    if(C().version!==version)render();else watchCleanup()
   }
  }catch(e){notify('已保留填写内容，下次打开档案时会同步。')}
  finally{locked(false)}
 },1400);
}
function render(){
 watchCleanup();
 $('#header').innerHTML=header();
 app.className=draft.stage==='intro'?'intro':'';
 app.innerHTML=panel==='library'?records():draft.stage==='intro'?intro():['summary','edit'].includes(draft.stage)?summary(draft.stage==='edit'):conversation();
 if($('#address')){
  $('#address').poi=(draft.basic||identity()).poi;
  if(info.amap_enabled)showStore('',$('#address').poi)
 }
}
function header(){
 return `<div class="brand"><img src="/logo.svg" width="31" alt="">GEO<i></i><b>品牌资料</b></div>
 <div class="tools row"><span class="quiet">${icon('cloud')}<span id="sync">${storageOK?'草稿已存本机':'未保存草稿'}</span></span>
 <button class="quiet help" data-a="help" aria-label="使用说明">${icon('help')}<span>帮助</span></button>
 <button class="chip" data-a="${panel==='library'?'intake':'library'}">${panel==='library'?icon('back',16)+' 返回填写':icon('folder',16)+' 我的档案'}</button></div>`;
}

// The browser owns only unfinished edits and the current answer. Durable records live in Workspace.
const basicValue=k=>find(s.basic[k])?.value||'';
const find=k=>k?P().facts.find(f=>f.id===k):null;
const identity=()=>({name:P().brand.name||'',industry:basicValue('industry'),address:basicValue('address'),contact:basicValue('contact'),poi:P().brand.poi||null});
function snapshot(){
 if(!s)return;
 write(id(),{...draft,version:s.version,cardVersion:C()?.version??null});
 const msg=$('#sync');if(msg)msg.textContent=storageOK?'草稿已存本机':'浏览器无法保存草稿';
}
function accept(next){s=next;snapshot()}
async function setSession(next){
 turn++;fetching=false;s=next;err='';panel='intake';
 if(!next.card&&!missingBasic(identity()))next=s=await api('card');
 const cached=read(id(),null);
 draft={text:'',selected:[],basic:null,noAddress:false,...(cached?.version===s.version&&cached?.cardVersion===(C()?.version??null)?cached:{})};
 const refresh=info.model&&openTurn()&&!openTurn().context_checked&&!draft.text&&!draft.selected.length;
 const resume=info.model&&C()&&!openTurn()&&(C().state.error||C().state.turns.length)&&
  C().result.fields.some(f=>!BASE_FIELDS.includes(f.key)&&!C().state.turns.some(t=>t.field===f.key&&t.question&&(t.skipped||t.text||t.selected.length)));
 draft.stage=!C()&&missingBasic(identity())?'intro':openTurn()||resume?'question':'summary';
 write('last',id());snapshot();render();scrollTo(0,0);
 if(refresh||resume)await nextCard();else if(C()?.state.finished&&C().state.values.some(v=>v.cleaning))await finishPreview()
}
function readBasic(p=''){
 const data={};
 for(const k of ['name','industry','address',...(p?['area']:[])])data[k]=$('#'+p+k)?.value.trim()||'';
 data.poi=$('#'+p+'address').poi||null;
 return data;
}
async function persistBasic(){
 const data=draft.basic;if(!data)return;
 const next=await api('basic',data);draft.basic=null;accept(next);
}
function go(stage){
 ++turn;fetching=false;draft.stage=stage;
 if(modal.open)modal.close();
 snapshot();render();scrollTo(0,0);
}
async function update(route,data,notice='已保存'){
 const next=await api(route,data);
 if(route==='basic')draft.basic=null;
 accept(next);err='';
 if(modal.open)modal.close();
 render();notify(notice);
}
function missingBasic(d){
 return [['name','请填写公司或品牌名称。'],['industry','请选择行业，或输入自己的行业。'],['address','请填写真实的公司或经营地址。不方便填写可以先存为草稿。']].find(([key])=>!d[key]);
}
function businessHints(){
 const clue=draft.businessClue;
 const original=clue?.label===(draft.basic?.industry||identity().industry)?clue?.raw:'';
 return [original?'商家描述的实际经营：'+original:'',draft.hints].filter(Boolean).join('\n').slice(0,3000)
}
async function nextCard(){
 const request=++turn;
 fetching=true;err='';draft.stage='loading';snapshot();render();scrollTo(0,0);
 try{
  const next=await api('card',{start:true,hints:businessHints()});
  if(request!==turn)return;
  accept(next);
  if(openTurn(next))go('question');
  else if(C().state.finished)await finishPreview();
  else go('summary');
 }catch(e){
  if(request===turn){err='连接暂时中断，请刷新页面恢复进度。';go('summary')}
 }
}
async function begin(){
 draft.basic=readBasic();draft.hints=$('#hints')?.value||'';snapshot();
 const missing=missingBasic(draft.basic);
 if(missing){
  const [key,message]=missing;
  $('#missing').textContent=message;
  if(key==='address')$('#missing').insertAdjacentHTML('beforeend',quiet('no-address','暂时没有适用的地址，继续填写'));
  $('#'+key).setAttribute('aria-invalid','true');
  setTimeout(()=>$('#'+key)?.focus(),0);return
 }
 await settleIndustry();
 await persistBasic();
 draft.selected=[];draft.text='';
 if(!info.model){accept(await api('card'));go('summary');return}
 await nextCard()
}
async function finishPreview(){
 go('finalizing');
 const request=turn;
 const deadline=Date.now()+18000;
 do{
  await new Promise(resolve=>setTimeout(resolve,650));
  if(request!==turn)return;
  if(!C().state.values.some(v=>v.cleaning))break;
  try{accept(await api('card',{collect:true}))}catch{break}
 }while(Date.now()<deadline);
 if(request===turn)go('summary')
}
async function submit(skip=false){
 const text=draft.selected.length||draft.text.trim();
 if(!skip&&!text)throw Error('请选择答案或填写自定义内容，也可以跳过。');
 const limits={average_order_value:100,brand_positioning:200};
 const limit=limits[openTurn().field]||300;
 if(!skip&&draft.text.trim().length>limit)throw Error(`本题自定义内容最多可填 ${limit} 字。`);
 fetching=true;render();
 try{
  await persistBasic();
  const next=await api('answer',skip?{skip:true}:{selected:draft.selected,text:draft.text});
  draft.selected=[];draft.text='';
  accept(next);err='';
  if(openTurn(next))go('question');
  else if(C().state.finished)await finishPreview();
  else if(C().state.error)await nextCard();
  else go('summary');
 }catch(e){
  fetching=false;err=e.message;render();return;
 }
}
let amapPromise;
function loadAmap(){
 if(!amapPromise)amapPromise=api('amap-config').then(({js_key})=>{
  if(!js_key)return null;
  window._AMapSecurityConfig={serviceHost:location.origin+'/_AMapService'};
  return new Promise((resolve,reject)=>{
   const script=document.createElement('script');
   const timeout=setTimeout(()=>{script.remove();reject(Error('地图加载超时'));},9000);
   script.src='https://webapi.amap.com/maps?v=2.0&key='+encodeURIComponent(js_key);
   script.onload=()=>{clearTimeout(timeout);window.AMap?resolve(window.AMap):reject(Error('地图初始化失败'))};
   script.onerror=()=>{clearTimeout(timeout);script.remove();reject(Error('地图加载失败'))};
   document.head.append(script)
  })
 }).catch(e=>{amapPromise=null;throw e});
 return amapPromise
}

function showStore(p,poi,candidates=[],list=''){
 const target=$('#'+p+'places');
 if(!target)return;
 target.innerHTML=`<div class="store-location">
 <div class="store-map" aria-label="高德地图">${spin()}</div>
 ${poi?`<div class="store-binding">${poi.name.startsWith("门牌定位")?"已定位地址：":"已绑定高德门店："}${h(poi.name)}（${h([poi.city,poi.district].filter(Boolean).join(' · '))}）${quiet('unbind','解除绑定','',p)}</div>`:''}
 </div>${list}`;
 const box=$('.store-map',target);
 loadAmap().then(AMap=>{
  if(!box.isConnected)return;
  if(!AMap){box.hidden=true;return}
  const point=place=>place?.longitude&&place?.latitude?[Number(place.longitude),Number(place.latitude)]:null;
  const center=point(poi);
  box.replaceChildren();
  const map=new AMap.Map(box,{center:center||[113.264385,23.129112],zoom:center?17:13,viewMode:'2D',resizeEnable:true});
  const marker=(position,title,label)=>new AMap.Marker({position,title,anchor:'bottom-center',
   content:`<div class="store-marker"><span>${label}</span><i></i></div>`});
  if(center)map.add(marker(center,poi.name,poi.name.startsWith('门牌定位')?'当前地址':'当前门店'));
  const markers=candidates.flatMap((candidate,index)=>{
   const position=point(candidate);
   if(!position)return [];
   const pin=marker(position,candidate.name,String(index+1));
   pin.on('click',()=>$('.places [data-a=place][data-k="'+index+'"]',target)?.click());
   return [pin]
  });
  if(markers.length){map.add(markers);map.setFitView(markers,false,[50,50,50,50],17)}
  const observer=new MutationObserver(()=>{
   if(!box.isConnected){observer.disconnect();map.destroy()}
  });
  observer.observe(document.body,{childList:true,subtree:true})
 }).catch(()=>{box.textContent='地图暂时无法加载，可以从下方列表选择门店。'})
}
async function search(p){
 const el=$('#'+p+'address'),target=$('#'+p+'places');
 const keyword=el.value.trim()||$('#'+p+'name')?.value.trim()||identity().name;
 if(!keyword)throw Error('请先输入门店名或地址关键词。');
 target.innerHTML=spin();
 try{
  const result=await api('places',{keyword});
  if(!target.isConnected)return;
  places=result.places;
  const list=places.length?`<div class="places">${places.map((r,i)=>`<div class="between"><button data-a="place" data-k="${i}" data-prefix="${p}"><b>${h(r.name)}</b><p>${h(r.full_address)}</p></button>${r.map_url?`<a href="${h(r.map_url)}" target="_blank" rel="noreferrer">看地图</a>`:''}</div>`).join('')}</div>`:meta('没有找到匹配的门店，请换个关键词或直接填地址。');
  showStore(p,el.poi,places,list);
 }catch(e){target.textContent=e.message}
}
function valueDialog(vid){
 const v=C().state.values.find(x=>x.id===vid);if(!v)return;
 dialog('修改资料',`<label class='field'>字段<select id='field'>${C().result.fields.filter(f=>!BASE_FIELDS.includes(f.key)).map(f=>option(f.key,f.label,v.field)).join('')}</select></label><label class='field'>具体内容<textarea id='value' rows='3' maxlength='300'>${h(v.text)}</textarea></label><label class='field'>适用产品或服务（通用则留空）<input id='scope' maxlength='40' value='${h(v.applies_to)}'></label>`,
 act('close','取消',false)+act('save-value','保存修改',true,vid));
}
function addDialog(key=''){
 dialog('填写资料',`<label class="field">填写哪个字段<select id="field">${C().result.fields.filter(f=>!BASE_FIELDS.includes(f.key)).map(f=>option(f.key,f.label,key)).join('')}</select></label>
 <label class="field">具体内容<textarea id="value" rows="3" maxlength="300" placeholder="写一件实际经营中的事，不要写宣传语。"></textarea></label>
 <label class='field'>适用产品或服务（通用则留空）<input id='scope' maxlength='40'></label><p class="muted">名称、行业和地址可在编辑页直接修改。</p>`,
 act('close','取消',false)+act('save-add','保存',true));
}
async function command(a,k,button){
 if(a==='close'){modal.close();return}
 if(a==='help'){
  dialog('如何建立品牌档案',`<h4>用平常和顾客说话的方式填写</h4><p>先填名称、所属行业和公司地址。行业可直接输入，手填地址即可继续。请勿在回答里提供客户隐私或保密内容。</p>
 <h4>按实际情况回答</h4><p>助手会依次覆盖六项经营资料。每题可以点选、自己写，也可以跳过；跳过的字段不再追问。你的回答会直接保存，问完后可以统一修改。</p>
 <h4>保存</h4><p>档案保存在本机，未提交的草稿保存在本浏览器。请勿在经营介绍中填写隐私信息。详细地址和联系方式将尽量过滤。</p>
 <div class="note">${h(info.mode==='local'?'本机模型':info.mode==='manual'?'手动整理':'已配置的模型接口')}　${h(info.model||'')}</div>
 <p class="meta">${info.amap_enabled?'主动搜索门店时，关键词会发送给高德。':'高德服务未配置。可直接手填地址。'}</p>`);return
 }
 if(a==='intake'){panel='intake';render();return}
 if(a==='no-address'){await settleIndustry();draft.noAddress=true;await persistBasic();if(!C())accept(await api('card',{hints:businessHints()}));if(info.model)await nextCard();else go('summary');return}
 if(a==='library'){
  if(fetching)return;
  snapshot();await persistBasic();info=await api('sessions');library=info.sessions;panel='library';render();return
 }
 if(a==='open')return setSession(await api('open',{id:k}));
 if(a==='delete'){
  const r=library.find(x=>x.id===k);if(!r)return;
  return dialog('删除这份档案？',`<p>「${h(r.name||'未命名草稿')}」的全部填写内容和核对记录会从这台电脑上删除，删除后无法恢复。</p>`,
   act('delete-yes','确认删除',true,k)+quiet('close','取消'));
 }
 if(a==='delete-yes'){
  const mine=id()===k;await api('delete',{id:k});modal.close();
  info=await api('sessions');library=info.sessions;
  if(mine)return setSession(await api('create'));
  panel='library';render();return;
 }
 if(a==='new'){
  if(!hasTurns()&&!draft.text&&!Object.values(identity()).some(Boolean)&&!draft.basic){panel='intake';render();return}
  return setSession(await api('create'))
 }
 if(a==='begin')return begin();
 if(a==='industry-options'){
   const clue=$('#industry').value.trim()||$('#hints')?.value.trim();
   if(!clue)throw Error('请先输入几个经营关键词。');
   const result=await api('industry-options',{clue});
   dialog('确认所属行业',`<p>选择一个符合实际经营的行业，或关闭后继续使用自己的行业描述。</p><div class='choices'>${result.choices.map(x=>act('pick-industry',h(x),false,x)).join('')}</div>`);return
 }
 if(a==='pick-industry'){draft.businessClue={raw:$('#industry').value.trim(),label:k};$('#industry').value=k;draft.basic=readBasic();snapshot();modal.close();return}

 if(a==='expand'){button.parentElement.removeAttribute('data-short');button.remove();return}
 if(a==='unbind'){
  $('#'+k+'address').poi=null;showStore(k,null);
  if(!k){draft.basic=readBasic();snapshot()}
  return
 }
 if(a==='search')return search(k);
 if(a==='place'){
  const p=button.dataset.prefix,r=places[Number(k)],el=$('#'+p+'address');
  el.value=r.full_address;el.poi=r;showStore(p,r);
  if(!p){draft.basic=readBasic();draft.noAddress=false;$('#missing').textContent='';el.removeAttribute('aria-invalid');snapshot()}return
 }
 if(a==='edit-all')return go('edit');
 if(a==='edit-basic'||a==='clear-basic'){
  const f=C().result.fields.find(x=>x.key===k);
  const key=baseKey(k);
  if(a==='clear-basic')return dialog('删除'+f.label+'？',h(f.text),act('close','取消',false)+act('delete-basic','删除',true,key));
  if(key==='address'&&info.amap_enabled){
   dialog('修改公司地址',`<div class="address"><div class="input"><input id="basic-address" maxlength="200" value="${h(identity().address)}">${quiet('search','搜索门店','store','basic-')}</div><div id="basic-places"></div></div>`,
    act('close','取消',false)+act('save-basic','保存修改',true,key),true);
   $('#basic-address').poi=identity().poi;
   showStore('basic-',identity().poi);
   return
  }
  return dialog('修改'+f.label,input('basic-value',f.label,identity()[key]||'',''),act('close','取消',false)+act('save-basic','保存修改',true,key));
 }
 if(a==='save-basic'||a==='delete-basic'){
  const el=$('#basic-address')||$('#basic-value');
  if(k==='industry'&&a==='save-basic'&&el.value.trim()!==identity().industry)await identifyIndustry(el);
  const value=a==='delete-basic'?'':el.value.trim();
  if(a==='save-basic'&&!value)throw Error('请填写内容，或使用删除按钮。');
  return update('basic',{[k]:value,...(k==='address'?{poi:el?.poi||null}:{})},value?'已修改':'已删除');
 }
 if(a==='choose'){
  const g=openTurn(),c=g.choices[Number(k)];
  draft.selected=draft.selected.includes(c)?draft.selected.filter(x=>x!==c):g.multiple?[...draft.selected,c]:[c];
  snapshot();
  $$('.choice').forEach((b,i)=>{
   const active=draft.selected.includes(g.choices[i]);
   b.setAttribute('aria-pressed',String(active));b.classList.toggle('active',active);
   $('em',b).innerHTML=active?icon('check',15):'';
  });return
 }
 if(a==='summary')return go('summary');
 if(a==='skip')return submit(true);
 if(a==='submit')return submit();
 if(a==='remove-value')return update('value',{vid:k,do:'remove'},'已删除');
 if(a==='edit-value')return valueDialog(k);
 if(a==='save-value')return update('value',{vid:k,do:'edit',text:$('#value').value,field:$('#field').value,applies_to:$('#scope').value},'已修改');
 if(a==='add-field')return addDialog(k);
 if(a==='save-add')return update('add',{field:$('#field').value,text:$('#value').value,applies_to:$('#scope').value},'已添加');

}

function report(error){
 const msg=error.message||'操作失败，请重试。';
 if(modal.open)$('#dialog-error').textContent=msg;else notify(msg);
}
document.addEventListener('click',async e=>{
 const b=e.target.closest('button[data-a]');if(!b||working||b.disabled)return;
 e.preventDefault();const a=b.dataset.a;
 if(modal.open)$('#dialog-error').textContent='';
 locked(true);
 try{
  await command(a,b.dataset.k||'',b);
 }catch(e){report(e)}finally{locked(false)}
});
modal.addEventListener('cancel',e=>{if(working)e.preventDefault()});
document.addEventListener('input',e=>{
 const el=e.target,key=el.id;
 if(key==='industry')delete draft.businessClue;
 if(key==='text'){draft.text=el.value;snapshot();return}
  if(key==='hints'){draft.hints=el.value;snapshot();return}
 if(key==='address'||key==='basic-address'){
  if(el.poi){el.poi=null;showStore(key==='address'?'':'basic-',null)}
  if(key==='address'&&draft.noAddress){draft.noAddress=false;$('#missing').textContent=''}
 }
 if(el.matches('.sector input'))browseIndustry(el.closest('.sector'),null,true);
 if(el.hasAttribute('aria-invalid')){el.removeAttribute('aria-invalid');if($('#missing'))$('#missing').textContent=''}
 if(['name','address','industry','contact'].includes(key)){draft.basic=readBasic();snapshot()}
});
document.addEventListener('keydown',e=>{
 if(e.isComposing||working||e.key!=='Enter')return;
 if(e.target.id==='text'&&(e.ctrlKey||e.metaKey)){e.preventDefault();$('[data-a="submit"]')?.click()}
 if(info.amap_enabled&&['basic-address','address'].includes(e.target.id)){
  e.preventDefault();$('[data-a="search"]',e.target.parentElement).click()
 }
});
async function boot(){
 info=await api('sessions');
 const last=read('last',null),row=info.sessions.find(r=>r.id===last);
 await setSession(await api(row?'open':'create',row?{id:last}:{}));
}
boot().catch(e=>{app.innerHTML=`<div class="page"><p>暂时无法打开档案。${h(e.message)}</p><button class="link" id="retry">重新连接</button></div>`;$('#retry').onclick=()=>location.reload()});
