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
############################## GlobalVarAnalyzer ##############################
###############################################################################

@dataclass
class FuncDefRewriter(RewritePattern):
    store_cache: dict[SSAValue, SSAValue] = None
    func_global_map: dict[str, set[SSAValue]] = None

    def __post_init__(self):
        if self.store_cache is None:
            self.store_cache = {}
        if self.func_global_map is None:
            self.func_global_map = {}

    @op_type_rewrite_pattern
    def match_and_rewrite(self, op: FuncDef, rewriter: PatternRewriter) -> None:
        self.store_cache.clear() 

        for inner_op in op.func_body.ops:
            self.process_operation(inner_op, rewriter)

    def process_operation(self, op: Operation, rewriter: PatternRewriter) -> None:
        # Überspringe verschachtelte Funktionen, weil diese auch schon verarbeitet wurden
        if isinstance(op, FuncDef):
            return

        if isinstance(op, (While, For)):
            self.store_cache.clear()  
            return

        # Verarbeite Store-Operationen
        if isinstance(op, Store):
            self.process_store(op)

        # Verarbeite Load-Operationen
        if isinstance(op, Load):
            self.process_load(op, rewriter)

        # Verarbeite CallExpr-Operationen
        if isinstance(op, CallExpr):
            self.process_call_expr(op)

        # Iteriere durch alle Regionen der Operation
        for region in op.regions:
            for block in region.blocks:
                for inner_op in block.ops:
                    self.process_operation(inner_op, rewriter)

    def process_store(self, op: Store) -> None:
        # Speichere den Wert der Store-Operation im Cache
        self.store_cache[op.memloc] = op.value

    def process_load(self, op: Load, rewriter: PatternRewriter) -> None:
        # Überprüfen, ob der Speicherort im Cache existiert
        if op.memloc in self.store_cache:
            cached_value = self.store_cache[op.memloc]

            if cached_value.type == op.result.type:
                rewriter.replace_op(op, [], [cached_value])

    def process_call_expr(self, op: CallExpr) -> None:
        func_name = op.func_name.data

        if func_name in self.func_global_map:    
            global_vars = self.func_global_map[func_name]

            # Wenn globale Variablen existieren, clear die store_cache
            if global_vars:
                self.store_cache.clear()  
    
###############################################################################
################################### Walker ####################################
###############################################################################

class ChocoFlatRedundantLoadElimination(ModulePass):
    name = "choco-flat-redundant-load-elimination"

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