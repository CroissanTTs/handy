// Offline, reproducible assembly. node build.cjs. Optional --vendor /absolute/path/to/node_modules
const fs=require('node:fs'), path=require('node:path')
const get=p=>fs.readFileSync(path.join(__dirname,p),'utf8')
const save=(p,data)=>fs.writeFileSync(path.join(__dirname,p),data)
const uri=(p,mime)=>'data:'+mime+';base64,'+fs.readFileSync(path.join(__dirname,p)).toString('base64')
if(process.argv[2]==='--vendor'){
 const modules=path.resolve(process.argv[3])
 const file=(p,enc='utf8')=>fs.readFileSync(path.join(modules,p),enc)
 const esbuild=require(path.join(modules,'esbuild'))
 const src='export {prepare,layout} from "@chenglou/pretext";'
 const pt=esbuild.buildSync({bundle:true,write:false,format:'iife',globalName:'Pretext',target:['safari15','chrome95'],minify:true,stdin:{contents:src,resolveDir:modules}})
 save('assets/pretext.min.js',pt.outputFiles[0].contents)
 save('assets/manrope.woff2',file('@fontsource-variable/manrope/files/manrope-latin-wght-normal.woff2',null))
 const pkgs=['lucide-static','@fontsource-variable/manrope','@chenglou/pretext']
 save('NOTICE.txt',pkgs.map(n=>n+' '+JSON.parse(file(n+'/package.json')).version+'\n\n'+file(n+'/LICENSE')).join('\n\n'))
 let names=get('src/icons.txt').trim().split(/\s+/)
 let missing=[]
 let svg=Array.from(new Set(names)).map(n=>{
   if(!fs.existsSync(path.join(modules,'lucide-static/icons/'+n+'.svg'))){missing.push(n);return ''}
   const raw=file('lucide-static/icons/'+n+'.svg')
   return '<symbol id="ic-'+n+'" viewBox="0 0 24 24">'+raw.split(/<svg[^>]*>/)[1].split('</svg>')[0].replace(/\s+/g,' ').trim()+'</symbol>'
 }).join('\n')
 if(missing.length){console.error('Missing icons',missing);process.exit(1)}
 save('assets/icons.svg','<svg xmlns="http://www.w3.org/2000/svg" aria-hidden="true" width="0" height="0" style="position:absolute"><defs>'+svg+'</defs></svg>')
}
if(process.argv.includes('--assets-only'))process.exit(0)
let tokens=JSON.parse(get('tokens.json'))
const vars=obj=>Object.entries(obj).map(([k,v])=>'--'+k+':'+v+';').join('')
const css=[`@font-face{font-family:"Manrope";font-weight:200 800;src:url(${uri('assets/manrope.woff2','font/woff2')}) format('woff2');font-display:swap}`,
':root{'+['ridge','tide','moss','clay'].map(n=>`--${n}:url("${uri('assets/'+n+'.webp','image/webp')}");`).join('')+vars(tokens.shared)+'}',
...['dark','light'].map(t=>`[data-theme="${t}"]{color-scheme:${t};${vars(tokens[t])}}`),
...['base','home','session','pages','overlays','device-ui'].map(x=>get('src/'+x+'.css'))].join('\n')
const makeGlyph=name=>get('assets/'+name+'.svg').match(/<path [^>]+\/>/g).join('')
const glyphs=JSON.stringify([makeGlyph('handy'),makeGlyph('handy-small')])
const brand=`const mark=(w=30)=>'<svg class="mark" aria-hidden="true" fill="currentColor" width="'+w+'" height="'+w+'" viewBox="0 0 '+(w<25?'16 16':'48 48')+'">'+${glyphs}[w<25?1:0]+'</svg>';`
save('assets/mark.js',brand)
const js=brand+'\n'+['devices','core','hardware','screens','chassis','device-ui','home','session','pages','overlays','actions','studio'].map(x=>get('src/'+x+'.js')).join('\n;\n')
const dict={FAVICON:uri('assets/handy-small.svg','image/svg+xml'),DEVICES:JSON.stringify(JSON.parse(get('devices.json'))),FRAMES:JSON.stringify(tokens.frames),CSS:css,JS:js,ICONS:get('assets/icons.svg'),PRETEXT:get('assets/pretext.min.js'),NOTICES:get('NOTICE.txt').replaceAll('--','- -')}
const output=get('src/shell.html').replace(/@@(\w+)@@/g,(_,n)=>dict[n]).replace(/%%(ridge|tide|moss|clay)%%/g,(_,n)=>uri('assets/'+n+'.webp','image/webp'))
new Function(js)
save('index.html',output)
console.log('Handy design prototype',Buffer.byteLength(output),'bytes')
