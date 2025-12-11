# type: ignore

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
from riscv.ssa_dialect import *


class LiteralPattern(RewritePattern):
    @op_type_rewrite_pattern
    def match_and_rewrite(self, op: Literal, rewriter: PatternRewriter):
        value = op.value
        if isinstance(value, IntegerAttr):
            constant = LIOp(op.value)
            rewriter.replace_op(op, [constant])
            return

        if isinstance(value, BoolAttr):
            if value.data is True:
                constant = LIOp(1)
                rewriter.replace_op(op, [constant])
                return
            
            if value.data is False:
                constant = LIOp(0)
                rewriter.replace_op(op, [constant])
                return

        if isinstance(value, NoneAttr):
            # None is represented as 0
            constant = LIOp(0)
            rewriter.replace_op(op, [constant])
            return

        if isinstance(value, StringAttr):
            # Strings werden wie Listen behandelt
            s = value.data
            n = len(s)
            
            # Speichergröße ist (n + 1) * 4 Bytes (1 für die Länge, 4 für jeden Char)
            size_in_bytes = LIOp((n + 1) * 4)
            rewriter.insert_op_before_matched_op(size_in_bytes)

            # Speicher allozieren
            malloc = CallOp("_malloc", [size_in_bytes], has_result=True)
            rewriter.insert_op_before_matched_op(malloc)
            base_ptr = malloc.result

            # base_ptr in ein Register speichern
            base_ptr_reg = AllocOp()
            rewriter.insert_op_before_matched_op(base_ptr_reg)
            rewriter.insert_op_before_matched_op(SWOp(base_ptr, base_ptr_reg, 0))

            # länge der Liste an base_ptr + 0 speichern
            len_val = LIOp(n)
            rewriter.insert_op_before_matched_op(len_val)
            rewriter.insert_op_before_matched_op(SWOp(len_val, base_ptr, 0))

            # char speichern an base_ptr + 4, base_ptr + 8, ...
            for i, c in enumerate(s):
                char_val = LIOp(ord(c)) # char in ASCII umwandeln
                rewriter.insert_op_before_matched_op(char_val)
                rewriter.insert_op_before_matched_op(SWOp(char_val, base_ptr, 4 * (i + 1)))

            # Ersetze Literal durch geladenen base_ptr
            rewriter.replace_op(op, [LWOp(base_ptr_reg, 0)])
            return

        raise NotImplementedError()

class CallPattern(RewritePattern):
    @op_type_rewrite_pattern
    def match_and_rewrite(self, op: CallExpr, rewriter: PatternRewriter):
        if op.func_name.data == "len":
            zero = LIOp(0)
            maybe_fail = BEQOp(op.args[0], zero, f"_error_len_none")
            read_size = LWOp(op.args[0], 0)
            rewriter.replace_op(op, [zero, maybe_fail, read_size])
            return

        call = CallOp(op.func_name, op.args, has_result=bool(len(op.results)))
        rewriter.replace_op(op, [call])


class AllocPattern(RewritePattern):
    @op_type_rewrite_pattern
    def match_and_rewrite(self, alloc_op: Alloc, rewriter: PatternRewriter):
        alloca = AllocOp() # Alloziert 4 Bytes für eine einfache Variable
        rewriter.replace_op(alloc_op, [alloca])


class StorePattern(RewritePattern):
    @op_type_rewrite_pattern
    def match_and_rewrite(self, store_op: Store, rewriter: PatternRewriter):
        store = SWOp(store_op.value, store_op.memloc, 0)  # Offset 0 für einfache Variablen
        rewriter.replace_op(store_op, [store])


class LoadPattern(RewritePattern):
    @op_type_rewrite_pattern
    def match_and_rewrite(self, load_op: Load, rewriter: PatternRewriter):
        load = LWOp(load_op.memloc, 0)  # Offset 0 für einfache Variablen
        rewriter.replace_op(load_op, [load])


class UnaryExprPattern(RewritePattern):
    @op_type_rewrite_pattern
    def match_and_rewrite(self, unary_op: UnaryExpr, rewriter: PatternRewriter):
        value = unary_op.value
        op = unary_op.op.data

        # Arithmetische Negation:
        if op == "-":
            # Ersetze "-x" durch "0 - x"
            zero = LIOp(0)
            rewriter.insert_op_before_matched_op(zero)

            neg = SubOp(zero, value)
            rewriter.replace_op(unary_op, [neg])
            return

        # Logische Negation:
        if op == "not":
            # Ersetze "not x" durch "(x < 1)"
            one = LIOp(1)
            rewriter.insert_op_before_matched_op(one)

            not_op = SLTOp(value, one)
            rewriter.replace_op(unary_op, [not_op])
            return

        raise NotImplementedError()


class BinaryExprPattern(RewritePattern):
    @op_type_rewrite_pattern
    def match_and_rewrite(self, bin_op: BinaryExpr, rewriter: PatternRewriter):
        op = bin_op.op.data
        lhs = bin_op.lhs
        rhs = bin_op.rhs

        # Arithmetische Operatoren
        if op == "+":
            add = AddOp(lhs, rhs)
            rewriter.replace_op(bin_op, [add])
            return

        if op == "-":
            sub = SubOp(lhs, rhs)
            rewriter.replace_op(bin_op, [sub])
            return

        if op == "*":
            mul = MULOp(lhs, rhs)
            rewriter.replace_op(bin_op, [mul])
            return

        if op == "//":
            div = DIVOp(lhs, rhs)
            rewriter.replace_op(bin_op, [div])
            return

        if op == "%":
            rem = REMOp(lhs, rhs)
            rewriter.replace_op(bin_op, [rem])
            return

        # Vergleichsoperatoren
        if op == "==":
            # Ersetze "x == y" durch "(x - y) < 1 && (y - x) < 1"
            diff = SubOp(lhs, rhs)
            rewriter.insert_op_before_matched_op(diff)
            neg_diff = SubOp(rhs, lhs)
            rewriter.insert_op_before_matched_op(neg_diff)
            one = LIOp(1)
            rewriter.insert_op_before_matched_op(one)
            lt1 = SLTOp(diff, one) # x - y < 1
            rewriter.insert_op_before_matched_op(lt1)
            lt2 = SLTOp(neg_diff, one) # y - x < 1
            rewriter.insert_op_before_matched_op(lt2)
            eq = ANDOp(lt1, lt2)
            rewriter.replace_op(bin_op, [eq])
            return

        if op == "!=":
            # Ersetze "x != y" durch "(x - y) < 0 || (y - x) < 0"
            diff = SubOp(lhs, rhs)
            rewriter.insert_op_before_matched_op(diff)
            neg_diff = SubOp(rhs, lhs)
            rewriter.insert_op_before_matched_op(neg_diff)
            zero = LIOp(0)
            rewriter.insert_op_before_matched_op(zero)
            lt1 = SLTOp(diff, zero)      # x - y < 0
            rewriter.insert_op_before_matched_op(lt1)
            lt2 = SLTOp(neg_diff, zero)  # y - x < 0
            rewriter.insert_op_before_matched_op(lt2)
            neq = OROp(lt1, lt2)
            rewriter.replace_op(bin_op, [neq])
            return

        if op == "<":
            lt = SLTOp(lhs, rhs)
            rewriter.replace_op(bin_op, [lt])
            return

        if op == "<=":
            # Ersetze "x <= y" durch "not (y < x)"
            gt = SLTOp(rhs, lhs)         # y < x
            rewriter.insert_op_before_matched_op(gt)
            one = LIOp(1)
            rewriter.insert_op_before_matched_op(one)
            le = XOROp(gt, one)          # invertiere
            rewriter.replace_op(bin_op, [le])
            return

        if op == ">":
            # Ersetze "x > y" durch "y < x"
            gt = SLTOp(rhs, lhs)
            rewriter.replace_op(bin_op, [gt])
            return

        if op == ">=":
            # Ersetze "x >= y" durch "not (x < y)"
            lt = SLTOp(lhs, rhs)      # x < y
            rewriter.insert_op_before_matched_op(lt)
            one = LIOp(1)
            rewriter.insert_op_before_matched_op(one)
            ge = XOROp(lt, one)       # invertiere
            rewriter.replace_op(bin_op, [ge])
            return
        
        if op == "is":
            # Vergleiche die Pointer auf Gleichheit
            # Ersetze "x is y" druch "(x == y) ? 1 : 0"
            sub = SubOp(lhs, rhs)
            rewriter.insert_op_before_matched_op(sub)
            is_result = SLTIUOp(sub, 1)
            rewriter.replace_op(bin_op, [is_result])
            return

        raise NotImplementedError()


class IfPattern(RewritePattern):
    counter: int = 0

    @op_type_rewrite_pattern
    def match_and_rewrite(self, if_op: If, rewriter: PatternRewriter):
        # Erzeuge eindeutige Labelnamen
        then_label = f"if_then_{IfPattern.counter}"
        else_label = f"if_else_{IfPattern.counter}"
        after_label = f"if_after_{IfPattern.counter}"
        IfPattern.counter += 1

        # Branch Bedingung einfügen,
        # wenn cond == 0 (false), springe zu else_label
        cond = if_op.cond
        zero = LIOp(0)
        rewriter.insert_op_before_matched_op(zero)
        branch = BEQOp(cond, zero, else_label)
        rewriter.insert_op_before_matched_op(branch)
        
        # then_label einfügen
        then_label_op = LabelOp(then_label)
        rewriter.insert_op_before_matched_op(then_label_op)
        rewriter.inline_block_before_matched_op(if_op.then.block)
        # nach dem then-Block, springe zu after_label
        jump_after_label = JOp(after_label)
        rewriter.insert_op_before_matched_op(jump_after_label)


        # else_label einfügen
        else_label_op = LabelOp(else_label)
        rewriter.insert_op_before_matched_op(else_label_op)
        rewriter.inline_block_before_matched_op(if_op.orelse.block)


        # after_label einfügen
        after_label_op = LabelOp(after_label)
        rewriter.insert_op_before_matched_op(after_label_op)

        # enfernt den ursprünglichen if operator
        rewriter.erase_matched_op()


class AndPattern(RewritePattern):
    counter: int = 0

    @op_type_rewrite_pattern
    def match_and_rewrite(self, and_op: EffectfulBinaryExpr, rewriter: PatternRewriter):
        if and_op.op.data != "and":
            return

        # Erzeuge eindeutige Labelnamen
        after_label = f"and_after_{AndPattern.counter}"
        AndPattern.counter += 1

        # Linker Block auswerten
        # Wert, den der linke Block nach Ausführung liefern wird, bestimmen
        lhs_last_op = and_op.lhs.block.ops.last
        assert isinstance(lhs_last_op, Yield)
        left_yield_result = lhs_last_op.value

        # linker Block einfügen
        rewriter.inline_block_before_matched_op(and_op.lhs.block)

        # Wenn linker Block 0 (false) liefert, springe zu after_label
        # sonst weiter mit dem rechten Block
        zero = LIOp(0)
        rewriter.insert_op_before_matched_op(zero)
        branch = BEQOp(left_yield_result, zero, after_label)
        rewriter.insert_op_before_matched_op(branch)

        # Rechter Block auswerten
        # Wert, den der rechte Block nach Ausführung liefern wird, bestimmen
        rhs_last_op = and_op.rhs.block.ops.last
        assert isinstance(rhs_last_op, Yield)
        right_yield_result = rhs_last_op.value

        # rechten Block einfügen
        rewriter.inline_block_before_matched_op(and_op.rhs.block)


        # AND-Operation erzeugen
        and_result = ANDOp(left_yield_result, right_yield_result)
        
        # after_label einfügen
        jump_after = JOp(after_label)
        rewriter.insert_op_before_matched_op(jump_after)
        after_label_op = LabelOp(after_label)
        rewriter.insert_op_before_matched_op(after_label_op)

        rewriter.replace_op(and_op, [and_result])


class OrPattern(RewritePattern):
    counter: int = 0

    @op_type_rewrite_pattern
    def match_and_rewrite(self, or_op: EffectfulBinaryExpr, rewriter: PatternRewriter):
        if or_op.op.data != "or":
            return

        # Erzeuge eindeutige Labelnamen
        after_label = f"or_after_{OrPattern.counter}"
        OrPattern.counter += 1

        # Linker Block auswerten
        # Wert, den der linke Block nach Ausführung liefern wird, bestimmen
        lhs_last_op = or_op.lhs.block.ops.last
        assert isinstance(lhs_last_op, Yield)
        lhs_yield_value = lhs_last_op.value

        # Linken Block inline einfügen
        rewriter.inline_block_before_matched_op(or_op.lhs.block)

        # Wenn linker Block 0 (false) liefert, springe zum rechten Block
        # sonst weiter mit dem after_label
        zero = LIOp(0)
        rewriter.insert_op_before_matched_op(zero)
        branch = BNEOp(lhs_yield_value, zero, after_label)
        rewriter.insert_op_before_matched_op(branch)

        # Rechter Block auswerten
        # Wert, den der rechte Block nach Ausführung liefern wird, bestimmen
        rhs_last_op = or_op.rhs.block.ops.last
        assert isinstance(rhs_last_op, Yield)
        rhs_yield_value = rhs_last_op.value

        # Rechten Block einfügen
        rewriter.inline_block_before_matched_op(or_op.rhs.block)

        
        # OR-Operation erzeugen
        or_result = OROp(lhs_yield_value, rhs_yield_value)

        # after_label einfügen
        jump_after = JOp(after_label)
        rewriter.insert_op_before_matched_op(jump_after)
        after_label_op = LabelOp(after_label)
        rewriter.insert_op_before_matched_op(after_label_op)

        rewriter.replace_op(or_op, [or_result])


class IfExprPattern(RewritePattern):
    counter: int = 0

    @op_type_rewrite_pattern
    def match_and_rewrite(self, if_expr: IfExpr, rewriter: PatternRewriter):
        # Erzeuge eindeutige Labelnamen
        then_label = f"ifexpr_then_{IfExprPattern.counter}"
        else_label = f"ifexpr_else_{IfExprPattern.counter}"
        after_label = f"ifexpr_after_{IfExprPattern.counter}"
        IfExprPattern.counter += 1


        # Temporäres Register für das Ergebnis anlegen
        result_reg = AllocOp()
        rewriter.insert_op_before_matched_op(result_reg)
    
        # Falls cond == 0 (false), springe zu else_label, sonst zu then_label
        zero = LIOp(0)
        rewriter.insert_op_before_matched_op(zero)
        branch = BEQOp(if_expr.cond, zero, else_label)
        rewriter.insert_op_before_matched_op(branch)

        # Then Block auswerten
        # Wert, den der then Block nach Ausführung liefern wird, bestimmen
        then_last_op = if_expr.then.block.ops.last
        assert isinstance(then_last_op, Yield)
        then_yield_result = then_last_op.value

        # then_label einfügen 
        then_label_op = LabelOp(then_label)
        rewriter.insert_op_before_matched_op(then_label_op)
        rewriter.inline_block_before_matched_op(if_expr.then.block)

        # Result vom then Block in result_reg schreiben
        rewriter.insert_op_before_matched_op(SWOp(then_yield_result, result_reg, 0))
        
        # Nach then Block zum after_label springen
        jump_after_then = JOp(after_label)
        rewriter.insert_op_before_matched_op(jump_after_then)


        # Else Block auswerten
        # Wert, den der else Block nach Ausführung liefern wird, bestimmen
        else_last_op = if_expr.or_else.block.ops.last
        assert isinstance(else_last_op, Yield)
        else_yield_result = else_last_op.value

        # else_label einfügen 
        else_label_op = LabelOp(else_label)
        rewriter.insert_op_before_matched_op(else_label_op)
        rewriter.inline_block_before_matched_op(if_expr.or_else.block)

        # Result vom else Block in result_reg schreiben
        rewriter.insert_op_before_matched_op(SWOp(else_yield_result, result_reg, 0))

        # Nach else Block zum after_label springen
        jump_after_else = JOp(after_label)
        rewriter.insert_op_before_matched_op(jump_after_else)


        # after_label einfügen
        after_label_op = LabelOp(after_label)
        rewriter.insert_op_before_matched_op(after_label_op)

        # Lade das Ergebnis aus result_reg
        loaded_result = LWOp(result_reg, 0)
        rewriter.replace_op(if_expr, [loaded_result])

class WhilePattern(RewritePattern):
    counter: int = 0

    @op_type_rewrite_pattern
    def match_and_rewrite(self, while_op: While, rewriter: PatternRewriter):
        # Erzeuge eindeutige Labelnamen
        cond_label = f"while_cond_{WhilePattern.counter}"
        body_label = f"while_body_{WhilePattern.counter}"
        after_label = f"while_after_{WhilePattern.counter}"
        WhilePattern.counter += 1

        # Sprung zum cond_label am Anfang
        jump_cond = JOp(cond_label)
        rewriter.insert_op_before_matched_op(jump_cond)

        # Wert, den der cond Block nach Ausführung liefern wird, bestimmen
        cond_last_op = while_op.cond.block.ops.last
        assert isinstance(cond_last_op, Yield)
        cond_value = cond_last_op.value

        # cond_label einfügen
        cond_label_op = LabelOp(cond_label)
        rewriter.insert_op_before_matched_op(cond_label_op)
        rewriter.inline_block_before_matched_op(while_op.cond.block)

        # Wenn die Condition 0 (false) ist, dann springen wir zum after_label,
        # sonst zum body_label
        zero = LIOp(0)
        rewriter.insert_op_before_matched_op(zero)
        branch = BEQOp(cond_value, zero, after_label)
        rewriter.insert_op_before_matched_op(branch)

        # body_label einfügen
        body_label_op = LabelOp(body_label)
        rewriter.insert_op_before_matched_op(body_label_op)
        rewriter.inline_block_before_matched_op(while_op.body.block)

        # Nach dem Body wieder zum cond_label springen
        jump_back = JOp(cond_label)
        rewriter.insert_op_before_matched_op(jump_back)

        # after_label einfügen 
        after_label_op = LabelOp(after_label)
        rewriter.insert_op_before_matched_op(after_label_op)

        # Entferne den ursprünglichen while operator
        rewriter.erase_matched_op()


class ListExprPattern(RewritePattern):
    @op_type_rewrite_pattern
    def match_and_rewrite(self, list_expr: ListExpr, rewriter: PatternRewriter):
        elems = list(list_expr.elems)
        n = len(elems)

        # Speichergröße ist (n + 1) * 4 Bytes (1 für die Länge, 4 für jedes Element)
        size_in_bytes = LIOp((n + 1) * 4)
        rewriter.insert_op_before_matched_op(size_in_bytes)

        # Speicher allozieren
        malloc = CallOp("_malloc", [size_in_bytes], has_result=True)
        rewriter.insert_op_before_matched_op(malloc)
        base_ptr = malloc.result

        # base_ptr in ein speichern
        base_ptr_reg = AllocOp()
        rewriter.insert_op_before_matched_op(base_ptr_reg)
        rewriter.insert_op_before_matched_op(SWOp(base_ptr, base_ptr_reg, 0))

        # länge der Liste an base_ptr + 0 speichern
        len_val = LIOp(n)
        rewriter.insert_op_before_matched_op(len_val)
        rewriter.insert_op_before_matched_op(SWOp(len_val, base_ptr, 0))

        # elemente speichern an base_ptr + 4, base_ptr + 8, ...
        for i, elem in enumerate(elems):
            rewriter.insert_op_before_matched_op(SWOp(elem, base_ptr, 4 * (i + 1)))

        # erste list expr durch den geladenen base_ptr ersetzen
        rewriter.replace_op(list_expr, [LWOp(base_ptr_reg, 0)])


def insert_list_index_error_checks(rewriter, list_ptr, index):
    zero = LIOp(0)
    rewriter.insert_op_before_matched_op(zero)

    # None-Error: if list_ptr == 0 -> _list_index_none
    rewriter.insert_op_before_matched_op(BEQOp(list_ptr, zero, "_list_index_none"))


    # Out of Bounds Error:
    # Lade Listengröße (size steht an Offset 0)
    size = LWOp(list_ptr, 0)
    rewriter.insert_op_before_matched_op(size)

    # Negativer Index Error: if index < 0 -> _list_index_oob
    neg = SLTOp(index, zero)
    rewriter.insert_op_before_matched_op(neg)
    rewriter.insert_op_before_matched_op(BNEOp(neg, zero, "_list_index_oob"))

    # Positiver Index Error: if index >= size -> _list_index_oob
    lt = SLTOp(index, size)
    rewriter.insert_op_before_matched_op(lt)
    rewriter.insert_op_before_matched_op(BEQOp(lt, zero, "_list_index_oob"))


class GetAddressPattern(RewritePattern):
    @op_type_rewrite_pattern
    def match_and_rewrite(self, get_address: GetAddress, rewriter: PatternRewriter):
        list_ptr = get_address.value
        index = get_address.index

        insert_list_index_error_checks(rewriter, list_ptr, index)

        # element_index = index + 1
        element_index = AddIOp(index, 1)
        rewriter.insert_op_before_matched_op(element_index)

        # berechne den richtigen Offset für das Element
        imm_4 = LIOp(4)
        rewriter.insert_op_before_matched_op(imm_4)
        # offset = element_index * 4
        offset = MULOp(element_index, imm_4)
        rewriter.insert_op_before_matched_op(offset)

        # addr = list_ptr + offset
        addr = AddOp(list_ptr, offset)
        rewriter.insert_op_before_matched_op(addr)

        # speichere die Adresse in ein temporäres Register
        tmp_reg = AllocOp()
        rewriter.insert_op_before_matched_op(tmp_reg)
        rewriter.insert_op_before_matched_op(SWOp(addr, tmp_reg, 0))

        # Ersetze get_address durch die geladenen addresse
        rewriter.replace_op(get_address, [LWOp(tmp_reg, 0)])


class IndexStringPattern(RewritePattern):
    @op_type_rewrite_pattern
    # ref_ptr → [string_ptr] → [length | char]
    def match_and_rewrite(self, indexString: IndexString, rewriter: PatternRewriter):
        string_ptr = indexString.value
        index = indexString.index

        insert_list_index_error_checks(rewriter, string_ptr, index)

        # element_index = index + 1
        element_index = AddIOp(index, 1)
        rewriter.insert_op_before_matched_op(element_index)

        # berechne den richtigen Offset für das Element
        imm_4 = LIOp(4)
        rewriter.insert_op_before_matched_op(imm_4)
        # offset = element_index * 4
        offset = MULOp(element_index, imm_4)
        rewriter.insert_op_before_matched_op(offset)

        # addr = string_ptr + offset
        addr = AddOp(string_ptr, offset)
        rewriter.insert_op_before_matched_op(addr)

        # Zeichen laden
        char_val = LWOp(addr, 0)
        rewriter.insert_op_before_matched_op(char_val)

        # Neuen String der Länge 1 allozieren (8 Bytes)
        size_in_bytes = LIOp(8)
        rewriter.insert_op_before_matched_op(size_in_bytes)
        malloc = CallOp("_malloc", [size_in_bytes], has_result=True)
        rewriter.insert_op_before_matched_op(malloc)
        new_str_ptr = malloc.result

        # Länge 1 speichern
        len_val = LIOp(1)
        rewriter.insert_op_before_matched_op(len_val)
        rewriter.insert_op_before_matched_op(SWOp(len_val, new_str_ptr, 0))

        # Zeichen speichern
        rewriter.insert_op_before_matched_op(SWOp(char_val, new_str_ptr, 4))

        # 4 Bytes im Heap für einen ref ptr allozieren
        imm_4 = LIOp(4)
        rewriter.insert_op_before_matched_op(imm_4)
        ref_ptr_malloc = CallOp("_malloc", [imm_4], has_result=True)
        rewriter.insert_op_before_matched_op(ref_ptr_malloc)
        ref_ptr = ref_ptr_malloc.result

        # String-Pointer beim Ref-Pointer speichern
        rewriter.insert_op_before_matched_op(SWOp(new_str_ptr, ref_ptr, 0))

        # Ref-Pointer in Register speichern
        ref_ptr_reg = AllocOp()
        rewriter.insert_op_before_matched_op(ref_ptr_reg)
        rewriter.insert_op_before_matched_op(SWOp(ref_ptr, ref_ptr_reg, 0))

        # Ref-Pointer aus dem Register laden und als Ergebnis zurückgeben
        rewriter.replace_op(indexString, [LWOp(ref_ptr_reg, 0)])


class YieldPattern(RewritePattern):
    @op_type_rewrite_pattern
    def match_and_rewrite(self, get_address: Yield, rewriter: PatternRewriter):
        rewriter.erase_matched_op()


class FuncDefPattern(RewritePattern):
    @op_type_rewrite_pattern
    def match_and_rewrite(self, func: FuncDef, rewriter: PatternRewriter):
        new_func = FuncOp.create(
            result_types=[],
            properties={"func_name": StringAttr(func.func_name.data)},
        )

        new_region = rewriter.move_region_contents_to_new_regions(func.func_body)
        new_func.add_region(new_region)
        for arg in new_region.block.args:
            rewriter.modify_value_type(arg, RegisterType())

        rewriter.replace_op(func, new_func)


class ReturnPattern(RewritePattern):
    @op_type_rewrite_pattern
    def match_and_rewrite(self, ret_op: Return, rewriter: PatternRewriter):
        ret = ReturnOp(ret_op.value)
        rewriter.replace_op(ret_op, [ret])


class ChocoFlatToRISCVSSA(ModulePass):
    name = "choco-flat-to-riscv-ssa"

    def apply(self, ctx: MLContext, op: ModuleOp) -> None:
        walker = PatternRewriteWalker(
            GreedyRewritePatternApplier(
                [
                    LiteralPattern(),
                    CallPattern(),
                    UnaryExprPattern(),
                    BinaryExprPattern(),
                    StorePattern(),
                    LoadPattern(),
                    AllocPattern(),
                    IfPattern(),
                    AndPattern(),
                    OrPattern(),
                    IfExprPattern(),
                    WhilePattern(),
                    ListExprPattern(),
                    GetAddressPattern(),
                    IndexStringPattern(),
                    FuncDefPattern(),
                    ReturnPattern(),
                ]
            ),
            apply_recursively=True,
        )

        walker.rewrite_module(op)

        walker = PatternRewriteWalker(
            GreedyRewritePatternApplier(
                [
                    YieldPattern(),
                ]
            ),
            apply_recursively=True,
        )

        walker.rewrite_module(op)
