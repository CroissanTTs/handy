let returnFocus=null;
function closeRecorder(){
 clearInterval(voiceTimer);s.listening=false;s.interim='';
}
function openPane(id,stack=true){
 if(id==='showQR'&&(!desktop()||!s.receiving||s.scene!=='share'))return;
 if(id==='catalog')s.catalogGroup='all';
 if(id==='add'){s.addMode='near';s.ipErr=''}
 if(id==='approve')resetApproval()
 if(id==='rename')s.renameValue=host().name;
 if(id==='voice')s.speechFrom=s.pane==='batch'?'batch':'';
 if(id==='batch')s.focusTarget=true;
 if(id==='keyboard')s.live='';
 if(s.pane==='voice')closeRecorder();
 if(!s.pane){returnFocus=document.activeElement;s.backPanes=[]}
 if(!stack)s.backPanes=[];
 else if(s.pane&&s.pane!==id)(s.backPanes??=[]).push(s.pane);
 s.pane=id;
 if(page.contains(document.activeElement))document.activeElement.blur();
 page.inert=true;page.setAttribute('aria-hidden','true');
 drawOverlay();drawBar();
 if(id==='keyboard')$('[data-field=live]')?.focus({preventScroll:true});
}
function dismiss(all=false,paint=false){
 const returningFrom=s.pane;
 clearTimeout(connectTimer);closeRecorder();
 if(s.pane==='calibrate'&&!s.calibrated){s.mode='touch';paint=true}
 if(s.pane==='connecting'||s.pane==='lost')all=true;
 if(s.pane==='lost')return leave();
 if(s.pane==='voice'&&s.voiceOriginal!=null&&s.speechFrom==='batch'){s.draft=s.voiceOriginal;s.voiceOriginal=null}
 if(all)s.backPanes=[];
 s.pane=s.backPanes?.pop()||'';
 page.inert=!!s.pane;page.setAttribute('aria-hidden',String(!!s.pane));
 if(paint)render();else{drawOverlay();drawBar()}
 if(returningFrom==='sample'&&s.pane==='catalog'){
   $('.catalogSheet .sheetBody').scrollTop=s.catalogScroll||0;
   $('[data-act="viewModel:'+s.modelSample.key+'"]')?.focus({preventScroll:true})
 }
 if(!s.pane&&returnFocus?.isConnected)returnFocus.focus({preventScroll:true});
}
function go(scene,keepOrigin=false){
 clearTimeout(connectTimer);closeRecorder();
 s.pane='';s.backPanes=[];s.keysDown.clear();
 if(!keepOrigin)s.fileOrigin='devices';
 if(scene==='files'){
  if(host().state==='offline'||!host().paired){s.h=s.hosts.findIndex(d=>d.paired&&d.state==='online');if(s.h<0)s.h=0}
  s.folder=fileStart();s.sub='remote';s.selected.clear();
 }
 s.scene=scene;refreshPreview(false)
}
function leave(){
 s.view=false;s.tools=true;s.multi=false;s.draft='';s.live='';s.clipboard=false;s.demoText='';s.activeApp=true;s.zoom=1;s.res='native';s.sx=s.sy=0;
 if(s.landBefore!=null){s.land=s.landBefore;s.landBefore=null}
 go('devices')
}
function selectHost(i,paint=true){
 if(!s.hosts[i])return;
 if(s.h!==i){
   s.h=i;s.selected.clear();s.draft='';s.live='';s.interim='';s.demoText='';s.activeApp=true;s.folder=fileStart();
   s.clipboard=false;s.keysDown.clear();s.px=.59;s.py=.5;s.zoom=1;s.sx=s.sy=0;
 }
 if(paint)render()
}
function connect(mode){
 if(host().state!=='online')return notice('这台电脑已离线');
 if(!host().paired)return openPane('pairing');
 clearTimeout(connectTimer);
 const label=mode==='mouse'?'正在建立鼠标通道':mode==='files'?'正在打开文件通道':mode==='view'?'等待首帧画面':'等待画面和控制通道就绪';
 s.connectLabel='正在核验设备';openPane('connecting',false);
 connectTimer=setTimeout(()=>{
   if(s.pane!=='connecting')return;
   s.connectLabel=label;drawOverlay();
   connectTimer=setTimeout(()=>{
    if(s.pane!=='connecting')return;
    s.tools=true;s.pause=false;s.backPanes=[];
    if(mode==='files')return go('files');
    if(s.scene==='devices')s.landBefore=s.land;
    if(mode==='mouse'){
      if(phone())s.land=false;
      s.mode='touch';s.step=0;s.calibrated=false;
      go('mouse');return
    }
    if(s.autoRotate&&touchOS()&&s.scene==='devices')s.land=true;
    s.view=mode==='view';s.px=.59;s.py=.5;
    go('session')
   },540)
 },320)
}
function addPeer(){
 const value=s.typed.trim();
 if(s.addMode==='manual'&&!(value.split(':')[0].split('.').length===4&&value.split(':')[0].split('.').every(n=>/^\d{1,3}$/.test(n)&&Number(n)<=255)&&/^\d[\d.]*(:[0-9]{1,5})?$/.test(value)&&(!value.includes(':')||(+value.split(':')[1]<=65535&&+value.split(':')[1]>0)))){
  s.ipErr='请输入完整的 IPv4 地址，例如 192.0.2.52';drawOverlay();return
 }
 const index=s.addMode==='manual'?s.hosts.findIndex(d=>d.ip===value):s.hosts.findIndex(d=>d.ip==='192.0.2.52');
 if(index!==-1){selectHost(index,false);go('devices');notice('这台电脑已在列表中');return}
 s.waitHost={name:s.addMode==='manual'?'新电脑':'剪辑工作站',os:s.addMode==='manual'?'系统待确认':'Windows 11',ip:s.addMode==='manual'?value:'192.0.2.52',art:'clay',state:'online',seen:'尚未连接',network:'局域网',paired:false,ping:8};
 openPane('pairing')
}
const putOutput=value=>{
 s.activeApp=true;
 s.demoText=(s.demoText+value).slice(-2400);
 for(const n of $$('.currentWell .demoOutput'))n.textContent=s.demoText;
 $('.currentWell .noteWindow')?.classList.remove('away');
};
function updateFields(){
 const len=$('#charCount');if(len)len.textContent=s.draft.length+' / 2400';
 const button=$('[data-act="sendVoice"],[data-act="sendDraft"]',overlay);
 if(button)button.disabled=!s.draft.trim()||s.listening
}
function record(){
 if(s.listening){s.draft+=s.interim;closeRecorder();drawOverlay();return}
 s.listening=true;s.interim='';drawOverlay();
 let parts=['我们','明天上午','十点','开会，','请带上','最新的','设计稿。'];
 voiceTimer=setInterval(()=>{
   s.interim+=parts.shift();if(!parts.length){s.draft=(s.draft+s.interim).slice(0,2400);closeRecorder()}
   if(s.pane==='voice')drawOverlay()
 },330)
}
function runTransfers(){
 clearInterval(transferTimer);
 transferTimer=setInterval(()=>{
   for(const j of s.jobs)if(!j.done&&!j.stopped){
     j.progress=Math.min(100,j.progress+10);
     if(j.progress===100){
       j.done=true;
       if(j.up)s.uploaded.push({host:j.hostId,where:j.where,name:j.name,size:j.size});
     }
   }
   if(s.scene==='files'&&s.sub==='jobs'&&!s.pane)render();
   if(!s.jobs.some(j=>!j.done&&!j.stopped)){
    clearInterval(transferTimer);
    if(s.notify&&s.jobs.some(j=>j.done))notice('模拟传输已结束，可在记录中查看');
   }
 },260);
}
function transfer(up){
 if(fileScope()==='none'||up&&!canUpload())return;
 const options=[['界面批注.pdf','1.3 MB'],['讨论记录.txt','4 KB'],['样式参考.png','2.6 MB']];
 let list=up?[options[+(s.uploadChoice||0)]]:[...s.selected].map(i=>folderItems()[i].slice(1,3));
 if(!list.length)return;
 for(const [entry,size] of list){
   let n=entry,number=1;
   if(up)while(folderItems().some(it=>it[1]===n)||s.jobs.some(j=>j.up&&j.name===n&&j.where===s.folder&&j.hostId===s.h))n=entry.replace(/(\.\w+)$/, ' ('+(++number)+')$1');
   s.jobs.unshift({id:s.jobs.length,host:host().name,hostId:s.h,where:s.folder,location:up?filePlace(s.folder):({docs:'文稿',downloads:'下载',handy:'Handy'})[s.downloadPlace||'downloads'],name:n,size,up,progress:0,stopped:false,done:false})
 }
 s.selected.clear();s.sub='jobs';s.pane='';s.backPanes=[];render();runTransfers()
}
function handle(a,x,event) {
 if(previewAction(a,x)||lookAction(a,x))return;
 const index=Number(x);
 switch(a){
 case 'go':
   if(x==='files'&&s.scene!=='files')return connect('files');
   if(x==='files'&&s.scene==='files'){s.sub='remote';render();return}
   return go(x);
 case 'jump':chooseScene(x,false);return refreshPreview(false);
 case 'open':return openPane(x);
 case 'dismiss':return dismiss();
 case 'closeOverlay':return dismiss(true);
 case 'minimize':case 'closeApp':return openPane('background');
 case 'select':selectHost(index);if(tall()||desktop())$('.homeScroll')?.scrollTo({top:0,behavior:matchMedia('(prefers-reduced-motion:reduce)').matches?'instant':'smooth'});return;
 case 'actions':selectHost(index);return openPane('actions');
 case 'start':return connect(x);
 case 'lookup':s.lookup=!s.lookup;s.search='';render();if(s.lookup)$('[data-field=search]')?.focus();return;
 case 'copyAddress':if(s.pane)dismiss(true);return notice('地址已复制 · 演示');
 case 'refreshFiles':if(fileScope()==='none')return notice('文件访问仍未开启');return notice('目录已刷新');
 case 'refresh':
   if(s.pane==='actions')dismiss(true);
   $('.reload .ic')?.animate([{transform:'rotate(0)'},{transform:'rotate(360deg)'}],{duration:425});
   return notice(host().state==='offline'?'电脑离线，请在电脑端开启接收':'已重新查找附近的电脑');
 case 'filter':s.statusFilter=x;return dismiss(true,true);
 case 'rename':if(!s.renameValue.trim())return notice('名称不能为空');host().name=s.renameValue.trim();return dismiss(true,true);
 case 'addMode':s.addMode=x;s.ipErr='';return drawOverlay();
 case 'newPeer':case 'manualAdd':return addPeer();
 case 'paired':
   if(s.waitHost){s.waitHost.paired=true;s.hosts.push(s.waitHost);selectHost(s.hosts.length-1,false);s.waitHost=null}
   s.statusFilter='all';s.search='';s.lookup=false;go('devices');return notice('已配对，现在可以选择连接方式');
 case 'refused':s.waitHost=null;dismiss();return notice('电脑未允许连接，未保存新设备');
 case 'receive':if(s.receiving)return openPane('stopReceive');s.receiving=true;s.approved=s.declined=false;return render();
 case 'stopReceive':forgetTemporary();s.receiving=false;s.approved=false;s.stopAfter=true;return dismiss(true,true);
 case 'approve':case 'decline':
   s.approved=a==='approve';s.declined=!s.approved;
   if(s.approved){
     let peer=savedRequest();
     if(!peer){
       peer={...requestDevice,files:'none',control:false,clip:false,temporary:true};
       s.authorized.push(peer);
     }
     if(s.grantFiles&&peer.files==='none'){
       peer.files=s.pendingScope;peer.temporary=false;
     }
     s.peer=s.authorized.indexOf(peer);
   }else forgetTemporary();
   dismiss(true,true);return notice(s.approved?(s.grantFiles?'已允许连接并记住文件权限':'已允许本次连接'):'已拒绝请求');
 case 'dropPhone':s.stopAfter=true;return render();
 case 'dropTablet':forgetTemporary();s.approved=false;s.declined=true;return render();
 case 'net':s.net=x;return dismiss(true,true);
 case 'peer':s.peer=index;return render();
 case 'permit':{
   const peer=s.authorized[s.peer];peer[x]=!peer[x];
   if(peer[x])peer.temporary=false;
   return render()
 }
 case 'filesToggle':{
   const p=s.authorized[s.peer];
   if(p.files==='none'){p.files=lastScope(p);p.temporary=false}else{p.lastFiles=p.files;p.files='none'}
   render();return notice(p.files==='none'?'已关闭这台设备的文件访问':'已记住这台设备的文件权限')
 }
 case 'initialScope':s.pendingScope=x;return dismiss();
 case 'permission':{
   const peer=s.authorized[s.peer],off=peer.files==='none';
   if(off)peer.lastFiles=x;else peer.files=x;
   dismiss(true,true);return notice(off?'范围已选好，文件访问仍关闭':'文件权限已更新')
 }
 case 'revoke':{
   const [removed]=s.authorized.splice(s.peer,1);
   if(removed.id===requestDevice.id){s.approved=false;s.declined=true;s.grantFiles=false}
   if(removed.id==='phone-demo')s.stopAfter=true;
   s.peer=0;return dismiss(true,true);
 }
 case 'switch':s[x]=!s[x];return render();
 case 'fileTab':s.sub=x;return render();
 case 'fromSession':s.fileOrigin='session';go('files',true);return;
 case 'backSession':return go('session');
 case 'dest':selectHost(index,false);s.fileOrigin='devices';s.sub='remote';return dismiss(true,true);
 case 'updir':case 'dir':if(['none','folder'].includes(fileScope()))return;s.folder=a==='updir'?(navTree[s.folder][0]||'root'):x;s.selected.clear();return render(false);
 case 'pick':if(s.selected.has(index))s.selected.delete(index);else s.selected.add(index);return render();
 case 'all':{const selectable=folderItems().map((f,i)=>!f[4]?i:-1).filter(i=>i>=0);s.selected=new Set(s.selected.size===selectable.length?[]:selectable);return render()}
 case 'unpick':s.selected.clear();return render();
 case 'single':s.selected=new Set([index]);render();return openPane('download');
 case 'download':return openPane('download');
 case 'upload':if(!canUpload())return;s.uploadChoice='0';return openPane('upload');
 case 'downloadPlace':case 'uploadChoice':s[a]=x;return drawOverlay();
 case 'doUpload':case 'doDownload':return transfer(a==='doUpload');
 case 'retryJob':case 'stopJob':{const j=s.jobs.find(it=>it.id===index);j.stopped=a==='stopJob';render();if(!j.stopped)runTransfers();return}
 case 'chooseCombo':s.chosen=index;return render();
 case 'newCombo':case 'editCombo':{
   let c=s.combos[s.chosen];s.comboEdit=a==='newCombo'?{fresh:true,name:'',steps:''}:{name:c.name,steps:c.steps.join('\n')};return openPane('comboEdit')
 }
 case 'saveCombo':{
   const c=s.comboEdit,steps=c.steps.split('\n').map(x=>x.trim()).filter(Boolean);
   if(!c.name.trim()||!steps.length)return notice('请填写名称和至少一个步骤');
   if(c.fresh)s.chosen=s.combos.length;
   s.combos[s.chosen]={name:c.name.trim(),steps,icon:'workflow'};return dismiss(true,true)
 }
 case 'tryCombo':return openPane('testCombo');
 case 'pickTheme':s.theme=x;return refreshPreview();
 default:return handleSession(a,x,event)
 }
}
function handleSession(a,x,event){
 switch(a){
 case 'showTools':case 'hideTools':s.tools=a==='showTools';return render();
 case 'end':return openPane('confirmEnd',false);
 case 'leave':return leave();
 case 'interrupt':return openPane('lost',false);
 case 'reconnect':return connect(s.view?'view':'desktop');
 case 'another':s.multi=!s.multi;if(s.other===s.h)s.other=s.h===0?1:0;return render();
 case 'activate':if(+x!==s.h){s.other=s.h;selectHost(+x)}return;
 case 'cursorToggle':s.visibleMouse=!s.visibleMouse;render();return notice(s.visibleMouse?'滑动移动鼠标':'双指捏合缩放，单指移动画面');
 case 'rotateClose':dismiss(true);return previewAction('rotate');
 case 'sync':if(!s.clipboard)return openPane('syncConfirm');s.clipboard=false;return drawOverlay();
 case 'agreeSync':s.clipboard=true;return dismiss();
 case 'keys':case 'source':case 'quality':case 'frame':case 'res':case 'cursor':case 'approval':s[a]=x;return render();
 case 'modeRef':s.modeRef=x;s.step=0;return drawOverlay();
 case 'mouseMode':
   s.mode=x;s.pause=false;
   if(x==='point'){s.step=0;s.calibrated=false;render();openPane('calibrate');return}
   return render();
 case 'calibrate':if(s.mode==='tilt')return notice('已设为当前中立位置 · 演示');s.step=0;s.calibrated=false;return openPane('calibrate');
 case 'calibrateStep':if(++s.step<3)return drawOverlay();s.calibrated=true;s.step=0;dismiss(true,true);return notice('三点校准完成，可以开始指向');
 case 'cancelCalibration':s.mode='touch';return dismiss(true,true);
 case 'right':if(!s.pause)notice('右键单击');return;
 case 'pause':s.pause=!s.pause;return render();
 case 'key':{
    const key=shortcuts()[+x];
    if(+x===5)s.activeApp=!s.activeApp;
    if(+x===0)s.clipDemo=s.demoText||'示例文字';
    if(+x===1)putOutput(s.clipDemo||'示例文字');
    if(+x===2)s.demoText=s.demoText.slice(0,-1);
    dismiss(true,true);return notice(key[0]+'　'+key[1])
 }
 case 'fireCombo':{
    const combo=s.combos[+x];dismiss(true);return notice('模拟运行 '+combo.name+' · '+combo.steps.length+' 步')
 }
 case 'fnkey':
    if(['Ctrl','Alt','Win','Shift','⌘'].includes(x)){
      if(s.keysDown.has(x))s.keysDown.delete(x);else s.keysDown.add(x);
      drawOverlay();return
    }
    notice('模拟按键　'+[...s.keysDown,x].join(' + '));s.keysDown.clear();return drawOverlay();
 case 'letter':{
   if(x==='确认'){dismiss(true);return}
   if(x==='123'||x==='ABC'){s.digits=!s.digits;s.chinese=false;drawOverlay();return}
   if(x==='中'||x==='英'){s.chinese=!s.chinese;s.digits=false;drawOverlay();return}
   if(x==='⇧'){s.caps=!s.caps;drawOverlay();return}
   if(x==='⌫'){s.live=s.live.slice(0,-1);s.demoText=s.demoText.slice(0,-1);putOutput('')}
   else{
    let v=x==='空格'?' ':s.caps?x:x.toLowerCase();
    if(s.keysDown.size){notice([...s.keysDown,x].join(' + '));s.keysDown.clear();return drawOverlay()}
    s.live+=v;putOutput(v)
   }
   const field=$('[data-field=live]');if(field){field.value=s.live;field.focus({preventScroll:true})}return
 }
 case 'voice':s.voiceOriginal=s.draft;return openPane('voice');
 case 'record':return record();
 case 'rewrite':if(!s.draft.trim())return notice('请先输入或录制一段文字');
    s.draft=s.draft.trim().replace(/^(嗯|那个)[ ，,]*/,'').replace(/([，。！？])\1+/g,'$1').replace(/ {2,}/g,' ');
    if(!/[。！？.!?]$/.test(s.draft))s.draft+='。';drawOverlay();return notice('已整理标点和空格 · 本地演示');
 case 'sendVoice':
    if(s.speechFrom==='batch'){s.voiceOriginal=null;s.speechFrom='';dismiss();return notice('转写已填入草稿')}
    s.focusTarget=true;
 case 'sendDraft':{
    if(!s.draft.trim())return;
    if(s.focusTarget)putOutput(s.draft);else s.clipDemo=s.draft;
    s.draft='';s.voiceOriginal=null;s.speechFrom='';dismiss(true);
    return notice(s.focusTarget?'已输入到示例文档':'已存入模拟远端剪贴板')
 }
 default:console.warn('Unhandled control',a,x);
 }
}
let committing=false;
document.addEventListener('click',e=>{
 const el=e.target.closest('[data-act]');
 if(!el||el.disabled)return;
 const ref=el.getAttribute('data-act'),i=ref.indexOf(':');
 handle(i===-1?ref:ref.slice(0,i),i===-1?'':ref.slice(i+1),e)
});
document.addEventListener('change',e=>{
 let kind=e.target.dataset.preview,id=e.target.value;
 if(kind==='scene'){chooseScene(id,false);refreshPreview(false)}
 if(kind==='platform')switchPlatform(id)
});
function updateField(target) {
 const field=target.dataset.field,value=target.value;
 if(!field)return;
 if(field==='search'){s.search=value;const group=$('#pcList');if(group)group.innerHTML=computerRows()}
 else if(field==='sensitivity'){
  s.sens=+value;target.previousElementSibling.textContent='移动灵敏度　'+s.sens.toFixed(1)+'×';
  if($('.modeState>span')&&s.mode!=='point')$('.modeState>span').textContent='灵敏度　'+s.sens.toFixed(1)+'×';
 }else if(field==='live'){
   if(s.live&&s.demoText.endsWith(s.live))s.demoText=s.demoText.slice(0,-s.live.length);
   s.live=value;putOutput(value)
 }else if(field==='comboName')s.comboEdit.name=value;
 else if(field==='comboSteps')s.comboEdit.steps=value;
 else if(['typed','renameValue','draft','prompt','provider','asrModel'].includes(field)){
   s[field]=value;updateFields();
   if(field==='typed'){s.ipErr='';const err=$('.fieldErr');if(err)err.textContent=''}
 }
}
document.addEventListener('compositionstart',()=>{committing=true});
document.addEventListener('compositionend',e=>{committing=false;updateField(e.target)});
document.addEventListener('input',e=>{if(!committing&&!e.isComposing)updateField(e.target)});
document.addEventListener('keydown',e=>{
 if(e.isComposing||committing)return;
 const el=e.target, key=e.key;
 if(key==='Escape'){
   e.preventDefault();
   if(s.pane)dismiss(false,s.pane==='calibrate');
   else if(s.raw&&!rawRequested)previewAction('previewFull');
   else if(s.reviewBase)previewAction('returnToPermissions');
   else if(!s.tools&&s.scene==='session'){s.tools=true;render()}
   else if(['mouse','session'].includes(s.scene))openPane('confirmEnd');
   else if(s.scene!=='devices')go('devices');
   return
 }
 if(el.matches('input,textarea,select,[contenteditable]')){
    if(key==='Enter'&&el.dataset.field==='typed'){e.preventDefault();addPeer()}
    if(key==='Enter'&&el.dataset.field==='live'){e.preventDefault();putOutput('\n');el.value='';s.live=''}
    return
 }
 if(e.ctrlKey||e.altKey||e.metaKey)return;
 if(s.pane){
   if(key==='Tab'&&el.closest('.sheet')){
      const items=$$('button:not(:disabled),select,textarea,input',overlay);
      if(items.length&&((e.shiftKey&&el===items[0])||(!e.shiftKey&&el===items[items.length-1]))){e.preventDefault();items[e.shiftKey?items.length-1:0].focus()}
   }
   return
 }
 if(s.scene==='session'&&desktop()&&!s.view&&s.activeApp&&el.closest('#app')&&el.tagName!=='BUTTON'){
   if(key.length===1||key==='Backspace'||key==='Enter'){
     e.preventDefault();if(key==='Backspace')s.demoText=s.demoText.slice(0,-1);
     putOutput(key==='Enter'?'\n':key==='Backspace'?'':key);return
   }
 }
 const next={ArrowLeft:'prev',ArrowRight:'next',t:'theme',T:'theme',r:'rotate',R:'rotate'}[key];
 if(next){e.preventDefault();previewAction(next)}
});
const clamp=(v,lo=0,hi=1)=>Math.min(hi,Math.max(lo,v));
const pointers=new Map();
let grip=null,holdTimer;
const travel=(a,b)=>Math.hypot(a.x-b.x,a.y-b.y);
function pointAt(well,x,y){
 const layer=$('.cursorLayer',well);
 if(!layer)return;
 const bounds=layer.getBoundingClientRect();
 s.px=clamp((x-bounds.x)/bounds.width);s.py=clamp((y-bounds.y)/bounds.height);plotCursor()
}
function handMove(e){
 if(!grip||!pointers.has(e.pointerId))return;
 const el=grip.el,prev=pointers.get(e.pointerId),pos={x:e.clientX,y:e.clientY};
 const dx=(pos.x-prev.x)/scale,dy=(pos.y-prev.y)/scale;
 pointers.set(e.pointerId,pos);
 if(pointers.size>1){
  let [a,b]=[...pointers.values()],span=travel(a,b);
  if(grip.span>10&&Math.abs(span-grip.span)>10&&grip.twoMode!=='scroll')grip.twoMode='pinch';
  if(!grip.twoMode&&Math.abs((a.y+b.y)/2-grip.middle)>13)grip.twoMode='scroll';
  if(grip.twoMode==='pinch'&&s.scene==='session'){s.zoom=clamp(grip.zoom*span/grip.span,1,3);fitPicture()}
  if(grip.twoMode==='scroll'&&s.visibleMouse&&!s.view)notice('滚动示例');
  return;
 }
 if(grip.two)return;
 if(travel(grip,pos)>5*scale){grip.moved=true;clearTimeout(holdTimer)}
 const trail=$('.touchTrail',el);
 if(trail){
   const b=el.getBoundingClientRect();Object.assign(trail.style,{left:(e.clientX-b.left)/scale+'px',top:(e.clientY-b.top)/scale+'px'})
 }
 if(s.view||(!s.visibleMouse&&s.scene==='session')){
   s.sx+=dx;s.sy+=dy;sizeScreen();return
 }
 if(desktop()&&!trail)pointAt(el,e.clientX,e.clientY);
 else{const r=$('.currentWell .cursorLayer')?.getBoundingClientRect()||el.getBoundingClientRect();s.px=clamp(s.px+dx*scale*s.sens/r.width);s.py=clamp(s.py+dy*scale*s.sens/r.height);plotCursor()}
}
function localClick(el,right){
 if(s.view||!s.visibleMouse&&s.scene==='session'||s.pause&&s.scene==='mouse')return;
 if(right){notice('右键单击');return}
 if(s.scene==='mouse'){notice('左键单击');return}
 const bounds=$('.currentWell .cursorLayer')?.getBoundingClientRect();
 if(!bounds)return;
 const fx=bounds.left+s.px*bounds.width,fy=bounds.top+s.py*bounds.height;
 const over=e=>{const b=e.getBoundingClientRect();return fx>b.left&&fx<b.right&&fy>b.top&&fy<b.bottom};
 if($$('.currentWell .taskItem').some(n=>n.dataset.task==='3'&&over(n))){
   s.activeApp=!s.activeApp;$('.currentWell .noteWindow')?.classList.toggle('away',!s.activeApp)
 }else if($('.currentWell .noteWindow')&&over($('.currentWell .noteWindow'))&&s.activeApp){
   $('.currentWell')?.focus({preventScroll:true});notice('已定位到示例文档')
 }else{
   const ptr=$('.currentWell .remotePointer');ptr?.animate([{opacity:1},{opacity:.35},{opacity:1}],{duration:270})
 }
}
page.addEventListener('pointerdown',e=>{
 if(e.target.closest('button')||s.pane||s.pause&&s.scene==='mouse')return;
 const el=e.target.closest('[data-pad],.screenWell');
 if(!el)return;
 if(el.classList.contains('secondaryWell')){handleSession('activate',el.dataset.host);return}
 if(pointers.size>=2)return;
 el.setPointerCapture(e.pointerId);
 pointers.set(e.pointerId,{x:e.clientX,y:e.clientY});
 if(pointers.size===2&&grip){
   clearTimeout(holdTimer);
   const [a,b]=[...pointers.values()];
   Object.assign(grip,{two:true,span:travel(a,b),zoom:s.zoom,middle:(a.y+b.y)/2});return
 }
 grip={el,x:e.clientX,y:e.clientY,start:Date.now(),right:e.button===2};
 el.classList.add('pressing');handMove(e);
 if(!s.view&&(e.pointerType!=='mouse'||el.dataset.pad))holdTimer=setTimeout(()=>{
   if(!grip||grip.two||grip.moved)return;
   grip.holding=true;$('.touchTrail',el)?.classList.add('hold');
   $('.currentWell .remotePointer')?.classList.add('held')
 },s.scene==='mouse'?500:180);
});
page.addEventListener('pointermove',e=>{
 if(grip)handMove(e);
 else if(desktop()&&!s.view&&s.scene==='session'&&e.target.closest('.currentWell'))pointAt(e.target.closest('.currentWell'),e.clientX,e.clientY);
});
function finishTouch(e){
 if(!pointers.has(e.pointerId))return;
 pointers.delete(e.pointerId);
 if(pointers.size||!grip)return;
 clearTimeout(holdTimer);
 let {el,two,twoMode,moved,holding,right}=grip;
 el.classList.remove('pressing');$('.touchTrail',el)?.classList.remove('hold');
 $('.currentWell .remotePointer')?.classList.remove('held');
 if(e.type==='pointerup'&&!moved&&!twoMode&&!holding)localClick(el,two||right);
 if(twoMode==='pinch')notice('本机缩放 '+Math.round(s.zoom*100)+'%');
 if(holding&&moved)notice('已结束拖拽 · 演示');
 grip=null
}
for(const ev of ['pointerup','pointercancel','lostpointercapture'])page.addEventListener(ev,finishTouch);
page.addEventListener('contextmenu',e=>{if(e.target.closest('[data-pad],.screenWell'))e.preventDefault()});
page.addEventListener('wheel',e=>{
 if(!e.target.closest('.screenWell')||s.pane)return;
 if(e.ctrlKey){e.preventDefault();s.zoom=clamp(s.zoom*Math.exp(-e.deltaY*.003),1,3);fitPicture()}
 else if(!s.view)notice('滚动画面 · 演示')
},{passive:false});
// end src/actions.js
