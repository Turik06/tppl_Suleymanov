import unittest

from interpreter.ast_nodes import (
    Program,
    Repeat,
    SetBrightness,
    SetColor,
    TurnOff,
    TurnOn,
    Wait,
)
from interpreter.errors import LexicalError, ParseError
from interpreter.parser import Parser
from interpreter.tokens import Token, TokenType


class ParserTests(unittest.TestCase):
    def test_declaration_alone_is_a_program(self):
        program = Parser("leds 9; // без команд").parse()
        self.assertEqual(program, Program(Token(TokenType.INTEGER, "9", 1, 6), []))

    def test_commands_and_argument_positions(self):
        source = (
            "leds 3;\n"
            "set all color #aB00Ff;\n"
            "set 2 brightness 75%;\n"
            "on 2;\n"
            "wait 500ms;\n"
            "off all;\n"
            "wait 1 s;"
        )
        self.assertEqual(Parser(source).parse().statements, [
            SetColor(Token(TokenType.ALL, "all", 2, 5),
                     Token(TokenType.COLOR_LITERAL, "#aB00Ff", 2, 15)),
            SetBrightness(Token(TokenType.INTEGER, "2", 3, 5),
                          Token(TokenType.INTEGER, "75", 3, 18)),
            TurnOn(Token(TokenType.INTEGER, "2", 4, 4)),
            Wait(Token(TokenType.INTEGER, "500", 5, 6),
                 Token(TokenType.MS, "ms", 5, 9)),
            TurnOff(Token(TokenType.ALL, "all", 6, 5)),
            Wait(Token(TokenType.INTEGER, "1", 7, 6),
                 Token(TokenType.S, "s", 7, 8)),
        ])

    def test_nested_repeats_preserve_order_and_scope(self):
        source = (
            "leds 9;\n"
            "repeat 2 {\n"
            "  on all;\n"
            "  repeat 0 { off 8; }\n"
            "  wait 0ms;\n"
            "}\n"
            "off all;"
        )
        outer, last = Parser(source).parse().statements
        self.assertIsInstance(outer, Repeat)
        self.assertEqual(outer.count, Token(TokenType.INTEGER, "2", 2, 8))
        first, inner, wait = outer.body
        self.assertIsInstance(first, TurnOn)
        self.assertIsInstance(inner, Repeat)
        self.assertEqual(inner.count.value, "0")
        self.assertEqual(inner.body, [TurnOff(Token(TokenType.INTEGER, "8", 4, 18))])
        self.assertIsInstance(wait, Wait)
        self.assertIsInstance(last, TurnOff)

    def test_empty_repeat_can_be_followed_by_another_command(self):
        block, command = Parser("leds 1; repeat 3 {}on all;").parse().statements
        self.assertEqual(block.body, [])
        self.assertIsInstance(command, TurnOn)

    def test_semantic_errors_are_preserved_for_validation(self):
        source = "leds 3;\nset 5 brightness 150%;"
        command, = Parser(source).parse().statements
        self.assertEqual(command.target, Token(TokenType.INTEGER, "5", 2, 5))
        self.assertEqual(command.brightness, Token(TokenType.INTEGER, "150", 2, 18))

    def test_invalid_declaration_and_extra_tokens(self):
        cases = [
            ("", "'leds'", (1, 1)),
            ("on 0;", "'leds'", (1, 1)),
            ("leds all;", "целое число", (1, 6)),
            ("leds 1\non all;", "';'", (2, 1)),
            ("leds 1; leds 2;", "команда", (1, 9)),
            ("leds 1; }", "'}'", (1, 9)),
        ]
        for source, message, position in cases:
            with self.subTest(source=source):
                self.assert_parse_error(source, message, position)

    def test_invalid_command_arguments_and_missing_semicolons(self):
        cases = [
            ("on ;", "'all'", 4),
            ("off 0", "';'", 6),
            ("set all on;", "'color' или 'brightness'", 9),
            ("set 0 color 123;", "#RRGGBB", 13),
            ("set 0 brightness %;", "целое число", 18),
            ("set all brightness 70;", "'%'", 22),
            ("wait ms;", "целое число", 6),
            ("wait 500;", "'ms' или 's'", 9),
            ("wait 5s", "';'", 8),
            ("repeat { }", "целое число", 8),
            ("repeat 1 on 0;", "'{'", 10),
            ("repeat 0 { on 0 }", "';'", 17),
            ("repeat 5 {};", "';'", 12),
        ]
        for command, message, column in cases:
            with self.subTest(command=command):
                self.assert_parse_error("leds 1;\n" + command, message, (2, column))

    def test_unclosed_outer_repeat_at_end_of_file(self):
        source = "leds 1;\nrepeat 2 {\n  repeat 3 { on 0; }\n"
        self.assert_parse_error(source, "незакрытый блок repeat (строка 2, столбец 10)", (4, 1))

    def test_lexer_errors_reach_the_caller(self):
        with self.assertRaises(LexicalError):
            Parser("leds 1; set 0 color #ZZ0000;").parse()

    def assert_parse_error(self, source, message, position):
        with self.assertRaises(ParseError) as caught:
            Parser(source).parse()
        error = caught.exception
        self.assertIn(message, str(error))
        self.assertEqual((error.line, error.column), position)
