// Preview controls stay outside the proposed apps.

const studio=$('#studio'), rawRequested=param.get('raw')==='1';
const isSmallPreview=()=>innerWidth<681||innerHeight<516;
function placeDevice(){
 let first=s.foldPreview?(s.platform==='android'?[380,848]:[772,886]):frames[s.platform];
 W=first[0];H=first[1];
 if(!desktop()&&s.land){[W,H]=[H,W]}
 if(rawRequested && param.has('w') && param.has('h')){
   W=Math.min(1800,Math.max(300,Number(param.get('w'))||W));
   H=Math.min(1500,Math.max(300,Number(param.get('h'))||H));
 }
 if(s.raw&&!rawRequested){
    if(!desktop()&&innerWidth/innerHeight>.5&&innerWidth/innerHeight<2.6&&((s.land&&innerWidth>innerHeight)||(!s.land&&innerHeight>innerWidth))&&innerWidth>=320&&innerWidth<=1400&&innerHeight>=320){
       if((phone()&&Math.min(innerWidth,innerHeight)<535)||(tablet()&&Math.min(innerWidth,innerHeight)>=740)){
          W=innerWidth;H=innerHeight;
       }
    }else if(desktop()&&innerWidth>=1020&&innerHeight>=620&&innerWidth<=1919){W=innerWidth;H=innerHeight}
 }
 studio.classList.toggle('raw',s.raw);
 document.body.dataset.theme=s.theme;
 device.className=[s.platform,type(),apple()?'apple':'',desktop()?'':'touch',tall()?'tallDevice':'wideDevice',flat()?'flatDevice':'',W<380||H<370?'smallCanvas':'',flat()&&W<765?'veryFlat':'',W<1090&&desktop()?'smallDesktop':''].join(' ');
 device.style.width=W+'px';device.style.height=H+'px';
 device.dataset.scene=s.scene;device.dataset.platform=s.platform;
 let pad=s.raw?0:isSmallPreview()?(desktop()?6:12):desktop()?24:tablet()?28:26;
 let vpad=s.raw?0:isSmallPreview()?12:desktop()?14:19;
 scale=Math.min((stage.clientWidth-2*pad)/W,(stage.clientHeight-2*vpad)/H,s.raw?6:1.4);
 device.style.transform='scale('+scale+')';
}
const previewSelect=(id,label,value,data)=>`<label class="previewSelect"><span>${esc(data[value])}</span>${ic('chevron-down',15)}<select aria-label="${label}" data-preview="${id}">${Object.entries(data).map(([k,v])=>`<option value="${k}" ${k===value?'selected':''}>${esc(v)}</option>`).join('')}</select></label>`;
function shown(){
 const paneMap={voice:'voice',stats:'traffic',approve:'approval',keys:'shortcuts',add:'pair',input:'input',calibrate:'calibrate',catalog:'models',sample:'models'};
 return paneMap[s.pane]||currentScreen();
}
// The permission preview has a private copy of the controller. A file transfer
// here cannot modify the host or any other participant in the prototype.
function previewFileAccess(){
 const base=s, peer=s.authorized[s.peer], label=localName(), os=mac()?'macOS':'Windows 11';
 if(!desktop()||s.scene!=='access'||s.pane||!peer||s.reviewBase)return;
 const platform={'phone-demo':'android','iphone-demo':'ios','fold-demo':'droidpad','pad-demo':'ipad','tablet-demo':'matepad','mac-demo':'mac'}[peer.id];
 if(!platform)return;
 clearInterval(transferTimer);clearTimeout(toastTimer);$('#toast').classList.remove('show');
 s=Object.assign(init(),{reviewBase:base,reviewName:peer.name,platform,scene:'files',theme:base.theme,foldPreview:peer.kind==='fold'});
 s.land=tablet();
 s.hosts[0]={...s.hosts[0],name:label,os,scope:peer.files,ip:base.net==='tunnel'?'198.51.100.10':'192.0.2.10',...localComputerFor(base)};
 s.folder=fileStart();
 refreshPreview(false);
}
function restoreFileAccess(){
 if(!s.reviewBase)return;
 clearTimeout(connectTimer);clearInterval(transferTimer);closeRecorder();
 clearTimeout(toastTimer);$('#toast').classList.remove('show');
 s=s.reviewBase;refreshPreview(false);
 if(s.jobs.some(j=>!j.done&&!j.stopped))runTransfers();
 $('[data-act="reviewAccess"]')?.focus({preventScroll:true});
}
function drawBar(){
 const canReview=!s.reviewBase&&s.scene==='access'&&!!s.authorized[s.peer]&&!s.pane;
 $('#caption').classList.toggle('canReview',canReview);
 if(s.reviewBase){
   const scope=scopeNames[s.hosts[0].scope]||'已关闭';
   bar.innerHTML=`${btn('returnToPermissions','返回权限设置','arrow-left','small')}<span class="reviewName clip">${esc(s.reviewName)} · ${scope}</span><div class="barEnd">${s.foldPreview?btn('changeFold',phone()?'展开':'合上','','small'):''}${!desktop()?ib('rotate','切换横竖屏','rotate-cw'):''}${ib('theme','切换配色',s.theme==='dark'?'sun':'moon')}</div>`;
   $('#caption').innerHTML=`<span>控制端预览</span><i></i><span>${s.foldPreview?(phone()?'折叠屏 · 外屏':'折叠屏 · 内屏'):platformName()}</span><i></i><span>模拟数据</span>`;
   $('#previewTools').innerHTML='';
   return
 }
 const sceneLabels=Object.fromEntries(sceneList().map(n=>[n,screens[n][0]]));
 const opts=Object.fromEntries(types[type()].map(k=>[k,platforms[k]]));
 
 bar.innerHTML=`<div class="brandcaption">${logo(20)}${divider}<span>设计预览</span></div>
 <div class="barCenter">
   <div class="previewGroup">${Object.entries(textTypes).map(([key,t],i)=>act('previewType:'+key,type()===key?'active':'',ic(['monitor','smartphone','tablet'][i],16)+`<span>${t}</span>`,t,`aria-pressed="${key===type()}"`)).join('')}</div>
   ${previewSelect('platform','选择系统',s.platform,opts)}
   ${!desktop()?ib('rotate','切换横竖屏','rotate-cw','protoRotate',17):''}
   ${divider}
   <div class="previewCombo">${ib('prev','上一页','chevron-left','',16)}${previewSelect('scene','选择页面',shown(),sceneLabels)}${ib('next','下一页','chevron-right','',16)}</div>
 </div>
 <div class="barEnd">${ib('theme','切换到'+(s.theme==='dark'?'暖白陶橙':'石墨琥珀'),s.theme==='dark'?'sun':'moon','',18)}
 ${ib('reset','复位演示','rotate-ccw','resetBtn',17)}${ib('guide','浏览说明','circle-help','infoBtn',17)}
 ${divider}${ib('previewFull','单独查看界面','maximize','',17)}</div>`;
 $('#caption').innerHTML=`<span>${platformName()}</span><i></i><span>${W} × ${H}</span><i></i>${act('theme','captionItem',idOfTheme(),'切换配色')}<i></i>${!desktop()?act('rotate','captionItem','旋转','切换横竖屏')+'<i></i>':''}${act('guide','captionItem','模拟数据','操作说明')}<span class="optional">${Math.round(100*scale)}%</span>`;
 if(!s.pane&&['devices','share'].includes(s.scene)){
   const guide=$('[data-act=guide]',$('#caption'));
   if(guide)guide.outerHTML=act('open:catalog','captionItem modelLink','机型图鉴','查看所有设备外观')
 }
 if(canReview){
   $('#caption').innerHTML=`<span>${platformName()}</span><i></i><span>模拟数据</span><i></i>${act('reviewAccess','captionItem reviewAccess',ic('eye',15)+'预览对方文件页')}`;
 }
 $('#previewTools').innerHTML=s.raw&&!rawRequested?ib('previewFull','返回设计预览','minimize','backStudio',15):'';
 if(!rawRequested){
  try{
   const query=new URLSearchParams({platform:s.platform,theme:s.theme,scene:shown(),layout:!desktop()&&tall()?'portrait':'landscape'});
   if(s.scene==='access'&&s.authorized[s.peer]?.kind)query.set('peer',s.authorized[s.peer].kind);
   if(s.scene==='files'&&host().scope)query.set('scope',host().scope);
   if((s.scene==='devices'&&!s.pane&&host().isSample)||s.pane==='sample'){
     const shownLook=s.pane==='sample'?s.modelSample:profile.look(host());
     query.set('model',shownLook.key);query.set('finish',shownLook.finish);
   }
   history.replaceState(null,'','#'+query)
  }catch{}
 }
}
function chooseScene(id,zero=true){
 if(!sceneList().includes(id))id='devices';
 clearTimeout(connectTimer);clearInterval(voiceTimer);s.listening=false;
 Object.assign(s,{pane:'',backPanes:[],scene:id,view:false,tools:true,appState:'normal',multi:false,keysDown:new Set(),fileOrigin:'devices',keys:'frequent',zoom:1,sx:0,sy:0});
 if(host().state!=='online'||!host().paired)s.h=0;
 if(['traffic','voice','input','view','shortcuts'].includes(id)){
   s.scene='session';s.view=id==='view';
   s.pane={traffic:'stats',shortcuts:'keys',voice:'voice',input:'input'}[id]||'';
   if(id==='voice'){s.speechFrom='';if(!s.draft)s.draft='把今天的进度整理一下，明天上午十点一起过一遍。'}
 }
 if(id==='models'){s.scene='devices';s.catalogGroup='all';s.pane='catalog'}
 if(id==='calibrate'){s.scene='mouse';s.mode='point';s.step=0;s.calibrated=false;s.pane='calibrate'}
 if(id==='pair'){s.scene='devices';s.pane='add';s.addMode='near'}
 if(id==='approval'){s.receiving=true;s.scene='share';s.pane='approve';resetApproval()}
 if(id==='files'&&zero){s.sub='remote';s.folder=fileStart();s.selected.clear()}
 if(zero)s.land=!desktop()&&(['session','files'].includes(s.scene)||tablet()&&s.scene!=='mouse');
}
function switchPlatform(name,resetOrientation=false){
 if(!isKey(frames,name))return;
 const want=shown(),before=s.land;
 s.platform=name;
 if(resetOrientation)s.land=tablet()||(phone()&&s.scene==='session');
 if(!sceneList().includes(want)){chooseScene('devices',false)}
 else if(['mode','add','connecting','pairing','guide','filter','more','confirmEnd','showQR','appearance','receiveRules'].includes(s.pane))s.pane='';
 if(!resetOrientation)s.land=before;
 if(desktop())s.land=false;
 if(!desktop())s.multi=false;if(s.pane==='calibrate'&&desktop())s.pane='';
 refreshPreview(false);
}
function refreshPreview(keep=true){placeDevice();render(keep)}
function previewAction(a,x){
 if(a==='changeFold'&&s.foldPreview){
   s.platform=phone()?'droidpad':'android';s.land=tablet();refreshPreview(false);return true
 }
 if(a==='reviewAccess'){previewFileAccess();return true}
 if(a==='returnToPermissions'){restoreFileAccess();return true}
 if(a==='previewType')switchPlatform(types[x][0],true);
 else if(a==='theme'){s.theme=s.theme==='dark'?'light':'dark';document.body.dataset.theme=s.theme;drawBar();const hit=$('#themeChoices');if(hit)render()}
 else if(a==='reset'){const prev={platform:s.platform,theme:s.theme,land:s.land,raw:s.raw};clearTimeout(connectTimer);clearInterval(voiceTimer);clearInterval(transferTimer);s=Object.assign(init(),prev);refreshPreview(false)}
 else if(a==='rotate'){if(!desktop()){s.land=!s.land;s.zoom=1;s.sx=s.sy=0;refreshPreview(false)}}
 else if(a==='previewFull'||a==='maximize'){s.raw=!s.raw;refreshPreview()}
 else if(a==='guide'){openPane('guide')}
 else if(a==='prev'||a==='next'){const list=sceneList();let k=list.indexOf(shown())+(a==='prev'?-1:1);chooseScene(list[(k+list.length)%list.length],false);refreshPreview(false)}
 else return false;
 return true;
}
function startPreview(){
 document.body.insertAdjacentHTML('afterbegin',hardwarePaint());
 const requested=param.get('platform');
 const mobile=innerWidth<680||innerHeight<500&&innerWidth<960;
 s.platform=isKey(frames,requested)?requested:(mobile?'android':'win');
 s.theme=param.get('theme')==='light'?'light':param.get('theme')==='auto'&&matchMedia('(prefers-color-scheme:light)').matches?'light':'dark';
 s.raw=rawRequested;
 chooseScene(param.get('scene')||'devices');
 if(!desktop()&&param.has('layout'))s.land=param.get('layout')==='landscape';
 if(mobile&&!requested)s.land=innerWidth>innerHeight;
 if(param.has('host')&&/^[0-3]$/.test(param.get('host')))s.h=Number(param.get('host'));
 if(s.scene==='files'&&['write','read','folder','none'].includes(param.get('scope'))){
    host().scope=param.get('scope');s.folder=fileStart();
 }
 if(s.scene==='access'&&param.has('peer'))s.peer=Math.max(0,s.authorized.findIndex(p=>p.kind===param.get('peer')));
 const requestedModel=param.get('model'),paintColor=param.get('finish');
 if(profile.has(requestedModel)){
   if(s.pane==='catalog'){
     chooseSample(requestedModel,paintColor);s.backPanes=['catalog'];s.pane='sample';
   }else if(s.scene==='share'&&profile.models[requestedModel].group===s.platform){
     Object.assign(localComputer(),sampleMachine(requestedModel,paintColor))
   }else if(s.scene==='devices'&&!s.pane)insertSample(requestedModel,paintColor);
 }
 if(param.get('clean')==='1'&&s.scene==='session')s.tools=false;
 let pending;
 const resize=()=>{
   cancelAnimationFrame(pending);pending=requestAnimationFrame(()=>{
      const before=[W,H].join('x');placeDevice();if(before!==[W,H].join('x'))render();else{drawBar();fitPicture();scheduleLabels()}
   })
 };
 addEventListener('resize',resize);new ResizeObserver(resize).observe(stage);
 addEventListener('orientationchange',()=>setTimeout(()=>{if(!desktop()&&isSmallPreview()){s.land=innerWidth>innerHeight;refreshPreview()}},220));
 refreshPreview(false);
}
startPreview();
