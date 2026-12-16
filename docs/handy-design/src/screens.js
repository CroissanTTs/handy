// Small vector wallpapers are part of the computer illustrations.
// The remote session has a separate, entirely fictitious desktop.
function screenArt(){
 let defs=hwGradient('wing-base',[[0,'#072031'],[58,'#134759'],[100,'#223557']],'0% 20% 88% 100%')+
   hwGradient('wing-sky',[[0,'#a5f3ea'],[38,'#55c6d8'],[90,'#384cc3']],'72% 4% 38% 86%')+
   hwGradient('wing-tail',[[0,'#265ebb'],[64,'#3889d2'],[100,'#c7c7f9']],'0% 0% 70% 96%')+
   hwGradient('wing-edge',[[0,'#86a0eb'],[100,'#baf1fc']])+
   hwGradient('wing-fold',[[0,'#001525',.52],[100,'#e3f7ff',0]]);
 const sets={
  slate:['#112033','#234a78','#508ccc','#b7e3e8','#273c67'],
  neutral:['#202731','#475768','#91a3b0','#e7dfd3','#2f3845'],
  lake:['#13273d','#296986','#76b9c7','#ffe2a7','#164661'],
  dusk:['#212440','#49416f','#b588ad','#f0b597','#332448'],
  iris:['#201b4e','#473677','#9f91e2','#eacbf6','#383773'],
  aurora:['#070f24','#0d4254','#54bfae','#cff5ce','#38467d'],
  ember:['#170e1a','#431d2e','#c15435','#ffd498','#623d56'],
  bloom:['#075349','#269788','#94dcca','#e8f5c8','#287e91'],
  pool:['#143355','#21689a','#69bfda','#e4f1f9','#1e5698'],
  air:['#193d76','#467bb5','#a4d4fa','#f4fafc','#5d78b1'],
  sun:['#59421c','#d98821','#ffcf51','#fffcba','#b1ce57'],
  peach:['#683034','#bb6363','#f1af96','#fff0bd','#c58fad']
 };
 for(const [id,[base,mid,bright,hi,side]] of Object.entries(sets)){
   const gradient=(tag,colors,angle)=>{
     defs+=hwGradient('wall-'+id+'-'+tag,colors,angle);
     return paint('wall-'+id+'-'+tag)
   };
   const sky=gradient('sky',[[0,base],[44,mid],[72,bright],[100,hi]],'5% 10% 85% 90%');
   const silk=gradient('silk',[[0,hi],[32,bright],[92,mid],[100,base]],'0% 10% 75% 77%');
   const low=gradient('low',[[0,base],[40,side],[75,bright],[100,hi]],'5% 89% 95% 11%');
   const reverse=gradient('back',[[0,side],[46,mid],[72,bright],[100,hi]],'96% 16% 10% 100%');
   let scene=hwRect(0,0,320,180,0,sky);
   if(id==='lake'||id==='dusk'){
     const horizon=gradient('skyline',[[0,base],[36,mid],[68,bright],[89,hi],[100,side]],'0% 0% 0% 100%');
     const water=gradient('water',[[0,bright],[26,mid],[100,base]],'0% 0% 0% 100%');
     const far='M0 86L49 59L68 72L91 63L105 74L154 48L178 70L188 68L215 90L250 81L295 50L320 66V122H0Z';
     const near='M0 32L28 52L58 67L87 78L93 85L145 101L175 108L208 94L242 74L260 73L292 54L320 28V121H0Z';
     scene+=hwRect(0,0,320,128,0,horizon)+hwDot(id==='lake'?214:129,66,12,hi)+
      hwPath(far,mid,'opacity=".73"')+hwPath('M104 75L154 48L178 70L160 60L151 62L147 59L129 66Z',hi,'opacity=".53"')+
      hwPath(near,side)+hwPath('M0 71Q54 86 74 101L133 116H219L266 88L320 71V124H0Z',base)+
      hwRect(0,114,320,66,0,water)+hwPath(near,base,'transform="translate(0 178) scale(1 -.54)" opacity=".52"')+
      hwPath('M0 89L98 117L0 137ZM320 81L238 116L320 154Z',base)+
      hwRepeat(35,i=>{const x=100+Math.sin(i*34)*64+i%7*13,y=115+i*1.21;return hwLine(`M${x} ${y}h${5+(i*21)%42}`,hi,.52,.18)})+
      hwPath('M0 154L17 148L42 152L58 160L104 168L146 180H0ZM320 139L267 153L224 180H320Z',base)
   }else if(id==='bloom'||id==='sun'||id==='peach'){
     scene+=hwRect(0,0,320,180,0,silk);
     const a=id==='sun'?176:128,b=id==='peach'?125:107;
     scene+=`<g transform="translate(${a} ${b}) rotate(${id==='sun'?-30:id==='bloom'?18:65})">`;
     const n=id==='sun'?8:6;
     for(let j=0;j<n;j++){
       const fill=gradient('petal'+j,[[0,j%2?side:mid],[32,bright],[66,hi],[100,j%2?bright:side]],'10% 75% 60% 0%');
       scene+=hwPath('M-4 0C-68 -33 -99 -125 -43 -190C-7 -238 57 -160 49 -108C47 -53 20 -3 -4 0Z',fill,
         `transform="rotate(${j*360/n})" stroke="${hi}" stroke-opacity=".42" stroke-width=".6"`)
     }
     scene+='</g>'+hwPath('M-6 117Q75 169 124 162Q237 179 321 67V195H0Z',reverse,'opacity=".39"');
   }else if(id==='air'||id==='pool'||id==='neutral'){
     scene+=hwRect(0,0,320,180,0,silk)+
      hwPath('M0 0H246Q181 10 130 81C95 130 43 107 0 143Z',low)+
      hwPath('M320 1C267 49 185 126 77 94C18 79 17 55 0 47V180H320Z',reverse)+
      hwPath('M0 145C78 73 177 151 231 110C271 84 284 51 320 41V180H0Z',silk)+
      hwPath('M44 180C134 46 247 218 320 91V180Z',sky)+
      hwLine('M0 145C78 73 177 151 231 110C271 84 284 51 320 41',hi,1,.72);
   }else{
     scene+=hwRect(0,0,320,180,0,low);
     const offset=id==='iris'?80:id==='ember'?10:id==='aurora'?-16:38;
     scene+=`<g transform="rotate(${offset} 160 90)">`;
     for(let i=0;i<7;i++){
       const x=-40+i*48;
       const g=gradient('fold'+i,[[0,base],[38,i%2?mid:side],[74,bright],[98,hi],[100,bright]],'60% 86% 30% 13%');
       scene+=hwPath(`M${x-100} 342 C${x+137} 181 ${x-27} 48 ${x+87} -125 H${x+462}V343Z`,g,`stroke="${hi}" stroke-opacity="${i===4?.8:.3}" stroke-width="1.25"`)
     }
     scene+='</g>';
   }
   defs+=`<g id="hw-wall-${id}">${scene}</g>`;
 }
 return defs
}
