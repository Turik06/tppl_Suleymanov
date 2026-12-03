from dataclasses import replace
import unittest

from pascal.interpreter import ExecutionError, evaluate, execute
from pascal.parser import Parser


class InterpreterTests(unittest.TestCase):
    def test_unknown_binary_operator_does_not_fall_through_to_division(self):
        assignment, = Parser("BEGIN x := 2 + 1 END.").parse().statements
        expression = assignment.value
        invalid = replace(expression, op=replace(expression.op, value="%"))
        with self.assertRaisesRegex(ExecutionError, "invalid operator"):
            evaluate(invalid, [])

    def test_numeric_values_and_types(self):
        program = Parser("""BEGIN
          x := 2 + 3 * (2 + 3);
          y := 2 / 2 - 2 + 3 * ((1 + 1) + (1 + 1));
          a := -7 / 2;
          b := +3 * -2;
          c := 1.5 * 2;
          d := 10 - 2 - 3;
          e := 12 / 3 / 2;
        END.""").parse()
        result = execute(program)
        expected = {"x": 17, "y": 11.0, "a": -3.5, "b": -6, "c": 3.0, "d": 5, "e": 2.0}
        self.assertEqual(result, expected)
        for name, value in expected.items():
            with self.subTest(name=name):
                self.assertIs(type(result[name]), type(value))

    def test_nested_blocks_update_visible_names(self):
        program = Parser("""BEGIN
          x := 1;
          BEGIN
            y := 10;
            BEGIN
              y := y + x;
              x := x + y
            END;
            X := 100
          END;
          X := x + 1
        END.""").parse()
        self.assertEqual(execute(program), {"x": 12, "X": 13})

    def test_empty_program_and_independent_runs(self):
        program = Parser("BEGIN x := 1 END.").parse()
        result = execute(program)
        result["x"] = 2
        self.assertEqual(execute(program), {"x": 1})
        self.assertEqual(execute(Parser("BEGIN ; ; END.").parse()), {})

    def test_undefined_variable_position(self):
        cases = [
            ("BEGIN\n  x := y + 1\nEND.", (2, 8)),
            ("BEGIN BEGIN y := 10 END; x := y END.", (1, 31)),
            ("BEGIN x := x + 1 END.", (1, 12)),
        ]
        for code, position in cases:
            with self.subTest(code=code):
                with self.assertRaises(ExecutionError) as caught:
                    execute(Parser(code).parse())
                error = caught.exception
                self.assertIn("undefined variable", str(error))
                self.assertEqual((error.line, error.column), position)

    def test_division_by_zero_points_to_start_of_divisor(self):
        for divisor in ("0", "0.0", "(2 - 2)"):
            with self.subTest(divisor=divisor):
                program = Parser(f"BEGIN\n  x := 1 / {divisor}\nEND.").parse()
                with self.assertRaises(ExecutionError) as caught:
                    execute(program)
                error = caught.exception
                self.assertEqual(str(error), "division by zero")
                self.assertEqual((error.line, error.column), (2, 12))
