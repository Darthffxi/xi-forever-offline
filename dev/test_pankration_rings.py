"""(2026-12-12) pankration_rings.py builds each skill ring record from a guild ring record (stand-in records here, no
game files needed): our id, name, description, level 1, and the icon ring's icon. python dev/test_pankration_rings.py"""
import struct, sys
sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.dirname(__import__('os').path.abspath(__file__))))
import pankration_rings as pr, forever_beta_shirt as fbs, forever_gear_records as gear
def fake(item_id, name, icon_byte):
    rec = bytearray(gear.SIZE)
    struct.pack_into('<I', rec, 0, item_id); struct.pack_into('<H', rec, 0x10, 1)
    entries = [(0, name), (1, 0), (0, name), (0, name + 's'), (0, 'Synthesis: x')]
    table = bytearray(); heads = []; base = 4 + 8 * len(entries)
    for kind, value in entries:
        heads.append((base + len(table), kind))
        if kind == 1: table += struct.pack('<I', value)
        else:
            t = value.encode() + b'\0'; t += b'\0' * (-len(t) % 4); table += struct.pack('<I', 1) + b'\0' * 24 + t
    blob = struct.pack('<I', len(entries)) + b''.join(struct.pack('<II', o, k) for o, k in heads) + table
    rec[0x30:0x30 + len(blob)] = blob
    struct.pack_into('<I', rec, 0x280, 0x839); rec[0x284:0x28D] = b'\x91armor   '; rec[0x28D:0x295] = b'%05d   ' % item_id
    rec[0x300:0x310] = bytes([icon_byte]) * 16
    return bytes(rec)
carp, rajas = fake(15819, "Carpenter's Ring", 1), fake(15543, 'Rajas Ring', 7)
out = pr.build_record(carp, rajas, 23886, 'Combat Pit Ring', 'Combat')
s = fbs.strings(bytearray(out))
assert struct.unpack_from('<I', out, 0)[0] == 23886, 'id'
assert s[0] == 'Combat Pit Ring' and s[3] == 'Combat Pit Rings' and s[4] == 'Combat skill-up rate +50%\nA Pankration prize from Zandjarl.', s
assert out[0x300] == 7 and out[0x28D:0x295] == b'23886   ', 'icon from Rajas with our id'
assert gear.item_name(out.translate(gear.ENC), 'EN') == 'Combat Pit Ring'
both = gear.expected(out, 23886)
assert gear.item_name(both['JP'], 'JP') == '闘技の指輪：戦闘'
for r in pr.RINGS:
    rec = pr.build_record(carp, carp, r[0], r[1], r[2]); assert len(rec) == gear.SIZE
    gear.expected(rec, r[0])
print('ok', len(pr.RINGS), 'rings')
