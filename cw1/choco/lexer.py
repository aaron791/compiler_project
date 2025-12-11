from dataclasses import dataclass
from enum import Enum, auto
from io import TextIOBase
from typing import Any, List, Optional, Union


class TokenKind(Enum):
    EOF = auto()
    NEWLINE = auto()
    INDENT = auto()
    DEDENT = auto()
    CLASS = auto()
    DEF = auto()
    GLOBAL = auto()
    NONLOCAL = auto()
    PASS = auto()
    RETURN = auto()
    IDENTIFIER = auto()
    INTEGER = auto()
    STRING = auto()
    IF = auto()
    ELIF = auto()
    ELSE = auto()
    WHILE = auto()
    FOR = auto()
    IN = auto()
    PLUS = auto()
    MINUS = auto()
    MUL = auto()
    DIV = auto()
    MOD = auto()
    ASSIGN = auto()
    LROUNDBRACKET = auto()
    RROUNDBRACKET = auto()
    COLON = auto()
    LSQUAREBRACKET = auto()
    RSQUAREBRACKET = auto()
    COMMA = auto()
    RARROW = auto()
    EQ = auto()
    NE = auto()
    LT = auto()
    GT = auto()
    LE = auto()
    GE = auto()
    IS = auto()
    NONE = auto()
    TRUE = auto()
    FALSE = auto()
    OR = auto()
    AND = auto()
    NOT = auto()
    OBJECT = auto()
    INT = auto()
    BOOL = auto()
    STR = auto()


@dataclass
class Token:
    kind: TokenKind
    value: Any = None
    line: int = 0
    column: int = 0
    source_line: str = ""

    def __repr__(self) -> str:
        if self.kind is TokenKind.STRING:
            str2 = (
                self.value.replace("\\", "\\\\")
                .replace("\t", "\\t")
                .replace("\r", "\\r")
                .replace("\n", "\\n")
                .replace('"', '\\"')
            )
            return self.kind.name + ":" + str2
        else:
            return self.kind.name + (
                (":" + str(self.value)) if self.value is not None else ""
            )


class Scanner:
    def __init__(self, stream: TextIOBase):
        self.stream: TextIOBase = stream
        self.buffer: Optional[str] = None
        self.line = 0
        self.column = 0
        self.current_line = ""
        self.line_pos = 0

    def _read_line(self):
        self.current_line = self.stream.readline()
        self.line_pos = 0
        if self.current_line:
            self.line += 1
            self.column = 0

    def peek(self) -> str:
        if self.buffer is None:
            self.buffer = self.consume()
        return self.buffer

    def consume(self) -> str:
        if self.buffer is not None:
            c = self.buffer
            self.buffer = None
            return c

        if self.line_pos >= len(self.current_line):
            self._read_line()
            if not self.current_line:
                return ""  # EOF

        c = self.current_line[self.line_pos]
        self.line_pos += 1
        self.column += 1
        return c

    def get_current_line(self) -> str:
        return self.current_line.rstrip("\n").rstrip("\r")


# Der Tokenizer und der Rest bleibt unverändert,
# da sie automatisch von der neuen Scanner-Logik profitieren.

# Beispiel: Lexer bleibt wie gehabt
class Tokenizer:
    def __init__(self, scanner: Scanner):
        self.scanner = scanner
        self.buffer: List[Token] = []
        self.is_new_line = True
        self.is_logical_line = False
        self.line_indent_lvl = 0
        self.indent_stack = [0]

    def peek(self, k: int = 1) -> Union[Token, List[Token]]:
        if not self.buffer:
            self.buffer = [self.consume()]

        buffer_size = len(self.buffer)
        if buffer_size < k:
            for _ in list(range(k - buffer_size)):
                self.buffer.append(self.consume(keep_buffer=True))

        if k == 1:
            return self.buffer[0]

        return self.buffer[0:k]

    def consume(self, keep_buffer: bool = False) -> Token:
        if self.buffer and not keep_buffer:
            c = self.buffer[0]
            self.buffer = self.buffer[1:]
            return c

        c = self.scanner.peek()
        token_line = self.scanner.line
        token_column = self.scanner.column
        source_line = self.scanner.get_current_line()

        while True:
            if c.isspace():
                if c == "\t":
                    if self.is_new_line:
                        self.line_indent_lvl += 8 - self.line_indent_lvl % 8
                elif c == "\n":
                    self.line_indent_lvl = 0
                    self.is_new_line = True
                    if self.is_logical_line:
                        self.is_logical_line = False
                        self.scanner.consume()
                        return Token(TokenKind.NEWLINE, None, token_line, token_column, source_line)
                elif c == "\r":
                    self.line_indent_lvl = 0
                    self.is_new_line = True
                    if self.is_logical_line:
                        self.is_logical_line = False
                        self.scanner.consume()
                        return Token(TokenKind.NEWLINE, None, token_line, token_column, source_line)
                else:
                    if self.is_new_line:
                        self.line_indent_lvl += 1
                self.scanner.consume()
                return self.consume(keep_buffer)
            elif c == "#":
                self.scanner.consume()
                c = self.scanner.peek()
                while c and c != "\n" and c != "\r":
                    self.scanner.consume()
                    c = self.scanner.peek()
                continue
            elif c and not c.isspace() and c != "#" and self.is_new_line:
                self.is_logical_line = True
                if self.line_indent_lvl > self.indent_stack[-1]:
                    self.indent_stack.append(self.line_indent_lvl)
                    return Token(TokenKind.INDENT, None, token_line, token_column, source_line)
                elif self.line_indent_lvl < self.indent_stack[-1]:
                    try:
                        self.indent_stack.index(self.line_indent_lvl)
                        self.indent_stack = self.indent_stack[0:-1]
                        return Token(TokenKind.DEDENT, None, token_line, token_column, source_line)
                    except ValueError:
                        print("Indentation error: mismatched blocks.")
                        exit(1)
                self.is_new_line = False
            elif c == "+":
                self.scanner.consume()
                return Token(TokenKind.PLUS, "+", token_line, token_column, source_line)
            elif c == "-":
                self.scanner.consume()
                next_c = self.scanner.peek()
                if next_c == ">":
                    self.scanner.consume()
                    return Token(TokenKind.RARROW, "->", token_line, token_column, source_line)
                else:
                    return Token(TokenKind.MINUS, "-", token_line, token_column, source_line)
            elif c == "*":
                self.scanner.consume()
                return Token(TokenKind.MUL, "*", token_line, token_column, source_line)
            elif c == "%":
                self.scanner.consume()
                return Token(TokenKind.MOD, "%", token_line, token_column, source_line)
            elif c == "/":
                self.scanner.consume()
                next_c = self.scanner.peek()
                if next_c == "/":
                    self.scanner.consume()
                    return Token(TokenKind.DIV, "//", token_line, token_column, source_line)
                else:
                    raise Exception("Unknown lexeme: {}".format(c))
            elif c == "=":
                self.scanner.consume()
                next_c = self.scanner.peek()
                if next_c == "=":
                    self.scanner.consume()
                    return Token(TokenKind.EQ, "==", token_line, token_column, source_line)
                else:
                    return Token(TokenKind.ASSIGN, "=", token_line, token_column, source_line)
            elif c == "!":
                self.scanner.consume()
                next_c = self.scanner.peek()
                if next_c == "=":
                    self.scanner.consume()
                    return Token(TokenKind.NE, "!=", token_line, token_column, source_line)
                else:
                    raise Exception("Unknown lexeme: {}".format(c))
            elif c == "<":
                self.scanner.consume()
                next_c = self.scanner.peek()
                if next_c == "=":
                    self.scanner.consume()
                    return Token(TokenKind.LE, "<=", token_line, token_column, source_line)
                else:
                    return Token(TokenKind.LT, "<", token_line, token_column, source_line)
            elif c == ">":
                self.scanner.consume()
                next_c = self.scanner.peek()
                if next_c == "=":
                    self.scanner.consume()
                    return Token(TokenKind.GE, ">=", token_line, token_column, source_line)
                else:
                    return Token(TokenKind.GT, ">", token_line, token_column, source_line)
            elif c == "(":
                self.scanner.consume()
                return Token(TokenKind.LROUNDBRACKET, "(", token_line, token_column, source_line)
            elif c == ")":
                self.scanner.consume()
                return Token(TokenKind.RROUNDBRACKET, ")", token_line, token_column, source_line)
            elif c == ":":
                self.scanner.consume()
                return Token(TokenKind.COLON, ":", token_line, token_column, source_line)
            elif c == "[":
                self.scanner.consume()
                return Token(TokenKind.LSQUAREBRACKET, "[", token_line, token_column, source_line)
            elif c == "]":
                self.scanner.consume()
                return Token(TokenKind.RSQUAREBRACKET, "]", token_line, token_column, source_line)
            elif c == ",":
                self.scanner.consume()
                return Token(TokenKind.COMMA, ",", token_line, token_column, source_line)
            elif c.isalpha() or c == "_":
                name = self.scanner.consume()
                c = self.scanner.peek()
                while c.isalnum() or c == "_":
                    name += self.scanner.consume()
                    c = self.scanner.peek()
                if name == "class":
                    return Token(TokenKind.CLASS, "class", token_line, token_column, source_line)
                if name == "def":
                    return Token(TokenKind.DEF, "def", token_line, token_column, source_line)
                if name == "global":
                    return Token(TokenKind.GLOBAL, "global", token_line, token_column, source_line)
                if name == "nonlocal":
                    return Token(TokenKind.NONLOCAL, "nonlocal", token_line, token_column, source_line)
                if name == "if":
                    return Token(TokenKind.IF, "if", token_line, token_column, source_line)
                if name == "elif":
                    return Token(TokenKind.ELIF, "elif", token_line, token_column, source_line)
                if name == "else":
                    return Token(TokenKind.ELSE, "else", token_line, token_column, source_line)
                if name == "while":
                    return Token(TokenKind.WHILE, "while", token_line, token_column, source_line)
                if name == "for":
                    return Token(TokenKind.FOR, "for", token_line, token_column, source_line)
                if name == "in":
                    return Token(TokenKind.IN, "in", token_line, token_column, source_line)
                if name == "None":
                    return Token(TokenKind.NONE, "None", token_line, token_column, source_line)
                if name == "True":
                    return Token(TokenKind.TRUE, "True", token_line, token_column, source_line)
                if name == "False":
                    return Token(TokenKind.FALSE, "False", token_line, token_column, source_line)
                if name == "pass":
                    return Token(TokenKind.PASS, "pass", token_line, token_column, source_line)
                if name == "or":
                    return Token(TokenKind.OR, "or", token_line, token_column, source_line)
                if name == "and":
                    return Token(TokenKind.AND, "and", token_line, token_column, source_line)
                if name == "not":
                    return Token(TokenKind.NOT, "not", token_line, token_column, source_line)
                if name == "is":
                    return Token(TokenKind.IS, "is", token_line, token_column, source_line)
                if name == "object":
                    return Token(TokenKind.OBJECT, "object", token_line, token_column, source_line)
                if name == "int":
                    return Token(TokenKind.INT, "int", token_line, token_column, source_line)
                if name == "bool":
                    return Token(TokenKind.BOOL, "bool", token_line, token_column, source_line)
                if name == "str":
                    return Token(TokenKind.STR, "str", token_line, token_column, source_line)
                if name == "return":
                    return Token(TokenKind.RETURN, "return", token_line, token_column, source_line)
                return Token(TokenKind.IDENTIFIER, name, token_line, token_column, source_line)
            elif c.isdigit():
                value = self.scanner.consume()
                while self.scanner.peek().isnumeric():
                    value += self.scanner.consume()
                return Token(TokenKind.INTEGER, int(value), token_line, token_column, source_line)
            elif c == '"':
                string: str = ""
                self.scanner.consume()
                c = self.scanner.peek()
                while c != '"':
                    if 32 <= ord(c) <= 126:
                        if c != "\\":
                            string += self.scanner.consume()
                        else:
                            self.scanner.consume()
                            c = self.scanner.peek()
                            if c == "n":
                                string += "\n"
                            elif c == "t":
                                string += "\t"
                            elif c == '"':
                                string += '"'
                            elif c == "\\":
                                string += "\\"
                            else:
                                print('Error: "\\{}" not recognized'.format(c))
                                exit(1)
                            self.scanner.consume()
                    else:
                        print("Error: Unknown ASCII number {}".format(ord(c)))
                        exit(1)
                    c = self.scanner.peek()
                self.scanner.consume()
                return Token(TokenKind.STRING, string, token_line, token_column, source_line)
            elif not c:
                if self.is_logical_line:
                    self.is_logical_line = False
                    return Token(TokenKind.NEWLINE, None, token_line, token_column, source_line)
                if self.indent_stack[-1] > 0:
                    self.indent_stack = self.indent_stack[0:-1]
                    return Token(TokenKind.DEDENT, None, token_line, token_column, source_line)
                return Token(TokenKind.EOF, None, token_line, token_column, source_line)
            else:
                raise Exception("Invalid character detected: '" + c + "'")


class Lexer:
    def __init__(self, stream: TextIOBase):
        scanner = Scanner(stream)
        self.tokenizer = Tokenizer(scanner)

    def peek(self, k: int = 1) -> Union[Token, List[Token]]:
        return self.tokenizer.peek(k)

    def consume(self) -> Token:
        return self.tokenizer.consume()