"""Offline checks of packet builders against values observed in DPC's code."""
import unittest

from swordsman import protocol as P


class LightingTests(unittest.TestCase):
    def test_static_default_matches_dpc_seed(self):
        self.assertEqual(P.lighting_command(P.Mode.STATIC), bytes.fromhex("05fe018fffe10000"))

    def test_restore_routine_packet(self):
        # FUN_10054b30 ends with 05 FE 01 29: static, brightness 9 (bit 7 forced by us)
        pkt = P.lighting_command(P.Mode.STATIC, brightness=9)
        self.assertEqual(pkt[:3], bytes([5, 0xFE, 1]))
        self.assertEqual(pkt[3] & 0x0F, 9)

    def test_speed_bits(self):
        pkt = P.lighting_command(P.Mode.BREATHING, speed=4, brightness=3)
        self.assertEqual(pkt[3], 0x43)

    def test_color_bytes(self):
        pkt = P.lighting_command(P.Mode.STATIC, color=(1, 2, 3))
        self.assertEqual(pkt[4:7], bytes([1, 2, 3]))

    def test_rainbow_direction(self):
        self.assertEqual(P.lighting_command(P.Mode.RAINBOW, direction=3)[4], 3)

    def test_rejects_colour_on_spectrum(self):
        with self.assertRaises(ValueError):
            P.lighting_command(P.Mode.SPECTRUM, color=(1, 2, 3))


class KeyTests(unittest.TestCase):
    def test_tables_match_dpc_lengths(self):
        self.assertEqual(len(P.KEY_INDEX_VK["87"]), 91)
        self.assertEqual(len(P.KEY_INDEX_VK["88"]), 92)
        self.assertEqual(len(P.KEY_INDEX_VK["91"]), 91)

    def test_slot_header(self):
        # profile 1, key 'a' on 88: slot = 1*0x5C + index('a')
        idx = P.KEY_INDEX_VK["88"].index(0x41)
        slot = 0x5C + idx
        buf = P.key_default_payload("88", 1, 0x41)
        self.assertEqual(buf[:4], bytes([0xFF, 0, slot >> 4, (slot << 4) & 0xFF]))
        self.assertEqual(len(buf), 0x100)
        self.assertEqual(set(buf[4:]), {0})

    def test_disable_is_ff(self):
        self.assertEqual(set(P.key_disable_payload("88", 0, 0x41)[4:]), {0xFF})

    def test_remap(self):
        buf = P.key_remap_payload("88", 0, 0x14, P.resolve_hid("esc"))
        self.assertEqual(buf[4:9], bytes([0, 0x29, 0x00, 0x29, 0x80]))

    def test_combo_like_dpc_win_d(self):
        # FUN_10053ba0(key, 0xE3, 0x07): count 1, E3 01 07 01 E3 81 07 81
        buf = P.key_combo_payload("88", 0, 0x41, [0xE3, 0x07])
        self.assertEqual(buf[4:13], bytes.fromhex("01e3010701e3810781"))

    def test_timing(self):
        self.assertEqual(P.timing_byte(False, 10), 0x01)
        self.assertEqual(P.timing_byte(True, 0), 0x80)
        self.assertEqual(P.timing_byte(False, 100), 10)
        self.assertEqual(P.timing_byte(False, 2000) >> 5, 3 - 1)


class FramingTests(unittest.TestCase):
    def test_seven_byte(self):
        reports = P.chunk_payload(bytes(range(0x100)) , seven_byte=True)
        self.assertEqual(len(reports), 36)
        self.assertEqual(reports[1], bytes([5]) + bytes(range(7, 14)))

    def test_six_byte(self):
        data = bytes(range(0x100))
        reports = P.chunk_payload(data)
        self.assertEqual(len(reports), 0x100 // 6)
        self.assertEqual(reports[0], bytes([5]) + data[0:7])
        self.assertEqual(reports[1], bytes([5, 0]) + data[7:13])
        self.assertTrue(all(len(r) == 8 for r in reports))

    def test_marker(self):
        self.assertFalse(P.uses_seven_byte_framing("Pro88_H0.01_S2.03"))
        self.assertTrue(P.uses_seven_byte_framing("xx180905"))


class ColorTests(unittest.TestCase):
    def test_header(self):
        buf = P.color_payload("88", {0: (1, 2, 3)})
        self.assertEqual(buf[:7], bytes([0xF3, 0, 0, 0x80, 1, 2, 3]))
        self.assertEqual(len(buf), 0x198)


if __name__ == "__main__":
    unittest.main()
