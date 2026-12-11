from .errors import PascalError
from .lexer import Lexer, Token, TokenType
from .nodes import Assignment, BinOp, Block, Expression, Number, Statement, UnaryOp, Variable, Print


class ParseError(PascalError):
    category = "syntax"

    def __init__(self, token: Token, message: str):
        super().__init__(message, token.line, token.column)


class Parser:
    def __init__(self, code: str):
        self.tokens = list(Lexer(code).tokens())
        self.pos = 0

    @property
    def current(self) -> Token:
        return self.tokens[self.pos]

    def advance(self) -> Token:
        token = self.current
        self.pos += 1
        return token

    def expect(self, kind: TokenType, label: str | None = None) -> Token:
        if self.current.type != kind:
            raise ParseError(self.current, f"expected {label or kind.name}")
        return self.advance()

    def parse(self) -> Block:
        block = self.complex_statement()
        self.expect(TokenType.DOT, "'.'")
        self.expect(TokenType.EOF, "end of file")
        return block

    def complex_statement(self) -> Block:
        self.expect(TokenType.BEGIN)
        statements = self.statement_list()
        self.expect(TokenType.END)
        return Block(statements)

    def statement_list(self) -> list[Statement]:
        statements = [self.statement()]
        while self.current.type == TokenType.SEMI:
            self.advance()
            statements.append(self.statement())

        if self.current.type in (TokenType.BEGIN, TokenType.ID):
            raise ParseError(self.current, "expected ';'")
        return [statement for statement in statements if statement is not None]

    def statement(self) -> Statement | None:
        match self.current.type:
            case TokenType.BEGIN:
                return self.complex_statement()
            case TokenType.ID:
                return self.assignment()
            case TokenType.SEMI | TokenType.END:
                return None
            case _:
                raise ParseError(self.current, "expected statement")

    def assignment(self) -> Assignment:
        target = self.variable()
        self.expect(TokenType.ASSIGN, "':='")
        return Assignment(target, self.expr())

    def variable(self) -> Variable:
        return Variable(self.expect(TokenType.ID))

    def expr(self) -> Expression:
        result = self.term()
        while self.current.type == TokenType.OPERATOR and self.current.value in ("+", "-"):
            op = self.advance()
            right_start = self.current
            result = BinOp(result, op, self.term(), right_start)
        return result

    def term(self) -> Expression:
        result = self.factor()
        while self.current.type == TokenType.OPERATOR and self.current.value in ("*", "/","%"):
            op = self.advance()
            right_start = self.current
            result = BinOp(result, op, self.factor(), right_start)
        return result

    def factor(self) -> Expression:
        token = self.current
        match token.type:
            case TokenType.OPERATOR if token.value in ("+", "-"):
                return UnaryOp(self.advance(), self.factor())
            case TokenType.NUMBER:
                return Number(self.advance())
            case TokenType.LPAREN:
                self.advance()
                result = self.expr()
                self.expect(TokenType.RPAREN, "')'")
                return result
            case TokenType.ID:
                return self.variable()
            case _:
                raise ParseError(token, "expected expression")
