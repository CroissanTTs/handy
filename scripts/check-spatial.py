"""Optional CPU comparison. Requires skia-python, numpy, Pillow and av.

Run from the project root with Android sources prepared. No device access.
This isolates H.264 payload and the exact shader, not network overhead or FPS.
"""
from pathlib import Path
import sys
import textwrap

import av
import numpy as np
import skia
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from windows.office_adaptive import AdaptiveEncoder, VIDEO_HEADER, SCALED_VIDEO_HEADER


def filter_frame(image, neural=False, pitch=1.5):
    filename = 'LearnedVideoShader.java' if neural else 'SpatialVideoLayer.java'
    source = ROOT / 'android/app/src/main/java/com/limelight/control' / filename
    shader = textwrap.dedent(source.read_text('utf8').split('"""')[1])
    effect = skia.RuntimeEffect.MakeForShader(shader)
    builder = skia.RuntimeShaderBuilder(effect)
    picture = skia.Image.fromarray(np.asarray(image.convert('RGBA')), skia.kRGBA_8888_ColorType)
    builder.setChild('picture', picture.makeShader(skia.SamplingOptions(skia.FilterMode.kLinear)))
    builder.setUniform('origin', skia.V2(0, 0))
    builder.setUniform('extent', skia.V2(*image.size))
    builder.setUniform('pitch', skia.V2(pitch, pitch))
    surface = skia.Surface(*image.size)
    surface.getCanvas().drawPaint(skia.Paint(Shader=builder.makeShader()))
    return Image.fromarray(surface.toarray(colorType=skia.kRGBA_8888_ColorType)).convert('RGB')


def synthetic(stress):
    rng = np.random.default_rng(42)
    font = ImageFont.truetype('C:/Windows/Fonts/msyh.ttc', 25)
    page = Image.new('RGB', (1920, 1600), '#f7f9fa')
    draw = ImageDraw.Draw(page)
    for i in range(38):
        draw.text((64, 25 + i*41), f'{i:02d}    Handy     远程桌面与视频测试    {i*i} px', font=font, fill='#17354c')
    for i in range(15):
        draw.line((650+i*55, 0, 730+i*55, 1600), fill='#365f77', width=2)
    texture = [np.asarray(Image.fromarray(rng.integers(0, 256, (135, 240, 3), dtype=np.uint8))
                         .resize((1120, 700), Image.Resampling.BICUBIC), dtype=np.int16) for _ in range(2)]
    for i in range(180):
        y = int((1-np.cos(i/35))*240)
        image = page.crop((0, y, 1920, y+1080))
        if stress:
            moving = (np.roll(texture[0], (3*i,7*i), (0,1)) + np.roll(texture[1], (-i,5*i), (0,1)))//2
            image.paste(Image.fromarray(moving.astype(np.uint8)), (670, 110))
        else:
            draw=ImageDraw.Draw(image)
            draw.rectangle((630, 0, 1919, 1080), fill='#132f40')
            draw.text((690, 111), 'Handy    /    动态图表     1920 × 1080', font=font, fill='white')
            for y in range(210,915,100):
                draw.line((690,y,1850,y), fill='#2c4a58')
            for k, color in enumerate(('#67e6ce','#f7b556','#d5d6fc')):
                x=np.arange(690,1850,3)
                y=500+150*np.sin(x/119+i/18+k*2)+75*np.cos(x/58-i/30+k)
                points=list(zip(x.tolist(),y.astype(int).tolist()))
                draw.line(points,fill=color,width=4)
                for px,py in points[::38]:
                    draw.ellipse((px-7,py-7,px+7,py+7),fill=color)
        yield image


def run(stress):
    encoders = [AdaptiveEncoder(enable_video=True) for _ in range(2)]
    totals = [0,0]
    decoder = av.CodecContext.create('h264','r')
    for i, encoder in enumerate(encoders):
        encoder.configure_strategy('video',2048,bool(i))
    try:
        for frame, image in enumerate(synthetic(stress)):
            for i, encoder in enumerate(encoders):
                [(kind, body)] = encoder._h264(image, (0,0,False), frame/30)
                assert kind==b'H'
                unit = body[(SCALED_VIDEO_HEADER if i else VIDEO_HEADER).size:]
                totals[i] += len(unit)
                if i:
                    [decoded] = decoder.decode(av.Packet(unit))
                    if frame==90:
                        reference = image
                        linear = decoded.to_image().resize(image.size, Image.Resampling.BILINEAR)
        print('H.264 bytes at 30 fps for 6s', totals, 'reduction %.1f%%' % (100*(1-totals[1]/totals[0])))
    finally:
        for encoder in encoders:
            encoder.close()
    enhanced = filter_frame(linear)
    learned = filter_frame(linear,neural=True)
    assert enhanced.size==learned.size==linear.size
    assert enhanced.tobytes()!=linear.tobytes() and learned.tobytes()!=enhanced.tobytes()
    target = ROOT / ('.cache/spatial' if stress else '.cache/spatial-chart')
    target.mkdir(parents=True,exist_ok=True)
    for label, image in [('source',reference),('linear',linear),('spatial',enhanced),('learned',learned)]:
        image.save(target / (label+'.png'))
        if image is not reference:
            mse = np.mean((np.asarray(reference,dtype=float)-np.asarray(image))**2)
            print(label, 'sample PSNR %.2f dB' % (10*np.log10(255**2/mse)))


def sweep():
    """Check an unseen dark code panel over moving P frames at three fit scales."""
    from windows.office_video import H264Encoder
    # Use a font absent from the training pages.
    background = Image.new('RGB',(1920,1400),'#11212e')
    draw=ImageDraw.Draw(background)
    for row in range(40):
        size=(17,21,25,29)[row%4]
        font=ImageFont.truetype('C:/Windows/Fonts/msjh.ttc',size)
        draw.text((30,35*row),f'{row:02}   状态检查  错误码  0x{row*37:04X}   return item[{row}] + 1',
                  font=font,fill=('#ecf1ff','#72cbc3','#ffd397')[row%3])
    same = Image.new('RGB',(32,24),'#566876')
    assert filter_frame(same,True).tobytes()==same.tobytes(), 'Flat fields must not change'
    for bitrate in (500000,1000000):
        frames=[]
        encoder=H264Encoder(1280,720,bitrate=bitrate)
        decoder=av.CodecContext.create('h264','r')
        try:
            for i in range(25):
                y=7*i
                src=background.crop((0,y,1920,y+1080))
                [decoded]=decoder.decode(av.Packet(encoder.encode(src.resize((1280,720),Image.Resampling.BILINEAR))))
                if i in (2,5,8,11,14,17,20,23):
                    frames.append((src,decoded.to_image()))
        finally:
            encoder.close()
        for pitch in (1.25,1.5,2.0):
            # Multiples of 30 align the phase across all tiles. Exclude borders
            # so adjoining frames cannot leak into the evaluated 5x5 regions.
            dims=tuple(int(x*pitch) for x in (1280,720))
            crop=(30,120,450,210)
            def stack(index, method):
                return Image.fromarray(np.vstack([np.asarray(pair[index].resize(dims,method).crop(crop)) for pair in frames]))
            ground=stack(0,Image.Resampling.BICUBIC)
            fitted=stack(1,Image.Resampling.BILINEAR)
            def score(im):
                diff=(np.asarray(im,dtype=float)-np.asarray(ground,dtype=float)).reshape(len(frames),90,420,3)
                mse=(diff[:,5:-5,5:-5]**2).mean(axis=(1,2,3))
                return 10*np.log10(255**2/mse)
            linear,spatial,learned=map(score,(fitted,filter_frame(fitted,False,pitch),filter_frame(fitted,True,pitch)))
            print(f'{bitrate//1000} kbps, {pitch}x, mean PSNR linear {linear.mean():.2f}, '
                  f'spatial {spatial.mean():.2f}, neural {learned.mean():.2f}, '
                  f'neural wins vs spatial {sum(learned>spatial)}/{len(frames)}',flush=True)


if __name__=='__main__':
    if '--sweep' in sys.argv:
        sweep()
    else:
        run('--stress' in sys.argv)
