from dataclasses import dataclass
from enum import Enum, auto

from .errors import PascalError


class TokenType(Enum):
    BEGIN = auto()
    END = auto()
    ID = auto()
    NUMBER = auto()
    OPERATOR = auto()
    ASSIGN = auto()
    SEMI = auto()
    LPAREN = auto()
    RPAREN = auto()
    DOT = auto()
    EOF = auto()
    PRINT = auto()


@dataclass(frozen=True)
class Token:
    type: TokenType
    value: str
    line: int
    column: int


class LexicalError(PascalError):
    category = "lexical"

    def __init__(self, char: str, line: int, column: int):
        super().__init__(f"unexpected character {char!r}", line, column)


class Lexer:
    keywords = {"BEGIN": TokenType.BEGIN, "END": TokenType.END,"PRINT":TokenType.PRINT}
    single_char_tokens = {
        "+": TokenType.OPERATOR,
        "-": TokenType.OPERATOR,
        "*": TokenType.OPERATOR,
        "/": TokenType.OPERATOR,
        "%":TokenType.OPERATOR, 
        ";": TokenType.SEMI,
        "(": TokenType.LPAREN,
        ")": TokenType.RPAREN,
        ".": TokenType.DOT,
    }

    def __init__(self, text: str):
        self.text = text
        self.pos = 0
        self.line = 1
        self.column = 1

    def peek(self, offset: int = 0) -> str:
        pos = self.pos + offset
        return self.text[pos:pos + 1]

    def advance(self):
        if self.peek() == "\n":
            self.line += 1
            self.column = 1
        else:
            self.column += 1
        self.pos += 1

    def read_while(self, predicate) -> str:
        start = self.pos
        while predicate(self.peek()):
            self.advance()
        return self.text[start:self.pos]

    def read_number(self) -> str:
        number = self.read_while(is_digit)
        if self.peek() == "." and is_digit(self.peek(1)):
            self.advance()
            number += "." + self.read_while(is_digit)
        return number

    def tokens(self):
        while char := self.peek():
            if char in " \t\n":
                self.advance()
                continue

            line, column = self.line, self.column
            value = char
            if is_digit(char):
                kind, value = TokenType.NUMBER, self.read_number()
            elif char.isalpha() or char == "_":
                value = self.read_while(lambda char: char.isalnum() or char == "_")
                kind = self.keywords.get(value.upper(), TokenType.ID)
            elif char == ":" and self.peek(1) == "=":
                self.advance()
                self.advance()
                kind, value = TokenType.ASSIGN, ":="
            elif char in self.single_char_tokens:
                kind = self.single_char_tokens[char]
                self.advance()
            else:
                raise LexicalError(char, line, column)

            yield Token(kind, value, line, column)

        yield Token(TokenType.EOF, "", self.line, self.column)


def is_digit(char: str) -> bool:
    return "0" <= char <= "9"
