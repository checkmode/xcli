import socket
import threading
import time
import unittest
from unittest.mock import patch

from check_reserve import verify
from exit_reserve import Reserve, negotiate
from test_check_rto_load import trial

GREETING = bytes([5, 1, 2])


class ReserveTest(unittest.TestCase):
    def setUp(self):
        self.peers = []

        def dial(greeting):
            sock, peer = socket.socketpair()
            self.addCleanup(sock.close)
            self.addCleanup(peer.close)
            self.peers.append(peer)
            return sock

        self.dial = dial

    def start(self):
        mock = patch("exit_reserve.negotiate", side_effect=self.dial)
        mock.start()
        self.addCleanup(mock.stop)
        reserve = Reserve()
        self.addCleanup(reserve.close)
        reserve.take(GREETING).close()
        deadline = time.monotonic()+2
        while time.monotonic() < deadline:
            with reserve.lock:
                if reserve.spare:
                    return reserve, reserve.spare[1]
            time.sleep(0.001)
        self.fail("no spare")

    def test_single_owner(self):
        reserve, spare = self.start()
        with reserve.take(GREETING) as first, reserve.take(GREETING) as second:
            self.assertIs(first, spare)
            self.assertIsNot(first, second)
        reserve.close()
        self.assertFalse(reserve.worker.is_alive())
        with self.assertRaises(RuntimeError):
            reserve.take(GREETING)

    def test_failed_background_dial_does_not_block_foreground(self):
        caller = threading.current_thread()
        failed = threading.Event()

        def fail_fill(greeting):
            if threading.current_thread() is caller:
                return self.dial(greeting)
            failed.set()
            raise OSError("synthetic unavailable spare")

        with patch("exit_reserve.negotiate", side_effect=fail_fill):
            reserve = Reserve()
            try:
                reserve.take(GREETING).close()
                self.assertTrue(failed.wait(timeout=2))
                reserve.take(GREETING).close()
            finally:
                reserve.close()
        self.assertEqual(reserve.stats["miss"], 2)
        self.assertGreaterEqual(reserve.stats["failed"], 1)

    def test_changed_greeting_discards(self):
        reserve, spare = self.start()
        with reserve.take(bytes([5, 2, 0, 2])) as replacement:
            self.assertIsNot(spare, replacement)
            self.assertEqual(spare.fileno(), -1)

    def test_stale_socket_discards(self):
        reserve, spare = self.start()
        spare.shutdown(socket.SHUT_RDWR)
        with reserve.take(GREETING) as replacement:
            self.assertIsNot(spare, replacement)
            self.assertEqual(reserve.stats["stale"], 1)

    def test_idle_expires_without_another_request(self):
        reserve, spare = self.start()
        deadline = time.monotonic()+2
        while spare.fileno() != -1 and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual(spare.fileno(), -1)
        self.assertIsNone(reserve.spare)

    def test_method_mismatch_closes_socket(self):
        class Endpoint:
            def setsockopt(self, *args):
                pass

            def sendall(self, data):
                self.greeting = data

            def recv(self, count):
                return bytes([5, 0])

            def close(self):
                self.closed = True

        endpoint = Endpoint()
        with patch("socket.create_connection", return_value=endpoint), self.assertRaises(ValueError):
            negotiate(GREETING)
        self.assertEqual(endpoint.greeting, GREETING)
        self.assertTrue(endpoint.closed)

    def test_fault_accounting(self):
        r = trial(17, False)
        r.update(reserve="cut", fixture_cpu=0.25, fixture_peak_kib=32000,
                 edge_loss="0%", stats=dict(hit=113, miss=14, stale=12, cut=12,
                                             prepared=126, failed=0))
        verify([r], "cut")
        for key in ("stale", "hit", "cut", "prepared"):
            with self.assertRaises(ValueError):
                verify([dict(r, stats={**r["stats"], key: 0})], "cut")
        with self.assertRaises(ValueError):
            verify([r], "clean")
