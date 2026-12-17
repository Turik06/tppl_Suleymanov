import unittest

from interpreter.errors import SemanticError
from interpreter.parser import Parser
from interpreter.semantic import MAX_WAIT_MS, validate


class SemanticTests(unittest.TestCase):
    def test_valid_boundaries_and_all_targets(self):
        source = """leds 9;
set 0 brightness 0%;
set all brightness 100%;
set 8 color #FF0000;
on 8;
off all;
wait 0ms;
wait 3600000ms;
wait 3600s;
repeat 0 {
    on all;
}
"""
        self.assertEqual(validate(Parser(source).parse()), [])

    def test_led_count_must_be_positive(self):
        errors = validate(Parser("leds 0;\nset all brightness 120%;").parse())
        self.assertEqual([(error.line, error.column) for error in errors], [(1, 6), (2, 20)])
        self.assertIn("количество светодиодов должно быть положительным", str(errors[0]))
        self.assertIn("120%", str(errors[1]))

    def test_reports_both_errors_in_one_statement(self):
        program = Parser("leds 3;\nset 5 brightness 150%;").parse()
        errors = validate(program)
        self.assertTrue(all(isinstance(error, SemanticError) for error in errors))
        self.assertEqual([str(error) for error in errors], [
            "2:5: семантическая ошибка: индекс светодиода 5 вне диапазона 0..2",
            "2:18: семантическая ошибка: яркость 150% вне диапазона 0-100%",
        ])

    def test_checks_targets_for_each_command(self):
        for command, column in (("on 9;", 4), ("off 9;", 5), ("set 9 color #00FF00;", 5)):
            with self.subTest(command=command):
                error, = validate(Parser(f"leds 9;\n{command}").parse())
                self.assertEqual((error.line, error.column), (2, column))
                self.assertIn("индекс светодиода 9 вне диапазона 0..8", str(error))

    def test_checks_wait_limit_in_milliseconds_and_seconds(self):
        for duration in ("3600001ms", "3601s"):
            with self.subTest(duration=duration):
                error, = validate(Parser(f"leds 1;\nwait {duration};").parse())
                self.assertEqual((error.line, error.column), (2, 6))
                self.assertIn(f"длительность {duration} превышает предел {MAX_WAIT_MS} мс", str(error))

    def test_checks_nested_repeat_zero_and_continues_after_block(self):
        source = """leds 1;
repeat 0 {
    repeat 5 {
        off 1;
        wait 3601s;
    }
}
set all brightness 101%;
"""
        errors = validate(Parser(source).parse())
        self.assertEqual([(error.line, error.column) for error in errors], [
            (4, 13), (5, 14), (8, 20),
        ])

    def test_leading_zeros_are_decimal(self):
        program = Parser("leds 009; on 008; wait 001ms;").parse()
        self.assertEqual(validate(program), [])
