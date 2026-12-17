from dataclasses import dataclass
from enum import Enum, auto


class TokenType(Enum):
    LEDS = auto()
    SET = auto()
    ALL = auto()
    COLOR = auto()
    BRIGHTNESS = auto()
    ON = auto()
    OFF = auto()
    WAIT = auto()
    REPEAT = auto()
    MS = auto()
    S = auto()

    INTEGER = auto()
    COLOR_LITERAL = auto()
    PERCENT = auto()
    SEMICOLON = auto()
    LBRACE = auto()
    RBRACE = auto()
    EOF = auto()


@dataclass(frozen=True)
class Token:
    type: TokenType
    value: str
    line: int
    column: int
