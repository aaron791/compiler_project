# type: ignore

from dataclasses import dataclass
from xdsl.context import MLContext
from xdsl.dialects.builtin import ModuleOp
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

def get_integer_literal_value(op: Operation):
    if isinstance(op, Literal):
        if isinstance(op.value, IntegerAttr):
            return op.value.parameters[0].data
    return None

def is_integer_literal(op: Operation):
    return isinstance(op, Literal) and isinstance(op.value, IntegerAttr)

###############################################################################
######################### Algebraic Simplification ############################
###############################################################################

@dataclass
class AlgebraicSimplification(RewritePattern):
    @op_type_rewrite_pattern
    def match_and_rewrite(self, expr: BinaryExpr, rewriter: PatternRewriter) -> None:
        lhs_op = expr.lhs.op
        rhs_op = expr.rhs.op


        ###############################################################################################
        ################################### Form: a + x oder x + a ####################################
        ###############################################################################################

        if (is_integer_literal(lhs_op) and isinstance(rhs_op, Literal)) or \
           (is_integer_literal(rhs_op) and isinstance(lhs_op, Literal)):
            
            self.simplify_literals(expr, rewriter)
            return


        ###############################################################################################
        ################################### Form: (a + x) + b oder (x + a) + b #######################
        ###############################################################################################

        if isinstance(lhs_op, BinaryExpr) and is_integer_literal(rhs_op):
            outer_expr = expr
            inner_expr = lhs_op
            inner_op = inner_expr.op.data
            outer_op = outer_expr.op.data

            ###############################################################################################
            ################################ Form: (a + x) + b ############################################
            ###############################################################################################

            if is_integer_literal(inner_expr.lhs.op):
                a = get_integer_literal_value(inner_expr.lhs.op)
                x = inner_expr.rhs.op
                b = get_integer_literal_value(outer_expr.rhs.op)

                if a is None or b is None:
                    return  # Keine Vereinfachung möglich

                if inner_op == "+" and outer_op == "+":
                    result = a + b
                    new_operator = "+"
                elif inner_op == "*" and outer_op == "*":
                    result = a * b
                    new_operator = "*"
                else:
                    return

                new_constant = Literal.get(result)
                new_expr = BinaryExpr.build(
                    properties={"op": StringAttr(new_operator)},
                    operands=[x, new_constant.results[0]],
                    result_types=[outer_expr.result.type],
                )

                # Ersetze den ursprünglichen Ausdruck
                rewriter.replace_op(outer_expr, [new_constant, new_expr], [new_expr.results[0]])
                rewriter.erase_op(inner_expr)

                return
                
            ###############################################################################################
            ################################ Form: (x + a) + b ############################################
            ###############################################################################################

            if is_integer_literal(inner_expr.rhs.op):
                x = inner_expr.lhs.op
                a = get_integer_literal_value(inner_expr.rhs.op)
                b = get_integer_literal_value(outer_expr.rhs.op)

                if a is None or b is None:
                    return  # Keine Vereinfachung möglich

                if inner_op == "+" and outer_op == "+":
                    result = a + b
                    new_operator = "+"
                elif inner_op == "*" and outer_op == "*":
                    result = a * b
                    new_operator = "*"
                elif inner_op == "*" and outer_op == "//":
                    if a % b != 0:
                        return
                    result = a // b
                    new_operator = "*"
                elif inner_op == "%" and outer_op == "%":
                    if a % b != 0:
                        return  
                    result = b
                    new_operator = "%"
                else:
                    return

                new_constant = Literal.get(result)
                new_expr = BinaryExpr.build(
                    properties={"op": StringAttr(new_operator)},
                    operands=[x, new_constant.results[0]],
                    result_types=[outer_expr.result.type],
                )

                # Ersetze den ursprünglichen Ausdruck
                rewriter.replace_op(outer_expr, [new_constant, new_expr], [new_expr.results[0]])
                rewriter.erase_op(inner_expr)

                return


        ###############################################################################################
        ################################### Form: a + (b + x) oder a + (x + b) ########################
        ###############################################################################################

        if is_integer_literal(lhs_op) and isinstance(rhs_op, BinaryExpr):
            outer_expr = expr
            inner_expr = rhs_op
            inner_op = inner_expr.op.data
            outer_op = outer_expr.op.data

            ##########################################################################################
            ################################### Form: a + (b + x) ####################################
            ##########################################################################################

            if is_integer_literal(inner_expr.lhs.op):
                a = get_integer_literal_value(outer_expr.lhs.op)
                b = get_integer_literal_value(inner_expr.lhs.op)
                x = inner_expr.rhs.op
                
                if a is None or b is None:
                    return  # Keine Vereinfachung möglich

                if inner_op == "+" and outer_op == "+":
                    result = a + b
                    new_operator = "+"
                elif inner_op == "*" and outer_op == "*":
                    result = a * b
                    new_operator = "*"
                else:
                    return

                new_constant = Literal.get(result)
                new_expr = BinaryExpr.build(
                    properties={"op": StringAttr(new_operator)},
                    operands=[x, new_constant.results[0]],
                    result_types=[outer_expr.result.type],
                )

                # Ersetze den ursprünglichen Ausdruck
                rewriter.replace_op(outer_expr, [new_constant, new_expr], [new_expr.results[0]])
                rewriter.erase_op(inner_expr)

                return

            

            #############################################################################################
            ################################ Form: a + (x + b) ##########################################
            #############################################################################################

            if is_integer_literal(inner_expr.rhs.op):
                a = get_integer_literal_value(outer_expr.lhs.op)
                x = inner_expr.lhs.op
                b = get_integer_literal_value(inner_expr.rhs.op)
                
                if a is None or b is None:
                    return  # Keine Vereinfachung möglich

                if inner_op == "+" and outer_op == "+":
                    result = a + b
                    new_operator = "+"
                elif inner_op == "*" and outer_op == "*":
                    result = a * b
                    new_operator = "*"
                else:
                    return

                new_constant = Literal.get(result)
                new_expr = BinaryExpr.build(
                    properties={"op": StringAttr(new_operator)},
                    operands=[x, new_constant.results[0]],
                    result_types=[outer_expr.result.type],
                )

                # Ersetze den ursprünglichen Ausdruck
                rewriter.replace_op(outer_expr, [new_constant, new_expr], [new_expr.results[0]])
                rewriter.erase_op(inner_expr)

                return

    ###############################################################################
    ############################# Simplify Literals ###############################
    ###############################################################################

    def simplify_literals(self, expr: BinaryExpr, rewriter: PatternRewriter) -> None:          
        lhs_val = get_integer_literal_value(expr.lhs.op)
        rhs_val = get_integer_literal_value(expr.rhs.op)
        operator = expr.op.data

        # x * 1 -> x, 1 * x -> x
        if operator == "*" and rhs_val == 1:
            rewriter.replace_op(expr, [], [expr.lhs])
            return
        if operator == "*" and lhs_val == 1:
            rewriter.replace_op(expr, [], [expr.rhs])
            return

        # x * 0 or 0 * x -> 0
        if operator == "*" and (rhs_val == 0 or lhs_val == 0):
            new_constant = Literal.get(0)
            rewriter.replace_op(expr, [new_constant])
            return

        # x + 0 or 0 + x -> x
        if operator == "+" and rhs_val == 0:
            rewriter.replace_op(expr, [], [expr.lhs])
            return
        if operator == "+" and lhs_val == 0:
            rewriter.replace_op(expr, [], [expr.rhs])
            return

        # x - 0 -> x
        if operator == "-" and rhs_val == 0:
            rewriter.replace_op(expr, [], [expr.lhs])
            return 
        

class ChocoFlatAlgebraicSimplification(ModulePass):
    name = "choco-flat-algebraic-simplification"

    def apply(self, ctx: MLContext, op: ModuleOp) -> None:
        walker = PatternRewriteWalker(
            GreedyRewritePatternApplier(
                [
                    AlgebraicSimplification()
                ]
            )
        )

        walker.rewrite_module(op)
