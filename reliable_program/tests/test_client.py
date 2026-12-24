import socket
import time
import unittest
from queue import Queue
from threading import Event
from unittest.mock import Mock, patch

from . import client, protocol
from .packets import packet


class RequesterTests(unittest.TestCase):
    def read(self, sensor, packets):
        stop = Event()
        q = Queue()
        requester = client.Requester("127.0.0.1", sensor, q)
        replies = [b"granted", *packets]

        def receive(size):
            reply = replies.pop(0)
            if reply is None:
                raise TimeoutError
            if len(reply) > size:
                replies.insert(0, reply[size:])
                reply = reply[:size]
            if not replies:
                stop.set()
            return reply

        with patch.object(socket, "create_connection") as connect:
            sock = connect.return_value.__enter__.return_value
            sock.recv.side_effect = receive
            requester(time.monotonic() + 1, stop, 1, False)
        self.assertEqual(sock.sendall.call_args_list[0].args, (b"isu_pt",))
        self.assertEqual(sock.sendall.call_args_list[-1].args, (b"get",))
        return requester, q

    def test_signed_values_and_exact_timestamp(self):
        timestamp = 2**53 + 1
        for sensor, fmt, values in (
            (protocol.TEMP_PRESSURE, ">Qfh", (timestamp, -12.125, -32768)),
            (protocol.ACCEL, ">Qiii", (timestamp, -(2**31), 0, 2**31 - 1)),
        ):
            with self.subTest(fmt=fmt):
                requester, q = self.read(sensor, [packet(fmt, *values)])
                self.assertEqual(q.get_nowait(), values)
                self.assertEqual((requester.received, requester.valid), (1, 1))

    def test_bad_checksum_skipped_and_duplicates_counted(self):
        data = packet(">Qfh", 123, 21.375, 1010)
        damaged = data[:-1] + bytes([data[-1] ^ 1])
        requester, q = self.read(protocol.TEMP_PRESSURE, [data, damaged, data])
        self.assertEqual((requester.received, requester.valid), (3, 2))
        self.assertEqual(q.qsize(), 2)

    def test_oversized_answer_does_not_spoil_next_packet(self):
        first = packet(">Qiii", 123, 1, 2, 3)
        second = packet(">Qiii", 124, 4, 5, 6)
        requester, q = self.read(protocol.ACCEL, [first[:8], first[8:] + bytes(20), second])
        self.assertEqual((requester.received, requester.valid), (2, 1))
        self.assertEqual(q.get_nowait(), (124, 4, 5, 6))

    def test_temporary_timeout_keeps_bytes_and_stop_keeps_full_packet(self):
        data = packet(">Qiii", 1, -2, 3, 4)
        requester, q = self.read(protocol.ACCEL, [data[:3], None, data[3:]])
        self.assertEqual(q.get_nowait(), (1, -2, 3, 4))
        self.assertEqual(requester.received, 1)

    def test_partial_reads_share_one_deadline(self):
        sock = Mock()
        sock.recv.side_effect = [b"a", b"bc"]
        with (
            patch.object(time, "monotonic", side_effect=[1, 1.1, 1.2, 1.6]),
            self.assertRaisesRegex(TimeoutError, "3/15"),
        ):
            client.exchange(sock, b"get", 15, 10, 0.5, Event())
        self.assertEqual(sock.recv.call_count, 2)

    def test_failed_auth_reconnects_before_sending_get(self):
        stop = Event()
        requester = client.Requester(None, protocol.ACCEL, Queue())
        rejected, accepted = Mock(), Mock()
        rejected.recv.return_value = b"denied!"

        replies = iter([b"granted", packet(">Qiii", 42, 1, 2, 3)])

        def receive(size):
            reply = next(replies)
            if reply != b"granted":
                stop.set()
            return reply

        accepted.recv.side_effect = receive
        with patch.object(socket, "create_connection") as connect:
            connect.return_value.__enter__.side_effect = [rejected, accepted]
            requester(time.monotonic() + 1, stop, 1, False)
        rejected.sendall.assert_called_once_with(b"isu_pt")
        self.assertEqual(
            [call.args[0] for call in accepted.sendall.call_args_list], [b"isu_pt", b"get"]
        )
        self.assertEqual(requester.q.get_nowait(), (42, 1, 2, 3))
