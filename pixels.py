"""Преобразование изображений. Модуль не зависит от окна и базы данных."""
from dataclasses import dataclass
from io import BytesIO
from PIL import Image, ImageOps, ImageColor, ImageEnhance


@dataclass(frozen=True)
class Settings:
    grid: int = 96
    palette_code: str = "auto"
    color_limit: int = 32
    brightness: int = 0
    contrast: int = 0
    dithering: bool = False


def read_image(source):
    with Image.open(source, formats=("JPEG", "PNG", "WEBP")) as img:
        if max(img.size)>8192 or img.width*img.height>24_000_000:
            raise ValueError("Размер больше 8192 по стороне или 24 млн пикселей.")
        result = ImageOps.exif_transpose(img).convert("RGBA")
    if result.getchannel("A").getextrema()[1] < 128:
        raise ValueError("Изображение полностью прозрачное.")
    return result


def png(image):
    stream = BytesIO()
    image.save(stream, format="PNG")
    return stream.getvalue()


def cells(image):
    buf = image.tobytes()
    return zip(buf[0::4], buf[1::4], buf[2::4], buf[3::4])


def convert(image, opt, swatches=()):
    """Длинная сторона задаёт размер сетки. Цвета подбираются по непрозрачным ячейкам."""
    if not 12 <= opt.grid <= 160 or opt.color_limit not in (4,8,16,32):
        raise ValueError("Недопустимый размер сетки или палитры.")
    if not -50<=opt.brightness<=50 or not -50<=opt.contrast<=50:
        raise ValueError("Яркость и контраст должны быть в пределах от −50 до 50.")
    size = tuple(max(1, round(s*opt.grid/max(image.size))) for s in image.size)
    small = image.resize(size, Image.Resampling.BOX)
    mask = small.getchannel("A").point(lambda x: 255 if x >= 128 else 0)
    if not mask.getbbox():
        raise ValueError("Все детали исчезли. Увеличьте размер сетки.")
    rgb = small.convert("RGB")
    if opt.brightness:
        rgb = ImageEnhance.Brightness(rgb).enhance(1+opt.brightness/100)
    if opt.contrast:
        rgb = ImageEnhance.Contrast(rgb).enhance(1+opt.contrast/100)
    if opt.palette_code=="auto":
        data = rgb.tobytes()
        samples = b"".join(data[i*3:i*3+3] for i,a in enumerate(mask.tobytes()) if a)
        sample = Image.frombytes("RGB", (len(samples)//3, 1), samples)
        reduced = sample.quantize(colors=opt.color_limit, method=Image.Quantize.MEDIANCUT)
        values = reduced.getpalette()[:3*len(reduced.getcolors())]
    else:
        if not swatches:
            raise ValueError("Палитра не найдена.")
        values = [v for color in swatches for v in ImageColor.getrgb(color)]
    table = Image.new("P", (1,1))
    # Все незанятые индексы повторяют первый оттенок, чтобы не добавлять чёрный.
    table.putpalette(values+values[:3]*(256-len(values)//3))
    mode = Image.Dither.FLOYDSTEINBERG if opt.dithering else Image.Dither.NONE
    art = rgb.quantize(palette=table, dither=mode).convert("RGBA")
    art.putalpha(mask)
    colors = {"#%02x%02x%02x"%(r,g,b) for r,g,b,a in cells(art) if a}
    return art, sorted(colors, key=lambda x:(sum(ImageColor.getrgb(x)),x))


def enlarge(art, scale):
    return art.resize((art.width*scale,art.height*scale), Image.Resampling.NEAREST)


def stylesheet(art, scale):
    """Фрагмент можно подключить к пустому div с классом pixel-art."""
    shadows = []
    for i, (r,g,b,a) in enumerate(cells(art)):
        if a:
            y,x = divmod(i,art.width)
            shadows.append(f"{x*scale}px {y*scale}px #{r:02x}{g:02x}{b:02x}")
    return ('/* <div class="pixel-art"></div> */\n'
            '.pixel-art { display:block; position:relative; overflow:hidden; '
            f'width:{art.width*scale}px; height:{art.height*scale}px; }}\n'
            '.pixel-art::before { content:""; position:absolute; top:0; left:0; '
            f'width:{scale}px; height:{scale}px; box-shadow:\n  '+
            ',\n  '.join(shadows)+';\n}\n')
