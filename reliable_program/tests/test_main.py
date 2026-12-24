import io
import os
import signal
import subprocess
import sys
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from . import main


class MainTests(unittest.TestCase):
    def test_terminal_progress_keeps_stdout_for_summary(self):
        def collect(collectors, args, progress):
            collectors[0].saved = 5
            collectors[1].saved = 8
            progress(1, collectors)

        with (
            redirect_stderr(io.StringIO()) as terminal,
            patch.object(terminal, "isatty", return_value=True),
            redirect_stdout(io.StringIO()) as summary,
            patch.object(main, "collect", collect),
        ):
            self.assertEqual(main.main([]), 0)
        self.assertIn("server1=5", terminal.getvalue())
        self.assertIn("server2=8", terminal.getvalue())
        self.assertEqual(len(summary.getvalue().splitlines()), 2)
        self.assertNotIn("Сохранено", summary.getvalue())

    def test_invalid_options(self):
        bad_seconds = ("0", "-1", "nan", "inf", "abc")
        options = {
            "--duration": bad_seconds,
            "--timeout": bad_seconds,
            "--connections": ("0", "5", "1.5"),
            "--host": ("", "300.1.2.3"),
        }
        for option, values in options.items():
            for value in values:
                with (
                    self.subTest(option=option, value=value),
                    redirect_stderr(io.StringIO()),
                    self.assertRaises(SystemExit) as error,
                ):
                    main.main([option, value])
                self.assertEqual(error.exception.code, 2)

    @unittest.skipUnless(os.name == "posix", "Остановка дочернего процесса сигналом SIGINT")
    def test_ctrl_c_prints_summary_and_flushes_both_files(self):
        script = Path(main.__file__).resolve()
        with TemporaryDirectory() as directory:
            root = Path(directory)
            paths = [root / "temp_pressure.csv", root / "accel.csv"]
            command = [
                sys.executable,
                str(script),
                "--host",
                "127.0.0.1",
                "--connections",
                "1",
                "--timeout",
                "0.25",
                "--verbose",
            ]
            with subprocess.Popen(
                command, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
            ) as process:
                try:
                    end = time.monotonic() + 3
                    while not all(path.exists() and path.stat().st_size for path in paths):
                        if time.monotonic() >= end or process.poll() is not None:
                            self.fail("Программа не создала CSV")
                        time.sleep(0.01)
                    process.send_signal(signal.SIGINT)
                    stdout, stderr = process.communicate(timeout=3)
                finally:
                    if process.poll() is None:
                        process.kill()
            self.assertEqual(process.returncode, 0, stderr)
            self.assertEqual(len(stdout.splitlines()), 2)
            for i, path in enumerate(paths, 1):
                saved = len(path.read_text().splitlines()) - 1
                self.assertRegex(
                    stdout.splitlines()[i - 1],
                    rf"^server{i}: received=\d+, valid=\d+, saved={saved}$",
                )
            self.assertNotIn("Traceback", stderr)


if __name__ == "__main__":
    unittest.main()
