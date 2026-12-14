"""Reproduce Handy's small luminance residual network on synthetic content.

Optional developer tool. CPU PyTorch is only needed for training. No desktop
capture, external data, downloaded weights, or inference runtime in the APK.
"""
from pathlib import Path
import sys

import av
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import torch
from torch import nn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from windows.office_video import H264Encoder

SEED = 3948
OFFSETS = [(x, y) for y in range(-2, 3) for x in range(-2, 3) if x or y]
FONTS = ('msyh.ttc', 'Deng.ttf', 'simhei.ttf', 'msyhbd.ttc', 'consola.ttf', 'segoeui.ttf')


def page(rng, index):
    """Unrelated to the evaluation chart. Text, UI elements, diagonals and textures."""
    dark = index % 2
    low, high = (18, 61) if dark else (212, 255)
    image = Image.new('RGB', (1920, 1170), (int(rng.integers(low, high)),)*3)
    draw = ImageDraw.Draw(image)
    for y in range(12, 1120, 55):
        font_index = int(rng.integers(len(FONTS)))
        font = ImageFont.truetype('C:/Windows/Fonts/'+FONTS[font_index], int(rng.integers(14, 42)))
        chars = '0123456789if(tag[x]) return { end: 0x10 }; abcz DEFG >%#[]+=?'
        if font_index < 4:
            chars += '安排项目今天会议文字编辑发送图像保存技术文件颜色输入系统服务开发空间数字网络控制更新项目移动设置新建预览' * 2
        color = int(rng.integers(105, 254) if dark else rng.integers(5, 155))
        draw.text((int(rng.integers(8, 90)), y), ''.join(rng.choice(list(chars), 62)),
                  font=font, fill=(color,)*3)
    for i in range(85):
        x, y = int(rng.integers(1090, 1890)), int(rng.integers(1140))
        color = tuple(int(v) for v in rng.integers(5, 250, 3))
        w = int(rng.integers(1, 7))
        if i%3 == 0:
            draw.line((x, y, int(rng.integers(1100,1920)), y+int(rng.integers(-300,300))),color,w)
        elif i%3 == 1:
            draw.ellipse((x,y,x+61,y+61),outline=color,width=w)
        else:
            draw.rounded_rectangle((x,y,x+108,y+52),radius=9,fill=color if i%2 else None,outline=color,width=w)
    n = (40, 98, 180, 270)[index%4]
    field = Image.fromarray(rng.integers(0,256,(n,n,3),dtype=np.uint8))
    image.paste(field.resize((480,456),Image.Resampling.BICUBIC), (1410,660))
    return image


def luma(im):
    rgb = np.asarray(im, dtype=np.float32)
    return (0.2126*rgb[:,:,0]+0.7152*rgb[:,:,1]+0.0722*rgb[:,:,2])/255


def sample(rng, original, decoded, scale):
    w,h = round(1280*scale), round(720*scale)
    source = luma(decoded.resize((w,h),Image.Resampling.BILINEAR))
    target = luma(original.resize((w,h),Image.Resampling.BICUBIC))
    y = rng.integers(2,h-2,62000)
    x = rng.integers(2,w-2,62000)
    center = source[y,x]
    features = np.stack([source[y+j,x+i]-center for i,j in OFFSETS],axis=1)
    # Continuous subpixel phase features, including when the grid wraps.
    dx,dy = ((x+.5)*1280/w-.5)%1, ((y+.5)*720/h-.5)%1
    phase = np.stack((dx*(1-dx)-.125,dy*(1-dy)-.125,
                      4*dx*(1-dx)*(dx-.5),4*dy*(1-dy)*(dy-.5)),axis=1)
    keep = (np.abs(features).max(axis=1)>.025) | (rng.random(len(y)) < .025)
    return np.column_stack((features, phase, target[y,x]-center))[keep].astype('float32')


def examples(rng):
    rows = []
    for index in range(20):
        image = page(rng,index)
        encoder = H264Encoder(1280,720,bitrate=(500000,1000000,2000000,4000000)[(index//2)%4])
        decoder = av.CodecContext.create('h264','r')
        try:
            for frame in range(6):
                y = frame*(3+index%11)
                original = image.crop((0,y,1920,y+1080))
                low = original.resize((1280,720),Image.Resampling.BILINEAR)
                [decoded] = decoder.decode(av.Packet(encoder.encode(low)))
                # Include clean edges as well as I/P frames with coding loss.
                scale = float(rng.choice([1.13,1.27,1.39,1.5,1.5,1.5,1.61,1.8,2.0]))
                rows.append(sample(rng,original,low if frame==2 else decoded.to_image(),scale))
        finally:
            encoder.close()
    return np.concatenate(rows)


def train():
    torch.set_num_threads(3)
    torch.manual_seed(SEED)
    data = torch.from_numpy(examples(np.random.default_rng(SEED)))
    print('training patches',len(data),flush=True)
    net = nn.Sequential(nn.Linear(28,16),nn.ReLU(),nn.Linear(16,12),nn.ReLU(),nn.Linear(12,1))
    optimizer = torch.optim.Adam(net.parameters(), lr=.004)
    for step in range(6500):
        if step in (4000,5600,6200):
            optimizer.param_groups[0]['lr'] *= .4
        batch = data[torch.randint(len(data),(2048,))]
        prediction = net(batch[:,:28]).squeeze(1)
        loss = nn.functional.smooth_l1_loss(prediction,batch[:,28],beta=.09)
        optimizer.zero_grad(set_to_none=True)
        loss.backward()
        optimizer.step()
        if step%1000==0:
            print(step, round(loss.item(),6),flush=True)
    weights = {name:value.detach().numpy() for name,value in net.named_parameters()}
    folder = ROOT / '.cache/detail'
    folder.mkdir(exist_ok=True,parents=True)
    np.savez(folder/'weights.npz',**weights)


if __name__=='__main__':
    train()
