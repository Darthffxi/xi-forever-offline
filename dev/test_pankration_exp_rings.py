"""(2026-12-12) pankration_exp_rings.py builds each experience ring record from the Empress Band's (stand-in records
here, no game files needed): our id, name, description, level 1, charges, wait between uses, and the icon item's icon.
python dev/test_pankration_exp_rings.py"""
import struct, sys
sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.dirname(__import__('os').path.abspath(__file__))))
import pankration_exp_rings as per, forever_beta_shirt as fbs, forever_gear_records as gear
from test_pankration_rings import fake
band, anniv = bytearray(fake(15762, 'Empress Band', 1)), fake(15793, 'Anniversary Ring', 9)
band[0x20] = 7; struct.pack_into('<I', band, 0x24, 72000); band = bytes(band)
try:
    per.build_record(fake(15819, "Carpenter's Ring", 1), anniv, per.RINGS[0]); raise SystemExit('took a non-band template')
except RuntimeError:
    pass
out = per.build_record(band, anniv, per.RINGS[3])
s = fbs.strings(bytearray(out))
assert struct.unpack_from('<I', out, 0)[0] == 23890, 'id'
assert s[0] == "Pankrator's Ring" and s[3] == "Pankrator's Rings", s
assert s[4] == ('Experience point bonus: +100%\nMaximum duration: 240 min.\nMaximum bonus: 5000\n'
                'A Pankration prize from Zandjarl.'), s[4]
assert out[0x20] == 2 and struct.unpack_from('<I', out, 0x24)[0] == 57600, 'charges and wait'
assert out[0x300] == 9 and out[0x28D:0x295] == b'23890   ', 'icon from the Anniversary Ring with our id'
both = gear.expected(out, 23890)
assert gear.item_name(both['JP'], 'JP') == 'パンクラチオンの指輪'
assert gear.item_name(both['EN'], 'EN') == "Pankrator's Ring"
server = {23887: (10, 900), 23888: (5, 3600), 23889: (3, 28800), 23890: (2, 57600)}   # the server's item_usable rows
for r in per.RINGS:
    rec = per.build_record(band, band, r); assert len(rec) == gear.SIZE
    assert (rec[0x20], struct.unpack_from('<I', rec, 0x24)[0]) == server[r[0]], r[1]
    gear.expected(rec, r[0])
print('ok', len(per.RINGS), 'experience rings')
