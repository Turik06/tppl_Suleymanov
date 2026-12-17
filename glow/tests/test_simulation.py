import unittest
from io import StringIO

from interpreter.errors import SemanticErrors
from interpreter.parser import Parser
from interpreter.simulation import simulate


class SimulationTests(unittest.TestCase):
    def trace(self, source: str) -> str:
        output = StringIO()
        simulate(Parser(source).parse(), output)
        return output.getvalue()

    def test_trace_from_specification(self):
        source = """leds 1;
set 0 color #FF0000;
on 0;
wait 500ms;
off 0;
"""
        self.assertEqual(self.trace(source), (
            "0ms: LED 0 off, color #000000, brightness 100%\n"
            "0ms: LED 0 off, color #FF0000, brightness 100%\n"
            "0ms: LED 0 on, color #FF0000, brightness 100%\n"
            "500ms: LED 0 off, color #FF0000, brightness 100%\n"
            "Время завершения программы: 500 ms\n"
        ))

    def test_all_and_single_led_print_complete_snapshots_in_index_order(self):
        source = "leds 2; wait 1s; on all; off 0;"
        self.assertEqual(self.trace(source), (
            "0ms: LED 0 off, color #000000, brightness 100%\n"
            "0ms: LED 1 off, color #000000, brightness 100%\n"
            "1000ms: LED 0 on, color #000000, brightness 100%\n"
            "1000ms: LED 1 on, color #000000, brightness 100%\n"
            "1000ms: LED 0 off, color #000000, brightness 100%\n"
            "1000ms: LED 1 on, color #000000, brightness 100%\n"
            "Время завершения программы: 1000 ms\n"
        ))

    def test_trace_shows_configured_rgb_and_brightness(self):
        source = "leds 1; set all color #010aff; set 0 brightness 25%; on 0; off 0;"
        self.assertEqual(self.trace(source).splitlines()[2:5], [
            "0ms: LED 0 off, color #010AFF, brightness 25%",
            "0ms: LED 0 on, color #010AFF, brightness 25%",
            "0ms: LED 0 off, color #010AFF, brightness 25%",
        ])

    def test_trailing_wait_only_changes_completion_time(self):
        source = "leds 1; repeat 2 { wait 250ms; } wait 1s;"
        self.assertEqual(self.trace(source), (
            "0ms: LED 0 off, color #000000, brightness 100%\n"
            "Время завершения программы: 1500 ms\n"
        ))

    def test_semantic_error_leaves_output_empty(self):
        output = StringIO()
        program = Parser("leds 1; on 0; repeat 0 { off 1; }").parse()
        with self.assertRaises(SemanticErrors):
            simulate(program, output)
        self.assertEqual(output.getvalue(), "")
