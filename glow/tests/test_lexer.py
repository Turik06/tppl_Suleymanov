import unittest

from interpreter.errors import LexicalError
from interpreter.lexer import Lexer
from interpreter.tokens import Token, TokenType


class LexerTests(unittest.TestCase):
    def test_program_tokens_and_positions(self):
        source = "leds 8;\nset all color #aB00Ff;\nwait 500ms;"
        self.assertEqual(list(Lexer(source).tokens()), [
            Token(TokenType.LEDS, "leds", 1, 1),
            Token(TokenType.INTEGER, "8", 1, 6),
            Token(TokenType.SEMICOLON, ";", 1, 7),
            Token(TokenType.SET, "set", 2, 1),
            Token(TokenType.ALL, "all", 2, 5),
            Token(TokenType.COLOR, "color", 2, 9),
            Token(TokenType.COLOR_LITERAL, "#aB00Ff", 2, 15),
            Token(TokenType.SEMICOLON, ";", 2, 22),
            Token(TokenType.WAIT, "wait", 3, 1),
            Token(TokenType.INTEGER, "500", 3, 6),
            Token(TokenType.MS, "ms", 3, 9),
            Token(TokenType.SEMICOLON, ";", 3, 11),
            Token(TokenType.EOF, "", 3, 12),
        ])

    def test_repeat_and_adjacent_commands(self):
        source = "repeat 3{set 0 brightness 75%;on 0;wait 1s;off all;}"
        self.assertEqual([token.type for token in Lexer(source).tokens()], [
            TokenType.REPEAT, TokenType.INTEGER, TokenType.LBRACE,
            TokenType.SET, TokenType.INTEGER, TokenType.BRIGHTNESS,
            TokenType.INTEGER, TokenType.PERCENT, TokenType.SEMICOLON,
            TokenType.ON, TokenType.INTEGER, TokenType.SEMICOLON,
            TokenType.WAIT, TokenType.INTEGER, TokenType.S, TokenType.SEMICOLON,
            TokenType.OFF, TokenType.ALL, TokenType.SEMICOLON,
            TokenType.RBRACE, TokenType.EOF,
        ])

    def test_optional_space_before_time_unit(self):
        for unit, kind in (("ms", TokenType.MS), ("s", TokenType.S)):
            for space in ("", " "):
                with self.subTest(unit=unit, space=space):
                    tokens = list(Lexer(f"300{space}{unit}").tokens())
                    self.assertEqual(tokens[0], Token(TokenType.INTEGER, "300", 1, 1))
                    self.assertEqual(tokens[1], Token(kind, unit, 1, 4 + len(space)))

    def test_comments_and_whitespace(self):
        source = "// @ #zzz\r\n\ton 0;// off all;\n\n  // конец"
        self.assertEqual(list(Lexer(source).tokens()), [
            Token(TokenType.ON, "on", 2, 2),
            Token(TokenType.INTEGER, "0", 2, 5),
            Token(TokenType.SEMICOLON, ";", 2, 6),
            Token(TokenType.EOF, "", 4, 11),
        ])

    def test_empty_input_and_trailing_newline(self):
        for source, line in (("", 1), ("  \n", 2), ("//\n\n", 3)):
            with self.subTest(source=source):
                self.assertEqual(list(Lexer(source).tokens()), [
                    Token(TokenType.EOF, "", line, 1),
                ])

    def test_invalid_color_points_to_hash(self):
        for color in ("#", "#abc", "#FF00ZZ", "#1234567", "#123456G"):
            with self.subTest(color=color):
                with self.assertRaisesRegex(LexicalError, "#RRGGBB") as caught:
                    list(Lexer(f"leds 1;\nset 0 color {color};").tokens())
                self.assertEqual((caught.exception.line, caught.exception.column), (2, 13))

    def test_unknown_words_and_wrong_case(self):
        for word in ("ON", "Wait", "blink", "msec", "onward"):
            with self.subTest(word=word):
                with self.assertRaises(LexicalError) as caught:
                    list(Lexer("  " + word).tokens())
                self.assertIn(word, str(caught.exception))
                self.assertEqual((caught.exception.line, caught.exception.column), (1, 3))

    def test_invalid_character_has_its_position(self):
        for char in ("@", "/", "-", ".", "٣"):
            with self.subTest(char=char):
                with self.assertRaises(LexicalError) as caught:
                    list(Lexer("leds 8;\n  wait " + char).tokens())
                self.assertIn(char, str(caught.exception))
                self.assertEqual((caught.exception.line, caught.exception.column), (2, 8))
