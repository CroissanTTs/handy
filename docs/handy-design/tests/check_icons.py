"""Validate transparent marks, PNG icon resources, Android XML and icon containers."""
from pathlib import Path
from xml.etree import ElementTree as ET
import struct,json,zlib,re
directory=Path(__file__).resolve().parents[1]/'assets'
brand=directory/'brand'
def png(data,w,alpha=True):
    assert data[:8]==bytes.fromhex('89504e470d0a1a0a')
    assert struct.unpack('>II',data[16:24])==(w,w)
    assert data[25]==(6 if alpha else 2)
    offset=8
    while offset<len(data):
        length=int.from_bytes(data[offset:offset+4],'big')
        end=offset+length+8
        crc=int.from_bytes(data[end:end+4],'big')
        assert zlib.crc32(data[offset+4:end])==crc
        offset=end+4
    assert offset==len(data) and data[-8:-4]==b'IEND'
for f in sorted(directory.rglob('*.svg')):ET.parse(f)
for f in (brand/'windows').glob('*.ico'):
    data=f.read_bytes()
    reserved,kind,n=struct.unpack('<HHH',data[:6])
    assert (reserved,kind)==(0,1)
    sizes=set()
    for i in range(n):
        w,h,_,_,planes,bits,count,offset=struct.unpack_from('<BBBBHHII',data,6+16*i)
        assert w==h and planes==1 and bits==32
        png(data[offset:offset+count],w or 256)
        sizes.add(w or 256)
    assert sizes.issuperset([16,20,24,32,48])
    print(f.name,sorted(sizes))
blob=(brand/'macos/Handy.icns').read_bytes()
assert blob[:4]==b'icns' and int.from_bytes(blob[4:8],'big')==len(blob)
pos=8
codes={'icp4':16,'icp5':32,'icp6':64,'ic07':128,'ic08':256,'ic09':512,'ic10':1024,'ic11':32,'ic12':64,'ic13':256,'ic14':512}
while pos<len(blob):
    key=blob[pos:pos+4].decode()
    length=int.from_bytes(blob[pos+4:pos+8],'big')
    png(blob[pos+8:pos+length],codes.pop(key))
    pos+=length
assert not codes and pos==len(blob)
apple=brand/'ios/AppIcon.appiconset'
manifest=json.loads((apple/'Contents.json').read_text())['images']
assert len(manifest)==18
assert set(i['idiom'] for i in manifest)=={'ipad','iphone','ios-marketing'}
for row in manifest:
    side=int(row['scale'][0])*float(row['size'].split('x')[0])
    png((apple/row['filename']).read_bytes(),int(side),False)
for bucket,n in [('mdpi',48),('hdpi',72),('xhdpi',96),('xxhdpi',144),('xxxhdpi',192)]:
    png((brand/f'android/res/mipmap-{bucket}/ic_handy.png').read_bytes(),n)
for f in (brand/'android/res').rglob('*.xml'):ET.parse(f)
foreground=brand/'android/res/drawable/handy_foreground.xml'
assert len(ET.parse(foreground).findall('.//path'))==2
assert not re.search(r'(?<![0-9])\.[0-9]',foreground.read_text('utf-8'))
for platform in ('android','harmony'):png((brand/platform/'Handy.png').read_bytes(),1024,False)
for f in brand.glob('*.png'):png(f.read_bytes(),1024)
print('SVG, Android XML, ICNS, ICO, all platform icons and CRCs passed.')
