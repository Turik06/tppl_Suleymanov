from typing import TextIO

from .ast_nodes import Program
from .interpreter import Snapshot, execute


def simulate(program: Program, output: TextIO) -> None:
    def write_snapshot(snapshot: Snapshot) -> None:
        for index, led in enumerate(snapshot.leds):
            state = "on" if led.is_on else "off"
            red, green, blue = led.color
            print(
                f"{snapshot.time_ms}ms: LED {index} {state}, "
                f"color #{red:02X}{green:02X}{blue:02X}, brightness {led.brightness}%",
                file=output,
            )

    elapsed_ms = execute(program, write_snapshot)
    print(f"Время завершения программы: {elapsed_ms} ms", file=output)
