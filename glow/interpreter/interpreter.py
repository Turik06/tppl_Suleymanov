from collections.abc import Callable
from dataclasses import dataclass, replace

from .ast_nodes import (
    Program,
    Repeat,
    SetBrightness,
    SetColor,
    Statement,
    TurnOff,
    TurnOn,
    Wait,
)
from .errors import ExecutionError, SemanticErrors
from .semantic import duration_ms, validate
from .tokens import Token, TokenType


@dataclass(frozen=True)
class LedState:
    is_on: bool = False
    color: tuple[int, int, int] = (0, 0, 0)
    brightness: int = 100


@dataclass(frozen=True)
class Snapshot:
    time_ms: int
    leds: tuple[LedState, ...]


def execute(program: Program, emit: Callable[[Snapshot], None]) -> int:
    return Interpreter(program).run(emit)


class Interpreter:
    def __init__(self, program: Program):
        errors = validate(program)
        if errors:
            raise SemanticErrors(errors)
        self.program = program
        self.led_count = int(program.leds.value)

    def run(
        self,
        emit: Callable[[Snapshot], None],
        wait: Callable[[int], None] | None = None,
    ) -> int:
        self.emit = emit
        self.wait = wait
        self.time_ms = 0
        try:
            self.leds = [LedState()] * self.led_count
            self.snapshot()
            self.execute_block(self.program.statements)
        except (OverflowError, MemoryError) as error:
            token = self.program.leds
            raise ExecutionError(
                "слишком много светодиодов для размещения в памяти",
                token.line, token.column,
            ) from error
        return self.time_ms

    def execute_block(self, statements: list[Statement]) -> None:
        for statement in statements:
            match statement:
                case SetColor(target, color):
                    red, green, blue = bytes.fromhex(color.value[1:])
                    self.update(target, color=(red, green, blue))
                case SetBrightness(target, brightness):
                    self.update(target, brightness=int(brightness.value))
                case TurnOn(target) | TurnOff(target):
                    self.update(target, is_on=isinstance(statement, TurnOn))
                case Wait():
                    delay = duration_ms(statement)
                    if self.wait and delay:
                        self.wait(delay)
                    self.time_ms += delay
                case Repeat(count, body):
                    if body:
                        for _ in range(int(count.value)):
                            self.execute_block(body)

    def update(self, target: Token, **changes: bool | int | tuple[int, int, int]) -> None:
        indices = range(self.led_count) if target.type == TokenType.ALL else (int(target.value),)
        for index in indices:
            self.leds[index] = replace(self.leds[index], **changes)
        self.snapshot()

    def snapshot(self) -> None:
        self.emit(Snapshot(self.time_ms, tuple(self.leds)))
