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
from .errors import ParseError
from .lexer import Lexer
from .tokens import Token, TokenType


class Parser:
    def __init__(self, source: str):
        self.tokens = list(Lexer(source).tokens())
        self.pos = 0

    @property
    def current(self) -> Token:
        return self.tokens[self.pos]

    def advance(self) -> Token:
        token = self.current
        self.pos += 1
        return token

    def expect(self, label: str, *kinds: TokenType) -> Token:
        if self.current.type not in kinds:
            found = "конец файла" if self.current.type == TokenType.EOF else repr(self.current.value)
            raise ParseError(self.current, f"ожидается {label}, получено {found}")
        return self.advance()

    def parse(self) -> Program:
        self.expect("'leds'", TokenType.LEDS)
        leds = self.expect("целое число", TokenType.INTEGER)
        self.expect("';'", TokenType.SEMICOLON)
        try:
            statements = self.statement_list()
        except RecursionError:
            raise ParseError(self.current, "слишком глубокая вложенность repeat") from None
        self.expect("конец файла", TokenType.EOF)
        return Program(leds, statements)

    def statement_list(self) -> list[Statement]:
        statements = []
        while self.current.type not in (TokenType.RBRACE, TokenType.EOF):
            statements.append(self.statement())
        return statements

    def statement(self) -> Statement:
        command = self.advance()
        match command.type:
            case TokenType.SET:
                node = self.set_statement()
            case TokenType.ON:
                node = TurnOn(self.target())
            case TokenType.OFF:
                node = TurnOff(self.target())
            case TokenType.WAIT:
                duration = self.expect("целое число", TokenType.INTEGER)
                unit = self.expect("'ms' или 's'", TokenType.MS, TokenType.S)
                node = Wait(duration, unit)
            case TokenType.REPEAT:
                return self.repeat_statement()
            case _:
                raise ParseError(command, f"ожидается команда, получено {command.value!r}")

        self.expect("';'", TokenType.SEMICOLON)
        return node

    def target(self) -> Token:
        return self.expect("индекс светодиода или 'all'", TokenType.INTEGER, TokenType.ALL)

    def set_statement(self) -> SetColor | SetBrightness:
        target = self.target()
        attribute = self.expect(
            "'color' или 'brightness'", TokenType.COLOR, TokenType.BRIGHTNESS
        )
        if attribute.type == TokenType.COLOR:
            color = self.expect("цвет #RRGGBB", TokenType.COLOR_LITERAL)
            return SetColor(target, color)

        brightness = self.expect("целое число", TokenType.INTEGER)
        self.expect("'%'", TokenType.PERCENT)
        return SetBrightness(target, brightness)

    def repeat_statement(self) -> Repeat:
        count = self.expect("целое число", TokenType.INTEGER)
        opening = self.expect("'{'", TokenType.LBRACE)
        body = self.statement_list()
        if self.current.type == TokenType.EOF:
            raise ParseError(
                self.current,
                f"незакрытый блок repeat (строка {opening.line}, столбец {opening.column}), "
                "ожидается '}'",
            )
        self.advance()
        return Repeat(count, body)
