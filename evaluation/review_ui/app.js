'use strict';
const $ = id => document.getElementById(id);
const token = new URLSearchParams(location.hash.slice(1)).get('token') || sessionStorage.getItem('m0ReviewToken') || '';
if (token) sessionStorage.setItem('m0ReviewToken', token);
history.replaceState(null, '', location.pathname);
let listing = [], current = null, readers = {}, imageUrl = null;
let recordGeneration=0, pageGeneration=0, recordReady=false, sourceReady=false, needsSource=false;
const names = {ground_truth:'四类 Ground Truth',answer:'Answer · 必要答案',anchors:'Evidence · 原始锚点',evidence:'Evidence · AND/OR 证据需求',reasoning:'Reasoning · 推理与计算',behavior:'Behavior · 回答状态',question:'问题',report_policy:'报告来源政策',required_scope:'所需口径',preparation_notes:'准备说明',expected_text:'人工标准文本（自动预填须逐字核验）',structural_assertions:'结构断言（每项一行）',difficulty_tags:'难点标签',selection_reason:'抽样理由',allowed_values:'允许数值（每项一行）',required_semantic_conclusions:'必要语义结论',context_requirements:'表头/单位/期间/口径等上下文',alternatives:'证据路径：外层 OR，每个内层列表 AND',page_index:'PDF 内部页索引（从 0 开始）',absolute_tolerance:'绝对容差',relative_tolerance:'相对容差'};
async function api(path, options={}) {
 const response = await fetch(path, {...options, headers:{'X-Review-Token':token,...(options.body?{'Content-Type':'application/json'}:{}),...options.headers}});
 if(!response.ok){let body;try{body=await response.json()}catch{body={error:response.statusText}}throw Error(body.error)}
 return response;
}
const schemaFor = resolveReviewSchema;
function defaults(raw, root){if('default' in raw)return structuredClone(raw.default);if((raw.anyOf||[]).some(x=>x.type==='null'))return null;const s=schemaFor(raw,root);if('default'in s)return structuredClone(s.default);if(s.enum)return s.enum[0];if(s.type==='object')return Object.fromEntries(Object.entries(s.properties||{}).map(([k,v])=>[k,defaults(v,root)]));if(s.type==='array')return [];if(s.type==='boolean')return false;if(s.type==='integer'||s.type==='number')return 0;return ''}
function form(raw,value,root,label){
 const box=document.createElement('div');let s=schemaFor(raw,root);const title=names[label]||label;
 const nullable=(raw.anyOf||[]).some(x=>x.type==='null');let enabled=true;
 if(nullable){const wrap=document.createElement('label');const check=document.createElement('input');check.type='checkbox';check.checked=value!==null&&value!==undefined;enabled=check.checked;wrap.append(check,document.createTextNode(title+'（填写 / 留空）'));box.append(wrap);const child=form(s,value??defaults(s,root),root,label);child.element.hidden=!enabled;check.onchange=()=>{enabled=check.checked;child.element.hidden=!enabled};box.append(child.element);return{element:box,read:()=>enabled?child.read():null}}
 if(s.type==='object'){
  const group=document.createElement('fieldset'),legend=document.createElement('legend');legend.textContent=title;group.append(legend);const getters={};
  for(const [key,field]of Object.entries(s.properties||{})){const child=form(field,value && Object.hasOwn(value,key)?value[key]:defaults(field,root),root,key);getters[key]=child.read;group.append(child.element)}box.append(group);return{element:box,read:()=>Object.fromEntries(Object.entries(getters).map(([k,get])=>[k,get()]))};
 }
 if(s.type==='array'){
  const group=document.createElement('fieldset'),legend=document.createElement('legend');legend.textContent=title;group.append(legend);if(s.prefixItems){const fields=s.prefixItems.map((entry,i)=>form(entry,value?.[i],root,String(i)));for(const child of fields)group.append(child.element);box.append(group);return{element:box,read:()=>fields.map(c=>c.read())}}
  const itemSchema=s.items||{};
  if(schemaFor(itemSchema,root).type==='string'){
   const input=document.createElement('textarea');input.value=(value||[]).join('\n');input.setAttribute('aria-label',title);group.append(input);box.append(group);return{element:box,read:()=>input.value.split('\n').map(v=>v.trim()).filter(Boolean)};
  }
  let children=[];const area=document.createElement('div');group.append(area);
  function add(val){const child=form(itemSchema,val,root,'项目');const row=document.createElement('div');row.className='array-item';const remove=document.createElement('button');remove.textContent='删除此项';remove.onclick=()=>{children=children.filter(c=>c!==child);row.remove()};row.append(child.element,remove);area.append(row);children.push(child)}
  for(const v of value||[])add(v);
  const addButton=document.createElement('button');addButton.textContent='增加一项';addButton.onclick=()=>add(defaults(itemSchema,root));group.append(addButton);box.append(group);return{element:box,read:()=>children.map(c=>c.read())};
 }
 const wrap=document.createElement('label');wrap.append(document.createTextNode(title));let input;
 if(s.enum){input=document.createElement('select');for(const choice of s.enum){const o=document.createElement('option');o.value=choice;o.textContent=choice;input.append(o)}input.value=value??s.enum[0]}
 else if(s.type==='boolean'){input=document.createElement('input');input.type='checkbox';input.checked=Boolean(value)}
 else {input=document.createElement(s.type==='integer'||s.type==='number'?'input':'textarea');if(input.tagName==='INPUT'){input.type='number';input.step=s.type==='integer'?'1':'any'}input.value=value??''}
 wrap.append(input);if(s.description){const note=document.createElement('small');note.textContent=s.description;wrap.append(note)}box.append(wrap);
 return{element:box,read:()=>s.type==='boolean'?input.checked:s.type==='integer'||s.type==='number'?Number(input.value):input.value};
}
function query(kind,id){return new URLSearchParams({kind,id}).toString()}
function updateActions(){
 const ready=recordReady&&current!==null;
 $('confirm').disabled=!ready||(needsSource&&!sourceReady);
 $('pdfChecked').disabled=!ready||(needsSource&&!sourceReady);
 $('draft').disabled=!ready;$('uncertain').disabled=!ready;
}
function clearSource(){
 if(imageUrl)URL.revokeObjectURL(imageUrl);imageUrl=null;
 $('pageImage').removeAttribute('src');$('displayedSource').textContent='未显示原始页';
 $('pdfChecked').checked=false;sourceReady=false;updateActions();
}
function invalidateSource(){pageGeneration++;clearSource()}
async function load(){
 const generation=++recordGeneration;pageGeneration++;
 recordReady=false;current=null;readers={};needsSource=false;clearSource();
 $('fields').replaceChildren();$('links').replaceChildren();$('material').replaceChildren();
 $('title').textContent='加载记录…';$('identity').textContent='';$('state').textContent='';$('sourceError').textContent='';
 try{
  const item=listing[$('record').selectedIndex];if(!item)return;
  const response=await(await api('/api/record?'+query(item.kind,item.identifier))).json();
  if(generation!==recordGeneration)return;
  current={...response,...item};$('title').textContent=item.label;
  $('state').textContent=`状态 ${current.record.annotation_status} · 版本 ${current.record.version} · 内容哈希 ${current.content_hash.slice(0,12)}`;
  $('identity').textContent=JSON.stringify(Object.fromEntries(Object.entries(current.record).filter(([k])=>!current.editable.includes(k))),null,2);
  for(const field of current.editable){const child=form(current.schema.properties[field],current.record[field],current.schema,field);readers[field]=child.read;$('fields').append(child.element)}
  $('notes').value='';for(const id of ['pdfChecked','humanConfirmed',...Array.from(document.querySelectorAll('#checks input')).map(x=>x.id)])$(id).checked=false;
  $('message').textContent='';recordReady=true;sourceLinks();updateActions();
 }catch(e){if(generation!==recordGeneration)return;current=null;recordReady=false;clearSource();$('title').textContent='记录加载失败';$('message').textContent=e.message}
}
function sourceLinks(){
 $('links').replaceChildren();renderMaterials(current.materials);const r=current.record;const anchors=r.ground_truth?.anchors||[];const pages=current.kind==='parsing'?r.page_indices.map(page=>({document_version_id:r.document_version_id,page_index:page,anchor_id:r.group_id})):anchors;
 needsSource=pages.length>0;
 for(const a of pages){const button=document.createElement('button');button.textContent=`${a.anchor_id} · PDF页 ${a.page_index+1}`;button.onclick=()=>{$('document').value=a.document_version_id;$('page').value=a.page_index+1;showPage()};$('links').append(button)}if(pages[0]){$('document').value=pages[0].document_version_id;$('page').value=pages[0].page_index+1;showPage()}
}
function renderMaterials(material) {
 const target=$('material');target.replaceChildren();
 if(!material){target.textContent='没有额外候选材料；请核对锚点对应原始PDF。';return}
 const note=document.createElement('p');note.textContent='下列内容为自动辅助候选，必须回到原始页核对年份、指标、单位及口径。';target.append(note);
 for(const [key,value] of Object.entries(material)){
  if(['question_id','group_id','pages'].includes(key)||value===null)continue;
  const section=document.createElement('div'),title=document.createElement('strong');title.textContent=key;section.append(title);
  const values=Array.isArray(value)?value:[value];for(const row of values){const text=document.createElement('p');text.textContent=typeof row==='object'?Object.entries(row).map(([k,v])=>k+': '+(Array.isArray(v)?v.join(' / '):typeof v==='object'?JSON.stringify(v):v)).join('；'):String(row);section.append(text)}target.append(section);
 }
 for(const page of material.pages||[]){const card=document.createElement('details'),title=document.createElement('summary');title.textContent='PDF页 '+(page.viewer_page??page.page_index+1)+' · 候选数值与上下文';card.append(title);const button=document.createElement('button');button.textContent='打开此原始页';button.onclick=()=>{$('document').value=page.document_version_id;$('page').value=page.page_index+1;showPage()};card.append(button);for(const row of page.numeric_candidates||[]){const p=document.createElement('p');p.textContent=[row.label,(row.numeric_tokens||[]).join(' / '),row.context].filter(Boolean).join('：');card.append(p)}if(page.snippet){const p=document.createElement('p');p.textContent=page.snippet;card.append(p)}target.append(card)}
}

async function showPage(){
 if(!current||!recordReady)return;
 const generation=++pageGeneration,record=recordGeneration;
 const version=$('document').value,index=Number($('page').value)-1;
 clearSource();$('sourceError').textContent='加载原始页…';
 let candidateUrl=null;
 try{
  const response=await api('/api/page?'+new URLSearchParams({version,page:index}));
  const blob=await response.blob();
  if(generation!==pageGeneration||record!==recordGeneration)return;
  candidateUrl=URL.createObjectURL(blob);const candidateImage=new Image();candidateImage.src=candidateUrl;await candidateImage.decode();
  if(generation!==pageGeneration||record!==recordGeneration){URL.revokeObjectURL(candidateUrl);return}
  imageUrl=candidateUrl;$('pageImage').src=imageUrl;sourceReady=true;
  $('displayedSource').textContent=`当前显示：${version} · PDF页 ${index+1}（内部索引 ${index}）`;
  $('sourceError').textContent='';updateActions();
 }catch(e){if(candidateUrl)URL.revokeObjectURL(candidateUrl);if(generation!==pageGeneration||record!==recordGeneration)return;clearSource();$('sourceError').textContent=e.message}
}
async function save(action){try{if(!current||!recordReady||(action==='confirm'&&needsSource&&!sourceReady))throw Error('请等待当前记录与对应原始页加载完成');const changes=Object.fromEntries(Object.entries(readers).map(([k,get])=>[k,get()]));const body={kind:current.kind,id:current.identifier,expected_hash:current.content_hash,ticket:current.ticket,action,changes,reviewer:$('reviewer').value,notes:$('notes').value,human_confirmed:$('humanConfirmed').checked,original_pdf_checked:$('pdfChecked').checked,checked_fields:Array.from(document.querySelectorAll('#checks input:checked')).map(x=>x.value)};const result=await(await api('/api/save',{method:'POST',body:JSON.stringify(body)})).json();await refresh();$('message').textContent=`已保存：${result.status}，版本 ${result.version}`;}catch(e){$('message').textContent='未保存：'+e.message}}
async function refresh(){const old=$('record').value;const data=await(await api('/api/list')).json();listing=data.records;$('record').replaceChildren();for(let i=0;i<listing.length;i++){const item=listing[i],option=document.createElement('option');option.value=item.kind+':'+item.identifier;option.textContent=`${i+1}/${listing.length} [${item.status}] ${item.label}`;$('record').append(option)}if(old)$('record').value=old;if($('record').selectedIndex<0)$('record').selectedIndex=0;if(!$('document').options.length)for(const doc of data.documents){const option=document.createElement('option');option.value=doc.id;option.textContent=doc.label;$('document').append(option)}await load()}
for(const [key,label]of Object.entries({question:'问题与范围',answer:'Answer：数值/语义/单位/口径/精度',evidence:'Evidence：原文版本/页码/锚点/AND与OR',reasoning:'Reasoning：公式/操作数/单位转换/舍入或N/A',behavior:'Behavior：回答状态/缺失或歧义理由'})){const wrap=document.createElement('label'),check=document.createElement('input');check.type='checkbox';check.value=key;check.id='check-'+key;wrap.append(check,document.createTextNode(label));$('checks').append(wrap)}
$('record').onchange=load;$('showPage').onclick=showPage;$('document').onchange=invalidateSource;$('page').oninput=invalidateSource;
$('previous').onclick=()=>{$('record').selectedIndex=Math.max(0,$('record').selectedIndex-1);load()};$('next').onclick=()=>{$('record').selectedIndex=Math.min(listing.length-1,$('record').selectedIndex+1);load()};
for(const action of ['draft','uncertain','confirm'])$(action).onclick=()=>save(action);
$('openPdf').onclick=async()=>{try{const response=await api('/api/pdf?'+new URLSearchParams({version:$('document').value}));const url=URL.createObjectURL(await response.blob());window.open(url+'#page='+$('page').value,'_blank','noopener');setTimeout(()=>URL.revokeObjectURL(url),60000)}catch(e){$('sourceError').textContent=e.message}};
for(const [id,kind]of [['exportQuestions','questions'],['exportParsing','parsing']])$(id).onclick=async()=>{try{const response=await api('/api/export?kind='+kind),url=URL.createObjectURL(await response.blob()),a=document.createElement('a');a.href=url;a.download=kind+'-reviewed.jsonl';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}catch(e){$('message').textContent=e.message}};
refresh().catch(e=>{$('message').textContent='请使用终端打印的完整本地审核地址打开。'+e.message});
