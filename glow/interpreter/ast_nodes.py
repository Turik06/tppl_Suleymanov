from __future__ import annotations

from dataclasses import dataclass

from .tokens import Token


@dataclass(frozen=True)
class Program:
    leds: Token
    statements: list[Statement]


@dataclass(frozen=True)
class SetColor:
    target: Token
    color: Token


@dataclass(frozen=True)
class SetBrightness:
    target: Token
    brightness: Token


@dataclass(frozen=True)
class TurnOn:
    target: Token


@dataclass(frozen=True)
class TurnOff:
    target: Token


@dataclass(frozen=True)
class Wait:
    duration: Token
    unit: Token


@dataclass(frozen=True)
class Repeat:
    count: Token
    body: list[Statement]


Statement = SetColor | SetBrightness | TurnOn | TurnOff | Wait | Repeat
