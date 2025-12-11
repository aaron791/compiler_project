# type: ignore

from dataclasses import dataclass

from xdsl.ir import BlockArgument
from xdsl.context import MLContext
from xdsl.dialects.builtin import ModuleOp
from xdsl.passes import ModulePass
from xdsl.pattern_rewriter import (
    PatternRewriter,
    RewritePattern,
    op_type_rewrite_pattern,
)

from choco.dialects.choco_flat import *
from choco.dialects.choco_type import *

###############################################################################
############################## GlobalVarAnalyzer ##############################
###############################################################################

class GlobalVarAnalyzer:
    def __init__(self):
        self.global_vars = set()
        self.func_global_map = {}

    def is_global(self, memloc: Operation) -> bool:
        return not isinstance(memloc, BlockArgument)

    def get_func_globals(self, func_def: FuncDef) -> set:
        """
        Analysiert eine Funktion und sammelt ihre globalen Variablen.
        """
        def walk_operation(op: Operation) -> None:
            if isinstance(op, (Store, Load)) and self.is_global(op.memloc):
                self.global_vars.add(op.memloc)

            for region in op.regions:
                for block in region.blocks:
                    for inner_op in block.ops:
                        walk_operation(inner_op)

        self.global_vars.clear()
        for op in func_def.func_body.ops:
            walk_operation(op)

        return self.global_vars

    def get_func_global_map(self, module: ModuleOp) -> dict[str, set[SSAValue]]:
        """
        Analysiert alle Funktionen und erstellt eine Map.
        Die Map enthält den Funktionsnamen als Schlüssel und die globalen Variablen der Funktion als Wert.
        """
        def walk_operation(op: Operation) -> None:
            if isinstance(op, FuncDef):
                global_vars = self.get_func_globals(op)
                self.func_global_map[op.func_name.data] = global_vars

            for region in op.regions:
                for block in region.blocks:
                    for inner_op in block.ops:
                        walk_operation(inner_op)

        self.func_global_map.clear()
        for op in module.ops:
            walk_operation(op)

        return self.func_global_map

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

###############################################################################
########################## Constant Propagation ###############################
###############################################################################

@dataclass
class FuncDefRewriter(RewritePattern):
    constant_map: dict[SSAValue, Literal] = None
    func_global_map: dict[str, set[SSAValue]] = None

    def __post_init__(self):
        if self.constant_map is None:
            self.constant_map = {}
        if self.func_global_map is None:
            self.func_global_map = {}


    @op_type_rewrite_pattern
    def match_and_rewrite(self, op: FuncDef, rewriter: PatternRewriter) -> None:
        self.constant_map.clear()

        # Iteriere durch alle Operationen im Funktionskörper
        for inner_op in op.func_body.ops:
            self.process_operation(inner_op, rewriter)


    def process_operation(self, op: Operation, rewriter: PatternRewriter) -> None:
        # Überspringe verschachtelte Funktionen, weil diese auch schon verarbeitet wurden
        if isinstance(op, FuncDef):
            return
        
        # Überspringe Kontrollflussstrukturen
        if isinstance(op, (While, For)):
            self.constant_map.clear()
            return

        # Verarbeite Store-Operationen
        if isinstance(op, Store):
            self.process_store(op)

        # Verarbeite CallExpr-Operationen
        if isinstance(op, CallExpr):
            self.process_call_expr(op)

        # Verarbeite Load-Operationen
        if isinstance(op, Load):
            self.process_load(op, rewriter)

        # Iteriere durch alle Regionen der Operation
        for region in op.regions:
            for block in region.blocks:
                for inner_op in block.ops:
                    self.process_operation(inner_op, rewriter)


    def process_store(self, op: Store) -> None:
        if isinstance(op.value, BlockArgument):
            return

        literal_op = op.value.op
        value = get_literal_value(literal_op)
        target = op.memloc

        # value ist eine konstante
        if value is not None:
            self.constant_map[target] = literal_op
        
        # value ist keine konstante 
        # und in target war davor eine konstante
        elif target in self.constant_map:
            del self.constant_map[target]


    def process_load(self, op: Load, rewriter: PatternRewriter) -> None:
        # Überprüfen, ob ein konstanter Wert für den Speicherort existiert
        if op.memloc in self.constant_map:
            constant = self.constant_map[op.memloc]
            
            # Erstelle eine Kopie des konstanten Werts
            cloned_constant = Literal.get(get_literal_value(constant))
            
            # Ersetze die Load-Operation durch den konstanten Wert
            rewriter.replace_op(op, [cloned_constant])


    def process_call_expr(self, op: CallExpr) -> None:
        func_name = op.func_name.data

        # print func global map
        if func_name in self.func_global_map:    
            global_vars = self.func_global_map[func_name]
            
            # Wenn globale Variablen existieren, clear die constant_map
            if global_vars:
                self.constant_map.clear()
                

###############################################################################
################################### Walker ####################################
###############################################################################

class ChocoFlatConstantPropagation(ModulePass):
    name = "choco-flat-constant-propagation"

    def apply(self, ctx: MLContext, op: ModuleOp) -> None:
        analyzer = GlobalVarAnalyzer()
        func_global_map = analyzer.get_func_global_map(op)

        rewriter = FuncDefRewriter(func_global_map=func_global_map)

        # Iteriere durch alle Operationen
        def walk_operation(operation: Operation):
            if isinstance(operation, FuncDef):
                rewriter.match_and_rewrite(operation, PatternRewriter(current_operation=operation))

            # Iteriere durch alle Regionen der Operation
            for region in operation.regions:
                for block in region.blocks:
                    for inner_op in block.ops:
                        walk_operation(inner_op)

        for operation in op.ops:
            walk_operation(operation)