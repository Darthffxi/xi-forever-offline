"""Build the Starlight launcher theme offline. See ../starlight/README.md for sources.

    python art-src/scripts/star_art.py [all|buttons|banners] [--out PRESS] [--sheet FILE]

In-game screenshots stay at full display resolution. The UI is laid out on
two-pixel (buttons) and four-pixel (gallery) grids. All coordinates are in
logical pixels until export. Only this theme's files are written.
"""
import argparse
from functools import lru_cache
from pathlib import Path
import random

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

import bit_buttons as B
import chron_buttons as C
from theme_loader_crystals import pixel_crystal

PRESS = Path(C.KIT) / 'assets' / 'press'
SRC = Path(__file__).resolve().parents[1] / 'starlight'
SIZE = 350, 140
SCALE = 4
SCREEN = tuple(n * SCALE for n in SIZE)
NEAREST = Image.Resampling.NEAREST
BG = (11, 20, 46)
INK = (6, 8, 34)
GOLD = (255, 211, 115)
CREAM = (255, 247, 210)
ICE = (187, 223, 255)
SNOW = (250, 252, 255)
GILT = [CREAM, (255, 238, 153), GOLD, (255, 182, 77), (236, 117, 46)]
SILVER = [SNOW, (234, 250, 255), ICE, (139, 185, 255)]
RUBY = [(221, 51, 75), (176, 30, 64), (134, 23, 57), (95, 18, 54)]
PINE = [(27, 126, 122), (22, 98, 101), (14, 74, 86), (12, 50, 77)]
BLUE = [(42, 77, 144), (31, 60, 119), (24, 46, 97), (18, 30, 71)]
VIOLET = [(118, 66, 154), (90, 47, 125), (62, 32, 96), (42, 25, 80)]
FONT = {**B.FONT, '×': ['.....', '#...#', '.#.#.', '..#..', '.#.#.', '#...#', '.....']}


def layer(size):
    return Image.new('RGBA', size)


def center(canvas, item, cx, cy):
    canvas.alpha_composite(item, (cx - item.width // 2, cy - item.height // 2))


def word(text, colour=SNOW, scale=1, gap=1):
    """Launcher bitmap lettering. Uppercase characters use the kit's 5x7 glyphs."""
    w, h = B.text_size(text, FONT, scale, gap)
    im = layer((w + scale, h + scale))
    ramp = colour if isinstance(colour, list) else None
    return B.draw_text(im, 0, 0, text, SNOW if ramp else colour, FONT, scale, gap, shadow=INK, ramp=ramp)


@lru_cache(None)
def font():
    return ImageFont.truetype(str(PRESS / 'fonts' / 'Galmuri11-Regular.ttf'), 11)


def line(text, colour=SNOW):
    f = font()
    left, _, right, _ = f.getbbox(text)
    im = layer((right - left + 2, 16))
    d = ImageDraw.Draw(im)
    d.fontmode = '1'
    d.text((1 - left, 2), text, font=f, fill=INK)
    d.text((-left, 1), text, font=f, fill=colour)
    return im


# Nine-pixel capitals for the gold display type. Each row is a bit mask,
# with a column of air between letters and a four-pixel space.
CAPS = {
    'A': '1c 36 63 63 7f 63 63 63 63',
    'B': '7e 63 63 63 7e 63 63 63 7e',
    'C': '1e 33 61 60 60 60 61 33 1e',
    'D': '7c 66 63 63 63 63 63 66 7c',
    'E': '7f 61 60 60 7c 60 60 61 7f',
    'G': '1e 33 61 60 6f 63 63 33 1f',
    'H': '63 63 63 63 7f 63 63 63 63',
    'I': '3f 0c 0c 0c 0c 0c 0c 0c 3f',
    'K': '63 66 6c 78 78 6c 66 63 63',
    'L': '60 60 60 60 60 60 60 61 7f',
    'M': 'c3 e7 ff db c3 c3 c3 c3 c3',
    'N': '63 73 73 7b 6b 6f 67 67 63',
    'O': '1c 36 63 63 63 63 63 36 1c',
    'P': '7e 63 63 63 7e 60 60 60 60',
    'R': '7e 63 63 63 7e 6c 66 63 63',
    'S': '3e 63 60 70 3e 07 03 63 3e',
    'T': 'ff 99 18 18 18 18 18 18 3c',
    'U': '63 63 63 63 63 63 63 36 1c',
    'V': '63 63 63 63 63 36 36 1c 08',
    'W': 'c3 c3 c3 c3 c3 db ff e7 42',
    'X': '63 63 36 1c 1c 36 63 63 63',
    'Y': 'c3 c3 66 3c 18 18 18 18 3c',
    "'": '03 03 02 00 00 00 00 00 00',
}


def capitals(text):
    mask = Image.new('L', (len(text)*10, 9))
    x = 0
    for ch in text.upper():
        if ch == ' ':
            x += 4
            continue
        rows = bytes.fromhex(CAPS[ch])
        width = max(rows).bit_length()
        for y, row in enumerate(rows):
            for dx in range(width):
                if row & (1 << (width-dx-1)):
                    mask.putpixel((x+dx, y), 255)
        x += width + 1
    return mask.crop(mask.getbbox())



def title(text, height, max_width, ramp=GILT):
    """Gold face, warm bevel and a dark keyline, with no smoothing at export."""
    mask = capitals(text)
    width = min(max_width, round(height * mask.width / mask.height))
    mask = mask.resize((width, height), NEAREST)
    out = layer((width + 4, height + 5))
    edge = ImageOps.expand(mask, 1).filter(ImageFilter.MaxFilter(3))
    out.paste(INK, (1, 3, width + 3, height + 5), edge)
    out.paste(INK, (1, 1, width + 3, height + 3), edge)
    out.paste((125, 45, 44), (2, 3, width + 2, height + 3), mask)
    fill = layer((width, height))
    d = ImageDraw.Draw(fill)
    for y in range(height):
        d.line((0, y, width, y), fill=ramp[y * len(ramp) // height])
    out.paste(fill, (2, 2), mask)
    return out


def star(d, x, y, r=2, colour=GOLD):
    d.line((x - r, y, x + r, y), fill=colour)
    d.line((x, y - r - 1, x, y + r + 1), fill=colour)
    if r > 2:
        d.rectangle((x - 1, y - 1, x + 1, y + 1), fill=colour)
    d.point((x, y), fill=SNOW)


def rule(canvas, x, y, half=40):
    d = ImageDraw.Draw(canvas)
    for side in (-1, 1):
        d.line((x + side * 6, y, x + side * half, y), fill=(180, 115, 64))
        d.point((x + side * (half + 2), y), fill=GOLD)
        star(d, x + side * 11, y, 1, CREAM)
    star(d, x, y, 4)


def jewel_frame(im, x0, y0, x1, y1, hover=False):
    """Stepped antique brass rim with ice-blue corner stones."""
    d = ImageDraw.Draw(im)
    for n, radius, col in [(0, 4, INK), (1, 3, CREAM if hover else (224, 161, 80)), (2, 2, INK)]:
        d.rounded_rectangle((x0+n, y0+n, x1-n, y1-n), radius=radius, outline=col)
    d.line((x0 + 4, y0 + 1, x1 - 4, y0 + 1), fill=SNOW if hover else (255, 231, 155))
    for x, dx in [(x0+2, 1), (x1-2, -1)]:
        for y, dy in [(y0+2, 1), (y1-2, -1)]:
            d.line((x, y + dy, x + dx, y), fill=CREAM)
            d.point((x+dx, y+dy), fill=SNOW if hover else (110, 224, 252))


@lru_cache(None)
def atlas():
    with Image.open(SRC / 'icons.png') as im:
        return im.convert('RGBA')


@lru_cache(None)
def icon(number, size):
    """Nine sprites. Use the clear gutters rather than splitting through the hat."""
    cols, rows = (0, 410, 839, 1254), (0, 439, 830, 1254)
    r, c = divmod(number, 3)
    cell = atlas().crop((cols[c], rows[r], cols[c+1], rows[r+1]))
    cell = cell.crop(cell.getchannel('A').point(lambda p: 255 if p > 128 else 0).getbbox())
    return ImageOps.contain(cell, (size, size), Image.Resampling.LANCZOS)


def ribbon(im, x, y, text, width, bands=RUBY):
    d = ImageDraw.Draw(im)
    a, b = x - width // 2, x + width // 2
    for u, step in [(a, -1), (b, 1)]:
        d.polygon([(u, y-4), (u+step*9, y-4), (u+step*6, y+2), (u+step*9, y+9), (u, y+9)],
                  fill=bands[-2], outline=INK)
        d.line((u, y+6, u+step*4, y+9), fill=INK)
    d.rectangle((a-1, y-8, b+1, y+8), fill=INK)
    for i, col in enumerate(bands):
        d.rectangle((a, y-6+i*3, b, y-3+i*3), fill=col)
    d.line((a, y-7, b, y-7), fill=GOLD)
    d.line((a, y+6, b, y+6), fill=(205, 116, 65))
    center(im, word(text, CREAM, gap=2), x, y)


# The first two filenames are stable so upgrading an existing kit replaces both.
def cover(song):
    with Image.open(SRC / ('music_box.png' if song else 'courier.png')) as scene:
        base = ImageOps.fit(scene.convert('RGBA'), SCREEN, Image.Resampling.LANCZOS)
    overlay = layer(SIZE)
    d = ImageDraw.Draw(overlay)
    if song:
        center(overlay, word('OPTIONS > THEME', ICE, gap=2), 86, 23)
        star(d, 27, 22)
        star(d, 145, 22)
        center(overlay, title('A Starlight', 17, 142), 86, 42)
        center(overlay, title('to Remember', 17, 149), 86, 65)
        ribbon(overlay, 86, 87, 'J-NULL × NOX', 101)
    else:
        center(overlay, word('XI FOREVER OFFLINE', ICE, gap=2), 87, 32)
        rule(overlay, 87, 45, 37)
        center(overlay, title('STARLIGHT', 22, 144), 87, 66)
        ribbon(overlay, 87, 94, 'CELEBRATION', 110)
        for x, y, radius in [(21, 47, 2), (156, 42, 3), (33, 109, 2), (142, 106, 1)]:
            star(d, x, y, radius)
    jewel_frame(overlay, 0, 0, 349, 139)
    base.alpha_composite(overlay.resize(SCREEN, NEAREST))
    return base


# In-game tips correspond to the three activities in starlight_smilebringers.lua.
CARDS = {
    'sandoria': ("San d'Oria", RUBY, 0, ['Ask Charmealaut for', 'a present. Wear a', 'Dream Hat to give', 'it to a child.']),
    'bastok': ('Bastok', BLUE, 6, ['Give Goblin Chocolate', 'to a Merrymaker in', 'Bastok Markets, then', 'talk to it again.']),
    'windurst': ('Windurst', PINE, 4, ['Give all three gift', 'tokens to a moogle', 'in Windurst Woods', 'for a Dream Bell.']),
}


def postcard(key):
    city, colours, sprite, lines = CARDS[key]
    im = layer(SIZE)
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, 349, 139), fill=BG)
    rng = random.Random(key)
    for _ in range(85):
        x, y = rng.randrange(5, 113), rng.randrange(4, 137)
        if y < 30 or y > 122 or x < 7 or x > 112:
            d.point((x, y), fill=rng.choice([ICE, BLUE[0], BLUE[1]]))
    if sprite != 0:
        center(im, icon(sprite, 22), 60, 18)
    for x, y, r in [(25, 15, 2), (95, 19, 2), (38, 24, 1), (83, 11, 1)]:
        star(d, x, y, r, ICE)
    center(im, word('STARLIGHT IN', ICE, gap=2), 60, 37)
    center(im, title(city, 15, 99), 60, 54)
    rule(im, 60, 68, 39)
    for x in range(6, 114):
        d.point((x, 130), fill=colours[0])
    star(d, 60, 130)
    jewel_frame(im, 0, 0, 349, 139)
    jewel_frame(im, 117, 3, 346, 136)
    base = im.resize(SCREEN, NEAREST)
    if sprite == 0:  # A finer pixel grid keeps the Elvaan's features legible.
        center(base, icon(0, 88), 60*SCALE, 18*SCALE)
    # Type the tip on a slightly finer (3 px) grid than the display lettering.
    for i, text in enumerate(lines):
        t = line(text)
        if t.width > 140:
            raise ValueError((key, text, t.width))
        center(base, t.resize((3*t.width, 3*t.height), NEAREST), 240, 320 + 48*i)
    # Keep the entire 16:9 frame, including the game's copyright line.
    with Image.open(SRC / (key + '.jpg')) as photo:
        base.paste(photo.resize((896, 504), Image.Resampling.LANCZOS), (480, 28))
    return base


VIEWS = {
    'avenue': ("NORTHERN SAN D'ORIA", 0.04, RUBY, False),
    'arches': ('BASTOK MARKETS', 0.83, BLUE, False),
    'lanterns': ('WINDURST WOODS', 0.47, PINE, True),
}


def view(key):
    name, anchor, colours, right = VIEWS[key]
    with Image.open(SRC / (key + '.jpg')) as shot:
        base = ImageOps.fit(shot.convert('RGBA'), SCREEN, Image.Resampling.LANCZOS, centering=(0.5, anchor))
    im = layer(SIZE)
    d = ImageDraw.Draw(im)
    jewel_frame(im, 0, 0, 349, 139)
    label = word(name, CREAM)
    width = label.width + 23
    left = 342 - width if right else 8
    top = 9 if right or key == 'arches' else 112
    d.rounded_rectangle((left, top, left+width, top+19), 3, fill=BG+(239,))
    d.line((left+3, top+17, left+width-3, top+17), fill=colours[0])
    star(d, left+8, top+9, 3)
    im.alpha_composite(label, (left+15, top+6))
    base.alpha_composite(im.resize(SCREEN, NEAREST))
    return base


BANNERS = ('title', 'song', 'avenue', 'windurst', 'arches', 'sandoria', 'lanterns', 'bastok')


def build_banners(out=PRESS):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for i, key in enumerate(BANNERS, 1):
        art = postcard(key) if key in CARDS else view(key) if key in VIEWS else cover(key == 'song')
        path = out / f'starlight_{i:02d}_{key}__theme-starlight.jpg'
        art.convert('RGB').save(path, quality=96, subsampling=0, optimize=True)
        paths.append(path)
    return paths



# The 8-Bit theme supplies the bitmap font and badge sizes. Chronicle has the
# complete list of actions except Share My PC, added after its last repaint.
LABELS = {key: data[0] for key, data in C.BUTTONS.items()}
LABELS.update(home='HOME', coop_share='SHARE MY PC')
ICONS = {
    0: 'play coop_play coop_visit coop_again coop_sendhome',
    1: 'home coop_home coop_host coop_takeback',
    2: 'world coop_test coop_tailscale coop_places',
    3: 'rules logs coop_copy coop_copylink coop_save coop_load coop_file coop_carry_save coop_carry_load coop_carry_folder',
    4: 'squad dualbox dualbox_small coop_share',
    5: 'config tools options settings coop_newcode coop_password',
    6: 'coop coop_on update coop_retry coop_unban',
    7: 'system hardcore addons',
    8: 'stop exit coop_stop coop_cancel coop_forget coop_ban coop_kick',
}
SPRITE = {key: k for k, keys in ICONS.items() for key in keys.split()}


def window(size, bands, active, seed):
    """A stepped enamel menu. Buttons keep the same silhouette in all states."""
    w, h = size
    im = layer(size)
    d = ImageDraw.Draw(im)
    shades = [tuple(min(255, c + (25 if active else 0)) for c in band) for band in bands]
    for y in range(2, h-2):
        idx = (y-2) * 4 // (h-4)
        d.line((2, y, w-3, y), fill=shades[idx])
        if idx and (y-3) * 4 // (h-4) != idx:
            for x in range(3, w-3, 2):
                d.point((x, y), fill=shades[idx-1])
    rng = random.Random(seed)
    for _ in range(w * h // 120):
        x, y = rng.randint(5, w-6), rng.choice((4, 5, h-6, h-5))
        d.point((x, y), fill=rng.choice([ICE, BLUE[0], SNOW] if active else [ICE, shades[0], shades[2]]))
    jewel_frame(im, 0, 0, w-1, h-1, active)
    if active:
        d.line((4, h-2, w-5, h-2), fill=GOLD)
        for x, y in [(5, 4), (w-6, h-5)]:
            star(d, x, y, 2, CREAM)
    return im


def button(key, hover):
    size = B.size_of(key)
    w, h = [n // B.PX for n in size]
    bands = BLUE
    if key in ('play', 'home', 'coop_host', 'coop_play', 'coop_on'):
        bands = PINE
    if key in C.STOPPING:
        bands = RUBY
    if key in ('dualbox', 'dualbox_small'):
        bands = VIOLET
    im = window((w, h), bands, hover, key)
    big = h >= 36
    if big:
        label = title(LABELS[key], 21 if key in ('play', 'stop') else 12, w-h-10, GILT if key == 'play' or hover else SILVER)
    else:
        label = word(LABELS[key], CREAM if hover else SNOW)
    gap = 5 if big else 2
    room = min(h-7, w - label.width - gap - 8)
    if room < 10:
        raise ValueError('Not enough room for ' + key)
    number = SPRITE.get(key, 7)
    # Render the courier at the output resolution, including on tiny Co-op buttons.
    detail = B.PX if number == 0 else 1
    sprite = icon(number, room * detail)
    sw = (sprite.width + detail - 1) // detail
    x = (w - label.width - gap - sw)//2
    y = (h * detail - sprite.height)//2 - int(hover)*detail
    if detail == 1:
        im.alpha_composite(sprite, (x, y))
    im.alpha_composite(label, (x+sw+gap, (h-label.height)//2))
    if big:
        d = ImageDraw.Draw(im)
        for sx, sy in ((w-10, 7), (w-18, h-8), (9, 10)):
            star(d, sx, sy, 2 if hover else 1, CREAM)
    result = B.to_screen(im, size)
    if detail > 1:
        result.alpha_composite(sprite, (x*detail, y))
    return result


def header(key):
    size = B.size_of(key)
    w, h = (v//2 for v in size)
    im = window((w,h), PINE, False, key)
    center(im, word(C.HEADERS[key], CREAM, gap=2), w//2, h//2)
    for x in (33, w-33):
        center(im, icon(6, 15), x, h//2)
    return B.to_screen(im, size)


def card(key, hover):
    label, subtitle, _ = C.CARDS[key]
    size = B.size_of('hc_card_' + key)
    w, h = (v//2 for v in size)
    im = window((w, h), dict(iron=PINE, steel=BLUE, silver=RUBY, random=VIOLET)[key], hover, key)
    # Retain the familiar symbols that also appear beside character names.
    with Image.open(Path(C.UI) / ('hc_icon_' + key + '.png')) as crest:
        center(im, crest.convert('RGBA').resize((62,62), Image.Resampling.LANCZOS), w//2, 49-int(hover))
    for x, y in [(17, 31), (w-18, 57), (24, 74), (w-20, 22)]:
        star(ImageDraw.Draw(im), x, y, 3 if hover else 2)
    rule(im, w//2, 89)
    center(im, title(label, 15, 98), w//2, 108)
    t = line(subtitle)
    if t.width > w-14:
        parts = subtitle.split()
        center(im, line(' '.join(parts[:2])), w//2, 132)
        center(im, line(' '.join(parts[2:])), w//2, 145)
    else:
        center(im, t, w//2, 137)
    return B.to_screen(im, size)


def logo():
    size = B.size_of('logo_tile')
    w, h = (v//2 for v in size)
    im = window((w,h), BLUE, False, 'logo')
    center(im, title('XI', 27, 50), 144, 31)
    rule(im, 144, 56, 48)
    center(im, word('FOREVER OFFLINE', CREAM, gap=2), 144, 70)
    result = B.to_screen(im, size)
    center(result, icon(0, 72*B.PX), 44*B.PX, 46*B.PX)
    return result


def crystals():
    """CrystalLoader reads 8 elements and a ready row, with 10 levels + 10 glints."""
    sheet = Image.new('RGB', (640,450), BG)
    colours = [(253, 77, 92), ICE, (73, 224, 169), GOLD, (193, 151, 255), (71, 163, 251),
               CREAM, (240, 119, 170), (105, 223, 179)]
    for row, colour in enumerate(colours):
        for col in range(20):
            tile = pixel_crystal(colour, (col % 10)/9, col >= 10, BG)
            sheet.paste(tile, (col*32, row*50))
    return sheet


def build_buttons(out):
    out.mkdir(parents=True, exist_ok=True)

    def save(key, image):
        if image.size != B.size_of(key):
            raise ValueError('Launcher size mismatch for ' + key)
        image.save(out / (key + '.png'), optimize=True)

    def states(name, make, key):
        normal = make(key, False)
        save(name, normal)
        save(name + '_hover', make(key, True))
        save(name + '_off', B.greyed(normal))

    for key in LABELS:
        if B.size_of(key):
            states(key, button, key)
    for key in C.CARDS:
        states('hc_card_' + key, card, key)
    for key in C.HEADERS:
        save(key, header(key))
    for key in B.BADGES:
        save('coop_badge_' + key, B.make_badge(key))
    save('logo_tile', logo())
    save('loader_crystals', crystals())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('what', choices=['buttons','banners','all'], nargs='?', default='all')
    parser.add_argument('--out', type=Path, default=PRESS)
    parser.add_argument('--sheet', type=Path)
    args = parser.parse_args()
    ui = args.out / 'starlight-ui'
    if args.what in ('buttons', 'all'):
        build_buttons(ui)
        print('buttons and related assets:', len(list(ui.glob('*.png'))))
    if args.what in ('banners', 'all'):
        print('banners:', len(build_banners(args.out)))
    if args.sheet:
        C.contact_sheet(str(ui), str(args.sheet), bg=BG)
