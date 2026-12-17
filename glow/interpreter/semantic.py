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
from .errors import SemanticError
from .tokens import Token, TokenType

MAX_WAIT_MS = 60 * 60 * 1000


def duration_ms(wait: Wait) -> int:
    multiplier = 1000 if wait.unit.type == TokenType.S else 1
    return int(wait.duration.value) * multiplier


def validate(program: Program) -> list[SemanticError]:
    errors: list[SemanticError] = []
    led_count = int(program.leds.value)
    if led_count <= 0:
        errors.append(SemanticError(
            program.leds, "количество светодиодов должно быть положительным"
        ))
    _validate_statements(program.statements, led_count, errors)
    return errors


def _validate_statements(
    statements: list[Statement], led_count: int, errors: list[SemanticError]
) -> None:
    for statement in statements:
        match statement:
            case SetBrightness(target, brightness):
                _validate_target(target, led_count, errors)
                if not 0 <= int(brightness.value) <= 100:
                    errors.append(SemanticError(
                        brightness, f"яркость {brightness.value}% вне диапазона 0-100%"
                    ))
            case SetColor(target, _) | TurnOn(target) | TurnOff(target):
                _validate_target(target, led_count, errors)
            case Wait(duration, unit):
                if duration_ms(statement) > MAX_WAIT_MS:
                    errors.append(SemanticError(
                        duration,
                        f"длительность {duration.value}{unit.value} превышает "
                        f"предел {MAX_WAIT_MS} мс",
                    ))
            case Repeat(_, body):
                _validate_statements(body, led_count, errors)


def _validate_target(target: Token, led_count: int, errors: list[SemanticError]) -> None:
    if led_count > 0 and target.type == TokenType.INTEGER and int(target.value) >= led_count:
        errors.append(SemanticError(
            target, f"индекс светодиода {target.value} вне диапазона 0..{led_count - 1}"
        ))
