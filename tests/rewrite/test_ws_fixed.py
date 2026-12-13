import asyncio
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from bench_ws_fixed import FixedExit
from check_ws_fixed import POLICIES, order, paired, read, verify_exit


def record():
    shape = dict(kind="netem", handle="40:", parent="1:4", drops=0,
                 options=dict(limit=4096, delay=dict(delay=.02, jitter=0, correlation=0)))
    return dict(support=True, tfo=True, first=False, accepted=177, auth=177, syn=176,
                start=dict(shape, bytes=0), end=dict(shape, bytes=64 * 2**20))


class FixedTests(unittest.TestCase):
    def test_tail_is_kept_in_paired_result(self):
        def arm(last):
            return {"windows": [{"parts": [(0, 1, 1, t) for t in [100] * 99 + [last]]}]}
        run = {"a": arm(1400), "b": arm(1800)}
        run["b"]["windows"][0]["parts"][-2] = (0, 1, 1, 250)
        self.assertEqual(paired(run, "a", "b"), [0, 0, -150])

    def test_rotation(self):
        script = Path(__file__).with_name("bench_ws_duplex_guest.sh").read_text()
        for i in range(4):
            seq = order(i, POLICIES)
            self.assertIn(f'fixed-{i}) order="{" ".join(seq)}"', script)
            self.assertCountEqual(seq, POLICIES)

    def test_syn_evidence(self):
        verify_exit(record(), "fast-on", True)
        verify_exit(dict(record(), first=True, syn=177), "fast-off", True)
        verify_exit(dict(record(), support=False, syn=0), "fast-off", False)
        verify_exit(dict(record(), tfo=False, syn=0), "base-on", True)
        for override in (dict(first=True), dict(syn=175), dict(syn=177), dict(auth=176),
                         dict(accepted=178), dict(support=False), dict(tfo=False)):
            with self.assertRaises(ValueError):
                verify_exit(dict(record(), **override), "fast-on", True)
        with self.assertRaises(ValueError):
            verify_exit(dict(record(), support=False, syn=1), "fast-on", False)

    def test_exit_link(self):
        for key, value in (("drops", 1), ("parent", "1:3"), ("bytes", 1)):
            row = record()
            row["end"][key] = value
            with self.assertRaises(ValueError):
                verify_exit(row, "fast-on", True)
        row = record()
        row["end"]["options"]["delay"]["delay"] = 0
        with self.assertRaises(ValueError):
            verify_exit(row, "fast-on", True)

    def test_truncated_guest(self):
        with self.assertRaises(ValueError):
            read("mtu 1500\nFINISHED", 0, True)

    def test_render(self):
        for enabled in (True, False):
            outbound = {"settings": {"servers": [{}]}}
            FixedExit(enabled, False).configure(None, outbound)
            self.assertEqual(outbound["settings"]["servers"][0]["users"], [{"user": "lab", "pass": "demo"}])
            self.assertEqual(outbound.get("streamSettings"), {"sockopt": {"tcpFastOpen": True}} if enabled else None)


class AuthTests(unittest.IsolatedAsyncioTestCase):
    @patch("bench_ws_fixed.socket.TCP_INFO", 11, create=True)
    async def test_auth(self):
        for hello, valid in ((b"\x05\x02\x00\x02\x01\x03lab\x04demo", True),
                             (b"\x05\x01\x00", False),
                             (b"\x05\x01\x02\x01\x03lab\x04nope", False)):
            fixed = FixedExit(True, True)
            writer = Mock()
            writer.get_extra_info.return_value.getsockopt.return_value = bytes(5) + bytes([32, 0, 0])
            reader = asyncio.StreamReader()
            reader.feed_data(hello)
            reader.feed_eof()
            if valid:
                await fixed.authenticate(reader, writer)
                self.assertEqual(fixed.syn, [True])
                self.assertEqual(fixed.auth, 1)
                writer.write.assert_called_with(b"\x01\x00")
            else:
                with self.assertRaises(ValueError):
                    await fixed.authenticate(reader, writer)
                self.assertEqual(fixed.auth, 0)
