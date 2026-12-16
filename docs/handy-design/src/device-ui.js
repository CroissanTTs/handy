// The catalogue is an evaluation tool. Only the per-device appearance dialog
// is part of the proposed Handy application.
const hostPlatforms=['win','mac','other'];
const colorName=finish=>profile.finishes[finish][0];
const lookTarget=()=>s.lookPeer?s.authorized[s.peer]:s.lookLocal?localComputer():host();
function deviceTile(key,cmd,selected=false){
 const model=profile.models[key];
 return act(cmd+':'+key,'modelTile'+(selected?' chosen':''),`<span>${hardware(sampleMachine(key),true)}</span><b>${model.title}</b>${selected?ic('check',13):''}`,model.title,cmd==='setLook'?`aria-pressed="${selected}"`:'')
}
function finishPicker(key,current,action){
 const options=profile.models[key].finishes;
 if(options.length===1)return '';
 return `<div class="finishZone"><div class="finishes" role="group" aria-label="机身配色">${options.map(f=>act(action+':'+f,'finishChoice',`<span style="background:${profile.finishes[f][1]}"></span>`,colorName(f),`aria-pressed="${current===f}"`)).join('')}</div><small>${colorName(current)}</small></div>`
}
function appearanceSheet(){
 const d=lookTarget(),auto=profile.detect(d),group=profile.platform(d);
 const key=s.lookKey||auto,name=profile.models[key].title,follow=!s.lookKey;
 const pool=profile.entries.filter(([k,m])=>group==='other'?hostPlatforms.includes(m.group)&&k!=='unknown':m.group===group);
 const autoHint=['mac','pc','unknown'].includes(auto)?'未提供具体机型，使用通用外观':profile.models[auto].title;
 const autoRow=act('setLook:auto','lookAuto'+(follow?' chosen':''),ic('monitor-smartphone',18)+
   `<span><b>跟随识别</b><small>${autoHint}</small></span>${ic(follow?'check':'circle',16)}`,'跟随识别',`aria-pressed="${follow}"`);
 return sheet(s.lookLocal?'本机外观':'设备外观',
   `<div class="lookLayout"><aside class="lookPreview"><div class="lookDrawing">${hardware(sampleMachine(key,s.lookFinish))}</div>
    <h3>${name}</h3>${finishPicker(key,s.lookFinish,'caseColor')}
    <small class="finishHint">仅修改本地显示，不影响连接和权限。</small></aside>
    <div class="lookOptions">${autoRow}<div class="lookGrid">${pool.map(([id])=>deviceTile(id,'setLook',s.lookKey===id)).join('')}</div></div></div>`,
    cancelButton()+okButton('saveLook','保存','check'),'appearanceSheet')
}
function catalogSheet(){
 const group=s.catalogGroup;
 const order=['win','mac','phone','tablet','other'];
 const groups=order.filter(g=>group==='all'||g===group);
 const nav=tabs('catalogGroup',[['all','全部'],['win','Windows'],['mac','Mac'],['phone','手机'],['tablet','平板']],group,'catalogTabs');
 const sections=groups.map(g=>{
   const items=profile.entries.filter(([,m])=>m.group===g);
   return `<section><h3>${profile.groups[g]}<small>${items.length}</small></h3><div class="lookGrid">${items.map(([k])=>deviceTile(k,'viewModel')).join('')}</div></section>`
 }).join('');
 return sheet('机型图鉴',`${nav}<div class="modelSections">${sections}</div>`,'','catalogSheet')
}
function chooseSample(key,finish){
 const m=profile.models[key];
 s.modelSample={key,finish:m.finishes.includes(finish)?finish:m.finishes[0]};
}
function sampleSheet(){
 const {key,finish}=s.modelSample,m=profile.models[key];
 const isHost=hostPlatforms.includes(m.group);
 return sheet(m.title,`<div class="lookPreview singleLook"><div class="lookDrawing">${hardware(sampleMachine(key,finish))}</div>
  ${finishPicker(key,finish,'sampleColor')}
  <p>${isHost?'可在电脑列表中预览这款示例设备。':'手机和平板作为控制端，外观用于连接请求与设备授权。'}</p></div>`,
  backButton()+(isHost?okButton('tryModel','在列表中预览','monitor'):okButton('closeOverlay','完成')),'sampleSheet')
}
function insertSample(key,finish){
 const item=profile.models[key];
 if(!hostPlatforms.includes(item.group))return;
 const macHost=item.group==='mac';
 const sample={...sampleMachine(key,finish),isSample:true,name:item.title,
   os:macHost?'macOS':item.group==='win'?'Windows 11':'系统待确认',art:macHost?'tide':'moss',
   ip:'192.0.2.180',network:'示例设备',state:'online',ping:8,seen:'刚刚',paired:true};
 let index=s.hosts.findIndex(d=>d.isSample);
 if(index<0)index=s.hosts.length;
 else{
   // Each sample is a different simulated device, even though it replaces
   // the single extra row. Do not carry files or draft inputs to the next one.
   s.jobs=s.jobs.filter(task=>task.hostId!==index);
   s.jobs.forEach((j,i)=>j.id=i);
   s.uploaded=s.uploaded.filter(task=>task.host!==index);
   if(index===s.h)s.h=0;
 }
 s.hosts[index]=sample;s.search='';s.statusFilter='all';s.lookup=false;
 selectHost(index,false)
}
function redrawLook(action){
 drawOverlay();
 const picked=$('[data-act="'+action+'"]',overlay);
 picked?.focus({preventScroll:true});
}
function lookAction(a,x){
 switch(a){
 case 'editLook':{
   s.lookPeer=x==='peer';s.lookLocal=x==='local';
   const appearance=profile.look(lookTarget());
   s.lookKey=appearance.custom?appearance.key:'';
   s.lookFinish=appearance.finish;
   openPane('appearance');break
 }
 case 'setLook':{
   s.lookKey=x==='auto'?'':x;
   const resolved=s.lookKey||profile.detect(lookTarget());
   s.lookFinish=profile.models[resolved].finishes[0];
   redrawLook(a+':'+x);break
 }
 case 'caseColor':s.lookFinish=x;redrawLook(a+':'+x);break;
 case 'saveLook':{
   const target=lookTarget();target.appearance=s.lookKey;target.finish=s.lookFinish;
   dismiss(true,true);notice('已更新'+(s.lookLocal?'本机':'设备')+'外观');break
 }
 case 'catalogGroup':s.catalogGroup=x;redrawLook(a+':'+x);$('.catalogSheet .sheetBody').scrollTop=0;break;
 case 'viewModel':s.catalogScroll=$('.catalogSheet .sheetBody')?.scrollTop||0;chooseSample(x);openPane('sample');break;
 case 'sampleColor':s.modelSample.finish=x;redrawLook(a+':'+x);break;
 case 'tryModel':insertSample(s.modelSample.key,s.modelSample.finish);go('devices');break;
 default:return false;
 }
 return true
}
