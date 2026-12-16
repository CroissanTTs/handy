// A presentation classifier only. No platform calls, discovery or authentication.
// Inputs are structured hints, never a nickname, a network address or a serial number.
function deviceProfiles(db){
 const {models,groups,finishes}=db;
 const entries=Object.entries(models);
 const byId=new Map(), byChassis=new Map();
 const byPlatform={win:'pc',mac:'mac',other:'unknown',phone:'android',tablet:'droidpad'};
 for(const [key,m] of entries){
   for(const code of m.modelIDs||[]){
     if(byId.has(code))throw Error('Duplicate hardware model '+code);
     byId.set(code,key)
   }
   for(const code of m.chassis||[])byChassis.set(code,key);
 }
 const has=key=>typeof key==='string'&&Object.prototype.hasOwnProperty.call(models,key);
 const platform=d=>{
   if(['win','mac','phone','tablet','other'].includes(d.group))return d.group;
   if(/^macos(?:\s|$)/i.test(d.os||''))return 'mac';
   if(/^windows(?:\s|$)/i.test(d.os||''))return 'win';
   return 'other'
 };
 const compatible=(k,g)=>has(k)&&models[k].group===g;
 function detect(d={}){
   const group=platform(d);
   if(compatible(d.kind,group))return d.kind;
   if(group==='win'){
     const raw=Array.isArray(d.chassis)?d.chassis:[d.chassis];
     const values=new Set(raw.filter(x=>Number.isInteger(x)).map(x=>byChassis.get(x)).filter(Boolean));
     return values.size===1?[...values][0]:'pc';
   }
   if(group==='mac'){
     const code=typeof d.modelID==='string'?d.modelID.trim():'';
     if(byId.has(code))return byId.get(code);
     // Older identifiers include the product family. New MacNN,N identifiers
     // must have an exact match. Never infer the product from the prefix Mac alone.
     const legacy=/^(MacBookPro|MacBookAir|MacBook|Macmini|MacPro|iMacPro|iMac)[1-9]\d?,[1-9]\d?$/.exec(code);
     if(legacy)return ({MacBookPro:'pro',MacBookAir:'air',MacBook:'book',Macmini:'mini',MacPro:'macpro',iMacPro:'imacpro',iMac:'imac'})[legacy[1]];
     return 'mac';
   }
   return 'unknown'
 }
 function look(d={}){
   const group=platform(d), detected=detect(d);
   const custom=compatible(d.appearance,group)||(group==='other'&&has(d.appearance)&&['win','mac'].includes(models[d.appearance].group));
   const key=custom?d.appearance:detected;
   const item=models[key];
   const finish=item.finishes.includes(d.finish)?d.finish:item.finishes[0];
   return {key,group,detected,finish,custom,item,title:item.title}
 }
 return {models,entries,groups,finishes,detect,look,has,platform};
}
const profile=deviceProfiles(deviceData);
const localComputerFor=state=>state.locals[state.platform]||state.locals.win;
const localComputer=()=>localComputerFor(s);
const modelHint=d=>{
 const {key,item}=profile.look(d);
 if(key==='unknown')return '机型未知';
 const os=d.os||'';
 if(item.group==='mac'&&key!=='mac'&&d.name!==item.title)return 'macOS · '+item.title;
 if(item.group==='win'&&key!=='pc')return os+' · '+item.title.replace('Windows ','');
 return os
};
const sampleMachine=(key,finish)=>({kind:key,group:profile.models[key].group,finish});
const detailArt=(d,local=false)=>act('editLook:'+(local?'local':'host'),'artButton',
 hardware(d)+`<span class="artHint">${ic('pencil-line',13)}外观</span>`,
 (local?'本机':'设备')+'外观 · '+profile.look(d).title);
const shownPeer=p=>s.authorized.find(item=>item.id===p.id)||p;
const peerImage=p=>{
 const known=shownPeer(p);
 return known.kind?`<span class="peerVisual">${hardware(known,true)}</span>`:ic(p.icon||'smartphone',20)
};
function peerHeading(p){
 const item=profile.look(p).item;
 const deviceNote=p.name===item.title||item.title.startsWith(p.model)||p.model.startsWith(item.title)?'':item.title;
 const sub=[p.model,deviceNote,p.temporary?'仅本次':''].filter(Boolean).join(' · ');
 const title=act('editLook:peer','peerImage',peerImage(p),'更改外观 · '+p.name);
 return `<div class="peerTitle">${title}<div class="peerWords"><h2>${esc(p.name)}${ic('shield-check',17,'green')}</h2><small>${esc(sub)}</small></div>${ib('editLook:peer','更改外观','pencil-line','changePeerLook',16)}</div>`
}
