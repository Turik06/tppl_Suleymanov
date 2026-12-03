import unittest

from pascal.lexer import Lexer, LexicalError, Token, TokenType


class LexerTests(unittest.TestCase):
    def test_program_tokens_and_positions(self):
        self.assertEqual(list(Lexer("BEGIN x := 5 END.").tokens()), [
            Token(TokenType.BEGIN, "BEGIN", 1, 1),
            Token(TokenType.ID, "x", 1, 7),
            Token(TokenType.ASSIGN, ":=", 1, 9),
            Token(TokenType.NUMBER, "5", 1, 12),
            Token(TokenType.END, "END", 1, 14),
            Token(TokenType.DOT, ".", 1, 17),
            Token(TokenType.EOF, "", 1, 18),
        ])

    def test_keywords_ignore_case_but_identifiers_keep_it(self):
        tokens = list(Lexer("begin x X _val1 BeginAgain eNd").tokens())
        self.assertEqual([(token.type, token.value) for token in tokens[:-1]], [
            (TokenType.BEGIN, "begin"),
            (TokenType.ID, "x"),
            (TokenType.ID, "X"),
            (TokenType.ID, "_val1"),
            (TokenType.ID, "BeginAgain"),
            (TokenType.END, "eNd"),
        ])

    def test_decimal_point_requires_digits_on_both_sides(self):
        tokens = list(Lexer(".5 5. -12.75 1e3").tokens())
        self.assertEqual([(token.type, token.value) for token in tokens[:-1]], [
            (TokenType.DOT, "."),
            (TokenType.NUMBER, "5"),
            (TokenType.NUMBER, "5"),
            (TokenType.DOT, "."),
            (TokenType.OPERATOR, "-"),
            (TokenType.NUMBER, "12.75"),
            (TokenType.NUMBER, "1"),
            (TokenType.ID, "e3"),
        ])

    def test_punctuation_and_operators(self):
        tokens = list(Lexer("(+2 * 3 / 4);").tokens())
        self.assertEqual([token.type for token in tokens], [
            TokenType.LPAREN, TokenType.OPERATOR, TokenType.NUMBER,
            TokenType.OPERATOR, TokenType.NUMBER, TokenType.OPERATOR,
            TokenType.NUMBER, TokenType.RPAREN, TokenType.SEMI, TokenType.EOF,
        ])

    def test_positions_after_whitespace(self):
        self.assertEqual(list(Lexer(" \n\tX\n").tokens()), [
            Token(TokenType.ID, "X", 2, 2),
            Token(TokenType.EOF, "", 3, 1),
        ])

    def test_invalid_character_has_its_position(self):
        for invalid in (":", ": =", "=", "\\", "{", "#"):
            with self.subTest(invalid=invalid):
                with self.assertRaises(LexicalError) as caught:
                    list(Lexer("BEGIN\n  x " + invalid).tokens())
                self.assertEqual((caught.exception.line, caught.exception.column), (2, 5))
