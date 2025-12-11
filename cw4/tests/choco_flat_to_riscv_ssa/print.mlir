// RUN: choco-opt -p "choco-flat-to-riscv-ssa" "%s" | filecheck "%s"

//
// print(5)
//

builtin.module {
  "choco_ir.func_def"() <{"func_name" = "_main", "return_type" = !choco_ir.named_type<"<None>">}> ({
    %0 = "choco_ir.literal"() <{"value" = 5 : i32}> : () -> !choco_ir.named_type<"int">
    "choco_ir.call_expr"(%0) <{"func_name" = "print"}> : (!choco_ir.named_type<"int">) -> ()
  }) : () -> ()
}

// CHECK:       builtin.module {
// CHECK-NEXT:    "riscv_ssa.func"() <{"func_name" = "_main"}> ({
// CHECK-NEXT:      %0 = "riscv_ssa.li"() <{"immediate" = 5 : i32}> : () -> !riscv_ssa.reg
// CHECK-NEXT:      "riscv_ssa.call"(%0) <{"func_name" = "print"}> : (!riscv_ssa.reg) -> ()
// CHECK-NEXT:    }) : () -> ()
// CHECK-NEXT:  }