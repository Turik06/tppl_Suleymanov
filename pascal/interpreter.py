from .errors import PascalError
from .lexer import Token
from .nodes import Block, Expression, Number, UnaryOp, Variable


Scope = dict[str, int | float]


class ExecutionError(PascalError):
    category = "runtime"

    def __init__(self, token: Token, message: str):
        super().__init__(message, token.line, token.column)


def execute(program: Block) -> Scope:
    return execute_block(program, [])


def execute_block(block: Block, scopes: list[Scope]) -> Scope:
    local_scope: Scope = {}
    scopes.append(local_scope)
    try:
        for statement in block.statements:
            if isinstance(statement, Block):
                execute_block(statement, scopes)
                continue

            value = evaluate(statement.value, scopes)
            name = statement.target.token.value
            target_scope = find_scope(name, scopes)
            if target_scope is None:
                target_scope = local_scope
            target_scope[name] = value
        return local_scope
    finally:
        scopes.pop()


def find_scope(name: str, scopes: list[Scope]) -> Scope | None:
    for scope in reversed(scopes):
        if name in scope:
            return scope
    return None


def evaluate(node: Expression, scopes: list[Scope]) -> int | float:
    match node:
        case Number(token):
            text = token.value
            return float(text) if "." in text else int(text)

        case Variable(token):
            name = token.value
            scope = find_scope(name, scopes)
            if scope is None:
                raise ExecutionError(token, f"undefined variable {name!r}")
            return scope[name]

        case UnaryOp(op, operand):
            value = evaluate(operand, scopes)
            return -value if op.value == "-" else value

    left = evaluate(node.left, scopes)
    right = evaluate(node.right, scopes)
    match node.op.value:
        case "+":
            return left + right
        case "-":
            return left - right
        case "*":
            return left * right
        case "/":
            if right == 0:
                raise ExecutionError(node.right_start, "division by zero")
            return left / right
        case "%":
            if right == 0:
                raise ExecutionError(node.right_start, "division by zero")
            return left % right
        case _:
            raise ExecutionError(node.op, f"invalid operator {node.op.value!r}")
