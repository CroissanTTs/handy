"""Local RGB scaling benchmark. All content is generated, no display or network access."""
import argparse
from pathlib import Path
from statistics import median
from time import perf_counter

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageStat

from windows import pc_desktop
from windows.pc_controls import fit


SOURCE = (1661, 1080)
BOUNDS = ((1280, 675), (1920, 953), (1920, 1080))
FONT = Path('C:/Windows/Fonts/msyh.ttc')


def font(size):
    if FONT.is_file():
        return ImageFont.truetype(str(FONT), size)
    return ImageFont.load_default(size=size)


def scene(*, sample=False):
    """Alternating dark and light panels of 13 to 19 pixel text."""
    image = Image.new('RGB', SOURCE)
    for index, (bg, fg) in enumerate((('#fafaf9', '#252931'), ('#252931', '#fafaf9'))):
        panel = Image.new('RGB', (831, 1080), bg)
        draw = ImageDraw.Draw(panel)
        for j in range(36):
            size = 13 + j % 7
            text = f'屏幕共享  页面文字与边缘测试 {size}px  ·  Docs / Editor 14:26:08'
            if not sample:
                text += '  1080p + 1 = 1081   abcdefghijklmnop'
            y = (14 if sample else 5) + j * 28
            draw.text((12, y), text, font=font(size), fill=fg, anchor='lm' if sample else None)
        image.paste(panel, (index * 831, 0))
    return image


def step_chart():
    chart = Image.new('RGB', SOURCE, (64, 64, 64))
    for x in range(0, chart.width, 24):
        chart.paste((192, 192, 192), (x, 0, x + 12, chart.height))
    return chart


def edge_rms(image):
    """RMS luma difference to right and lower neighbors. Higher means stronger edges."""
    gray = image.convert('L')
    box = (1, 1, gray.width, gray.height)
    axes = (ImageChops.difference(gray, ImageChops.offset(gray, *shift)).crop(box)
            for shift in ((1, 0), (0, 1)))
    return sum(ImageStat.Stat(axis).rms[0] ** 2 for axis in axes) ** .5


def run(preview=None, repetitions=9):
    source, steps = scene(), step_chart()
    # Keep the full-density chart for timing. Use shorter lines in the
    # side-by-side crops so glyphs remain complete at every reduction.
    sample = scene(sample=True) if preview else None
    sheet = Image.new('RGB', (1080, 896), '#edf1f5')
    draw = ImageDraw.Draw(sheet)
    draw.text((24, 14), '1661 × 1080   ·   合成文字原像素裁切', font=font(22), fill='#1c3548')
    draw.text((24, 58), '原显示', font=font(17), fill='#38576d')
    draw.text((552, 58), '本机文字增强', font=font(17), fill='#116852')
    for row, bounds in enumerate(BOUNDS):
        size = fit(source.size, bounds)[2:]
        y = 92 + row * 260
        title = f'{size[0]} × {size[1]}   ·   {100*size[1]/source.height:.1f}%'
        draw.text((24, y), title, font=font(16), fill='#30475a')
        for i, enabled in enumerate((False, True)):
            samples = []
            for iteration in range(repetitions + 1):
                start = perf_counter()
                scaled = pc_desktop.scale_canvas(source, size, enabled)
                if iteration:
                    samples.append(1000 * (perf_counter() - start))
            chart = pc_desktop.scale_canvas(steps, size, enabled)
            low, high = chart.getextrema()[0]
            halo = max(64 - low, high - 192, 0)
            rms = edge_rms(scaled)
            print(f'{size} enhanced={enabled} median={median(samples):.3f}ms edge_rms={rms:.2f} overshoot={halo}')
            if sample is not None:
                crop = pc_desktop.scale_canvas(sample, size, enabled)
                pitch = 28 * size[1] / source.height
                height = round(pitch * round(104 / pitch))
                for line, x in enumerate((0, (crop.width + 1) // 2 + 1)):
                    sheet.paste(crop.crop((x, 0, x + 504, height)), (24 + i * 528, y + 34 + line * height))
    if preview:
        sheet.save(preview)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--preview', type=Path)
    run(parser.parse_args().preview)
