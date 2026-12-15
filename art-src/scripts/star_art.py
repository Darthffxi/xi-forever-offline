"""The Starlight Celebration theme's pictures (assets\\press\\starlight__until-DATE.json): its buttons (starlight-ui) and
banners (starlight_NN_<name>__theme-starlight.jpg). (2026-12-14, Hurami: "full Starlight theme" for JØ's song
"A Starlight to Remember" by J-NULL x NOX.)

Usage:  python star_art.py [buttons|banners|all] [--sheet FILE]

It is the Windurst storybook look (wind_lib.py, wind_buttons.py, wind_banners.py) dressed for Starlight: frames of
evergreen pine, a band of festive red lacquer, gold stars, a snowy page with navy ink, and night-sky banners full of
stars. Nothing in the Windurst scripts or their pictures is changed: the colours are swapped in memory only.
Art: the official concept art in art-src\\newart and art-src\\FFXI_Art_Collection_Part2 (as the Windurst theme).
Lettering: Cherry Swash, Fondamento (SIL OFL 1.1), Cinzel Decorative for the XI. Pillow + numpy."""
import os
import random
import sys
import types

import numpy as np
from PIL import Image, ImageDraw

import wind_lib as L

SWAP = {
    'HONEY': (54, 92, 64), 'WOOD_DARK': (24, 46, 32),            # evergreen pine instead of Star Tree honey
    'GREEN': (168, 32, 44), 'GREEN_DEEP': (92, 16, 26),          # the band: Starlight red lacquer
    'GREEN_INK': (26, 40, 92),                                   # navy ink
    'CREAM': (242, 247, 255), 'MEADOW': (206, 222, 246), 'SKY': (228, 238, 252),   # a snowy page
    'BERRY': (64, 46, 118),                                      # buttons that stop or leave: winter violet
}


def _swap_defaults(mod, old_to_new):
    for v in vars(mod).values():
        if isinstance(v, types.FunctionType) and v.__defaults__:
            v.__defaults__ = tuple(old_to_new.get(d, d) if isinstance(d, tuple) else d for d in v.__defaults__)


old = {getattr(L, k): v for k, v in SWAP.items()}
for k, v in SWAP.items():
    setattr(L, k, v)
_swap_defaults(L, old)

import wind_buttons as WB      # noqa: E402  (after the swap: their defaults are read at import)
import wind_banners as WBan    # noqa: E402
_swap_defaults(WB, old)
_swap_defaults(WBan, old)

KIT = L.KIT
PRESS = os.path.join(KIT, 'assets', 'press')
UI_OUT = os.path.join(PRESS, 'starlight-ui')
W, H = WBan.W, WBan.H


# ------------------------------------------------------------------ banners: every page is the night sky
def frame(seed, night=True):
    return _frame(seed, night=True)


_frame = WBan.frame
WBan.frame = frame


def snow(img, pm, seed, count=220):
    """Falling snow over the night page."""
    rng = random.Random(seed)
    lay = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    for _ in range(count):
        x, y, r = rng.uniform(0, W), rng.uniform(0, H), rng.choice((1.2, 1.6, 2.2, 2.8))
        d.ellipse((x - r, y - r, x + r, y + r), fill=(255, 255, 255, rng.randint(90, 200)))
    a = np.minimum(np.asarray(lay.getchannel('A')), np.asarray(pm))
    lay.putalpha(Image.fromarray(a.astype(np.uint8), 'L'))
    img.alpha_composite(lay)


def b_title(rng):
    img, box, pm = frame(21)
    snow(img, pm, 21)
    WBan.plate(img, (720, 52, 1350, 508), WBan.STARLIGHT, 0.5, 0.5)
    WBan.wordmark(img, 64, 50, 58)
    WBan.heading(img, 64, 130, 'STARLIGHT', 'The Starlight Celebration',
                 'Lights in every window and a present from every Smilebringer.', width=500, size=92, colour=(250, 236, 190),
                 body_colour=(226, 232, 246))
    WBan.stick(img, 'mandragora', 150, 655, 506, edge=5)
    return WBan.finish(img, pm, box)


def b_song(rng):
    img, box, pm = frame(22)
    snow(img, pm, 22, 300)
    WBan.heading(img, 80, 90, 'A STARLIGHT TO REMEMBER', 'J-NULL x NOX, for the Starlight Celebration',
                 'Turn the launcher\'s music on (OPTIONS > Theme) to hear it, and find it in VanaSync any time of '
                 'the year. Happy holidays from everyone at XI: Forever Offline.', width=760, size=64,
                 colour=(250, 236, 190), body_colour=(226, 232, 246))
    WBan.stick(img, 'shantotto', 330, 1020, 520, crop=0.95, edge=6)
    WBan.stick(img, 'ajido', 300, 1190, 512, crop=0.98, edge=6, flip=True)
    return WBan.finish(img, pm, box)


def b_lights(rng):
    img, box, pm = frame(23)
    snow(img, pm, 23)
    return _lights(img, box, pm)


def _lights(img, box, pm):
    WBan.plate(img, (50, 50, 760, 510), WBan.STREET, 0.5, 0.5)
    WBan.heading(img, 820, 80, 'GIFTS AND LIGHTS', 'Windurst, Bastok and San d\'Oria dress up for winter',
                 'Find the Smilebringers in town for the season\'s quests, and keep an eye out for the dancers.',
                 width=500, size=52, colour=(250, 236, 190), body_colour=(226, 232, 246))
    WBan.stick(img, 'mandragora', 170, 1240, 506, edge=5)
    return WBan.finish(img, pm, box)


BANNERS = [('title', b_title), ('song', b_song)]


def build_banners(out=PRESS):
    paths = []
    for i, (name, fn) in enumerate(BANNERS, 1):
        path = os.path.join(out, f'starlight_{i:02d}_{name}__theme-starlight.jpg')
        fn(random.Random(i)).save(path, quality=90, optimize=True)
        paths.append(path)
    return paths


if __name__ == '__main__':
    args = sys.argv[1:]
    what = args[0] if args and not args[0].startswith('--') else 'all'
    if what in ('buttons', 'all'):
        WB.build_all(UI_OUT)
        print('buttons:', len([n for n in os.listdir(UI_OUT) if n.endswith('.png')]), 'in', UI_OUT)
    if what in ('banners', 'all'):
        print('banners:', build_banners())
    if '--sheet' in args:
        WB.contact_sheet(UI_OUT, args[args.index('--sheet') + 1]) if hasattr(WB, 'contact_sheet') else None
