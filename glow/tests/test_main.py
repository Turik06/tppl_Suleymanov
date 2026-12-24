import runpy
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from interpreter.errors import DeviceError
from interpreter.parser import Parser
from main import main

GLOW_DIR = Path(__file__).resolve().parents[1]


class MainTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "пример программы.glow"

    def run_main(self, *args):
        stdout, stderr = StringIO(), StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            try:
                code = main(list(args))
            except SystemExit as error:
                code = error.code
        return code, stdout.getvalue(), stderr.getvalue()

    def test_script_runs_simulation_by_default(self):
        self.path.write_text("leds 1; // начало\nwait 1s; on 0;", encoding="utf-8")
        result = subprocess.run(
            [sys.executable, "-B", "main.py", str(self.path)],
            cwd=GLOW_DIR,
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertEqual(result.stdout, (
            "0ms: LED 0 off, color #000000, brightness 100%\n"
            "1000ms: LED 0 on, color #000000, brightness 100%\n"
            "Время завершения программы: 1000 ms\n"
        ))

    def test_script_exits_with_code_one_for_missing_file(self):
        stdout, stderr = StringIO(), StringIO()
        with (
            patch.object(sys, "argv", ["main.py", str(self.path)]),
            redirect_stdout(stdout),
            redirect_stderr(stderr),
            self.assertRaises(SystemExit) as caught,
        ):
            runpy.run_path(str(GLOW_DIR / "main.py"), run_name="__main__")
        self.assertEqual(caught.exception.code, 1)
        self.assertEqual(stdout.getvalue(), "")
        self.assertIn(str(self.path), stderr.getvalue())

    def test_directory_and_invalid_utf8(self):
        code, stdout, stderr = self.run_main(str(self.path.parent))
        self.assertEqual((code, stdout), (1, ""))
        self.assertIn(str(self.path.parent), stderr)
        self.path.write_bytes(b"\xff")
        code, stdout, stderr = self.run_main(str(self.path))
        self.assertEqual((code, stdout), (1, ""))
        self.assertIn(str(self.path), stderr)
        self.assertIn("utf-8", stderr.lower())

    def test_lexical_and_syntax_errors_include_positions(self):
        for command, message in (
            ("@", f"{self.path}:2:1: лексическая ошибка: недопустимый символ '@'"),
            ("on 0", f"{self.path}:2:5: синтаксическая ошибка: ожидается ';'"),
        ):
            with self.subTest(command=command):
                self.path.write_text("leds 1;\n" + command, encoding="utf-8")
                code, stdout, stderr = self.run_main(str(self.path))
                self.assertEqual((code, stdout), (1, ""))
                self.assertIn(message, stderr)

    def test_semantic_errors_are_printed_together_before_execution(self):
        self.path.write_text("leds 3;\nset 5 brightness 150%;", encoding="utf-8")
        self.assertEqual(self.run_main(str(self.path)), (1, "", (
            f"{self.path}:2:5: семантическая ошибка: индекс светодиода 5 вне диапазона 0..2\n"
            f"{self.path}:2:18: семантическая ошибка: яркость 150% вне диапазона 0-100%\n"
        )))

    def test_deep_repeat_reports_a_source_position(self):
        self.path.write_text("leds 1;\n" + "repeat 1 {\n" * 400 + "}" * 400, encoding="utf-8")
        code, stdout, stderr = self.run_main(str(self.path))
        self.assertEqual((code, stdout), (1, ""))
        self.assertTrue(stderr.startswith(f"{self.path}:"))
        self.assertIn("синтаксическая ошибка: слишком глубокая вложенность repeat", stderr)

    def test_integer_too_long_is_rejected_before_execution(self):
        limit = getattr(sys, "get_int_max_str_digits", lambda: 0)()
        if not limit:
            self.skipTest("Ограничение длины int отключено")
        for source in ("leds %s;", "leds 1; on 0; repeat 0 { repeat %s {} }"):
            self.path.write_text(source % ("9" * (limit + 1)), encoding="utf-8")
            code, stdout, stderr = self.run_main(str(self.path), "--port", "missing")
            self.assertEqual((code, stdout), (1, ""))
            self.assertIn(f"{self.path}:1:{source.index('%') + 1}:", stderr)
            self.assertIn("слишком длинное целое число", stderr)

    def test_help(self):
        code, stdout, stderr = self.run_main("--help")
        self.assertEqual((code, stderr), (0, ""))
        for option in ("--port", "--device", "--baud", "--startup-wait", "--device-leds", "--simulate"):
            self.assertIn(option, stdout)

    def test_explicit_simulation_matches_default(self):
        self.path.write_text("leds 1; on all;", encoding="utf-8")
        self.assertEqual(self.run_main(str(self.path), "--simulate"), self.run_main(str(self.path)))

    def test_invalid_arguments_exit_with_code_two(self):
        for args in (
            [], ["a.glow", "b.glow"], ["a.glow", "--port"],
            ["a.glow", "--device-leds", "16"],
            ["a.glow", "--baud", "115200"],
            ["a.glow", "--startup-wait", "0"],
            ["a.glow", "--simulate", "--device", "port"],
            ["a.glow", "--device", "port", "--baud", "115"],
            ["a.glow", "--device", "port", "--startup-wait", "-1"],
            ["a.glow", "--port", "port", "--startup-wait", "nan"],
            ["a.glow", "--port", "port", "--startup-wait", "inf"],
            ["a.glow", "--port", "port", "--device-leds", "0"],
            ["a.glow", "--port", "port", "--device-leds", "abc"],
        ):
            with self.subTest(args=args):
                code, stdout, stderr = self.run_main(*args)
                self.assertEqual((code, stdout), (2, ""))
                self.assertTrue(stderr)

    def test_port_selects_device_and_passes_capacity(self):
        source = "leds 1; on all;"
        self.path.write_text(source, encoding="utf-8")
        for options, capacity in (([], 8), (["--device-leds", "16"], 16)):
            with self.subTest(options=options), patch("interpreter.device.run_device") as run_device:
                result = self.run_main(str(self.path), "--port", "/dev/pts/3", *options)
                self.assertEqual(result, (0, "", ""))
                run_device.assert_called_once_with(
                    Parser(source).parse(), "/dev/pts/3", capacity, baudrate=115200, startup_wait=2.0,
                )

    def test_custom_settings_reach_serial_device(self):
        self.path.write_text("leds 1; on all;", encoding="utf-8")
        for flag, wait in (("--device", 3.5), ("--port", 0)):
            with self.subTest(flag=flag), patch("interpreter.device.SerialDevice") as serial:
                result = self.run_main(
                    str(self.path), flag, "/dev/ttyACM0", "--baud", "57600", "--startup-wait", str(wait),
                )
                self.assertEqual(result, (0, "", ""))
                serial.assert_called_once_with("/dev/ttyACM0", baudrate=57600, startup_wait=wait)

    def test_capacity_mismatch_and_missing_port(self):
        port = str(self.path.parent / "missing-port")
        self.path.write_text("leds 9;", encoding="utf-8")
        code, stdout, stderr = self.run_main(str(self.path), "--port", port)
        self.assertEqual((code, stdout), (1, ""))
        self.assertIn("поддерживает 8", stderr)
        code, stdout, stderr = self.run_main(str(self.path), "--port", port, "--device-leds", "9")
        self.assertEqual((code, stdout), (1, ""))
        self.assertIn(port, stderr)

    def test_device_failure_is_reported_on_stderr(self):
        self.path.write_text("leds 1;", encoding="utf-8")
        for error in (DeviceError("ERR"), TimeoutError("таймаут")):
            with self.subTest(error=error), patch("interpreter.device.run_device", side_effect=error):
                code, stdout, stderr = self.run_main(str(self.path), "--port", "port")
                self.assertEqual((code, stdout), (1, ""))
                self.assertIn(str(error), stderr)
