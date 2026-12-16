"""Produce reusable brand assets from the two source glyphs and the local font.

All PNGs are direct browser renders of vector artwork. Windows and macOS
containers wrap lossless PNGs. Nothing is installed or signed.
"""
from pathlib import Path
import struct,json,re
from playwright.sync_api import sync_playwright
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from fontTools.pens.svgPathPen import SVGPathPen
from snap import ROOT,chrome

out=ROOT/'assets'/'brand'
out.mkdir(exist_ok=True,parents=True)
def read_svg(name):
    src=(ROOT/'assets'/name).read_text(encoding='utf8')
    return ''.join(re.findall('<path [^>]+/>',src))
glyph=read_svg('handy.svg')
tiny=read_svg('handy-small.svg')
colors={'graphite':('#1b1c1e','#ffb45f','#f1f0ed'),'ivory':('#fcfbf8','#a94320','#222321'),'clay':('#a94320','#fcfbf8','#fcfbf8')}
def wrap(vb,body,w=None):
    dims=vb.split(' ')
    return f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 {vb}" width="{w or dims[0]}" height="{w or dims[1]}" role="img" aria-label="Handy">{body}</svg>'
def foreground(side,color,scale,small=False):
    pad=(side-scale)/2
    return f'<g fill="{color}" transform="translate({pad:g} {pad:g}) scale({scale/(16 if small else 48):.8f})">{tiny if small else glyph}</g>'
def app(theme,variant='square',small=False):
    base,mark,_=colors[theme]
    rad={'square':0,'app':23,'desktop':21,'circle':50}[variant]
    pad=5 if variant=='desktop' else 0
    shape=f'<rect x="{pad}" y="{pad}" width="{100-2*pad}" height="{100-2*pad}" rx="{rad}" fill="{base}"/>'
    return wrap('100 100',shape+foreground(100,mark,77 if small else 62 if variant=='desktop' else 68,small),1024)
def lockup(theme):
    font=instantiateVariableFont(TTFont(ROOT/'assets'/'manrope.woff2'),{'wght':800})
    gs=font.getGlyphSet()
    size=font['head'].unitsPerEm
    sc=50/size
    pos=63
    result=foreground(64,colors[theme][1],51)
    for ch in 'Handy':
        name=font.getBestCmap()[ord(ch)]
        pen=SVGPathPen(gs)
        gs[name].draw(pen)
        result+=f'<path fill="{colors[theme][2]}" transform="translate({pos:.3f} 47) scale({sc:.7f} {-sc:.7f})" d="{pen.getCommands()}"/>'
        pos+=gs[name].width*sc-1.6
    return wrap(f'{round(pos)+6} 64',result)
def write(path,data):
    file=out/path
    file.parent.mkdir(exist_ok=True,parents=True)
    if isinstance(data,bytes):file.write_bytes(data)
    else:file.write_text(data,encoding='utf8')
def ico(images):
    header=struct.pack('<HHH',0,1,len(images))
    count=6+16*len(images); directory=b'';data=b''
    for size,png in images.items():
        directory+=struct.pack('<BBBBHHII',size%256,size%256,0,0,1,32,len(png),count+len(data))
        data+=png
    return header+directory+data
def icns(images):
    code={'icp4':16,'icp5':32,'icp6':64,'ic07':128,'ic08':256,'ic09':512,'ic10':1024,'ic11':32,'ic12':64,'ic13':256,'ic14':512}
    contents=b''.join(k.encode()+struct.pack('>I',len(images[n])+8)+images[n] for k,n in code.items())
    return b'icns'+struct.pack('>I',len(contents)+8)+contents

def draw(p,svg,size,transparent=True):
    p.set_viewport_size({'width':size,'height':size})
    p.set_content('<!doctype html><style>html,body{height:100%;width:100%;margin:0}svg{width:100%;height:100%;display:block}</style>'+svg)
    buf=p.screenshot(omit_background=transparent,animations='disabled')
    assert struct.unpack('>II',buf[16:24])==(size,size)
    if not transparent:assert buf[25]==2  # RGB for iOS
    return buf

def export():
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=chrome,headless=True)
        p=browser.new_page(reduced_motion='reduce')
        p.context.set_offline(True)
        for theme,(base,ink,_) in colors.items():
            stamp=wrap('48 48',f'<g fill="{ink}">{glyph}</g>',1024)
            write('mark-'+theme+'.svg',stamp)
            write('mark-'+theme+'.png',draw(p,stamp,1024))
            write('wordmark-'+theme+'.svg',lockup(theme))
            write('app-'+theme+'.svg',app(theme,'app'))
            write('app-'+theme+'.png',draw(p,app(theme,'app'),1024))
        print('Transparent marks, lettering and app icons exported.',flush=True)
        sizes=[16,20,24,32,40,48,64,128,256]
        appSizes={size:draw(p,app('graphite','app',size<32),size) for size in sizes}
        write('windows/Handy.ico',ico(appSizes))
        for mode,ink in [('dark',colors['graphite'][1]),('light',colors['ivory'][1])]:
            tray={n:draw(p,wrap('100 100',foreground(100,ink,96,n<25)),n) for n in sizes if n<=64}
            write('windows/Handy-tray-'+mode+'.ico',ico(tray))
        write('macos/Handy.icns',icns({n:draw(p,app('graphite','desktop',n<32),n) for n in (16,32,64,128,256,512,1024)}))
        specs={'iphone':[(n,d) for n in [20,29,40,60] for d in (2,3)],
               'ipad':[(n,d) for n in [20,29,40,76] for d in (1,2)]+[(83.5,2)],
               'ios-marketing':[(1024,1)]}
        entries=[];rgb={}
        for idiom,items in specs.items():
            for pt,scale in items:
                n=round(pt*scale)
                if n not in rgb:rgb[n]=draw(p,app('graphite','square'),n,False)
                filename=f'Handy-{idiom}-{pt}@{scale}x.png'
                write('ios/AppIcon.appiconset/'+filename,rgb[n])
                entries.append(dict(size=f'{pt}x{pt}',scale=f'{scale}x',idiom=idiom,filename=filename))
        write('ios/AppIcon.appiconset/Contents.json',json.dumps(dict(images=entries,info=dict(version=1,author='xcode')),indent=2))
        write('harmony/Handy.png',rgb[1024])
        write('android/Handy.png',rgb[1024])
        android='<vector xmlns:android="http://schemas.android.com/apk/res/android" android:width="108dp" android:height="108dp" android:viewportWidth="108" android:viewportHeight="108">\n'
        android+='  <group android:translateX="27.6" android:translateY="27.6" android:scaleX="1.1" android:scaleY="1.1">\n'
        android+=''.join(f'    <path android:fillColor="#FFB45F" android:pathData="{path}" />\n' for path in re.findall(' d="([^"]+)"',glyph))
        # Some older Android path parsers require leading zeros on decimals.
        android=re.sub(r'(?<![0-9])\.(?=[0-9])','0.',android)
        write('android/res/drawable/handy_foreground.xml',android+'  </group>\n</vector>\n')
        write('android/res/values/handy_colors.xml','<resources><color name="handy_icon_background">#1B1C1E</color></resources>\n')
        write('android/res/mipmap-anydpi-v26/ic_handy.xml','<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">\n  <background android:drawable="@color/handy_icon_background"/>\n  <foreground android:drawable="@drawable/handy_foreground"/>\n</adaptive-icon>\n')
        for bucket,n in [('mdpi',48),('hdpi',72),('xhdpi',96),('xxhdpi',144),('xxxhdpi',192)]:
            write('android/res/mipmap-'+bucket+'/ic_handy.png',draw(p,app('graphite','app'),n))
        print('Windows, macOS, iOS/iPadOS, Android, Harmony icon assets exported.')
        browser.close()
if __name__=='__main__':export()
