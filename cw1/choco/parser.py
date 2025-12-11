from typing import List, Union

from xdsl.dialects.builtin import ModuleOp
from xdsl.ir import Operation

import choco.dialects.choco_ast as ast
from choco.lexer import Lexer, Token, TokenKind


class SyntaxError(Exception):
    def __init__(self, message: str, token: Token):
        self.message = message
        self.line = token.line
        self.column = token.column
        self.source_line = token.source_line

    def get_message(self):
        pointer = "-" * (self.column - 1) + "^"
        return (
            f"SyntaxError (line {self.line}, column {self.column}): {self.message}\n"
            f">>>{self.source_line}\n"
            f">>>{pointer}"
        )


class Parser:
    """
    A Simple ChocoPy Parser

    Parse the given tokens from the lexer and call the xDSL API to create an AST.
    """

    def __init__(self, lexer: Lexer):
        """
        Create a new parser.

        Initialize parser with the corresponding lexer.
        """
        self.lexer = lexer

    def check(self, expected: Union[List[TokenKind], TokenKind]) -> bool:
        """
                Check that the next token is of a given kind. If a list of n TokenKinds
                is given, check that the next n TokenKinds match the next expected
                ones.

                :param expected: The kind of the token we expect or a list of expected
                                 token kinds if we look ahead more than one token at
                                 a time.
                :returns: True if the next token has the expected token kind, False
        ￼                 otherwise.
        """

        if isinstance(expected, list):
            tokens = self.lexer.peek(len(expected))
            assert isinstance(tokens, list), "List of tokens expected"
            return all([tok.kind == type_ for tok, type_ in zip(tokens, expected)])

        token = self.lexer.peek()
        assert isinstance(token, Token), "Single token expected"
        return token.kind == expected

    def match(self, expected: TokenKind) -> Token:
        """
        Match a token by first checking the token kind. In case the token is of
        the expected kind, we consume the token.  If a token with an unexpected
        token kind is encountered, an error is reported by raising an
        exception.

        The exception shows information about the line where the token was expected.

        :param expected: The kind of the token we expect.
        :returns: The consumed token if the next token has the expected token
                  kind, otherwise a parsing error is reported.
        """

        if self.check(expected):
            token = self.lexer.peek()
            assert isinstance(token, Token), "A single token expected"
            self.lexer.consume()
            return token

        token = self.lexer.peek()
        assert isinstance(token, Token), "A single token expected"
        raise SyntaxError(f"token of kind {expected} not found.", token)

    # ===========================================================
    # ==================== Program Structure ====================
    # ===========================================================

    def parse_program(self) -> ModuleOp:
        """
        program → declaration_seq stmt_seq EOF
        """
        defs = self.parse_declaration_seq()
        stmts = self.parse_stmt_seq()

        self.match(TokenKind.EOF)

        return ModuleOp([ast.Program(defs, stmts)])

    def parse_declaration_seq(self) -> List[Operation]:
        """
        declaration_seq → declaration declaration_seq | ε
        """
        declarations: List[Operation] = []

        while self.check(TokenKind.INDENT) or self.check(TokenKind.DEF) or self.check([TokenKind.IDENTIFIER, TokenKind.COLON]):

            if self.check(TokenKind.INDENT):
                token = self.lexer.peek()
                if isinstance(token, list):
                    token = token[0]
                
                newToken = Token(
                    kind=token.kind,
                    value=token.value,
                    line=token.line,
                    column=1,  # Indentation is one character less
                    source_line=token.source_line,
                )

                raise SyntaxError("Unexpected indentation.", newToken)

            declaration = self.parse_declaration()
            declarations.append(declaration)

        return declarations
    
    def parse_declaration(self) -> Operation:
        """
        declaration → func_def | var_def
        """
        if self.check(TokenKind.DEF):
            return self.parse_func_def()
        elif self.check([TokenKind.IDENTIFIER, TokenKind.COLON]):
            return self.parse_var_def()
        else:
            token = self.lexer.peek()
            # Falls token eine Liste ist, nimm das erste Element
            if isinstance(token, list):
                token = token[0]
            raise SyntaxError(
                "token of kind TokenKind.DEF or TokenKind.IDENTIFIER not found.",
                token
            )
        
    def parse_stmt_seq(self) -> List[Operation]:
        """
        stmt_seq → stmt stmt_seq | ε
        """
        stmt_seq: List[Operation] = []
        while self.is_stmt_first_set() or self.check(TokenKind.INDENT) or self.check(TokenKind.ASSIGN) or self.check([TokenKind.IDENTIFIER, TokenKind.COLON]):
            
            if self.check([TokenKind.IDENTIFIER, TokenKind.COLON]):
                self.match(TokenKind.IDENTIFIER)
                token = self.lexer.peek()
                if isinstance(token, list):
                    token = token[0]
                raise SyntaxError("Variable declaration after non-declaration statement.", token)

            if self.check(TokenKind.ASSIGN):  
                token = self.lexer.peek()
                if isinstance(token, list):
                    token = token[0]
                raise SyntaxError("No left-hand side in assign statement.", token)
            
            if self.check(TokenKind.INDENT):
                token = self.lexer.peek()
                if isinstance(token, list):
                    token = token[0]
                
                newToken = Token(
                    kind=token.kind,
                    value=token.value,
                    line=token.line,
                    column=token.column - 1,  # Indentation is one character less
                    source_line=token.source_line,
                )

                raise SyntaxError("Unexpected indentation.", newToken)
            
            stmt_op = self.parse_stmt()
            stmt_seq.append(stmt_op)
        return stmt_seq

    # ===========================================================
    # ==================== Function Definition ==================
    # ===========================================================
    
    def parse_func_def(self) -> Operation:
        """
        func_def → 'def' ID '(' param_seq_opt ')' return_type_opt ':' NEWLINE INDENT func_body DEDENT
        """
        self.match(TokenKind.DEF)
        function_name = self.match(TokenKind.IDENTIFIER)

        self.match(TokenKind.LROUNDBRACKET)
        parameters = self.parse_param_seq_opt()
        self.match(TokenKind.RROUNDBRACKET)

        return_type = self.parse_return_type_opt()

        self.match(TokenKind.COLON)
        self.match(TokenKind.NEWLINE)

        if not self.check(TokenKind.INDENT):
            token = self.lexer.peek()
            if isinstance(token, list):
                token = token[0]
            raise SyntaxError("expected at least one indented statement in function.", token)
        
        self.match(TokenKind.INDENT)

        func_body = self.parse_func_body()

        self.match(TokenKind.DEDENT)

        return ast.FuncDef(function_name.value, parameters, return_type, func_body)

    def parse_param_seq_opt(self) -> List[Operation]:
        """
        param_seq_opt → param_seq | ε
        """
        if self.check(TokenKind.IDENTIFIER):
            return self.parse_param_seq()
        return []

    def parse_param_seq(self) -> List[Operation]:
        """
        param_seq → param param_tail
        """
        params = [self.parse_param()]
        return self.parse_param_tail(params)

    def parse_param_tail(self, params: List[Operation]) -> List[Operation]:
        """
        param_tail → ',' param param_tail | ε
        """
        while self.check(TokenKind.COMMA):
            self.match(TokenKind.COMMA)
            params.append(self.parse_param())

        if self.check(TokenKind.IDENTIFIER):
            token = self.lexer.peek()
            if isinstance(token, list):
                token = token[0]
            raise SyntaxError("expression found, but comma expected.", token)

        return params

    def parse_param(self) -> Operation:
        """
        param → ID ':' type
        """
        param_name = self.match(TokenKind.IDENTIFIER)
        self.match(TokenKind.COLON)
        param_type = self.parse_type()
        return ast.TypedVar(param_name.value, param_type)

    def parse_return_type_opt(self) -> Operation:
        """
        return_type_opt → '->' type | ε
        """
        if self.check(TokenKind.RARROW):
            self.match(TokenKind.RARROW)
            return self.parse_type()
        
        # Standardwert zurückgeben, wenn kein Rückgabetyp angegeben ist
        return ast.TypeName("<None>")

    # ===========================================================
    # ==================== Function Body ========================
    # ===========================================================

    def parse_func_body(self) -> List[Operation]:
        """
        func_body ::= declaration_func_seq stmt stmt_seq
        """
        declarations = self.parse_declaration_func_seq()
        statements = self.parse_stmt_seq()

        if not statements:
            token = self.lexer.peek()
            if isinstance(token, list):
                token = token[0]
            raise SyntaxError("expected at least one indented statement in function.", token)

        return declarations + statements

    def parse_declaration_func_seq(self) -> List[Operation]:
        """
        declaration_func_seq ::= declaration_func declaration_func_seq | ε
        """
        declarations: List[Operation] = []

        while self.check(TokenKind.GLOBAL) or self.check([TokenKind.IDENTIFIER, TokenKind.COLON]):
            declarations.append(self.parse_declaration_func())

        return declarations

    def parse_declaration_func(self) -> Operation:
        """
        declaration_func → global_decl | var_def
        """
        if self.check(TokenKind.GLOBAL):
            return self.parse_global_decl()
        elif self.check([TokenKind.IDENTIFIER, TokenKind.COLON]):
            return self.parse_var_def()
        else:
            token = self.lexer.peek()
            if isinstance(token, list):
                token = token[0]
            raise SyntaxError(
                "token of kind TokenKind.GLOBAL or TokenKind.IDENTIFIER not found.",
                token
            )

    # ===========================================================
    # ===================== Declaration =========================
    # ===========================================================

    def parse_global_decl(self) -> Operation:
        """
        global_decl → 'global' ID NEWLINE
        """
        self.match(TokenKind.GLOBAL)
        identifier = self.match(TokenKind.IDENTIFIER)
        self.match(TokenKind.NEWLINE)

        return ast.GlobalDecl(identifier.value)

    def parse_var_def(self) -> Operation:
        """
        var_def → typed_var '=' literal NEWLINE
        """
        typed_var = self.parse_typed_var()

        self.match(TokenKind.ASSIGN)
        literal = self.parse_literal()
        self.match(TokenKind.NEWLINE)

        return ast.VarDef(typed_var, literal)

    def parse_typed_var(self) -> Operation:
        """
        typed_var → ID ':' type
        """
        var_name = self.match(TokenKind.IDENTIFIER)
        self.match(TokenKind.COLON)
        type_ = self.parse_type()

        return ast.TypedVar(var_name.value, type_)

    # ===========================================================
    # ===================== Types ===============================
    # ===========================================================

    def parse_type(self) -> Operation:
        """
        type → type_name | '[' type ']'
        """
        if self.check(TokenKind.LSQUAREBRACKET):
            self.match(TokenKind.LSQUAREBRACKET)
            elem_type = self.parse_type()
            self.match(TokenKind.RSQUAREBRACKET)
            return ast.ListType(elem_type)
        else:
            return self.parse_type_name()

    def parse_type_name(self) -> Operation:
        """
        type_name → 'object' | 'int' | 'bool' | 'str'
        """
        if self.check(TokenKind.OBJECT):
            self.match(TokenKind.OBJECT)
            return ast.TypeName("object")
        if self.check(TokenKind.INT):
            self.match(TokenKind.INT)
            return ast.TypeName("int")
        if self.check(TokenKind.BOOL):
            self.match(TokenKind.BOOL)
            return ast.TypeName("bool")
        if self.check(TokenKind.STR):
            self.match(TokenKind.STR)
            return ast.TypeName("str")
        
        token = self.lexer.peek()
        if isinstance(token, list):
            token = token[0]
        raise SyntaxError("Unknown type.", token)

    # ===========================================================
    # ======================== Literals =========================
    # ===========================================================

    def parse_literal(self) -> Operation:
        """
        literal → 'None' | 'True' | 'False' | INTEGER | STRING
        """
        if self.check(TokenKind.NONE):
            self.match(TokenKind.NONE)
            return ast.Literal(None)
        
        if self.check(TokenKind.TRUE):
            self.match(TokenKind.TRUE)
            return ast.Literal(True)
        
        if self.check(TokenKind.FALSE):
            self.match(TokenKind.FALSE)
            return ast.Literal(False)
        
        if self.check(TokenKind.INTEGER):
            token = self.match(TokenKind.INTEGER)
            return ast.Literal(int(token.value))
        
        if self.check(TokenKind.STRING):
            token = self.match(TokenKind.STRING)
            return ast.Literal(token.value)
        
        token = self.lexer.peek()
        if isinstance(token, list):
            token = token[0]
        raise SyntaxError("Expected literal.", token)

    # ===========================================================
    # ================== Statements and Blocks ==================
    # ===========================================================

    def parse_stmt(self) -> Operation:
        """
        stmt → simple_stmt NEWLINE
            | if_stmt
            | while_stmt
            | for_stmt
        """
        if self.check(TokenKind.IF):
            return self.parse_if_stmt()
        elif self.check(TokenKind.WHILE):
            return self.parse_while_stmt()
        elif self.check(TokenKind.FOR):
            return self.parse_for_stmt()
        else:
            simple_stmt = self.parse_simple_stmt()

            if self.check(TokenKind.RROUNDBRACKET):
                token = self.lexer.peek()
                if isinstance(token, list):
                    token = token[0]
                raise SyntaxError("unmatched ')'.", token)

            self.match(TokenKind.NEWLINE)
            return simple_stmt
    
    def parse_if_stmt(self) -> Operation:
        """
        if_stmt → 'if' expr ':' block elif_branch_seq else_branch_opt
        """
        self.match(TokenKind.IF)
        if_condition = self.parse_expr()  # Umbenannt von main_cond
        self.match(TokenKind.COLON)
        if_block = self.parse_block()  # Umbenannt von main_then

        elif_pairs = self.parse_elif_branch_seq()
        else_block = self.parse_else_branch_opt()

        tail: List[Operation] = else_block
        for cond, blk in reversed(elif_pairs):
            tail = [ast.If(cond, blk, tail)]

        return ast.If(if_condition, if_block, tail)

    def parse_elif_branch_seq(self) -> List[tuple[Operation, List[Operation]]]:
        """
        elif_branch_seq → elif_branch elif_branch_seq | ε
        """
        pairs = []
        while self.check(TokenKind.ELIF):
            pairs.append(self.parse_elif_branch())
        return pairs

    def parse_elif_branch(self) -> tuple[Operation, List[Operation]]:
        """
        elif_branch → 'elif' expr ':' block
        """
        self.match(TokenKind.ELIF)
        cond = self.parse_expr()
        self.match(TokenKind.COLON)
        block = self.parse_block()
        return cond, block

    def parse_else_branch_opt(self) -> List[Operation]:
        """
        else_branch_opt → 'else' ':' block | ε
        """
        if self.check(TokenKind.ELSE):
            self.match(TokenKind.ELSE)
            self.match(TokenKind.COLON)
            return self.parse_block()
        return []

    def parse_while_stmt(self) -> Operation:
        """
        while_stmt → 'while' expr ':' block
        """
        self.match(TokenKind.WHILE)
        condition = self.parse_expr()
        self.match(TokenKind.COLON)
        body = self.parse_block()
        return ast.While(condition, body)
    
    def parse_for_stmt(self) -> Operation:
        """
        for_stmt → 'for' ID 'in' expr ':' block
        """
        self.match(TokenKind.FOR)
        iter_name = self.match(TokenKind.IDENTIFIER)
        self.match(TokenKind.IN)
        iterable = self.parse_expr()
        self.match(TokenKind.COLON)
        body = self.parse_block()
        return ast.For(iter_name.value, iterable, body)

    def parse_block(self) -> List[Operation]:
        """
        block → NEWLINE INDENT stmt stmt_seq DEDENT
        """
        self.match(TokenKind.NEWLINE)
        
        if not self.check(TokenKind.INDENT):
            token = self.lexer.peek()
            if isinstance(token, list):
                token = token[0]
            raise SyntaxError("expected at least one indented statement in block.", token)
        
        self.match(TokenKind.INDENT)
        statements = [self.parse_stmt()]
        statements.extend(self.parse_stmt_seq())
        self.match(TokenKind.DEDENT)
        return statements

    # ===========================================================
    # ================== Simple Statements ======================
    # ===========================================================

    def parse_simple_stmt(self) -> Operation:
        """
        simple_stmt → 'pass'
                    | expr
                    | 'return' return_expr_opt
                    | assign_stmt
        """
        if self.check(TokenKind.PASS):
            self.match(TokenKind.PASS)
            return ast.Pass()

        if self.check(TokenKind.RETURN):
            self.match(TokenKind.RETURN)
            return_expr = self.parse_return_expr_opt()
            return ast.Return(return_expr)

        expr = self.parse_expr()
        if self.check(TokenKind.ASSIGN):
            return self.parse_assign_stmt(expr)
        return expr
    
    def parse_return_expr_opt(self) -> Union[Operation, None]:
        """
        return_expr_opt → expr | ε
        """
        if self.is_expr_first_set():
            return self.parse_expr()
        return None 

    def parse_assign_stmt(self, target: Operation) -> Operation:
        """
        assign_stmt → expr assignment_chain
        """
        return self.parse_assignment_chain(target)
    
    def parse_assignment_chain(self, target: Operation) -> Operation:
        """
        assignment_chain → '=' expr assignment_chain | '=' expr
        """
        self.match(TokenKind.ASSIGN)  
        value = self.parse_expr()  

        if self.check(TokenKind.ASSIGN):
            value = self.parse_assignment_chain(value)

        return ast.Assign(target, value)

    # ===========================================================
    # ================== Expressions ============================
    # ===========================================================

    def parse_complex_expr(self) -> Operation:
        """
        complex_expr → literal
                    | ID
                    | ID '(' argument_seq_opt ')'
                    | '(' expr ')'
                    | '[' argument_seq_opt ']'
        """
        if self.check(TokenKind.NONE) or self.check(TokenKind.TRUE) or self.check(TokenKind.FALSE) or \
        self.check(TokenKind.INTEGER) or self.check(TokenKind.STRING):
            # literal
            return self.parse_literal()

        if self.check(TokenKind.IDENTIFIER):
            # ID or ID '(' argument_seq_opt ')'
            identifier = self.match(TokenKind.IDENTIFIER)
            if self.check(TokenKind.LROUNDBRACKET):  
                self.match(TokenKind.LROUNDBRACKET)
                arguments = self.parse_argument_seq_opt()
                self.match(TokenKind.RROUNDBRACKET)  
                return ast.CallExpr(identifier.value, arguments)
            else:
                return ast.ExprName(identifier.value)

        if self.check(TokenKind.LROUNDBRACKET):  # '(' expr ')'
            self.match(TokenKind.LROUNDBRACKET)
            expression = self.parse_expr()
            self.match(TokenKind.RROUNDBRACKET)
            return expression

        if self.check(TokenKind.LSQUAREBRACKET):  # '[' argument_seq_opt ']'
            self.match(TokenKind.LSQUAREBRACKET)
            elements = self.parse_argument_seq_opt()
            self.match(TokenKind.RSQUAREBRACKET)
            return ast.ListExpr(elements)

        if self.check(TokenKind.MINUS):
            return self.parse_unary_expr()

        if self.check(TokenKind.NOT):
            return self.parse_not_expr()

        token = self.lexer.peek()
        if isinstance(token, list):
            token = token[0]
        raise SyntaxError("Expected expression.", token)

    def parse_argument_seq_opt(self) -> List[Operation]:
        """
        argument_seq_opt → argument_seq | ε
        """
        if self.is_expr_first_set():
            return self.parse_argument_seq()
        return []

    def parse_argument_seq(self) -> List[Operation]:
        """
        argument_seq → expr argument_tail
        """
        arguments = [self.parse_expr()]
        arguments.extend(self.parse_argument_tail())
        return arguments

    def parse_argument_tail(self) -> List[Operation]:
        """
        argument_tail → ',' expr argument_tail | ε
        """
        arguments = []
        while self.check(TokenKind.COMMA):
            self.match(TokenKind.COMMA)
            arguments.append(self.parse_expr())

        if self.is_expr_first_set():
            token = self.lexer.peek()
            if isinstance(token, list):
                token = token[0]
            raise SyntaxError("expression found, but comma expected.", token)

        return arguments

    def parse_expr(self) -> Operation:
        """
        expr → conditional_expr
        """
        return self.parse_conditional_expr()

    def parse_conditional_expr(self) -> Operation:
        """
        conditional_expr → or_expr ternary_tail
        """
        true_expr = self.parse_or_expr()
        return self.parse_ternary_tail(true_expr)

    def parse_ternary_tail(self, true_expr: Operation) -> Operation:
        """
        ternary_tail → 'if' or_expr 'else' conditional_expr | ε
        """
        if self.check(TokenKind.IF):
            self.match(TokenKind.IF)
            condition = self.parse_or_expr()
            self.match(TokenKind.ELSE)
            false_expr = self.parse_conditional_expr()
            return ast.IfExpr(condition, true_expr, false_expr)
        return true_expr

    def parse_or_expr(self) -> Operation:
        """
        or_expr → and_expr or_tail
        """
        lhs = self.parse_and_expr()
        return self.parse_or_tail(lhs)

    def parse_or_tail(self, lhs: Operation) -> Operation:
        """
        or_tail → 'or' and_expr or_tail | ε
        """
        while self.check(TokenKind.OR):
            self.match(TokenKind.OR)
            rhs = self.parse_and_expr()
            lhs = ast.BinaryExpr("or", lhs, rhs)
        return lhs

    def parse_and_expr(self) -> Operation:
        """
        and_expr → not_expr and_tail
        """
        lhs = self.parse_not_expr()
        return self.parse_and_tail(lhs)

    def parse_and_tail(self, lhs: Operation) -> Operation:
        """
        and_tail → 'and' not_expr and_tail | ε
        """
        while self.check(TokenKind.AND):
            self.match(TokenKind.AND)
            rhs = self.parse_not_expr()
            lhs = ast.BinaryExpr("and", lhs, rhs)
        return lhs

    def parse_not_expr(self) -> Operation:
        """
        not_expr → 'not' comparison_expr | comparison_expr
        """
        if self.check(TokenKind.NOT):
            self.match(TokenKind.NOT)
            operand = self.parse_comparison_expr()
            return ast.UnaryExpr("not", operand)
        return self.parse_comparison_expr()

    def parse_comparison_expr(self) -> Operation:
        """
        comparison_expr → additive_expr comparison_tail
        """
        lhs = self.parse_additive_expr()
        return self.parse_comparison_tail(lhs)

    def parse_comparison_tail(self, lhs: Operation) -> Operation:
        """
        comparison_tail → comparison_op additive_expr | ε
        """
        if self.check(TokenKind.EQ) or self.check(TokenKind.NE) or \
        self.check(TokenKind.LT) or self.check(TokenKind.GT) or \
        self.check(TokenKind.LE) or self.check(TokenKind.GE) or \
        self.check(TokenKind.IS):
            op = self.parse_comparison_op()  # Verwende die neue Funktion
            rhs = self.parse_additive_expr()

            # Prüfe, ob direkt danach wieder ein Vergleichsoperator kommt
            if self.check(TokenKind.EQ) or self.check(TokenKind.NE) or \
            self.check(TokenKind.LT) or self.check(TokenKind.GT) or \
            self.check(TokenKind.LE) or self.check(TokenKind.GE) or \
            self.check(TokenKind.IS):
                token = self.lexer.peek()
                if isinstance(token, list):
                    token = token[0]
                raise SyntaxError("Comparison operators are not associative.", token)

            return ast.BinaryExpr(op, lhs, rhs)
        return lhs
    
    def parse_comparison_op(self) -> str:
        """
        comparison_op → '==' | '!=' | '<' | '>' | '<=' | '>=' | 'is'
        """
        if self.check(TokenKind.EQ):
            return self.match(TokenKind.EQ).value
        elif self.check(TokenKind.NE):
            return self.match(TokenKind.NE).value
        elif self.check(TokenKind.LT):
            return self.match(TokenKind.LT).value
        elif self.check(TokenKind.GT):
            return self.match(TokenKind.GT).value
        elif self.check(TokenKind.LE):
            return self.match(TokenKind.LE).value
        elif self.check(TokenKind.GE):
            return self.match(TokenKind.GE).value
        elif self.check(TokenKind.IS):
            return self.match(TokenKind.IS).value
        else:
            token = self.lexer.peek()
            if isinstance(token, list):
                token = token[0]
            raise SyntaxError("token of kind comparison operator not found.", token)

    def parse_additive_expr(self) -> Operation:
        """
        additive_expr → multiplicative_expr add_tail
        """
        lhs = self.parse_multiplicative_expr()
        return self.parse_add_tail(lhs)

    def parse_add_tail(self, lhs: Operation) -> Operation:
        """
        add_tail → ('+' | '-') multiplicative_expr add_tail | ε
        """
        while self.check(TokenKind.PLUS) or self.check(TokenKind.MINUS):
            if self.check(TokenKind.PLUS):
                op = self.match(TokenKind.PLUS).value
            else:
                op = self.match(TokenKind.MINUS).value
            rhs = self.parse_multiplicative_expr()
            lhs = ast.BinaryExpr(op, lhs, rhs)
        return lhs

    def parse_multiplicative_expr(self) -> Operation:
        """
        multiplicative_expr → unary_expr mul_tail
        """
        lhs = self.parse_unary_expr()
        return self.parse_mul_tail(lhs)

    def parse_mul_tail(self, lhs: Operation) -> Operation:
        """
        mul_tail → ('*' | '//' | '%') unary_expr mul_tail | ε
        """
        while self.check(TokenKind.MUL) or self.check(TokenKind.DIV) or self.check(TokenKind.MOD):
            if self.check(TokenKind.MUL):
                op = self.match(TokenKind.MUL).value
            elif self.check(TokenKind.DIV):
                op = self.match(TokenKind.DIV).value
            else:
                op = self.match(TokenKind.MOD).value
            rhs = self.parse_unary_expr()
            lhs = ast.BinaryExpr(op, lhs, rhs)
        return lhs

    def parse_unary_expr(self) -> Operation:
        """
        unary_expr → '-' postfix_expr | postfix_expr
        """
        if self.check(TokenKind.MINUS):
            self.match(TokenKind.MINUS)
            operand = self.parse_postfix_expr()
            return ast.UnaryExpr("-", operand)
        return self.parse_postfix_expr()

    def parse_postfix_expr(self) -> Operation:
        """
        postfix_expr → complex_expr index_seq
        """
        expression = self.parse_complex_expr()
        return self.parse_index_seq(expression)

    def parse_index_seq(self, base: Operation) -> Operation:
        """
        index_seq → '[' expr ']' index_seq | ε
        """
        while self.check(TokenKind.LSQUAREBRACKET):
            self.match(TokenKind.LSQUAREBRACKET)
            index = self.parse_expr()
            self.match(TokenKind.RSQUAREBRACKET)
            base = ast.IndexExpr(base, index)
        return base
    
    # ===========================================================
    # ======================= helper functions ==================
    # ===========================================================

    def is_expr_first_set(self) -> bool:
        """
        Check if the next token is in the first set of an expression.
        """
        return (
            self.check(TokenKind.NONE)
            or self.check(TokenKind.TRUE)
            or self.check(TokenKind.FALSE)
            or self.check(TokenKind.INTEGER)
            or self.check(TokenKind.STRING)
            or self.check(TokenKind.IDENTIFIER)
            or self.check(TokenKind.LROUNDBRACKET)  
            or self.check(TokenKind.LSQUAREBRACKET) 
            or self.check(TokenKind.NOT)
            or self.check(TokenKind.MINUS)  
    )

    def is_stmt_first_set(self) -> bool:
        """
        Check if the next token is in the first set of a statement.
        """
        return (
            self.is_expr_first_set()
            or self.check(TokenKind.PASS)
            or self.check(TokenKind.RETURN)
            or self.check(TokenKind.IF)
            or self.check(TokenKind.WHILE)
            or self.check(TokenKind.FOR)
        )