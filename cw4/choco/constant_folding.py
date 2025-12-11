# type: ignore

from dataclasses import dataclass

from xdsl.context import MLContext
from xdsl.dialects.builtin import IntegerAttr, ModuleOp
from xdsl.passes import ModulePass
from xdsl.pattern_rewriter import (
    GreedyRewritePatternApplier,
    PatternRewriter,
    PatternRewriteWalker,
    RewritePattern,
    op_type_rewrite_pattern,
)

from choco.dialects.choco_flat import *
from choco.dialects.choco_type import *


###############################################################################
############################## Helper Functions ###############################
###############################################################################

def get_literal_value(op: Operation):
    if isinstance(op, Literal):
        if isinstance(op.value, IntegerAttr):
            return op.value.parameters[0].data
        
        if isinstance(op.value, BoolAttr):
            return op.value.data
    return None


def is_literal(op: Operation):
    return isinstance(op, Literal) and isinstance(op.value, (IntegerAttr, BoolAttr))


def get_ssa_value(region: Region) -> SSAValue | None:
    last_op = region.ops.last
    if isinstance(last_op, Yield):
        return last_op.value
    return None

def is_bool_literal(op: Operation) -> bool:
    return isinstance(op, Literal) and isinstance(op.value, BoolAttr)


###############################################################################
############################# Binary Expression ###############################
###############################################################################

@dataclass
class BinaryExprRewriter(RewritePattern):

    @op_type_rewrite_pattern
    def match_and_rewrite(  # type: ignore reportIncompatibleMethodOverride
        self, expr: BinaryExpr, rewriter: PatternRewriter
    ) -> None:
        lhs_op = expr.lhs.op
        rhs_op = expr.rhs.op
        operator = expr.op.data

        if is_literal(lhs_op) and is_literal(rhs_op):
            lhs_value = get_literal_value(lhs_op)
            rhs_value = get_literal_value(rhs_op)
            result = None

            # Arithmetic operators
            if operator == "+":
                result = lhs_value + rhs_value
            elif operator == "-":
                result = lhs_value - rhs_value
            elif operator == "*":
                result = lhs_value * rhs_value
            elif operator == "//" and rhs_value != 0:
                result = lhs_value // rhs_value
            elif operator == "%" and rhs_value != 0:
                result = lhs_value % rhs_value

            # Comparison operators
            elif operator == "<":
                result = lhs_value < rhs_value
            elif operator == ">":
                result = lhs_value > rhs_value
            elif operator == "<=":
                result = lhs_value <= rhs_value
            elif operator == ">=":
                result = lhs_value >= rhs_value
            elif operator == "==":
                result = lhs_value == rhs_value
            elif operator == "!=":
                result = lhs_value != rhs_value

            if result is not None:
                new_constant = Literal.get(result)
                rewriter.replace_op(expr, [new_constant])
        return


###############################################################################
####################### Effectful Binary Expression ###########################
###############################################################################

@dataclass
class EffectfulBinaryExprRewriter(RewritePattern):

    @op_type_rewrite_pattern
    def match_and_rewrite(  # type: ignore reportIncompatibleMethodOverride
        self, expr: EffectfulBinaryExpr, rewriter: PatternRewriter
    ) -> None:
        operator = expr.op.data

        lhs_ssa_value = get_ssa_value(expr.lhs)
        rhs_ssa_value = get_ssa_value(expr.rhs)

        if lhs_ssa_value is not None and rhs_ssa_value is not None:
            lhs_defining_op = lhs_ssa_value.op
            rhs_defining_op = rhs_ssa_value.op

            if is_bool_literal(lhs_defining_op) and is_bool_literal(rhs_defining_op):
                lhs_value = lhs_defining_op.value.data
                rhs_value = rhs_defining_op.value.data

                result = None
                if operator == "and":
                    result = lhs_value and rhs_value
                elif operator == "or":
                    result = lhs_value or rhs_value

                if result is not None:
                    new_literal = Literal.get(result)
                    rewriter.replace_op(expr, [new_literal])


###############################################################################
############################## Unary Expression ###############################
###############################################################################

@dataclass
class UnaryExprRewriter(RewritePattern):
    @op_type_rewrite_pattern
    def match_and_rewrite(self, expr: UnaryExpr, rewriter: PatternRewriter) -> None:
        operator = expr.op.data
        operand_op = expr.value.op

        if is_literal(operand_op):
            operand_value = get_literal_value(operand_op)
            result = None

            if operator == "-":
                result = -operand_value
            elif operator == "not":
                result = not operand_value

            if result is not None:
                new_literal = Literal.get(result)
                rewriter.replace_op(expr, [new_literal])


###############################################################################
################################### Walker ####################################
###############################################################################

class ChocoFlatConstantFolding(ModulePass):
    name = "choco-flat-constant-folding"

    def apply(self, ctx: MLContext, op: ModuleOp) -> None:
        walker = PatternRewriteWalker(
            GreedyRewritePatternApplier(
                [
                    BinaryExprRewriter(),
                    EffectfulBinaryExprRewriter(),
                    UnaryExprRewriter(),
                ]
            )
        )

        walker.rewrite_module(op)