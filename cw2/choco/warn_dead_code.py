from __future__ import annotations

from dataclasses import dataclass, field
from io import StringIO

from typing import Dict, Set, Optional

from xdsl.context import MLContext
from xdsl.dialects.builtin import ModuleOp
from xdsl.passes import ModulePass
from xdsl.printer import Printer

from choco.ast_visitor import Visitor
from choco.dialects.choco_ast import *


class DeadCodeError(Exception):
    pass


@dataclass
class UnreachableStatementsError(DeadCodeError):
    """Raised when some statements are unreachable."""

    def __str__(self) -> str:
        return "Program contains unreachable statements."


@dataclass
class UnreachableExpressionError(DeadCodeError):
    """Raised when parts of an expression is unreachable."""

    def __str__(self) -> str:
        return "Program contains unreachable expressions."


@dataclass
class UnusedStoreError(DeadCodeError):
    """Raised when a store operation is unused."""

    op: Assign

    def __str__(self) -> str:
        stream = StringIO()
        printer = Printer(stream=stream)
        print("The following store operation is unused: ", file=stream)
        printer.print_op(self.op)
        return stream.getvalue()


@dataclass
class UnusedVariableError(DeadCodeError):
    """Raised when a variable is unused."""

    name: str

    def __str__(self) -> str:
        return f"The following variable is unused: {self.name}."


@dataclass
class UnusedArgumentError(DeadCodeError):
    """Raised when a function argument is unused."""

    name: str

    def __str__(self) -> str:
        return f"The following function argument is unused: {self.name}."


@dataclass
class UnusedFunctionError(DeadCodeError):
    """Raised when a function is unused."""

    name: str

    def __str__(self) -> str:
        return f"The following function is unused: {self.name}."


@dataclass
class UnusedExpressionError(DeadCodeError):
    """Raised when the result of an expression is unused."""

    expr: Operation

    def __str__(self) -> str:
        stream = StringIO()
        printer = Printer(stream=stream)
        print("The following expression is unused: ", file=stream)
        printer.print_op(self.expr)
        return stream.getvalue()

# ==============================================================================
# =============================== UNUSED EXPR ==================================
# ==============================================================================

@dataclass
class UnusedExpressionVisitor(Visitor):
    def traverse_program(self, op: Program):
        for stmt in op.stmts.ops:
            self.check_unused_expression(stmt)

        for def_op in op.defs.ops:
            if isinstance(def_op, FuncDef):
                self.traverse_func_def(def_op)

    def traverse_func_def(self, op: FuncDef):
        for stmt in op.func_body.ops:
            self.check_unused_expression(stmt)

    def check_unused_expression(self, stmt: Operation):
        if isinstance(stmt, (BinaryExpr, UnaryExpr, Literal)):
            raise UnusedExpressionError(stmt)
        
        if isinstance(stmt, CallExpr):
            if not self.is_function_side_effect_free(stmt):
                raise UnusedExpressionError(stmt)

    def is_function_side_effect_free(self, op: Operation) -> bool:
        if isinstance(op, CallExpr):
            if isinstance(op.func, ExprName):
                func_name = op.func.id.data

                if func_name in {"print", "println"}:
                    return False
        return True

# ==============================================================================
# ======================= UNUSED VAR, ARG, FUNC STORE ==========================
# ==============================================================================

@dataclass
class UnusedVisitor(Visitor):
    used_variables: Set[str] = field(default_factory=set)
    used_functions: Set[str] = field(default_factory=set)
    declared_variables: Set[str] = field(default_factory=set)
    declared_functions: Set[str] = field(default_factory=set)
    last_assignments: Dict[str, Assign] = field(default_factory=dict)

    def visit_var_def(self, op: VarDef):
        # makiere die Variable als deklariert
        typed_var = op.typed_var.op
        assert isinstance(typed_var, TypedVar)
        var_name = typed_var.var_name.data
        self.declared_variables.add(var_name)

    def traverse_assign(self, op: Assign):
        # aktualisiere die Variable
        target_op = op.target.op
        if isinstance(target_op, ExprName):
            var_name = target_op.id.data

            # check, ob die Variable vorher verwendet wurde
            if var_name in self.last_assignments:
                if var_name not in self.used_variables:
                    raise UnusedStoreError(self.last_assignments[var_name])

            # aktualisiere die Variable
            self.last_assignments[var_name] = op

            if var_name in self.used_variables:
                self.used_variables.remove(var_name)

        self.traverse(op.value.op)

    def visit_expr_name(self, op: ExprName):
        # markiere die Variable als verwendet
        var_name = op.id.data
        self.used_variables.add(var_name)


    def visit_func_def(self, op: FuncDef):
        # markiere funktion als deklariert
        func_name = op.func_name.data
        self.declared_functions.add(func_name)

        # erstelle einen neuen Visitor für den Funktionsblock
        func_visitor = UnusedVisitor()

        # Füge Funktionsparameter hinzu
        for param in op.params.ops:
            assert isinstance(param, TypedVar)
            param_name = param.var_name.data
            func_visitor.declared_variables.add(param_name)

        func_visitor.traverse_block(op.func_body.block)
        
        # Überprüfe unbenutzte Parameter
        for param_name in func_visitor.declared_variables:
            if param_name not in func_visitor.used_variables:
                raise UnusedArgumentError(param_name)

        func_visitor.check_unused()
        
    def visit_call_expr(self, op: CallExpr):
        # markiere funktion als verwendet
        func_name = op.func.data
        self.used_functions.add(func_name)

    def traverse_block(self, block: Block):
        for op in block.ops:
            self.traverse(op)

    def check_unused(self):
        # Überprüfe unbenutzte Variablen
        for var_name in self.declared_variables:
            if var_name not in self.used_variables:
                raise UnusedVariableError(var_name)

        # Überprüfe unbenutzte Funktionen
        for func_name in self.declared_functions:
            if func_name not in self.used_functions:
                raise UnusedFunctionError(func_name)

        # Überprüfe ungenutzte Zuweisungen
        for var_name, assign_op in self.last_assignments.items():
            if var_name not in self.used_variables:
                raise UnusedStoreError(assign_op)

# ==============================================================================
# ================= UNREACHABLE CODE, UNREACHABLE EXPRESSION ===================
# ==============================================================================

@dataclass
class UnreachableCodeVisitor(Visitor):
    unreachable: bool = False 
    variable_values: Dict[str, int | bool | str] = field(default_factory=dict)

    def visit_var_def(self, op: VarDef):
        """
        Speichert den Initialwert einer Variablen, falls vorhanden.
        """
        typed_var = op.typed_var.op
        assert isinstance(typed_var, TypedVar)
        var_name = typed_var.var_name.data

        if op.literal.blocks:
            literal_op = op.literal.op
            assert isinstance(literal_op, Literal)
            value = self._extract_literal_value(literal_op)
            if value is not None:
                self.variable_values[var_name] = value

    def visit_assign(self, op: Assign):
        """
        Aktualisiert den Wert einer Variablen bei einer Zuweisung.
        """
        target_op = op.target.op
        if isinstance(target_op, ExprName):
            var_name = target_op.id.data
            value_op = op.value.op
            value = self._evaluate_expression(value_op)
            if value is not None: 
                self.variable_values[var_name] = value

    def traverse_block(self, block: Block):
        if self.unreachable:
            raise UnreachableStatementsError()

        self.unreachable = False
        for op in block.ops:
            self.traverse(op)


    def visit_return(self, op: Return):
        if self.unreachable:
            raise UnreachableStatementsError()
        self.unreachable = True


    def traverse_if(self, op: If):
        cond = op.cond.op
        self.traverse(cond)

        result = self._evaluate_expression(cond)
        if result is True:
            # Der `else`-Block ist unreachable
            if not isinstance(op.orelse.op, Pass):
                raise UnreachableStatementsError()
        elif result is False:
            # Der `then`-Block ist unreachable
            if not isinstance(op.then.op, Pass):
                raise UnreachableStatementsError()
        else:
            self.traverse_block(op.then.block)
            self.traverse_block(op.orelse.block)


    def traverse_while(self, op: While):
        cond = op.cond.op
        self.traverse(cond)

        print(f"Visiting while condition: {cond}")
        result = self._evaluate_expression(cond)
        print(f"Evaluating while condition: {result}")
        if result is False:
            raise UnreachableStatementsError()
        
        self.traverse_block(op.body.block)

    def visit_binary_expr(self, op: BinaryExpr):
        operator = op.op.data

        lhs = result = self._evaluate_expression(op.lhs.op)

        if operator == "and":
            if lhs is False:
                # Wenn der linke Operand False ist, wird der rechte Operand nie ausgewertet
                self.unreachable = True
                raise UnreachableExpressionError()
            self.traverse(op.rhs.op)

        elif operator == "or":
            if lhs is True:
                # Wenn der linke Operand True ist, wird der rechte Operand nie ausgewertet
                self.unreachable = True
                raise UnreachableExpressionError()
            self.traverse(op.rhs.op)

    def _extract_literal_value(self, literal_op: Literal) -> int | bool | str | None:
        value = literal_op.value
        if isinstance(value, IntegerAttr):
            return value.value.data
        elif isinstance(value, BoolAttr):
            return value.data
        elif isinstance(value, StringAttr):
            return value.data
        return None

    def _evaluate_expression(self, expr: Operation) -> int | bool | str | None:
        evaluator = ExpressionEvaluatorVisitor(variable_values=self.variable_values)
        evaluator.traverse(expr)
        return evaluator.result

# ==============================================================================
# ======================= CONDITION EVALUATOR VISITOR ==========================
# ==============================================================================

@dataclass
class ExpressionEvaluatorVisitor(Visitor):
    """
    Visitor zur Auswertung von Bedingungen zur Kompilierzeit.

    Traversiert Bedingungen und bestimmt deren Wert:
    - True: Bedingung ist wahr.
    - False: Bedingung ist falsch.
    - None: Bedingung kann nicht ausgewertet werden.
    """
    variable_values: Dict[str, int | bool | str] = field(default_factory=dict)
    result: Optional[bool | int | str] = None

    def visit_literal(self, op: Literal):
        value = op.value
        if isinstance(value, BoolAttr):
            self.result = value.data
        elif isinstance(value, IntegerAttr):
            self.result = value.value.data
        elif isinstance(value, StringAttr):
            self.result = value.data
        else:
            self.result = None

    def visit_expr_name(self, op: ExprName):
        # Hole den Wert der Variable aus den gespeicherten Werten
        var_name = op.id.data
        self.result = self.variable_values.get(var_name, None)
        print(f"Evaluating variable '{var_name}': {self.result}")

    def visit_unary_expr(self, op: UnaryExpr):
        operand_visitor = ExpressionEvaluatorVisitor(variable_values=self.variable_values)
        operand_visitor.traverse(op.value.op)
        operand = operand_visitor.result

        if operand is not None:
            if op.op.data == "-":
                if isinstance(operand, int):
                    self.result = -operand
                else:
                    self.result = None
            elif op.op.data == "not":
                if isinstance(operand, bool):
                    self.result = not operand
                else:
                    self.result = None
            else:
                raise ValueError(f"Unsupported unary operator: {op.op.data}")
        else:
            self.result = None

    def visit_binary_expr(self, op: BinaryExpr):
        lhs_visitor = ExpressionEvaluatorVisitor(variable_values=self.variable_values)
        rhs_visitor = ExpressionEvaluatorVisitor(variable_values=self.variable_values)

        lhs_visitor.traverse(op.lhs.op)
        rhs_visitor.traverse(op.rhs.op)

        lhs = lhs_visitor.result
        rhs = rhs_visitor.result

        if op.op.data == "and":
            if isinstance(lhs, bool) and isinstance(rhs, bool):
                self.result = lhs and rhs

        elif op.op.data == "or":
            if isinstance(lhs, bool) and isinstance(rhs, bool):
                self.result = lhs or rhs

        elif op.op.data in {"==", "<", ">", "<=", ">=", "!="}:
            if lhs is not None and rhs is not None:
                self.result = eval(f"{repr(lhs)} {op.op.data} {repr(rhs)}")

        elif op.op.data in {"+", "-", "*", "//"}:
            if isinstance(lhs, int) and isinstance(rhs, int):
                if op.op.data == "+":
                    self.result = lhs + rhs
                elif op.op.data == "-":
                    self.result = lhs - rhs
                elif op.op.data == "*":
                    self.result = lhs * rhs
                elif op.op.data == "//":
                    if rhs == 0:
                        raise ZeroDivisionError("Division by zero in constant evaluation")
                    self.result = lhs // rhs
        else:
            raise ValueError(f"Unsupported binary operator: {op.op.data}")

# ==============================================================================
# =============================== MAIN =========================================
# ==============================================================================

def warn_dead_code(_: MLContext, module: ModuleOp):
    program = module.ops.first
    assert isinstance(program, Program)

    unused_visitor = UnusedVisitor()
    unreachable_visitor = UnreachableCodeVisitor()
    unused_expr_visitor = UnusedExpressionVisitor()

    try:
        # Analysiere unbenutzte Ausdrücke
        unused_expr_visitor.traverse(program)

        # Analysiere unreachable code
        unreachable_visitor.traverse(program)

        # Analysiere ungenutzte Elemente
        unused_visitor.traverse(program)
        unused_visitor.check_unused()

    except DeadCodeError as e:
        print(f"[Warning] Dead code found: {e}")

class WarnDeadCode(ModulePass):
    name = "warn-dead-code"

    def apply(self, ctx: MLContext, op: ModuleOp) -> None:
        warn_dead_code(ctx, op)