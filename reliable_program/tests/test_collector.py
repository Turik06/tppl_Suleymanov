import io
import os
import socket
import time
import unittest
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from pathlib import Path
from socketserver import ThreadingTCPServer
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

from . import client, collector, main, protocol
from .packets import packet


@contextmanager
def sensor(respond):
    def handle(sock, address, server):
        sock.settimeout(2)
        with sock.makefile("rb") as incoming:
            if incoming.read(6) != b"isu_pt":
                return
            sock.sendall(b"gra")
            time.sleep(0.005)
            sock.sendall(b"nted")
            for data in respond():
                if data is None:
                    return
                if incoming.read(3) != b"get":
                    return
                sock.sendall(data[:2])
                sock.sendall(data[2:])
            # Здесь сервер больше не отвечает.
            incoming.read()

    with ThreadingTCPServer(("127.0.0.1", 0), handle) as server:
        thread = Thread(target=server.serve_forever, args=(0.01,))
        thread.start()
        try:
            yield server.server_address[1]
        finally:
            server.shutdown()
            thread.join()


class CollectionTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(directory.name)
        self.temperature = Path("temp_pressure.csv")
        self.accel = Path("accel.csv")

    def run_local(self, ports, *args):
        connect = socket.create_connection

        def connect_local(address, timeout):
            host, port = address
            if host != "127.0.0.1" or port not in ports:
                raise ConnectionRefusedError
            return connect((host, ports[port]), timeout=timeout)

        with (
            patch.object(client, "HOSTS", ("primary", "127.0.0.1")),
            patch.object(socket, "create_connection", side_effect=connect_local) as calls,
            redirect_stdout(io.StringIO()) as stdout,
            redirect_stderr(io.StringIO()) as stderr,
        ):
            self.code = main.main(["--duration", "0.4", "--connections", "1", *args])
        self.lines = stdout.getvalue().splitlines()
        self.log = stderr.getvalue()
        self.calls = [call.args[0] for call in calls.call_args_list]

    def test_fallback_after_refused_connection(self):
        with sensor(lambda: [packet(">Qiii", 123, 1, 2, 3)]) as port:
            self.run_local({5124: port})
        self.assertEqual([host for host, p in self.calls if p == 5124], ["primary", "127.0.0.1"])
        self.assertEqual(self.lines[1], "server2: received=1, valid=1, saved=1")

    def test_reconnect_after_repeated_bad_checksums(self):
        damaged = bytes(20) + b"x"
        sessions = iter([[damaged] * 3, [packet(">Qiii", 123, 1, 2, 3)]])
        with sensor(lambda: next(sessions)) as port:
            self.run_local({5124: port}, "--host", "127.0.0.1")
        self.assertEqual(self.lines[1], "server2: received=4, valid=1, saved=1")
        self.assertEqual(self.accel.read_text().splitlines()[1:], ["123,1,2,3"])

    def test_two_connections_per_sensor_share_one_recorder(self):
        first = packet(">Qfh", 123, -5.5, 990)
        second = packet(">Qfh", 123, -5.5, 991)
        accel = packet(">Qiii", 456, -10, 20, -30)
        with (
            sensor(lambda: [first, bytes(14) + b"x", second]) as port1,
            sensor(lambda: [accel]) as port2,
        ):
            self.run_local({5123: port1, 5124: port2}, "--connections", "2")
        self.assertEqual(self.code, 0)
        self.assertEqual(self.log, "")
        self.assertEqual(
            self.lines,
            [
                "server1: received=6, valid=4, saved=2",
                "server2: received=2, valid=2, saved=1",
            ],
        )
        self.assertEqual(
            self.temperature.read_text().splitlines(),
            [
                "timestamp_us,temperature,pressure",
                "123,-5.5,990",
                "123,-5.5,991",
            ],
        )
        self.assertEqual(
            self.accel.read_text().splitlines(),
            [
                "timestamp_us,x,y,z",
                "456,-10,20,-30",
            ],
        )

    def test_disconnected_mid_packet_and_other_server_stalled(self):
        first = packet(">Qiii", 1, 2, 3, 4)
        last = packet(">Qiii", 2, 5, 6, 7)
        sessions = iter([[first, last[:8], None], [first, last]])
        with sensor(list) as port1, sensor(lambda: next(sessions)) as port2:
            start = time.monotonic()
            self.run_local({5123: port1, 5124: port2})
            self.assertLess(time.monotonic() - start, 1.5)
        self.assertEqual(
            self.lines,
            [
                "server1: received=0, valid=0, saved=0",
                "server2: received=3, valid=3, saved=2",
            ],
        )
        self.assertEqual(self.accel.read_text().splitlines()[1:], ["1,2,3,4", "2,5,6,7"])

    def test_unavailable_servers(self):
        self.run_local({}, "--duration", "0.05")
        self.assertEqual(
            self.temperature.read_text().splitlines(), ["timestamp_us,temperature,pressure"]
        )
        self.assertEqual(self.accel.read_text().splitlines(), ["timestamp_us,x,y,z"])
        self.assertEqual(
            self.lines,
            [
                "server1: received=0, valid=0, saved=0",
                "server2: received=0, valid=0, saved=0",
            ],
        )

    def test_drain_queue_after_deadline(self):
        def send_batch(requester, *args):
            values = (1.5, 1000) if requester.sensor.port == 5123 else (1, 2, 3)
            for timestamp in range(300):
                requester.q.put((timestamp, *values))
                requester.received += 1
                requester.valid += 1

        with patch.object(client.Requester, "__call__", send_batch):
            self.run_local({}, "--duration", "0.001")
        self.assertEqual(self.code, 0)
        self.assertEqual(len(self.temperature.read_text().splitlines()), 301)
        self.assertEqual(self.lines[1], "server2: received=300, valid=300, saved=300")
        self.assertEqual(len(self.accel.read_text().splitlines()), 301)

    def test_identical_nan_packets_are_duplicates(self):
        data = packet(">Qfh", 123, float("nan"), 1010)
        with sensor(lambda: [data, data]) as port:
            self.run_local({5123: port})
        self.assertEqual(self.lines[0], "server1: received=2, valid=2, saved=1")

    def test_signed_zero_and_distinct_nan_payloads(self):
        packets = [
            packet(">QIh", 123, bits, 1001) for bits in (0, 0x80000000, 0x7FC00001, 0x7FC00002)
        ]
        with sensor(lambda: packets) as port:
            self.run_local({5123: port})
        self.assertEqual(self.lines[0], "server1: received=4, valid=4, saved=2")
        self.assertEqual(
            self.temperature.read_text().splitlines()[1:], ["123,0.0,1001", "123,nan,1001"]
        )

    def test_existing_files_are_backed_up_and_synced(self):
        self.accel.write_bytes(b"previous data\n")
        with patch.object(os, "fsync", wraps=os.fsync) as sync:
            self.run_local({}, "--duration", "0.05")
        self.assertEqual(sync.call_count, 2)
        backups = list(Path.cwd().glob("accel.csv.*.bak"))
        self.assertEqual([p.read_bytes() for p in backups], [b"previous data\n"])
        self.assertEqual(self.accel.read_text().splitlines(), ["timestamp_us,x,y,z"])

    def test_failed_flush_is_not_counted_as_saved(self):
        output = io.StringIO()
        recorder = collector.Collector(protocol.TEMP_PRESSURE)
        recorder.q.put((1, 0.5, 1000))
        recorder.q.put(None)
        with (
            patch.object(Path, "open", return_value=output),
            patch.object(output, "flush", side_effect=[None, OSError("no space")]),
            redirect_stderr(io.StringIO()) as stderr,
        ):
            recorder.write_csv()
        self.assertIn("no space", stderr.getvalue())
        self.assertEqual(recorder.saved, 0)
        self.assertTrue(recorder.stop.is_set())

    def test_write_error_does_not_block_other_sensor(self):
        self.temperature.mkdir()
        with sensor(lambda: [packet(">Qiii", 1, 2, 3, 4)]) as port:
            self.run_local({5124: port})
        self.assertEqual(self.code, 1)
        self.assertIn("temp_pressure.csv", self.log)
        self.assertEqual(self.lines[1], "server2: received=1, valid=1, saved=1")

    def test_verbose_includes_connection_and_partial_response(self):
        data = packet(">Qiii", 203, 1, 2, 3)
        with sensor(lambda: [data, bytes(20) + b"x", data[:6]]) as port:
            self.run_local(
                {5124: port},
                "--duration",
                "0.5",
                "--host",
                "127.0.0.1",
                "--timeout",
                "0.25",
                "--verbose",
            )
        self.assertEqual(len(self.lines), 2)
        self.assertIn("server2-1 127.0.0.1:5124", self.log)
        self.assertIn("AUTH", self.log)
        self.assertIn("контрольная сумма", self.log)
        self.assertIn("GET TimeoutError", self.log)
        self.assertIn("6/21", self.log)
