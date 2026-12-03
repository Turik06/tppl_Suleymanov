import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from pascal.main import main


class MainTests(unittest.TestCase):
    def run_main(self, args):
        stdout, stderr = StringIO(), StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = main(args)
        return code, stdout.getvalue(), stderr.getvalue()

    def test_examples_produce_sorted_json(self):
        cases = [
            ("BEGIN\nEND.\n", "{}"),
            (
                "BEGIN x := 2 + 3 * (2 + 3); y := 2 / 2 - 2 + 3 * ((1 + 1) + (1 + 1)); END.",
                '{"x": 17, "y": 11.0}',
            ),
            (
                "BEGIN y := 2; BEGIN a := 3; a := a; b := 10 + a + 10 * y / 4; c := a - b END;"
                " x := 11; END.",
                '{"x": 11, "y": 2}',
            ),
            ("BEGIN a := -7 / 2; b := +3 * -2; END.", '{"a": -3.5, "b": -6}'),
            (
                "BEGIN a := 1.5; b := a * 2; c := 1 / 4; d := a + 1; e := 4 / 2 END.",
                '{"a": 1.5, "b": 3.0, "c": 0.25, "d": 2.5, "e": 2.0}',
            ),
            ("BEGIN x := 1; BEGIN x := x + 1; y := 10 END; z := x END.", '{"x": 2, "z": 2}'),
        ]
        with TemporaryDirectory() as directory:
            path = Path(directory) / "input.pas"
            for source, output in cases:
                with self.subTest(source=source):
                    path.write_text(source, encoding="utf-8")
                    self.assertEqual(self.run_main([str(path)]), (0, output + "\n", ""))

    def test_source_errors_only_write_to_stderr(self):
        cases = [
            ("BEGIN\n  x := y + 1\nEND.", "2:8: runtime: undefined variable 'y'"),
            ("BEGIN\n  x := 1 / 0\nEND.", "2:12: runtime: division by zero"),
            ("BEGIN\n  x := 1\n  y := 2\nEND.", "3:3: syntax: expected ';'"),
            ("BEGIN\n  x : 1\nEND.", "2:5: lexical: unexpected character ':'"),
            ("BEGIN END\n", "2:1: syntax: expected '.'"),
        ]
        with TemporaryDirectory() as directory:
            path = Path(directory) / "input.pas"
            for source, message in cases:
                with self.subTest(source=source):
                    path.write_text(source, encoding="utf-8")
                    self.assertEqual(self.run_main([str(path)]), (1, "", f"{path}:{message}\n"))

    def test_unavailable_or_invalid_utf8_file(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "file.pas"
            for invalid_file in (path, Path(directory)):
                code, stdout, stderr = self.run_main([str(invalid_file)])
                self.assertEqual((code, stdout), (1, ""))
                self.assertIn(str(invalid_file), stderr)
            path.write_bytes(b"\xff")
            code, stdout, stderr = self.run_main([str(path)])
            self.assertEqual((code, stdout), (1, ""))
            self.assertIn(str(path), stderr)

    def test_nonfinite_values_are_not_written_as_json(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "input.pas"
            path.write_text("BEGIN x := " + "9" * 309 + ".0 END.", encoding="utf-8")
            code, stdout, stderr = self.run_main([str(path)])
            self.assertEqual((code, stdout), (1, ""))
            self.assertIn(": runtime: ", stderr)

    def test_one_argument_is_required(self):
        for args in ([], ["one.pas", "two.pas"]):
            code, stdout, stderr = self.run_main(args)
            self.assertEqual((code, stdout), (1, ""))
            self.assertIn("usage: python main.py", stderr)

    def test_script_can_be_run_from_pascal_directory(self):
        pascal_dir = Path(__file__).resolve().parents[1]
        with TemporaryDirectory() as directory:
            path = Path(directory) / "input program.pas"
            path.write_text("BEGIN x := 5 END.", encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-B", "main.py", str(path)],
                cwd=pascal_dir,
                capture_output=True,
                text=True,
                check=False,
            )
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, '{"x": 5}\n', ""))
