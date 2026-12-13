import asyncio
import unittest
from unittest.mock import patch

from bench_ws_soak import Soak


class Loopback:
    def write(self, data):
        self.data = data

    async def readexactly(self, size):
        if len(self.data) != size:
            raise ValueError("unexpected heartbeat")
        return self.data


class ScheduleTest(unittest.IsolatedAsyncioTestCase):
    async def test_late_short_does_not_delay_next_bulk_or_heartbeat(self):
        next_bulk, next_beat = asyncio.Event(), asyncio.Event()
        rows, ordered = [], []
        channel = Loopback()
        batch = Soak(20)

        async def exchange(due, seq, kind):
            if kind == b"E" and seq == 19:
                await next_bulk.wait()
                await next_beat.wait()
                ordered.append("late")
            if kind == b"D" and seq == 10:
                ordered.append("bulk")
                next_bulk.set()
            return [0, 1]

        async def instant(due):
            await asyncio.sleep(0)

        def take_sample():
            if channel.data == (10).to_bytes(8, "big"):
                ordered.append("heart")
                next_beat.set()
            return {}

        batch.exchange = exchange
        with patch("bench_ws_soak.until", instant), patch("bench_ws_soak.now", return_value=20), \
                patch("bench_ws_soak.usage", take_sample), patch("bench_ws_soak.emit", side_effect=lambda **r: rows.append(r)):
            await asyncio.wait_for(batch.schedule(0, channel, channel), 2)
        self.assertCountEqual(ordered, ["heart", "bulk", "late"])
        self.assertEqual(ordered[-1], "late")
        self.assertEqual([r["tick"] for r in rows], [0, 10])
        self.assertTrue(all(len(r["heart_lag"]) == 10 for r in rows))


if __name__ == "__main__":
    unittest.main()
