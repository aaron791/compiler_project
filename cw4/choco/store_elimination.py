# type: ignore

from dataclasses import dataclass
from typing import Set

from xdsl.context import MLContext
from xdsl.dialects.builtin import ModuleOp
from xdsl.ir import Operation, SSAValue
from xdsl.passes import ModulePass
from xdsl.pattern_rewriter import (
    GreedyRewritePatternApplier,
    PatternRewriter,
    PatternRewriteWalker,
    RewritePattern,
)

from choco.dialects.choco_flat import *

@dataclass
class StoreElimination(RewritePattern):
    live_memory_locations: Set[SSAValue]

    def __init__(self):
        self.live_memory_locations = set()

    def match_and_rewrite(self, op: Operation, rewriter: PatternRewriter):
        if isinstance(op, Load):
            self.process_load(op)
            return

        if isinstance(op, Store):
            self.process_store(op)
            return

    def process_load(self, op: Load):
        memloc = op.memloc
        self.live_memory_locations.add(memloc)

    def process_store(self, op: Store):
        memloc = op.memloc

        # Wenn die Speicheradresse ein GetAddress oder IndexString ist, ignoriere sie
        if isinstance(memloc.op, (GetAddress, IndexString)):
            return

        # Wenn die Speicheradresse nicht in der aktuellen Funktion ist, ignoriere sie
        if self.get_func_def(memloc) is not self.get_func_def(op):
            return
        
        # Wenn die Speicheradresse in einer Schleife ist, ignoriere sie
        if self.is_inside_loop(op):
            self.live_memory_locations.discard(memloc)
            return

        # Wenn die Speicheradresse nicht live ist, entfernen store 
        if memloc not in self.live_memory_locations:
            op.detach()
            op.erase()
            return

        # Wenn die Speicheradresse live ist, makiere sie nicht mehr live
        self.live_memory_locations.discard(memloc)
    
    def get_func_def(self, node: Operation | SSAValue) -> FuncDef | None:
        if isinstance(node, SSAValue):
            node = node.op  

        while node is not None:
            if isinstance(node, FuncDef):
                return node 
            node = node.parent_op()  

        return None  

    def is_inside_loop(self, op: Operation) -> bool:
        current_op = op.parent_op()
        while current_op is not None:
            if current_op.name in {"choco_ir.for", "choco_ir.while"}:
                return True
            current_op = current_op.parent_op()

        return False



class ChocoFlatStoreElimination(ModulePass):
    name = "choco-flat-store-elimination"

    def apply(self, ctx: MLContext, op: ModuleOp) -> None:
        walker = PatternRewriteWalker(
            GreedyRewritePatternApplier(
                [
                    StoreElimination()
                ]
            ),
            walk_regions_first=False,
            walk_reverse=True
        )

        walker.rewrite_module(op)