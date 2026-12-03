import unittest

from pascal.nodes import Assignment, BinOp, Block, Number, UnaryOp, Variable
from pascal.parser import ParseError, Parser


class ParserTests(unittest.TestCase):
    def test_ast_for_assignment(self):
        node, = Parser("BEGIN x := 5 END.").parse().statements
        self.assertIsInstance(node, Assignment)
        self.assertIsInstance(node.target, Variable)
        self.assertEqual(node.target.token.value, "x")
        self.assertIsInstance(node.value, Number)
        self.assertEqual(node.value.token.value, "5")

    def test_precedence_and_left_associativity(self):
        node, = Parser("BEGIN x := 10 - 2 * 3 / 4 - 1 END.").parse().statements
        outer = node.value
        self.assertIsInstance(outer, BinOp)
        self.assertEqual(outer.op.value, "-")
        self.assertEqual(outer.right.token.value, "1")
        inner = outer.left
        self.assertEqual(inner.op.value, "-")
        self.assertEqual(inner.left.token.value, "10")
        self.assertEqual(inner.right.op.value, "/")
        self.assertEqual(inner.right.left.op.value, "*")

    def test_nested_blocks_and_empty_statements(self):
        self.assertEqual(Parser("BEGIN END.").parse(), Block([]))
        self.assertEqual(Parser("begin ; ; end.").parse(), Block([]))
        outer = Parser("BEGIN ; BEGIN x := y; END; END.").parse()
        inner, = outer.statements
        self.assertIsInstance(inner, Block)
        assignment, = inner.statements
        self.assertEqual(assignment.value.token.value, "y")

    def test_parentheses_and_recursive_unary_operators(self):
        node, = Parser("BEGIN x := 2 * -+(3 + 4) END.").parse().statements
        self.assertEqual(node.value.op.value, "*")
        unary = node.value.right
        self.assertIsInstance(unary, UnaryOp)
        self.assertEqual(unary.op.value, "-")
        self.assertEqual(unary.operand.op.value, "+")
        self.assertIsInstance(unary.operand.operand, BinOp)

    def test_syntax_errors_have_token_coordinates(self):
        cases = [
            ("", "expected BEGIN", (1, 1)),
            ("BEGIN x := 1\n  y := 2 END.", "expected ';'", (2, 3)),
            ("BEGIN BEGIN END BEGIN END END.", "expected ';'", (1, 17)),
            ("BEGIN 1 END.", "expected statement", (1, 7)),
            ("BEGIN x END.", "expected ':='", (1, 9)),
            ("BEGIN x := .5 END.", "expected expression", (1, 12)),
            ("BEGIN x := (1 END.", "expected ')'", (1, 15)),
            ("BEGIN x := 5. END.", "expected END", (1, 13)),
            ("BEGIN x := 1\n", "expected END", (2, 1)),
            ("BEGIN END", "expected '.'", (1, 10)),
            ("BEGIN END. END", "expected end of file", (1, 12)),
        ]
        for code, message, position in cases:
            with self.subTest(code=code):
                with self.assertRaises(ParseError) as caught:
                    Parser(code).parse()
                error = caught.exception
                self.assertEqual(str(error), message)
                self.assertEqual((error.line, error.column), position)
