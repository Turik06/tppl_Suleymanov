import sys
import unittest
from unittest.mock import patch

from interpreter.errors import ExecutionError, SemanticErrors
from interpreter.interpreter import LedState, Snapshot, execute
from interpreter.parser import Parser


class InterpreterTests(unittest.TestCase):
    def test_initial_state_and_independent_runs(self):
        program = Parser("leds 9; on 8;").parse()
        first = []
        second = []
        self.assertEqual(execute(program, first.append), 0)
        self.assertEqual(execute(program, second.append), 0)
        self.assertEqual(first, second)
        self.assertEqual(first[0], Snapshot(0, (LedState(),) * 9))
        self.assertEqual(first[1], Snapshot(0, (LedState(),) * 8 + (LedState(is_on=True),)))

    def test_color_and_brightness_survive_off_and_on(self):
        source = """leds 1;
set 0 color #aB00Ff;
set 0 brightness 50%;
on 0;
wait 500ms;
off 0;
wait 1s;
on 0;
"""
        elapsed_ms, snapshots = self.run_program(source)
        color = (171, 0, 255)
        self.assertEqual(elapsed_ms, 1500)
        self.assertEqual(snapshots, [
            Snapshot(0, (LedState(),)),
            Snapshot(0, (LedState(color=color),)),
            Snapshot(0, (LedState(color=color, brightness=50),)),
            Snapshot(0, (LedState(is_on=True, color=color, brightness=50),)),
            Snapshot(500, (LedState(color=color, brightness=50),)),
            Snapshot(1500, (LedState(is_on=True, color=color, brightness=50),)),
        ])

    def test_all_updates_every_led_once_and_preserves_other_properties(self):
        source = """leds 3;
set 1 brightness 25%;
set all color #FF0000;
on all;
off 1;
set all brightness 80%;
off all;
"""
        _, snapshots = self.run_program(source)
        red = (255, 0, 0)
        self.assertEqual(len(snapshots), 7)
        self.assertEqual(snapshots[2].leds, (
            LedState(color=red), LedState(color=red, brightness=25), LedState(color=red),
        ))
        self.assertTrue(all(led.is_on for led in snapshots[3].leds))
        self.assertEqual([led.is_on for led in snapshots[4].leds], [True, False, True])
        self.assertEqual(snapshots[5].leds, (
            LedState(is_on=True, color=red, brightness=80),
            LedState(color=red, brightness=80),
            LedState(is_on=True, color=red, brightness=80),
        ))
        self.assertEqual(snapshots[6].leds, (LedState(color=red, brightness=80),) * 3)

    def test_nested_repeats_share_state_and_zero_skips_its_body(self):
        source = """leds 1;
repeat 2 {
    on 0;
    repeat 2 { wait 250ms; }
    repeat 0 { off 0; wait 1s; }
    off 0;
    wait 100ms;
}
"""
        elapsed_ms, snapshots = self.run_program(source)
        self.assertEqual(elapsed_ms, 1200)
        self.assertEqual([(s.time_ms, s.leds[0].is_on) for s in snapshots], [
            (0, False), (0, True), (500, False), (600, True), (1100, False),
        ])

    def test_wait_only_program_keeps_final_time_without_extra_snapshots(self):
        elapsed_ms, snapshots = self.run_program("leds 1; wait 0ms; wait 1s; wait 250ms;")
        self.assertEqual(elapsed_ms, 1250)
        self.assertEqual(snapshots, [Snapshot(0, (LedState(),))])

    def test_empty_repeat(self):
        source = "leds 1; repeat 10 {} on 0;"
        elapsed_ms, snapshots = self.run_program(source)
        self.assertEqual(elapsed_ms, 0)
        self.assertEqual(snapshots, [Snapshot(0, (LedState(),)), Snapshot(0, (LedState(is_on=True),))])

    def test_validation_precedes_execution_and_reports_all_errors(self):
        program = Parser("leds 1;\non 0;\nrepeat 0 { set 5 brightness 150%; }").parse()
        snapshots = []
        with self.assertRaises(SemanticErrors) as caught:
            execute(program, snapshots.append)
        self.assertEqual(snapshots, [])
        self.assertEqual([(e.line, e.column) for e in caught.exception.errors], [(3, 16), (3, 29)])
        self.assertIn("индекс светодиода 5", str(caught.exception))
        self.assertIn("яркость 150%", str(caught.exception))

    def test_unrepresentable_led_array_reports_position(self):
        program = Parser(f"leds {sys.maxsize + 1};").parse()
        snapshots = []
        with self.assertRaisesRegex(ExecutionError, "слишком много светодиодов") as caught:
            execute(program, snapshots.append)
        self.assertEqual((caught.exception.line, caught.exception.column), (1, 6))
        self.assertEqual(snapshots, [])

    def test_snapshot_memory_error_reports_led_count_position(self):
        program = Parser("leds 4;").parse()
        with (
            patch("interpreter.interpreter.Snapshot", side_effect=MemoryError),
            self.assertRaisesRegex(ExecutionError, "1:6: ошибка исполнения"),
        ):
            execute(program, self.fail)

    def run_program(self, source):
        snapshots = []
        elapsed_ms = execute(Parser(source).parse(), snapshots.append)
        return elapsed_ms, snapshots
