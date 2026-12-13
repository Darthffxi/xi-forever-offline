"""Draws assets/crystalboy/cart_duel.png: a clear Game Boy Color style cartridge for the Duel Recollection."""
from PIL import Image

W = 32
im = Image.new('RGBA', (W, W), (0, 0, 0, 0))
px = im.load()

OUT = (38, 26, 62, 255)        # outline
SH_D = (92, 64, 140, 255)      # shell, shaded
SH = (132, 100, 184, 255)      # shell
SH_L = (170, 142, 214, 255)    # shell, lit
SH_H = (214, 196, 240, 255)    # highlight
BOARD = (60, 110, 84, 255)     # circuit board showing through the clear shell
BOARD_D = (44, 84, 66, 255)
GOLD = (222, 180, 70, 255)
GOLD_D = (150, 112, 44, 255)
LAB = (22, 22, 44, 255)        # label
LAB_L = (48, 46, 86, 255)
LAB_E = (236, 226, 204, 255)   # label edge
STEEL = (206, 214, 228, 255)
STEEL_D = (120, 132, 156, 255)
HILT = (196, 140, 56, 255)
CRY = (246, 164, 60, 255)
CRY_L = (255, 226, 150, 255)
CRY_D = (190, 96, 36, 255)

def rect(x0, y0, x1, y1, c):
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            px[x, y] = c

# shell silhouette: a rounded hump on top (the Game Boy Color lip), square shoulders, rounded foot
rows = {3: (10, 21), 4: (7, 24), 5: (6, 25)}
for y in range(6, 29):
    rows[y] = (5, 26)
rows[29] = (6, 25)
for y, (a, b) in rows.items():
    rect(a, y, b, y, SH)
# outline
for y, (a, b) in rows.items():
    px[a, y] = OUT; px[b, y] = OUT
for x in range(10, 22): px[x, 3] = OUT
for x in (7, 8, 9, 22, 23, 24): px[x, 4] = OUT
for x in range(6, 26): px[x, 29] = OUT
px[6, 5] = OUT; px[25, 5] = OUT
# light from the top left, shade down the right and along the foot
for x in range(10, 22): px[x, 4] = SH_H
rect(7, 5, 24, 5, SH_L)
rect(6, 6, 6, 27, SH_L)
rect(25, 6, 25, 27, SH_D)
rect(7, 28, 24, 28, SH_D)
# the embossed pill where the system's name sits on a real cartridge
rect(9, 6, 22, 7, SH_L)
for x in range(10, 22): px[x, 7] = SH_D
px[9, 6] = SH; px[22, 6] = SH
# clear shell: the board shows below the label, with gold contacts at the foot
rect(8, 23, 23, 25, BOARD)
for x in range(8, 24, 3): px[x, 24] = BOARD_D
rect(8, 23, 23, 23, BOARD_D)
for x in range(8, 24):
    px[x, 26] = GOLD if x % 2 == 0 else GOLD_D
    px[x, 27] = GOLD if x % 2 == 0 else GOLD_D
# label
rect(8, 9, 23, 21, LAB_E)
rect(9, 10, 22, 20, LAB)
for x in range(9, 23): px[x, 20] = LAB_L
# crossed swords behind a crystal
for i in range(9):
    px[10 + i, 11 + i] = STEEL
    px[21 - i, 11 + i] = STEEL
for i in range(8):
    px[11 + i, 11 + i] = STEEL_D
    px[20 - i, 11 + i] = STEEL_D
for x, y in ((18, 19), (19, 18), (13, 19), (12, 18)):
    px[x, y] = HILT
for x, y in ((19, 19), (12, 19)):
    px[x, y] = CRY_D
# crystal
for dy, half in ((-3, 0), (-2, 1), (-1, 2), (0, 2), (1, 1), (2, 0)):
    for dx in range(-half, half + 1):
        px[15 + dx + (0 if True else 0), 15 + dy] = CRY
        px[16 + dx, 15 + dy] = CRY
for x, y in ((15, 12), (15, 13), (14, 14), (14, 13)):
    px[x, y] = CRY_L
for x, y in ((17, 16), (18, 15), (17, 15), (16, 17), (17, 14)):
    px[x, y] = CRY_D
px[11, 11] = (255, 255, 255, 255); px[20, 11] = (255, 255, 255, 255)

im.save('cart_duel.png')
pass  # (a large preview: im.resize((256, 256), Image.NEAREST).save("cart_duel_big.png"))
