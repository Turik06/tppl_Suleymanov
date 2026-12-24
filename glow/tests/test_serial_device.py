import os
import pty
import select
import sys
import termios
import unittest
from functools import partial
from unittest.mock import call, patch

from interpreter.device import SerialDevice, run_device
from interpreter.errors import DeviceError, SemanticErrors
from interpreter.parser import Parser


class SerialDeviceTests(unittest.TestCase):
    def setUp(self):
        self.master, self.slave = pty.openpty()
        self.addCleanup(os.close, self.master)
        self.addCleanup(os.close, self.slave)
        self.port = os.ttyname(self.slave)
        self.open_device = partial(SerialDevice, self.port, startup_wait=0.05)

    def test_ready_and_two_frames_on_one_connection(self):
        original = termios.tcgetattr(self.slave)
        os.write(self.master, b"READY\n")
        with self.open_device() as device:
            settings = termios.tcgetattr(self.slave)
            self.assertEqual(settings[4:6], [termios.B115200, termios.B115200])
            self.assertFalse(settings[3] & (termios.ICANON | termios.ECHO))
            termios.tcflush(self.master, termios.TCIFLUSH)
            for color in ("FF0000", "00FF00"):
                frame = "F" + color * 8 + "\n"
                os.write(self.master, b"OK\r\n")
                device.send_frame(frame)
                self.assertTrue(select.select([self.master], [], [], 1)[0])
                self.assertEqual(os.read(self.master, 100), frame.encode("ascii"))
        self.assertEqual(termios.tcgetattr(self.slave), original)

    def test_reconnect_and_late_ready(self):
        for reply in (b"OK\n", b"READY\nOK\n"):
            with (
                self.subTest(reply=reply),
                self.open_device(timeout=0.05) as device,
                patch.object(device, "_write_frame", wraps=device._write_frame) as write,
            ):
                os.write(self.master, reply)
                frame = "F" + "000000" * 8 + "\n"
                device.send_frame(frame)
                write.assert_called_once_with(frame)

    def test_configures_baud_and_8n1_without_startup_wait(self):
        for rate in (9600, 19200, 38400, 57600, 115200):
            with (
                self.subTest(rate=rate),
                patch("interpreter.device.select.select") as select_port,
                self.open_device(baudrate=rate, startup_wait=0) as device,
            ):
                select_port.assert_not_called()
                self.assertEqual(device.timeout, 2.0)
                settings = termios.tcgetattr(self.slave)
                self.assertEqual(settings[4:6], [getattr(termios, f"B{rate}")] * 2)
                self.assertEqual(settings[2] & termios.CSIZE, termios.CS8)
                self.assertFalse(settings[2] & (termios.CSTOPB | termios.PARENB | termios.CRTSCTS))

    def test_invalid_settings_fail_before_open(self):
        for options in ({"baudrate": 115}, {"startup_wait": -1}, {"startup_wait": float("nan")}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.open_device(**options)

    def test_startup_waits_for_quiet_after_last_chunk(self):
        readable = ([self.slave], [], [])
        idle = ([], [], [])
        with (
            patch("interpreter.device.select.select", side_effect=[idle, readable, readable, idle]) as poll,
            patch("interpreter.device.os.read", side_effect=[b"READY\r\n", b"booted\n"]) as read,
            SerialDevice(self.port),
        ):
            self.assertEqual(read.call_count, 2)
            self.assertEqual([c.args[3] for c in poll.call_args_list], [0.2] * 4)

    def test_disconnect_during_startup_restores_settings(self):
        original = termios.tcgetattr(self.slave)
        with (
            patch("interpreter.device.select.select", return_value=([self.slave], [], [])),
            patch("interpreter.device.os.read", return_value=b""),
            self.assertRaises(ConnectionError),
            self.open_device(),
        ):
            self.fail("Ожидалось отключение устройства")
        self.assertEqual(termios.tcgetattr(self.slave), original)

    def test_retries_first_frame_once_after_late_ready_without_ack(self):
        frame = "F" + "FF0000" * 8 + "\n"
        with (
            self.open_device(startup_wait=0, timeout=0.05) as device,
            patch.object(device, "_write_frame", wraps=device._write_frame) as write,
        ):
            with patch.object(device, "_read_response", side_effect=[b"READY", TimeoutError(), b"OK"]):
                device.send_frame(frame)
            self.assertEqual(write.call_args_list, [call(frame), call(frame)])
            write.reset_mock()
            os.write(self.master, b"READY\n")
            with self.assertRaisesRegex(TimeoutError, "115200"):
                device.send_frame(frame)
            write.assert_called_once_with(frame)

    def test_no_retry_on_silence_or_rejection(self):
        frame = "F" + "FF0000" * 8 + "\n"
        for reply, error in ((b"", TimeoutError), (b"READY\nERR\n", DeviceError)):
            with (
                self.subTest(reply=reply),
                self.open_device(startup_wait=0, timeout=0.05) as device,
                patch.object(device, "_write_frame", wraps=device._write_frame) as write,
            ):
                os.write(self.master, reply)
                with self.assertRaises(error):
                    device.send_frame(frame)
                write.assert_called_once_with(frame)

    def test_port_access_denied(self):
        with (
            patch("interpreter.device.os.open", side_effect=PermissionError),
            self.assertRaisesRegex(DeviceError, "Нет прав"),
            self.open_device(),
        ):
            self.fail("Ожидалась ошибка доступа")

    def test_response_errors_restore_port_settings(self):
        original = termios.tcgetattr(self.slave)
        for reply, message in ((b"ERR\n", "ERR"), (b"WHAT\n", "WHAT")):
            with (
                self.subTest(reply=reply),
                self.assertRaisesRegex(DeviceError, message),
                self.open_device(timeout=0.05) as device,
            ):
                os.write(self.master, reply)
                device.send_frame("F000000\n")
            self.assertEqual(termios.tcgetattr(self.slave), original)

    def test_incomplete_reply_times_out(self):
        for reply in (b"O", b"OKjunk"):
            with self.subTest(reply=reply), self.open_device(timeout=0.05) as device:
                os.write(self.master, reply)
                with self.assertRaises(TimeoutError):
                    device.send_frame("F000000\n")

    def test_reply_without_newline(self):
        with self.open_device(timeout=0.05) as device:
            for reply in (b"OK", b"OK\r"):
                os.write(self.master, reply)
                device.send_frame("F000000\n")
            os.write(self.master, b"ERR")
            with self.assertRaisesRegex(DeviceError, "ERR"):
                device.send_frame("F000000\n")

    def test_startup_discards_noise(self):
        original = termios.tcgetattr(self.slave)
        for greeting in (b"BOOT\nREADY\nnoise\n", b"BOOT\nREADY", b"noise"):
            with self.subTest(greeting=greeting):
                os.write(self.master, greeting)
                with self.open_device(timeout=0.05) as device:
                    os.write(self.master, b"OK\n")
                    device.send_frame("F000000\n")
                self.assertEqual(termios.tcgetattr(self.slave), original)

    def test_missing_port_and_non_serial_file(self):
        for port in ("/dev/null/missing", "/dev/null"):
            with self.subTest(port=port), self.assertRaises(OSError), SerialDevice(port):
                self.fail("Ожидалась ошибка открытия порта")

    def test_partial_writes_send_whole_frame(self):
        with self.open_device(timeout=0.05) as device:
            os.write(self.master, b"OK\n")
            with patch("interpreter.device.os.write", side_effect=[3, 5]) as write:
                device.send_frame("F010203\n")
        self.assertEqual(write.call_args_list[0].args[1], b"F010203\n")
        self.assertEqual(write.call_args_list[1].args[1], b"0203\n")

    def test_closed_port_cannot_be_used(self):
        with self.open_device(timeout=0.05) as device:
            device.close()
        with self.assertRaisesRegex(DeviceError, "закрыт"):
            device.send_frame("F010203\n")

    def test_blocked_write_times_out(self):
        with (
            self.open_device(timeout=0.05) as device,
            patch("interpreter.device.select.select", return_value=([], [], [])),
            self.assertRaisesRegex(TimeoutError, "отправки"),
        ):
            device.send_frame("F010203\n")

    def test_disconnection_during_write_or_read(self):
        with self.open_device(timeout=0.05) as device:
            with patch("interpreter.device.os.write", return_value=0), self.assertRaises(ConnectionError):
                device.send_frame("F010203\n")
            os.write(self.master, b"OK\n")
            with patch("interpreter.device.os.read", return_value=b""), self.assertRaises(ConnectionError):
                device.send_frame("F010203\n")


class RunDeviceTests(unittest.TestCase):
    def test_invalid_program_and_capacity_fail_before_opening_port(self):
        with patch("interpreter.device.SerialDevice") as serial:
            with self.assertRaises(SemanticErrors):
                run_device(Parser("leds 1; on 0; repeat 0 { off 1; }").parse(), "port")
            with self.assertRaises(SemanticErrors) as caught:
                run_device(Parser("leds 9;\nset 10 brightness 123%;").parse(), "port")
            self.assertEqual([(e.line, e.column) for e in caught.exception.errors], [(2, 5), (2, 19)])
            with self.assertRaisesRegex(ValueError, "размер кадра"):
                run_device(Parser("leds 1;").parse(), "port", sys.maxsize)
            with self.assertRaisesRegex(ValueError, "9.*8"):
                run_device(Parser("leds 9;").parse(), "port")
            serial.assert_not_called()

    def test_wait_starts_at_last_frame_and_includes_trailing_wait(self):
        program = Parser("""leds 1;
set all color #FF0000;
on 0;
wait 500ms;
off 0;
wait 1s;
""").parse()
        with patch("interpreter.device.SerialDevice") as serial, patch("interpreter.device.time") as clock:
            device = serial.return_value.__enter__.return_value
            clock.monotonic.return_value = 10.0

            def advance(seconds):
                clock.monotonic.return_value += seconds

            clock.sleep.side_effect = advance
            device.send_frame.side_effect = lambda frame: advance(0.0625)
            elapsed = run_device(program, "port", device_leds=2)
            self.assertEqual(elapsed, 1500)
            self.assertEqual(device.send_frame.call_args_list, [
                call("F000000000000\n"), call("F000000000000\n"),
                call("FFF0000000000\n"), call("F000000000000\n"),
            ])
            self.assertEqual(clock.sleep.call_args_list, [call(0.4375), call(0.9375)])
            self.assertEqual(clock.monotonic.return_value, 11.625)
            serial.return_value.__exit__.assert_called_once()

    def test_slow_reply_and_consecutive_waits(self):
        program = Parser("leds 1; wait 0ms; wait 125ms; wait 375ms; on 0;").parse()
        with patch("interpreter.device.SerialDevice") as serial, patch("interpreter.device.time") as clock:
            clock.monotonic.side_effect = [1.0, 1.25, 1.25, 1.5]
            self.assertEqual(run_device(program, "port"), 500)
            clock.sleep.assert_called_once_with(0.25)
            self.assertEqual(serial.return_value.__enter__.return_value.send_frame.call_count, 2)

    def test_error_stops_execution_and_closes_port(self):
        program = Parser("leds 1; on 0; wait 1s; off 0;").parse()
        with patch("interpreter.device.SerialDevice") as serial, patch("interpreter.device.time") as clock:
            clock.monotonic.return_value = 1.0
            device = serial.return_value.__enter__.return_value
            device.send_frame.side_effect = DeviceError("ERR")
            with self.assertRaises(DeviceError):
                run_device(program, "port")
            device.send_frame.assert_called_once()
            serial.return_value.__exit__.assert_called_once()
            clock.sleep.assert_not_called()
