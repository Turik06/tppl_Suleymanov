from .tokens import Token


class GlowError(Exception):
    category = "ошибка исполнения"

    def __init__(self, message: str, line: int, column: int):
        self.line = line
        self.column = column
        super().__init__(f"{line}:{column}: {self.category}: {message}")


class LexicalError(GlowError):
    category = "лексическая ошибка"


class ParseError(GlowError):
    category = "синтаксическая ошибка"

    def __init__(self, token: Token, message: str):
        super().__init__(message, token.line, token.column)


class SemanticError(GlowError):
    category = "семантическая ошибка"

    def __init__(self, token: Token, message: str):
        super().__init__(message, token.line, token.column)


class SemanticErrors(Exception):
    def __init__(self, errors: list[SemanticError]):
        self.errors = tuple(errors)
        super().__init__("\n".join(str(error) for error in self.errors))


class ExecutionError(GlowError):
    pass


class DeviceError(OSError):
    pass
