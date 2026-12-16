function drawOverlay(){if(!s.pane){overlay.innerHTML='';return}drawSheet()}
const escTitle=name=>`<span class="clip">${esc(name)}</span>`;
const actionRow=(id,title,icon,sub='',attr='')=>rowItem(esc(title),esc(sub),ic('chevron-right',15),icon,id,attr);
const pickRows=(cmd,options,val)=>options.map(([id,label,desc,icon])=>rowItem(esc(label),esc(desc),id===val?ic('check',18,'accent'):ic('circle',15,'muted'),icon,cmd+':'+id,id===val?'picked':'')).join('');
const codeDigits=(num='48 29 63')=>`<div class="securityCode" aria-label="演示安全码">${num.split(' ').map(v=>'<b>'+v+'</b>').join('')}</div>`;
const formLabel=(text,contents)=>`<label class="field"><span>${esc(text)}</span>${contents}</label>`;
const textInput=(key,placeholder,value='',limit=80)=>`<input class="textInput" data-field="${key}" placeholder="${esc(placeholder)}" value="${esc(value)}" autocomplete="off" maxlength="${limit}"/>`;
const caption=words=>`<p class="subtitle" data-wrap>${words}</p>`;
const backButton=()=>btn('dismiss','返回','','flat');
const okButton=(action,label,icon='',attr='')=>btn(action,label,icon,'main',attr);
const cancelButton=()=>btn('dismiss','取消','','flat');
function sheet(title,body,foot='',kind=''){
 return `<div class="veil ${kind}"><div class="veilOutside" data-act="dismiss"></div>
  <section class="sheet" role="dialog" tabindex="-1" aria-label="${esc(title)}" aria-modal="true" data-form="${s.pane}">
    <header class="sheetHead">${s.backPanes?.length?ib('dismiss','上一步','chevron-left','',20):''}<h2>${esc(title)}</h2>${ib('closeOverlay','关闭','x','xBtn',19)}</header>
    <div class="sheetBody" data-scroll="sheet">${body}</div>
    ${foot?`<footer class="sheetFoot">${foot}</footer>`:''}
  </section></div>`;
}
const choices=(title,cmd,list,val,description='')=>sheet(title,(description?caption(description):'')+pickRows(cmd,list,val),'','listSheet');
const confirmSheet=(title,desc,label,id,kind='')=>sheet(title,caption(desc),cancelButton()+btn(id,label,'',kind||'main'),'confirmSheet');
const side=(title,body,foot='')=>sheet(title,body,foot,'toolSheet');
const sheetMenu=(title,rows,foot='')=>sheet(title,rows.map(r=>actionRow(...r)).join(''),foot,'listSheet');
function keyboardRows(){
 const alphabet=s.caps?['Q W E R T Y U I O P','A S D F G H J K L','⇧ Z X C V B N M ⌫']:['q w e r t y u i o p','a s d f g h j k l','⇧ z x c v b n m ⌫'];
 const rows=s.digits?['1 2 3 4 5 6 7 8 9 0','+ - = / ( ) # %','， 。 ！ ？ @ ⌫']:s.chinese?['我 们 你 好 的 请 确 认','收 到 已 完 成 重 新','谢 明 天 上 午 ， 。 ⌫']:alphabet;
 return [...rows,(s.digits?'ABC':'123')+' '+(s.chinese?'英':'中')+' 空格 确认'].map(row=>`<div>${row.split(' ').map(letter=>act('letter:'+letter,letter.length>1?'long':'',letter)).join('')}</div>`).join('');
}
const functionBar=()=>`<div class="functionBar"><div class="fnScroll">${['Ctrl','Alt','Shift','Tab','Esc','←','→','Enter'].map(k=>act('fnkey:'+k,s.keysDown.has(k)?'isPressed':'',k)).join('')}</div>${ib('open:batch','放大编辑','expand','',16)}</div>`;
const qualityRows=[['auto','自动均衡','根据网络与画面变化调整'],['sharp','清晰优先','阅读代码和文档'],['smooth','流畅优先','滚动和视频']];
function addSheet(){
 const mode=s.addMode;
 const tip=s.addMode==='near'?'选择同一局域网内正在接收的电脑。':s.addMode==='scan'?'对准电脑上“共享本机”中的二维码。':'输入对方电脑显示的 IP 或虚拟局域网地址。';
 const parts=`${tabs('addMode',touchOS()?[['near','附近','radio'],['scan','扫码','scan-line'],['manual','手动','keyboard']]:[['near','附近的电脑','radio'],['manual','手动输入','keyboard']],mode)}
   ${caption(tip)}
   ${mode==='scan'?`<div class="scanArea">${qrSample()}<i></i></div><small class="demoHint">演示取景，不调用相机</small>`:
     mode==='manual'?formLabel('电脑地址',textInput('typed','例如 192.0.2.52',s.typed))+`<p class="fieldErr" role="status">${esc(s.ipErr||'')}</p>`:
     `<div class="addResults">${rowItem('剪辑工作站','Windows 11　·　192.0.2.52',s.hosts.some(h=>h.ip==='192.0.2.52')?ic('check',16,'green'):btn('newPeer','配对','','small main'),'monitor')}${rowItem('MacBook Pro','macOS　·　已添加',ic('circle-check',17,'green'),'laptop')}</div>`}`;
 return sheet('添加电脑',parts,mode==='near'?btn('refresh','重新查找','refresh-cw','flat'):cancelButton()+okButton(mode==='scan'?'newPeer':'manualAdd',mode==='scan'?'模拟扫码':'下一步'),'pairSheet')
}
function pairingSheet(){
 return sheet('等待电脑允许连接',`<div class="pairHost">${hardware(s.waitHost||host(),true)}<b>${esc((s.waitHost||host()).name)}</b></div>
   ${caption('请在两台设备上核对安全码。确认一致后，在对方电脑上允许本次连接。')}${codeDigits()}<small class="demoHint">仅供预览 · 不会发起网络连接</small>`,
  btn('refused','模拟拒绝','','flat')+okButton('paired','模拟允许','check'),'pairSheet')
}
function approvalSheet(){
 const saved=savedRequest();
 const existing=saved&&saved.files!=='none';
 const hint=s.grantFiles?({read:'只允许浏览和下载',write:'可浏览、下载和上传新文件',folder:'只在传输目录内收发'})[s.pendingScope]:
          saved?.lastFiles?'开启时沿用上次的「'+scopeNames[saved.lastFiles]+'」。':'开启后按设备记住。可在确认前选择范围。';
 const files=existing?rowItem('文件访问','已记住 · '+scopeNames[saved.files],ic('check',18,'green'),'folder'):
      rowItem('文件访问',hint,`<div class="fileGrant">${s.grantFiles?fileRange('open:initialScope',s.pendingScope):''}${toggle('switch:grantFiles','文件访问',s.grantFiles)}</div>`,'folder');
 return sheet('核对连接请求',rowItem('设计用平板','鸿蒙 · 192.0.2.34',dot(),requestDevice)+
     caption('请在两台设备上核对安全码。只有确认一致才允许连接。')+codeDigits()+
     `<h3 class="fieldTitle">本次允许</h3>`+pickRows('approval',[['view','仅显示','可看画面，无法操作'],['control','显示与控制','可操作本机键盘与鼠标']],s.approval)+
     files,
     btn('decline','拒绝','','flat danger')+okButton('approve',s.grantFiles?'允许并记住文件权限':'允许本次连接','check'),'pairSheet')
}
function graphView(){
 const plots=[[1,4,8,12,7,8,26,18,6,11,14,20,22,12,13,18,35,39,25,12,18,10,11,18,22,30,25,24,18,12,21,29,31,23,19,14,21,32,28,24],[4,3,4,2,3,4,4,8,7,2,5,4,4,7,3,7,8,4,3,3,4,4,7,8,5,6,5,3,2,1,5,3,4,3,5,4,4,3,2,2]];
 return `<div class="meters"><div><span>${ic('arrow-down',16,'green')} 下载</span><b>36 <small>KB/s</small></b></div><div><span>${ic('arrow-up',16,'accent')} 上传</span><b>2 <small>KB/s</small></b></div></div>
 <svg class="chart" viewBox="0 0 312 78" preserveAspectRatio="none" aria-label="最近一分钟的模拟流量"><path fill="none" stroke="var(--border)" stroke-dasharray="2 4" d="M0 10h312 M0 32h312 M0 54h312 M0 76h312"/>
 ${plots.map((arr,i)=>{const points=arr.map((n,k)=>(k*8)+','+(76-n*1.55)).join(' ');return `<polygon points="0,76 ${points} 312,76" fill="var(--${i?'accent':'green'})" opacity=".06"/><polyline points="${points}" fill="none" stroke="var(--${i?'accent':'green'})" stroke-width="1.7" stroke-linejoin="round"/>`}).join('')}</svg>
 <div class="between"><small>60 秒前</small><small>现在</small></div>`;
}
function picturePane(){
 return side('画面设置',`<h3>画面策略</h3>${pickRows('quality',qualityRows,s.quality)}
   <h3 class="fieldTitle">刷新率上限</h3>${tabs('frame',[['auto','自动'],['30','30 FPS'],['60','60 FPS']],s.frame)}
   <h3 class="fieldTitle">电脑分辨率</h3>${s.view?caption('仅显示时保持电脑原分辨率。'):pickRows('res',[['native','保持原分辨率','双指捏合只在本机放大'],['match','临时适配窗口','结束会话后恢复原分辨率']],s.res)}`,okButton('dismiss','完成'))
}
function statsPane(){
 return side('连接状态',`<p class="targetLine">${dot()} ${nameOfHost()} · ${host().network}</p>${graphView()}
  ${infoLine('本次流量','18.6 MB ↓　920 KB ↑')}${infoLine('往返延迟',host().ping+' ms')}${infoLine('连接时长','00:12:36')}
  <h3 class="fieldTitle">画面</h3>${infoLine('接收分辨率',s.res==='native'?'1920 × 1080':'适配窗口')}${infoLine('画面绘制',s.frame==='30'?'30 FPS':'60 FPS')}${infoLine('编码格式','H.264')}
  <small class="demoHint">画面和统计值均为示例</small>`,btn('open:picture','画面设置','sliders-horizontal','flat'))
}
function keyboardPane(){
 const body=`<div class="livePad"><div class="liveTarget">${dot()}本机输入法　·　${nameOfHost()}<input autocomplete="off" aria-label="本机输入法，确认后直接输入到示例文档" data-field="live" class="imeCapture" value="${esc(s.live)}"></div>${functionBar()}<div class="softKeys">${keyboardRows()}</div></div>`;
 return sheet('虚拟键盘',body,'','keyboardSheet')
}
function inputPane(){
 return sheetMenu('输入',[['open:keyboard','虚拟键盘','keyboard','确认文字后即时输入'],['open:batch','批量输出','square-pen','编辑整段文字，确认后再发送'],['voice','语音输入','mic','预览转写和修改草稿']]);
}
function draftText(){
 return `<textarea id="draftArea" data-field="draft" aria-label="编辑草稿" maxlength="2400" placeholder="在这里输入或修改文字…">${esc(s.draft)}</textarea>`;
}
function voicePane(){
 const msg=s.listening?'正在转写…':'点麦克风开始试录';
 return sheet('语音输入',`<div class="voiceHeader">${act('open:speechConfig','voiceSource',esc(speechProvider())+ic('chevron-down',15))}${ib('open:prompt','改写提示词','sliders-horizontal','',17)}</div>
   <div class="voiceVisual ${s.listening?'recording':''}">${Array.from({length:39},(_,i)=>`<i style="height:${Math.round(4+(Math.sin(i*.75)**2*.54+.22+.24*Math.cos(i*.47))*54*Math.sin(i/38*Math.PI))}px;animation-delay:-${(i%7)*.084}s"></i>`).join('')}</div>
   <div class="voiceControl">${ib('record',s.listening?'结束录音':'模拟开始录音',s.listening?'square':'mic','micButton',24)}<div><b>${msg}</b><small>不访问真实麦克风</small></div></div>
   ${s.interim?`<p class="interim">${esc(s.interim)}</p>`:''}
   ${draftText()}<div class="between">${btn('rewrite','整理文字','wand-sparkles','flat small')}<small>${s.speechFrom==='batch'?'回到批量输出':nameOfHost()}</small></div>`,
   cancelButton()+okButton('sendVoice',s.speechFrom==='batch'?'填入草稿':'发送文字','send',!s.draft.trim()||s.listening?'disabled':''),'voiceSheet')
}
function keysPane(){
 const special=['Ctrl','Alt','Shift',host().os==='macOS'?'⌘':'Win','Esc','Tab','Enter','Space','F1','F2','F3','F4','F5','F6','F7','F8','F9','F10','F11','F12','←','↑','↓','→'];
 return side('快捷键',`${tabs('keys',[['frequent','常用'],['single','按键'],['combo','组合']],s.keys)}
  ${s.keys==='frequent'?keyGrid():s.keys==='single'?`<div class="keyRack">${special.map(k=>act('fnkey:'+k,s.keysDown.has(k)?'isPressed':'',k)).join('')}</div>`:
   s.combos.map((c,i)=>rowItem(esc(c.name),c.steps.length+' 个步骤',ib('fireCombo:'+i,'运行 '+c.name,'play'),c.icon)).join('')}`+
   `<small class="demoHint">目标　${nameOfHost()} · ${host().os}</small>`);
}
const moveHelp=()=>side('触控手势',[
 ['单指滑动','移动指针'],['单指轻点','左键单击'],['双指轻点','右键单击'],['双指上下滑动','滚动页面'],['双指捏合','在本机缩放画面'],['按住后移动',s.scene==='mouse'?'等待 500 毫秒后拖拽':'等待 180 毫秒后拖拽']
].map(r=>infoLine(...r)).join('')+caption('长按时出现双圈提示。实际使用时可在设备支持的情况下开启触感反馈。'));
function panelMarkup(){
 switch(s.pane){
 case 'add':return addSheet();
 case 'appearance':return appearanceSheet();
 case 'catalog':return catalogSheet();
 case 'sample':return sampleSheet();
 case 'approve':return approvalSheet();
 case 'pairing':return pairingSheet();
 case 'connecting':return sheet('正在连接',`<div class="pairHost">${hardware(host(),true)}<b>${nameOfHost()}</b></div><div class="progressStep"><i></i>${s.connectLabel||'正在核验设备'}</div>`,btn('closeOverlay','取消连接','','flat'),'confirmSheet');
 case 'filter':return choices('筛选设备','filter',[['all','全部设备'],['online','在线'],['offline','离线']],s.statusFilter);
 case 'actions':{
 const acts=host().state==='online'?[['start:desktop','连接桌面','monitor'],['start:view','仅显示','eye'],...(!desktop()?[['start:mouse','独立鼠标','mouse']]:[]),['start:files','文件传输','folder']]:[['refresh','重新检测','refresh-cw']];
 return sheetMenu(host().name,[...acts,['editLook:host','设备外观','monitor-smartphone',profile.look(host()).title],['open:rename','重命名','pencil-line'],['copyAddress','复制地址','copy']])}
 case 'rename':return sheet('修改电脑名称',formLabel('显示名称',textInput('renameValue','电脑名称',s.renameValue??host().name,24)),cancelButton()+okButton('rename','保存'),'confirmSheet');
 case 'mode':return sheetMenu('连接方式',[['start:desktop','显示与控制','monitor','使用键鼠进行远程操作'],['start:view','仅显示','eye','只接收画面，不发送键鼠操作']]);
 case 'dest':return choices('选择电脑','dest',s.hosts.filter(h=>h.state==='online'&&h.paired).map(h=>[String(s.hosts.indexOf(h)),h.name,h.os,profile.look(h).item.form==='laptop'?'laptop':'monitor']),String(s.h));
 case 'initialScope':return choices('文件访问范围','initialScope',filePrefs,s.pendingScope,'确认连接后才会生效。');
 case 'filePermit':{
   const p=s.authorized[s.peer],off=p.files==='none';
   return choices('文件访问范围','permission',filePrefs,off?lastScope(p):p.files,off?'保存范围后，仍需开启文件访问。':'只允许访问当前账户有权访问的位置。')
 }
 case 'fileScope':return sheet('当前文件权限',caption('由 '+nameOfHost()+' 管理，可在该电脑的“设备与权限”中更改。')+infoLine('文件访问',({read:'仅查看和下载',write:'已允许上传和下载',folder:'仅限 Handy 传输目录',none:'未开启'})[fileScope()]),okButton('dismiss','知道了'),'confirmSheet');
 case 'upload':return sheet('上传文件',caption('上传至 '+nameOfHost()+' / '+pathTo().slice(fileScope()==='folder'?0:1).map(filePlace).join(' / '))+pickRows('uploadChoice',[['0','界面批注.pdf','1.3 MB','file-text'],['1','讨论记录.txt','4 KB','file-text'],['2','样式参考.png','2.6 MB','image']],s.uploadChoice||'0')+'<small class="demoHint">使用示例文件，不读取本机文件</small>',cancelButton()+okButton('doUpload','上传到这里','upload'));
 case 'download':return sheet('下载文件',caption('从 '+nameOfHost()+' 下载到本机。')+[...s.selected].map(i=>{const item=folderItems()[i];return infoLine(esc(item[1]),esc(item[2]))}).join('')+formLabel('保存位置',tabs('downloadPlace',[['downloads','下载'],['docs','文稿'],['handy','Handy']],s.downloadPlace||'downloads')),cancelButton()+okButton('doDownload','确认下载','download'));
 case 'revoke':return s.authorized[s.peer].temporary?confirmSheet('结束本次连接','断开后这台设备会从列表中移除。','结束连接','revoke','warning'):confirmSheet('撤销设备授权','“'+esc(s.authorized[s.peer].name)+'”将立即断开，再次连接时需要重新核对并授权。','确认撤销','revoke','warning');
 case 'address':return choices('本机地址','net',[['lan','192.0.2.10','局域网','wifi'],['tunnel','198.51.100.10','虚拟局域网','network']],s.net||'lan');
 case 'showQR':return s.receiving?sheet('扫码配对',`<div class="qrPair">${qrSample()}<b>${localName()}</b>${caption('在手机或平板上打开“添加电脑”，选择“扫码”。')}<small>演示二维码，不能实际连接</small></div>`,btn('dismiss','收起','chevron-up','main'),'qrSheet'):'';
 case 'receiveRules':return sheet('连接选项',rowItem('新设备需要本机确认','在本机核对设备名称和安全码。',ic('shield-check',18,'green'))+actionRow('editLook:local','本机外观','monitor-smartphone',profile.look(localComputer()).title)+actionRow('go:access','设备与权限','shield-check'),okButton('dismiss','完成'));
 case 'stopReceive':return confirmSheet('停止接收','已连接到本机的设备将会断开，保存的权限不变。','停止接收','stopReceive','warning');
 case 'diagnose':return sheet('连接诊断',infoLine('网络','局域网')+infoLine('发现电脑',s.hosts.filter(h=>h.state==='online').length+' 台')+infoLine('应用版本','设计预览')+caption('实际诊断仅展示连接阶段、错误摘要和画面状态。预览不读取网络或真实日志。'),okButton('dismiss','完成'));
 case 'speechConfig':return side('识别方式',pickRows('source',[['local','本机识别','使用系统端侧能力'],['model','离线 Whisper','使用自行导入的模型'],['custom','自定义转写服务','确认后才上传录音'],['stream','自定义流式服务','开启后实时发送音频']],s.source)+(['custom','stream'].includes(s.source)?formLabel('服务地址',textInput('provider','speech.example.invalid',s.provider))+formLabel('模型名称',textInput('asrModel','模型名称',s.asrModel))+caption('仅预览设置，不会调用网络服务。'):''),okButton('dismiss','完成'));
 case 'sensitivity':return side('指针与触感',formLabel('移动灵敏度　'+s.sens.toFixed(1)+'×',`<input type="range" aria-label="移动灵敏度" data-field="sensitivity" min="0.4" max="4" step="0.1" value="${s.sens}"/>`)+formLabel('指针大小',tabs('cursor',[['fine','精细'],['normal','标准'],['large','醒目']],s.cursor))+rowItem('拖拽触感','按稳后提供一次触感提示',toggle('switch:dragVibrate','拖拽触感',s.dragVibrate))+rowItem('实时悬停','关闭后在点击或拖拽时更新位置',toggle('switch:hoverSync','实时悬停',s.hoverSync)),okButton('dismiss','完成'));
 case 'stats':return statsPane();
 case 'gestures':return moveHelp();
 case 'picture':return picturePane();
 case 'more':return side('会话工具',`<p class="targetLine">${dot()} ${nameOfHost()} · ${s.view?'仅显示':'显示与控制'}</p>`+
   (touchOS()?actionRow('rotateClose','旋转屏幕','rotate-cw','只旋转本机显示'):'')+
   actionRow('open:picture','画面设置','sliders-horizontal',desktopMode())+
   (s.view?'':actionRow('fromSession','文件传输','folder')+actionRow('open:sensitivity','指针与触感','mouse-pointer-2')+
   rowItem('剪贴板同步',s.clipboard?'本次会话已启用':'关闭',toggle('sync','剪贴板同步',s.clipboard),'clipboard'))+
   actionRow('open:stats','连接状态','activity')+
   (touchOS()?actionRow('open:gestures','触控手势','hand'):'')+
   actionRow('interrupt','模拟中断','wifi-off'),btn('end','断开连接','power','flat danger'));
 case 'syncConfirm':return confirmSheet('启用剪贴板同步','允许本次会话在前台双向传递复制的文字。预览不会读取实际剪贴板。','本次开启','agreeSync');
 case 'lost':return sheet('连接暂时中断',caption('已暂停画面和键鼠操作。重新连接 '+nameOfHost()+' 后继续。'),btn('leave','返回电脑列表','','flat')+okButton('reconnect','重新连接','refresh-cw'));
 case 'input':return inputPane();
 case 'keys':return keysPane();
 case 'keyboard':return keyboardPane();
 case 'batch':return sheet('批量输出',caption('将整段文字发送至 '+nameOfHost()+'。')+draftText()+`<div class="between">${btn('voice','语音输入','mic','flat small')}<small id="charCount">${s.draft.length} / 2400</small></div>`+rowItem('目标有输入焦点','无输入焦点时写入远端剪贴板',toggle('switch:focusTarget','模拟输入焦点',s.focusTarget)),cancelButton()+okButton('sendDraft',s.focusTarget?'发送文字':'存入剪贴板','send',s.draft.trim()?'':'disabled'),'draftSheet');
 case 'voice':return voicePane();
 case 'prompt':return sheet('改写提示词',formLabel('整理方式',`<textarea data-field="prompt" maxlength="400">${esc(s.prompt??'保留原意，去掉口头重复，按顺序整理要点。')}</textarea>`)+caption('这里演示编辑过程，不调用真实模型。'),okButton('dismiss','完成'));
 case 'comboEdit':return sheet(s.comboEdit?.fresh?'新建组合':'编辑组合',formLabel('名称',textInput('comboName','给组合起个名字',s.comboEdit?.name,30))+formLabel('操作步骤 · 每行一步',`<textarea aria-label="操作步骤" data-field="comboSteps" maxlength="360" placeholder="Ctrl + S&#10;等待 200 ms&#10;F5">${esc(s.comboEdit?.steps)}</textarea>`),cancelButton()+okButton('saveCombo','保存','check'));
 case 'testCombo':return sheet('预览操作',caption('只演示步骤，不会发送真实按键。')+s.combos[s.chosen].steps.map((step,i)=>infoLine('第 '+(i+1)+' 步',esc(step))).join(''),okButton('dismiss','完成'));
 case 'calibrate':{
 const label=['中心','左上角','右下角'][s.step]||'中心';
 return sheet('遥控器校准',tabs('modeRef',[['monitor','电脑屏幕'],['pad','平板画面']],s.modeRef)+`<div class="calibrationScreen wall-${host().art}"><i class="aim${s.step}"></i></div>
 <h3>${s.step+1} / 3　对准${label}</h3>`+caption('竖握手机，让手机顶部指向'+(s.modeRef==='pad'?'平板上远程画面的':'电脑屏幕的')+label+'，保持稳定后确认。'),btn('cancelCalibration','取消','','flat')+okButton('calibrateStep',s.step===2?'完成校准':'确认'+label,'crosshair'),'calibrationSheet')}
 case 'confirmEnd':return confirmSheet('断开连接','结束与 '+nameOfHost()+' 的'+(s.scene==='mouse'?'鼠标':'桌面')+'会话，保留已配对设备。','断开连接','leave','warning');
 case 'background':return sheet('已收起窗口',caption(s.receiving?'Handy 仍在接收。实际应用可从'+(mac()?'菜单栏':'任务栏托盘')+'重新打开。':'当前没有共享本机。'),okButton('dismiss','恢复窗口'));
 case 'guide':return sheet('浏览设计稿',caption('顶部工具栏可以切换设备、系统、页面和两套配色。预览使用本地示例，不连接设备、不录音、不读取真实文件。')+actionRow('jump:devices','选择电脑','monitor','切换设备后连接桌面，或点箭头仅显示')+actionRow('jump:'+(desktop()?'approval':'calibrate'),desktop()?'核对接入请求':'体验三点校准',desktop()?'shield-check':'navigation')+actionRow('jump:models','机型图鉴','monitor-smartphone','查看各类电脑、手机和平板')+actionRow('jump:files','传输文件','folder','查看目录、选择多份文件、模拟传输')+actionRow('jump:voice','预览语音输入','mic','编辑后再发送，保留原文')+caption('键盘快捷键　← → 切页，T 切换配色，R 旋转，Esc 返回。'),btn('reset','重置演示','rotate-ccw','flat')+okButton('dismiss','继续浏览'));
 default:return ''
 }
}
function drawSheet(){
 const scroll=$('.sheetBody')?.scrollTop||0;
 const same=$('.sheet')?.dataset.form===s.pane;
 overlay.innerHTML=panelMarkup();
 if(same&&$('.sheetBody'))$('.sheetBody').scrollTop=scroll;
 else if($('.sheet'))$('.sheet').focus({preventScroll:true})
 scheduleLabels();
}
// end src/overlays.js
