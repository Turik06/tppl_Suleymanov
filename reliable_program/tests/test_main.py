import io
import socket
import time
import unittest
from contextlib import redirect_stderr
from queue import Queue
from unittest.mock import MagicMock, patch

from . import main


class MainTests(unittest.TestCase):
    def test_invalid_duration(self):
        for value in ("0", "-1", "nan", "inf", "abc"):
            with (
                self.subTest(value=value),
                redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit),
            ):
                main.main(["--duration", value])

    def test_exchange_reads_fragments(self):
        sock = MagicMock()
        sock.recv.side_effect = [b"gra", b"nt", b"ed"]
        reply = main.exchange(sock, b"isu_pt", 7, time.monotonic() + 1)
        self.assertEqual(reply, b"granted")

    def test_partial_reads_share_one_deadline(self):
        sock = MagicMock()
        sock.recv.side_effect = [b"a", b"bc"]
        with (
            patch.object(time, "monotonic", side_effect=[1, 1, 1.1, 1.2, 1.6]),
            self.assertRaises(TimeoutError),
        ):
            main.exchange(sock, b"get", 15, 1.5)
        self.assertEqual(sock.recv.call_count, 2)

    def test_rejected_auth_does_not_send_get(self):
        sock = MagicMock()
        sock.recv.return_value = b"denied!"
        queue = Queue()
        with patch.object(socket, "create_connection") as connect:
            connect.return_value.__enter__.return_value = sock
            main.request(5123, 15, time.monotonic() + 0.02, queue)
        sock.sendall.assert_called_once_with(b"isu_pt")
        self.assertIsNone(queue.get_nowait())
