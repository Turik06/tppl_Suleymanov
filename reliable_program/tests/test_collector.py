import io
import os
import socket
import struct
import time
import unittest
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from pathlib import Path
from socketserver import ThreadingTCPServer
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

from . import main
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

    def run_local(self, ports, duration=0.4, connections=1):
        connect = socket.create_connection

        def connect_local(address, timeout):
            host, port = address
            if host != "127.0.0.1" or port not in ports:
                raise ConnectionRefusedError
            return connect((host, ports[port]), timeout=timeout)

        with (
            patch.object(main, "HOSTS", ("primary", "127.0.0.1")),
            patch.object(main, "CONNECTIONS", connections),
            patch.object(socket, "create_connection", side_effect=connect_local) as calls,
            redirect_stdout(io.StringIO()) as stdout,
            redirect_stderr(io.StringIO()) as stderr,
        ):
            self.code = main.main(["--duration", str(duration)])
        self.lines = stdout.getvalue().splitlines()
        self.log = stderr.getvalue()
        self.calls = [call.args[0] for call in calls.call_args_list]

    def test_fallback_after_refused_connection(self):
        with sensor(lambda: [packet(">Qiii", 123, 1, 2, 3)]) as port:
            self.run_local({5124: port})
        self.assertEqual([host for host, p in self.calls if p == 5124], ["primary", "127.0.0.1"])
        self.assertEqual(self.lines[1], "server2: received=1, valid=1, saved=1")

    def test_reconnect_after_first_bad_checksum(self):
        damaged = bytes(20) + b"x"
        sessions = iter([[damaged], [packet(">Qiii", 123, 1, 2, 3)]])
        with sensor(lambda: next(sessions)) as port:
            self.run_local({5124: port})
        self.assertEqual(
            [h for h, p in self.calls if p == 5124], ["primary", "127.0.0.1", "127.0.0.1"]
        )
        self.assertEqual(self.lines[1], "server2: received=2, valid=1, saved=1")
        self.assertIn("accel.csv: valid/received = 50.0%, ниже 60%", self.log)
        self.assertEqual(self.accel.read_text().splitlines()[1:], ["123,1,2,3"])

    def test_reconnect_preserves_previous_measurements(self):
        bad = bytes(14) + b"x"
        first = packet(">Qfh", 1, 20.5, 1000)
        last = packet(">Qfh", 2, 21.5, 1001)
        sessions = iter([[first, bad], [bad], [first, last]])
        with sensor(lambda: next(sessions)) as port:
            self.run_local({5123: port})
        self.assertEqual(self.lines[0], "server1: received=5, valid=3, saved=2")
        self.assertEqual(self.log, "")
        self.assertEqual(
            self.temperature.read_text().splitlines()[1:], ["1,20.5,1000", "2,21.5,1001"]
        )

    def test_two_connections_per_sensor_share_one_recorder(self):
        first = packet(">Qfh", 123, -5.5, 990)
        second = packet(">Qfh", 123, -5.5, 991)
        accel = packet(">Qiii", 456, -10, 20, -30)
        with (
            sensor(lambda: [first, second]) as port1,
            sensor(lambda: [accel]) as port2,
        ):
            self.run_local({5123: port1, 5124: port2}, connections=2)
        self.assertEqual(self.code, 0)
        self.assertEqual(self.log, "")
        self.assertEqual(
            self.lines,
            [
                "server1: received=4, valid=4, saved=2",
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
        self.run_local({}, duration=0.05)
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
        def send_batch(port, size, deadline, queue):
            for timestamp in range(300):
                if port == 5123:
                    queue.put(struct.pack(">Qfh", timestamp, 1.5, 1000))
                else:
                    queue.put(struct.pack(">Qiii", timestamp, 1, 2, 3))
            queue.put(None)

        with patch.object(main, "request", send_batch):
            self.run_local({}, duration=0.001)
        self.assertEqual(self.code, 0)
        self.assertEqual(len(self.temperature.read_text().splitlines()), 301)
        self.assertEqual(self.lines[1], "server2: received=300, valid=300, saved=300")
        self.assertEqual(len(self.accel.read_text().splitlines()), 301)

    def test_nonfinite_temperature_and_invalid_pressure(self):
        packets = [
            packet(">Qfh", 1, float("nan"), 1010),
            packet(">Qfh", 2, float("inf"), 1010),
            packet(">Qfh", 3, float("-inf"), 1010),
            packet(">Qfh", 4, 999.99, -500),
            packet(">Qfh", 5, 20.0, 0),
            packet(">Qfh", 6, 21.5, 1001),
        ]
        with sensor(lambda: packets) as port:
            self.run_local({5123: port})
        self.assertEqual(self.lines[0], "server1: received=6, valid=6, saved=1")
        self.assertEqual(self.temperature.read_text().splitlines()[1:], ["6,21.5,1001"])

    def test_filtered_and_duplicate_packets_still_count_as_valid(self):
        packets = [packet(">Qfh", t, 20.0, 1001) for t in (1, 2, 3, 3)]
        packets.append(packet(">Qfh", 4, 999.99, -500))
        with sensor(lambda: packets) as port:
            self.run_local({5123: port})
        self.assertEqual(self.lines[0], "server1: received=5, valid=5, saved=3")
        self.assertEqual(self.log, "")

    def test_outliers_are_removed_and_target_uses_valid_packets(self):
        def send_batch(port, size, deadline, queue):
            if port == 5124:
                for timestamp in range(60):
                    x = 1 if timestamp < 50 else 1000
                    queue.put(struct.pack(">Qiii", timestamp, x, 0, 1))
                for _ in range(40):
                    queue.put(b"")
            queue.put(None)

        with patch.object(main, "request", send_batch):
            self.run_local({})
        self.assertEqual(self.code, 0)
        self.assertEqual(self.lines[1], "server2: received=100, valid=60, saved=50")
        self.assertEqual(self.log, "accel.csv: удалено строк с выбросами: 10\n")
        self.assertEqual(
            self.accel.read_text().splitlines(),
            ["timestamp_us,x,y,z", *(f"{timestamp},1,0,1" for timestamp in range(50))],
        )

    def test_timestamp_outlier_is_removed_from_four_rows(self):
        packets = [packet(">Qiii", t, 1, 2, 3) for t in (1, 2, 3, 100)]
        with sensor(lambda: packets) as port:
            self.run_local({5124: port})
        self.assertEqual(self.lines[1], "server2: received=4, valid=4, saved=3")
        self.assertEqual(
            self.accel.read_text().splitlines(),
            ["timestamp_us,x,y,z", "1,1,2,3", "2,1,2,3", "3,1,2,3"],
        )

    def test_failed_cleanup_keeps_original_csv_and_saved_count(self):
        def send_batch(port, size, deadline, queue):
            if port == 5124:
                for timestamp in range(20):
                    x = 1 if timestamp < 19 else 1000
                    queue.put(struct.pack(">Qiii", timestamp, x, 0, 1))
            queue.put(None)

        with (
            patch.object(main, "request", send_batch),
            patch.object(Path, "replace", side_effect=OSError("replace failed")),
        ):
            self.run_local({})
        self.assertEqual(self.code, 1)
        self.assertEqual(self.lines[1], "server2: received=20, valid=20, saved=20")
        self.assertIn("ошибка очистки CSV: replace failed", self.log)
        self.assertEqual(self.accel.read_text().splitlines()[-1], "19,1000,0,1")
        self.assertEqual(list(Path.cwd().glob("*.tmp")), [])

    def test_signed_zero_duplicates_and_distinct_nan_payloads(self):
        packets = [
            packet(">QIh", 123, bits, 1001) for bits in (0, 0x80000000, 0x7FC00001, 0x7FC00002)
        ]
        with sensor(lambda: packets) as port:
            self.run_local({5123: port})
        self.assertEqual(self.lines[0], "server1: received=4, valid=4, saved=1")
        self.assertEqual(
            self.temperature.read_text().splitlines()[1:], ["123,0.0,1001"]
        )

    def test_existing_files_are_backed_up(self):
        self.accel.write_bytes(b"previous data\n")
        self.run_local({}, duration=0.05)
        backups = list(Path.cwd().glob("accel.csv.*.bak"))
        self.assertEqual([p.read_bytes() for p in backups], [b"previous data\n"])
        self.assertEqual(self.accel.read_text().splitlines(), ["timestamp_us,x,y,z"])

    def test_write_error_does_not_block_other_sensor(self):
        self.temperature.mkdir()
        with sensor(lambda: [packet(">Qiii", 1, 2, 3, 4)]) as port:
            self.run_local({5124: port})
        self.assertEqual(self.code, 1)
        self.assertIn("temp_pressure.csv", self.log)
        self.assertEqual(self.lines[1], "server2: received=1, valid=1, saved=1")

    def test_oversized_and_corrupted_packets(self):
        data = packet(">Qiii", 2**53 + 1, -(2**31), 0, 2**31 - 1)
        damaged = bytearray(data)
        damaged[8] ^= 1
        sessions = iter([[data + bytes(5)], [damaged], [data]])
        with sensor(lambda: next(sessions)) as port:
            self.run_local({5124: port})
        self.assertEqual(self.lines[1], "server2: received=3, valid=1, saved=1")
        self.assertEqual(
            self.accel.read_text().splitlines()[1:], ["9007199254740993,-2147483648,0,2147483647"]
        )
