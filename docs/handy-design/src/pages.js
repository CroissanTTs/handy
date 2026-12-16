const sharePage=()=>receiveView(),filesPage=()=>explorer(),settingsPage=()=>preferences(),accessPage=()=>permissions(),combosPage=()=>commands();
const groupHead=(title,action='')=>`<div class="groupHead"><h2>${title}</h2>${action}</div>`;
function qrSample(){
 const g=Array.from({length:29},()=>Array(29).fill(null));
 for(const [x0,y0] of [[0,0],[22,0],[0,22]]){
  for(let x=-1;x<8;x++)for(let y=-1;y<8;y++){
   const dx=x+x0,dy=y+y0;if(dx<0||dy<0||dx>=29||dy>=29)continue;
   const r=Math.max(Math.abs(x-3),Math.abs(y-3));g[dy][dx]=r===3||r<=1;
  }
 }
 let seed=4482,path='';
 for(let y=0;y<29;y++)for(let x=0;x<29;x++){
  seed=(Math.imul(seed,1664525)+1013904223)>>>0;
  if((g[y][x]??(seed>2150000000))&&!(x>=10&&x<=18&&y>=10&&y<=18))path+=`M${x} ${y}h1v1h-1Z`;
 }
 return `<div class="qr"><svg viewBox="-2 -2 33 33" aria-label="示意图，不能用于实际配对" shape-rendering="crispEdges"><path d="${path}"/></svg>${mark(30)}</div>`;
}
function receiveView(){
 let pending=!s.approved&&!s.declined;
 return `${appTop(btn('go:access','管理权限','shield-check'))}
  <div data-scroll="sharing" class="pageScroll"><div class="contentWidth">
    <div class="receiver"><div class="receiverInfo">
      <span class="statusText">${dot(s.receiving?'online':'offline')}${s.receiving?'正在接收':'接收已关闭'}</span>
      <h2>${localName()}</h2>
      <div class="line localAddr">${act('open:address','chooseAddress',`<b>${s.net==='tunnel'?'198.51.100.10':'192.0.2.10'}</b><span>${s.net==='tunnel'?'虚拟局域网':'局域网'}</span>${ic('chevron-down',15)}`,'选择本机网络')}${ib('copyAddress','复制本机地址','copy')}</div>
      <div class="line">${btn('receive',s.receiving?'停止接收':'开始接收',s.receiving?'circle-stop':'play',s.receiving?'':'main')}
      ${s.receiving?btn('open:showQR','扫码配对','qr-code','flat'):''}${ib('open:receiveRules','连接选项','sliders-horizontal')}</div>
    </div>
    <div class="deviceArt ${s.receiving?'':'dimmed'}">${detailArt(localComputer(),true)}</div>
   </div>
   ${s.receiving?`<section>${groupHead('连接请求')}
   ${pending?`<div class="inboxRequest">${rowItem('设计用平板','鸿蒙 · 192.0.2.34　请求显示与控制',btn('open:approve','核对请求','shield-check','main'),requestDevice)}</div>`:rowItem('设计用平板',s.approved?'已允许本次连接':'已拒绝本次请求',s.approved?ic('circle-check',20,'green'):ic('circle-x',20,'muted'),requestDevice)}</section>
   <section>${groupHead('当前连接')}${!s.stopAfter?rowItem('随身手机','Android · 仅鼠标',btn('dropPhone','断开','','small'),{id:'phone-demo'}):''}
     ${s.approved?rowItem('设计用平板','鸿蒙 · '+(s.approval==='view'?'仅显示':'显示与控制'),btn('dropTablet','断开','','small'),requestDevice):''}
     ${s.stopAfter&&!s.approved?'<p>暂时没有设备连接。</p>':''}</section>`:
   `<div class="infoHint">${ic('lock',18)}<p data-wrap>已停止接收。其他设备暂时无法连接这台电脑，已保存的设备权限保持不变。</p></div>`}
   </div></div>`;
}
const filePrefs=[['write','全部文件','可浏览当前账户能访问的磁盘、下载和上传新文件'],['read','仅查看和下载','允许浏览所有可访问的磁盘，不能上传'],['folder','仅传输目录','只在 Handy 传输目录内上传和下载']];
function permissions(){
 const peer=s.authorized[s.peer];
 const disabledFileHint='当前已关闭。可以先选范围，再开启访问';
 return `${appTop()}<div class="pageScroll" data-scroll="peers"><div class="contentWidth">
   <p class="lead" data-wrap>按设备保存权限。文件访问仅限当前系统账户可访问的位置。</p>
   ${peer?`<div class="pairColumns"><div class="peerList">${s.authorized.map((p,i)=>rowItem(p.name,p.model+(p.temporary?' · 仅本次':''),ic('chevron-right',15),p,'peer:'+i,i===s.peer?'active':'')).join('')}</div>
   <section class="peerDetail">${peerHeading(peer)}
   ${rowItem('允许查看画面',peer.temporary?'仅本次连接有效':'已通过设备核对',ic('check',19,'green'))}
   ${rowItem('键盘与鼠标','允许这台设备在以后的连接中操作本机',toggle('permit:control','键盘与鼠标',peer.control))}
   ${rowItem('文件访问',peer.files==='none'?disabledFileHint:'已记住，下次连接无需再授权',`<div class="fileGrant">${fileRange('open:filePermit',peer.files==='none'?lastScope(peer):peer.files)}${toggle('filesToggle','文件访问',peer.files!=='none')}</div>`)}
   ${rowItem('剪贴板','允许传递文本和可用格式',toggle('permit:clip','剪贴板',peer.clip))}
   ${btn('open:revoke',peer.temporary?'结束本次连接':'撤销设备授权','unlink','flat danger revoke')}
   </section></div>`:`<div class="empty">${ic('shield',28)}没有已授权的设备</div>`}
  </div></div>`;
}
const fileTree={
 transfer:[['file-text','讨论记录.txt','4 KB','今天 10:18'],['file-image','样式参考.png','2.6 MB','昨天 16:35']],
 root:[['disk','本地磁盘 (C:)','硬盘','', 'system'],['disk','资料 (D:)','硬盘','','data']],
 system:[['dir','用户','文件夹','12 月 10 日','users'],['dir','公共文档','文件夹','12 月 8 日','shared']],
 data:[['dir','项目','文件夹','今天 10:24','project'],['dir','下载','文件夹','昨天 19:45','download'],['dir','归档','文件夹','12 月 8 日','archive']],
 project:[['dir','设计素材','文件夹','今天 10:24','art'],['dir','会议记录','文件夹','昨天 18:09','memo'],['file-image','桌面端预览.png','2.4 MB','今天 09:42'],['file-text','迭代计划.pdf','861 KB','昨天 21:06'],['file-archive','产品演示包.zip','18.6 MB','12 月 12 日'],['file-text','版本说明.md','8 KB','12 月 10 日']],
 art:[['file-image','日落山谷.webp','441 KB','今天 09:40'],['file-image','配色参考.png','1.2 MB','今天 09:18']],
 memo:[['file-text','周会纪要.docx','25 KB','昨天 18:09']],
 archive:[],users:[['dir','工作账户','文件夹','昨天 09:10','profile']],profile:[['dir','文稿','文件夹','今天 11:20','shared']],shared:[],download:[['file-archive','演示素材.zip','16.2 MB','12 月 13 日']]
};
const navTree={transfer:['','Handy 传输目录'],root:['','这台电脑'],system:['root','C:'],data:['root','D:'],project:['data','项目'],art:['project','设计素材'],memo:['project','会议记录'],archive:['data','归档'],users:['system','用户'],profile:['users','工作账户'],shared:['system','公共文档'],download:['data','下载']};
const appleFiles=()=>host().os==='macOS';
const fileScope=()=>host().scope||'write';
const fileRoot=()=>fileScope()==='folder'?'transfer':'root';
const fileStart=()=>fileScope()==='folder'?'transfer':'project';
const canUpload=()=>['write','folder'].includes(fileScope())&&s.folder!=='root';
const filePlace=id=>(appleFiles()&&['data','system','root','users'].includes(id)?{data:'文稿',system:'Macintosh HD',root:'这台 Mac',users:'用户'}[id]:navTree[id][1]);
function pathTo(id=s.folder){
 const names=[];while(id){names.unshift(id);id=navTree[id][0]}
 return names;
}
const folderItems=()=>fileScope()==='none'?[]:fileTree[s.folder].map(f=>(s.folder==='root'&&appleFiles())?[f[0],filePlace(f[4]),'位置','',f[4]]:f).concat(s.uploaded.filter(f=>f.host===s.h&&f.where===s.folder).map(f=>['file-text',f.name,f.size,'刚刚']));
function explorer(){
 if(fileScope()==='folder'&&s.folder!=='transfer'||fileScope()!=='folder'&&s.folder==='transfer'){s.folder=fileStart();s.selected.clear()}
 const list=folderItems(),sel=s.selected,setups=s.jobs.filter(j=>!j.done&&!j.stopped).length;
 const head=act('open:dest','hostSelect',dot()+nameOfHost()+ic('chevron-down',15),'切换目标电脑');
 if(fileScope()==='none')return appTop(head)+`<div class="scopeOff"><section class="empty">${ic('lock',32)}<h2>未开启文件访问</h2><p>在「${nameOfHost()}」上打开「设备与权限」，选择本设备并开启「文件访问」。</p>${btn('refreshFiles','刷新状态','refresh-cw','small')}</section></div>`;
 const checked=list.filter(item=>!item[4]);
 const checkbox=(action,title,selected)=>act(action,'boxBtn '+(selected?'selected':''),`<span>${selected?ic('check',14):''}</span>`,title,`role="checkbox" aria-checked="${selected}"`);
 return `${appTop(head)}<div class="explorer">
    <div class="fileNav">${tabs('fileTab',[['remote','远程文件'],['jobs','传输记录'+(setups?' ('+setups+')':'')]],s.sub)}
     <span class="fill"></span>${s.sub==='remote'?btn('upload','上传','upload','main',!canUpload()?'disabled':''):''}</div>
    ${s.sub==='jobs'?transferList():`
    <div class="filePath">${ib('updir','上一级','arrow-up','',17,s.folder===fileRoot()?'disabled':'')}
       <nav class="crumbs" aria-label="文件位置">${pathTo().slice(compact()?-2:0).map(id=>act('dir:'+id,'crumb',esc(filePlace(id)))).join(ic('chevron-right',13))}</nav>
       <div class="fill"></div>${act('open:fileScope','fileScope',ic('shield-check',15)+`<span>${fileScope()==='read'?'只读':'可上传'}</span>`,'当前文件权限')}
       ${ib('refreshFiles','刷新目录','refresh-cw','',16)}
    </div>
    <div class="fileHeader fileLine">${checked.length?checkbox('all','全选文件',sel.size===checked.length):'<span></span>'}<span>名称</span><span>大小</span><span>修改时间</span><span></span></div>
    <div class="fileList" data-scroll="files">${list.map(([icon,name,size,time,dir],i)=>`<div class="fileLine fileItem ${sel.has(i)?'marked':''}">
       ${dir?'<span></span>':checkbox('pick:'+i,'选择 '+esc(name),sel.has(i))}
       ${act(dir?'dir:'+dir:'pick:'+i,'fileLabel',ic(dir?(icon==='disk'?'hard-drive':'folder'):icon,22,dir?'folderInk':'')+`<span class="clip">${esc(name)}<small>${time}${!dir?' · '+size:''}</small></span>`,name)}
       <span class="fileSize">${size}</span><span class="fileDate">${time}</span>${dir?ib('dir:'+dir,'打开 '+name,'chevron-right','',16):ib('single:'+i,'下载 '+name,'download','',17)}
     </div>`).join('')||`<div class="empty">${ic('folder-open',36)}<p>这个文件夹是空的</p>${canUpload()?btn('upload','上传到这里','upload','small'):''}</div>`}</div>
    <footer class="fileFooter"><span>${sel.size?'已选 '+sel.size+' 个文件':list.length+' 个项目'}</span>
      ${sel.size?btn('unpick','取消选择','','flat small'):''}<div class="fill"></div>
      ${btn('download','下载'+(sel.size?' ('+sel.size+')':''),'download',sel.size?'main':'',sel.size?'':'disabled')}</footer>`}
   </div>`;
}
function transferList(){
 return `<div data-scroll="jobs" class="fileList taskList">${s.jobs.length?s.jobs.map(j=>rowItem(esc(j.name),`${esc(j.host)} · ${j.up?'上传至 '+esc(j.location):'下载到本机 / '+esc(j.location)} · ${j.done?'已保存':j.stopped?'已取消':j.progress+'%'}${!j.done&&!j.stopped?`<progress max="100" value="${j.progress}" aria-label="传输进度"></progress>`:''}`,j.done?ic('circle-check',19,'green'):btn((j.stopped?'retryJob:':'stopJob:')+j.id,j.stopped?'重试':'取消','','small'),j.up?'upload':'download')).join(''):`<div class="empty">${ic('inbox',34)}<h3>还没有传输记录</h3>${btn('fileTab:remote','浏览远程文件','folder','small')}</div>`}</div>`;
}
function themePreview(name,label){
 return act('pickTheme:'+name,'tone '+(s.theme===name?'selected':''),`<span class="toneArt" data-theme="${name}"><span class="toneSide">${mark(15)}<i></i><i></i><i></i></span><span class="toneView"><span>Handy</span><i></i><i></i><b></b></span></span><span>${label} ${s.theme===name?ic('circle-check',17,'accent'):ic('circle',17,'muted')}</span>`,label,`aria-pressed="${s.theme===name}"`);
}
function preferences(){
 const sw=(id,title,desc='',icon='')=>rowItem(title,desc,toggle('switch:'+id,title,s[id]),icon);
 return `${appTop(ib('guide','了解这份设计','circle-help','',19))}<div class="pageScroll" data-scroll="settings">
   <div class="contentWidth settingsContent">
    <section>${groupHead('外观')}<div id="themeChoices">${themePreview('dark','石墨琥珀')}${themePreview('light','暖白陶橙')}</div></section>
    <section>${groupHead('远程桌面')}
     ${rowItem('画面与流量',desktopMode()+' · '+(s.res==='native'?'保持电脑分辨率':'临时适配窗口'),ic('chevron-right',16),'monitor','open:picture')}
     ${touchOS()?sw('autoRotate','连接后自动横屏','手动旋转只影响本次会话','rotate-cw'):sw('toTray','关闭窗口后继续接收',mac()?'从菜单栏退出 Handy':'从系统托盘退出 Handy','panel-bottom')}
     ${rowItem('指针与输入',s.cursor==='fine'?'精细指针':s.cursor==='normal'?'标准指针':'醒目指针',ic('chevron-right',16),'mouse-pointer-2','open:sensitivity')}
     ${rowItem('语音识别',speechProvider(),ic('chevron-right',16),'mic','open:speechConfig')}
    </section>
    <section>${groupHead('通用')}
     ${sw('notify','传输完成通知','','bell')}
     ${rowItem('连接诊断','网络、握手与画面状态',ic('chevron-right',16),'activity','open:diagnose')}
     ${rowItem('关于 Handy','界面设计预览 2.0',ic('chevron-right',16),'info','guide')}
    </section>
   </div></div>`;
}
const speechProvider=()=>({local:'本机识别',model:'离线 Whisper',custom:'自定义转写服务',stream:'自定义流式服务'}[s.source]);
function commands(){
 const item=s.combos[s.chosen];
 const info=`<section class="commandSheet">
   <div class="between"><h2>${esc(item.name)}</h2>${ib('editCombo','编辑组合','pencil-line','',18)}</div>
   <div class="steps">${item.steps.map((v,i)=>`<div class="step"><span>${(i+1).toString().padStart(2,'0')}</span>${ic(v.startsWith('等待')?'timer':'keyboard',19)}<b>${esc(v)}</b></div>`).join('')}</div>
   <p data-wrap>${esc(host().name)} · ${host().os}　${primaryKey()==='⌘'?'自动映射 Command':'使用 Ctrl 键'}</p>
   <div class="line">${btn('tryCombo','预览步骤','play','main')}${btn('editCombo','编辑组合','pencil','flat')}</div>
 </section>`;
 return `${appTop(btn('newCombo','新建组合','plus','main'))}
  <div class="pageScroll" data-scroll="combos"><div class="contentWidth">
   <p class="lead" data-wrap>保存常用按键和等待步骤，连接后在“快捷键”里运行。</p>
   <div class="pairColumns commands">
     <div class="peerList">${s.combos.map((c,i)=>rowItem(esc(c.name),c.steps.length+' 个步骤',ic('chevron-right',16),c.icon,'chooseCombo:'+i,i===s.chosen?'active':'')).join('')}</div>
     ${info}
   </div>
   <section class="shortcutDemo">${groupHead('常用快捷键')}
      <div class="shortcutLegend">${shortcuts().map(([l,key,sym])=>`<div>${ic(sym,17)}<span>${l}</span><kbd>${key}</kbd></div>`).join('')}</div>
   </section>
  </div></div>`;
}
// end src/pages.js
