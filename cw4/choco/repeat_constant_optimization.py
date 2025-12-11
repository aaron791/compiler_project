# type: ignore

from xdsl.context import MLContext
from xdsl.dialects.builtin import ModuleOp
from xdsl.passes import ModulePass, PipelinePass

from choco.constant_folding import ChocoFlatConstantFolding
from choco.constant_propagation import ChocoFlatConstantPropagation
from choco.algebraic_simplification import ChocoFlatAlgebraicSimplification

class ChocoFlatRepeatConstantOptimization(ModulePass):
    name = "choco-flat-repeat-constant-optimization"

    def apply(self, ctx: MLContext, module: ModuleOp) -> None:
        stable = False
        iterations = 0
        max_iterations = 30

        pipeline = PipelinePass(
            (
                ChocoFlatConstantPropagation(),
                ChocoFlatConstantFolding(),
                ChocoFlatAlgebraicSimplification(),
            )
        )

        while not stable and iterations < max_iterations:
            iterations += 1
            previous_ir = str(module)

            pipeline.apply(ctx, module)

            current_ir = str(module)
            stable = previous_ir == current_ir