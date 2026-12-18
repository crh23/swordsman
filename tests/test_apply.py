"""Exercise `apply` with a fake keyboard that records reports instead of sending them."""
import argparse
import io
import os
import unittest
from contextlib import redirect_stdout

from swordsman import cli
from swordsman import protocol as P
from swordsman.device import Keyboard


class FakeDev:
    def __init__(self):
        self.reports = []

    def set_feature(self, data):
        self.reports.append(bytes(data))

    def get_feature(self, rid, n, prefill=None):
        return b"Pro88_H0.01_S2.03\x00".ljust(n, b"\x00")[:n]

    def close(self):
        pass


def fake_keyboard():
    kb = Keyboard.__new__(Keyboard)
    kb.model = P.MODELS_BY_PID[0xB58E]
    kb.layout = "88"
    kb.dev = FakeDev()
    kb._firmware = "Pro88_H0.01_S2.03"
    return kb


class ApplyTests(unittest.TestCase):
    def test_example_config(self):
        kb = fake_keyboard()
        path = os.path.join(os.path.dirname(__file__), "..", "example.toml")
        with redirect_stdout(io.StringIO()):
            cli.cmd_apply(kb, argparse.Namespace(file=path))
        reps = kb.dev.reports
        self.assertIn(bytes.fromhex("05f7010000000000"), reps)            # 1000 Hz
        self.assertIn(P.lighting_command(P.Mode.STATIC, color=(0xFF, 0xE1, 0), brightness=15), reps)
        self.assertEqual(reps[-1], bytes.fromhex("05fb000000000000"))      # active profile G1
        self.assertTrue(all(len(r) == 8 and r[0] == 5 for r in reps))


class KeysCommandTests(unittest.TestCase):
    def test_layout_option_needs_no_keyboard(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(cli.main(["keys", "--layout", "91"]), 0)
        self.assertIn(" 29  yen", out.getvalue())


if __name__ == "__main__":
    unittest.main()
