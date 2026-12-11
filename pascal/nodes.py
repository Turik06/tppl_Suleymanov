from __future__ import annotations

from dataclasses import dataclass

from .lexer import Token


@dataclass(frozen=True)
class Number:
    token: Token


@dataclass(frozen=True)
class Variable:
    token: Token


@dataclass(frozen=True)
class UnaryOp:
    op: Token
    operand: Expression


@dataclass(frozen=True)
class BinOp:
    left: Expression
    op: Token
    right: Expression
    right_start: Token

@dataclass(frozen=True)
class Print:
    value: Expression
    

Expression = Number | Variable | UnaryOp | BinOp | Print


@dataclass(frozen=True)
class Assignment:
    target: Variable
    value: Expression


@dataclass(frozen=True)
class Block:
    statements: list[Statement]


Statement = Assignment | Block | Print
