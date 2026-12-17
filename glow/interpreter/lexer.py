from collections.abc import Callable, Iterator
from string import digits, hexdigits
from typing import ClassVar

from .errors import LexicalError
from .tokens import Token, TokenType


class Lexer:
    keywords: ClassVar = {
        "leds": TokenType.LEDS,
        "set": TokenType.SET,
        "all": TokenType.ALL,
        "color": TokenType.COLOR,
        "brightness": TokenType.BRIGHTNESS,
        "on": TokenType.ON,
        "off": TokenType.OFF,
        "wait": TokenType.WAIT,
        "repeat": TokenType.REPEAT,
        "ms": TokenType.MS,
        "s": TokenType.S,
    }
    single_char_tokens: ClassVar = {
        "%": TokenType.PERCENT,
        ";": TokenType.SEMICOLON,
        "{": TokenType.LBRACE,
        "}": TokenType.RBRACE,
    }

    def __init__(self, text: str):
        self.text = text.replace("\r\n", "\n").replace("\r", "\n")
        self.pos = 0
        self.line = 1
        self.column = 1

    def peek(self) -> str:
        return self.text[self.pos:self.pos + 1]

    def advance(self):
        if self.peek() == "\n":
            self.line += 1
            self.column = 1
        else:
            self.column += 1
        self.pos += 1

    def read_while(self, predicate: Callable[[str], bool]) -> str:
        start = self.pos
        while (char := self.peek()) and predicate(char):
            self.advance()
        return self.text[start:self.pos]

    def read_color(self) -> str:
        column = self.column
        self.advance()
        value = self.read_while(str.isalnum)
        if len(value) != 6 or any(char not in hexdigits for char in value):
            raise LexicalError(
                f"некорректный цвет '#{value}', ожидается #RRGGBB", self.line, column
            )
        return "#" + value

    def tokens(self) -> Iterator[Token]:
        while char := self.peek():
            if char.isspace():
                self.advance()
                continue
            if self.text.startswith("//", self.pos):
                self.read_while(lambda c: c != "\n")
                continue

            line, column = self.line, self.column
            if char in digits:
                kind = TokenType.INTEGER
                value = self.read_while(lambda c: c in digits)
                try:
                    int(value)
                except ValueError:
                    raise LexicalError("слишком длинное целое число", line, column) from None
            elif char.isalpha():
                value = self.read_while(str.isalnum)
                if value not in self.keywords:
                    raise LexicalError(f"неизвестное слово {value!r}", line, column)
                kind = self.keywords[value]
            elif char == "#":
                kind = TokenType.COLOR_LITERAL
                value = self.read_color()
            elif char in self.single_char_tokens:
                kind = self.single_char_tokens[char]
                value = char
                self.advance()
            else:
                raise LexicalError(f"недопустимый символ {char!r}", line, column)

            yield Token(kind, value, line, column)

        yield Token(TokenType.EOF, "", self.line, self.column)
