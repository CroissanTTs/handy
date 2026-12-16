"""Build a file:// compatible contact sheet. All images stay next to their manifest."""
from pathlib import Path
import json

ROOT=Path(__file__).resolve().parents[1]
HERE=ROOT/'previews'
SCREENS=HERE/'screens'
platforms={'win':'Windows','mac':'macOS','ios':'iPhone','android':'Android 手机','harmony':'鸿蒙手机',
           'ipad':'iPadOS','droidpad':'Android 平板','matepad':'鸿蒙平板'}
groups={
    '设备外观':{
        'windows-fold':'折叠屏手机 · 权限','windows-android':'安卓手机 · 权限','mac-iphone':'iPhone · 权限',
        'mac-ipad':'iPad · 权限','windows-look':'本机外观 · Windows','mac-look':'本机外观 · Mac',
        'windows-server':'机架式服务器','mac-imac':'iMac · 共享本机','ios-neo':'MacBook Neo','ipad-studio':'Mac Studio'},
    '设备列表':{},
    '共享与权限':{
        'windows-sharing':'共享本机','windows-qr':'扫码配对 · 二级弹窗','windows-approval':'首次连接 · 允许文件访问',
        'windows-permissions':'设备与权限 · 按设备记住','android-access-none':'文件访问关闭',
        'android-access-read':'只读','android-access-folder':'仅传输目录','android-access-write':'全部文件'},
    '文件传输':{
        'windows-files':'按路径选择文件','mac-files':'多选下载','ios-files':'多选下载',
        'android-files':'横屏选择文件','matepad-files':'目录与多选','droidpad-files':'目录与多选'},
    '远程桌面':{
        'mac-session':'显示与控制','windows-dual':'两台电脑并排控制','android-view':'横屏控制',
        'ios-landscape':'紧凑工具栏','ios-touch':'画面与手势','harmony-display':'仅显示',
        'harmony-control':'竖屏控制','ipad-display':'只看画面 · 收起工具',
        'ipad-session':'临时适配窗口','ipad-portrait':'画面与手势'},
    '鼠标与校准':{
        'android-mouse':'独立触控板','harmony-calibration':'以平板为目标校准','ios-hand':'指向遥控器','matepad-mouse':'独立鼠标'},
    '输入与快捷操作':{
        'harmony-input':'选择输入方式','android-keyboard':'跟随输入法确认文字','ios-draft':'批量输出',
        'harmony-voice':'语音草稿','android-keys':'快捷键','droidpad-tools':'快捷键面板',
        'mac-shortcuts':'编辑组合操作','matepad-shortcuts':'调用组合操作','droidpad-preferences':'设置与外观'}
}
manifest=json.loads((SCREENS/'frames.json').read_text(encoding='utf8'))
frames={row['name']:row for row in manifest}
assert len(frames)==len(manifest)
for name,row in frames.items():
    if row['scene']=='devices' and not row.get('example'):groups['设备列表'][name]='我的电脑'
    assert (SCREENS/(name+'.png')).is_file(), name
rows=[]
for section,group in groups.items():
    for name,label in group.items():
        row=frames[name]
        platform=row['platform']
        kind='电脑' if platform in ('win','mac') else '手机' if platform in ('ios','android','harmony') else '平板'
        orient='' if kind=='电脑' else '竖屏' if row['orientation']=='portrait' else '横屏'
        rows.append(dict(**row,label=label,section=section,kind=kind,platformTitle=platforms[platform],orient=orient))
assert sorted(f['name'] for f in rows)==sorted(frames)
template=(ROOT/'src'/'gallery.html').read_text(encoding='utf8')
badge=(ROOT/'assets'/'handy.svg').read_text(encoding='utf8').replace('#A94320','currentColor').replace('="512"','="28"')
template=template.replace('@@BADGE@@',badge)
data=json.dumps(rows,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')
(HERE/'index.html').write_text(template.replace('@@FRAMES@@',data),encoding='utf8')
print('Gallery contains',len(rows),'artboards in',len(groups),'groups.')
