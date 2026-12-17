"""OpenPLC IEC 61131-3 Ladder <-> Structured Text (ST) codec and instruction catalog."""

from __future__ import annotations

import json
import re
from typing import Callable

from ladder.core.driver import PlcProtocolError
from ladder.core.ladder_ir import InstructionSpec, LadderNode, LadderProgram, LadderRung, OperandSpec
from ladder.drivers.openplc.memory_map import parse_openplc_operand

OPENPLC_INSTRUCTIONS: list[InstructionSpec] = [
    InstructionSpec(
        mnemonic="CONTACT_NO",
        kind="contact",
        variant="default",
        label="NO Contact",
        description="Normally open boolean contact (%IX, %QX, or COIL/DI).",
        operands=[OperandSpec(name="var", kind="bit", example="%IX0.0")],
    ),
    InstructionSpec(
        mnemonic="CONTACT_NC",
        kind="contact",
        variant="negated",
        label="NC Contact",
        description="Normally closed boolean contact (NOT).",
        operands=[OperandSpec(name="var", kind="bit", example="%IX0.1")],
    ),
    InstructionSpec(
        mnemonic="CONTACT_P",
        kind="contact",
        variant="risingEdge",
        label="Rising Edge Contact",
        description="Positive edge transition contact (R_TRIG).",
        operands=[OperandSpec(name="var", kind="bit", example="%IX0.2")],
    ),
    InstructionSpec(
        mnemonic="CONTACT_N",
        kind="contact",
        variant="fallingEdge",
        label="Falling Edge Contact",
        description="Negative edge transition contact (F_TRIG).",
        operands=[OperandSpec(name="var", kind="bit", example="%IX0.3")],
    ),
    InstructionSpec(
        mnemonic="COIL",
        kind="coil",
        variant="default",
        label="Output Coil",
        description="Standard boolean output coil (%QX or COIL).",
        operands=[OperandSpec(name="var", kind="bit", example="%QX0.0")],
    ),
    InstructionSpec(
        mnemonic="COIL_N",
        kind="coil",
        variant="negated",
        label="Negated Coil",
        description="Inverted boolean output coil.",
        operands=[OperandSpec(name="var", kind="bit", example="%QX0.1")],
    ),
    InstructionSpec(
        mnemonic="COIL_SET",
        kind="coil",
        variant="set",
        label="Set (Latch) Coil",
        description="Sets output TRUE when rung power is TRUE.",
        operands=[OperandSpec(name="var", kind="bit", example="%QX0.2")],
    ),
    InstructionSpec(
        mnemonic="COIL_RESET",
        kind="coil",
        variant="reset",
        label="Reset Coil",
        description="Resets output FALSE when rung power is TRUE.",
        operands=[OperandSpec(name="var", kind="bit", example="%QX0.2")],
    ),
    InstructionSpec(
        mnemonic="TON",
        kind="block",
        label="On-Delay Timer (TON)",
        description="IEC TON block: PT time preset (e.g. T#1s) and Q coil/bit.",
        operands=[
            OperandSpec(name="instance", kind="timer", example="T0"),
            OperandSpec(name="preset", kind="const", example="T#1000ms"),
        ],
    ),
    InstructionSpec(
        mnemonic="TOF",
        kind="block",
        label="Off-Delay Timer (TOF)",
        description="IEC TOF block.",
        operands=[
            OperandSpec(name="instance", kind="timer", example="T1"),
            OperandSpec(name="preset", kind="const", example="T#500ms"),
        ],
    ),
    InstructionSpec(
        mnemonic="CTU",
        kind="block",
        label="Up Counter (CTU)",
        description="IEC CTU counter block.",
        operands=[
            OperandSpec(name="instance", kind="counter", example="C0"),
            OperandSpec(name="preset", kind="const", example="10"),
        ],
    ),
    InstructionSpec(
        mnemonic="CTD",
        kind="block",
        label="Down Counter (CTD)",
        description="IEC CTD counter block.",
        operands=[
            OperandSpec(name="instance", kind="counter", example="C1"),
            OperandSpec(name="preset", kind="const", example="10"),
        ],
    ),
    InstructionSpec(
        mnemonic="MOV",
        kind="block",
        label="Move (MOV)",
        description="Assign src register/constant into dst register.",
        operands=[
            OperandSpec(name="src", kind="any", example="%IW0"),
            OperandSpec(name="dst", kind="word", example="%MW0"),
        ],
    ),
    InstructionSpec(
        mnemonic="ADD",
        kind="block",
        label="Add (ADD)",
        description="dst := in1 + in2",
        operands=[
            OperandSpec(name="in1", kind="any", example="%MW0"),
            OperandSpec(name="in2", kind="any", example="1"),
            OperandSpec(name="dst", kind="word", example="%MW1"),
        ],
    ),
    InstructionSpec(
        mnemonic="SUB",
        kind="block",
        label="Subtract (SUB)",
        description="dst := in1 - in2",
        operands=[
            OperandSpec(name="in1", kind="any", example="%MW0"),
            OperandSpec(name="in2", kind="any", example="1"),
            OperandSpec(name="dst", kind="word", example="%MW1"),
        ],
    ),
    InstructionSpec(
        mnemonic="GT",
        kind="block",
        label="Compare (>)",
        description="Passes rung power when in1 > in2.",
        operands=[
            OperandSpec(name="in1", kind="any", example="%MW0"),
            OperandSpec(name="in2", kind="any", example="100"),
        ],
    ),
    InstructionSpec(
        mnemonic="LT",
        kind="block",
        label="Compare (<)",
        description="Passes rung power when in1 < in2.",
        operands=[
            OperandSpec(name="in1", kind="any", example="%MW0"),
            OperandSpec(name="in2", kind="any", example="100"),
        ],
    ),
    InstructionSpec(
        mnemonic="EQ",
        kind="block",
        label="Compare (=)",
        description="Passes rung power when in1 = in2.",
        operands=[
            OperandSpec(name="in1", kind="any", example="%MW0"),
            OperandSpec(name="in2", kind="any", example="100"),
        ],
    ),
]


def _sanitize_ident(token: str) -> str:
    clean = token.strip().upper()
    if clean.startswith("%"):
        return "IO_" + re.sub(r"[^A-Z0-9]+", "_", clean[1:]).strip("_")
    return re.sub(r"[^A-Z0-9_]+", "_", clean).strip("_") or "VAR_0"


def _iec_location_for_operand(token: str) -> tuple[str, str, str] | None:
    """Return `(var_name, iec_type, location_or_empty)` if token looks like an IEC/Modbus location."""
    tok = token.strip().upper()
    if not tok:
        return None
    if tok.startswith("%"):
        area, idx, bit = parse_openplc_operand(tok)
        if area in ("QX", "IX"):
            return _sanitize_ident(tok), "BOOL", f"%{area}{idx}.{bit}"
        if area == "MD":
            return _sanitize_ident(tok), "DINT", f"%MD{idx}"
        return _sanitize_ident(tok), "INT", f"%{area}{idx}"

    if ":" in tok:
        area, word, bit = parse_openplc_operand(tok)
        if area == "COIL":
            coil_num = word * 16 + (bit or 0)
            return _sanitize_ident(tok), "BOOL", f"%QX{coil_num // 8}.{coil_num % 8}"
        if area == "DI":
            di_num = word * 16 + (bit or 0)
            return _sanitize_ident(tok), "BOOL", f"%IX{di_num // 8}.{di_num % 8}"
        if area == "IR":
            return _sanitize_ident(tok), "INT", f"%IW{word}"
        if area == "HR":
            return _sanitize_ident(tok), "INT", f"%QW{word}"
    return None


def _contact_expr(node: LadderNode, var_map: dict[str, tuple[str, str, str]], helper_decls: list[str], idx: int) -> str:
    op = node.operand.strip()
    if not op:
        raise PlcProtocolError(f"Contact node '{node.id}' is missing an operand.")
    info = _iec_location_for_operand(op)
    if info is not None:
        vname, _, _ = info
        var_map[vname] = info
    else:
        vname = _sanitize_ident(op)
        var_map.setdefault(vname, (vname, "BOOL", ""))

    if node.variant == "negated":
        return f"NOT {vname}"
    if node.variant == "risingEdge":
        trig = f"R_TRIG_{idx}"
        helper_decls.append(f"  {trig} : R_TRIG;")
        return f"{trig}.Q"
    if node.variant == "fallingEdge":
        trig = f"F_TRIG_{idx}"
        helper_decls.append(f"  {trig} : F_TRIG;")
        return f"{trig}.Q"
    return vname


def ladder_program_to_st(program: LadderProgram) -> str:
    """Compile a LadderProgram IR into OpenPLC-compatible IEC 61131-3 Structured Text."""
    var_map: dict[str, tuple[str, str, str]] = {}
    helper_decls: list[str] = []
    body_lines: list[str] = []
    trig_counter = 0

    for rung in program.rungs:
        if not rung.nodes:
            continue
        contacts = [n for n in rung.nodes if n.kind == "contact"]
        blocks = [n for n in rung.nodes if n.kind == "block"]
        coils = [n for n in rung.nodes if n.kind == "coil"]

        series = [c for c in contacts if c.branch == 0]
        branches: dict[int, list[LadderNode]] = {}
        for c in contacts:
            if c.branch > 0:
                branches.setdefault(c.branch, []).append(c)

        # Build pre-rung edge trigger calls if any
        for c in contacts:
            if c.variant in ("risingEdge", "fallingEdge"):
                trig_counter += 1
                info = _iec_location_for_operand(c.operand)
                vname = info[0] if info else _sanitize_ident(c.operand)
                if info:
                    var_map[vname] = info
                trig_name = f"{'R_TRIG' if c.variant == 'risingEdge' else 'F_TRIG'}_{trig_counter}"
                body_lines.append(f"  {trig_name}(CLK := {vname});")
                # Store counter index on comment temporarily? Better: map node.id -> trig idx

        # Recompute expressions deterministically
        local_trig = trig_counter - sum(
            1 for c in contacts if c.variant in ("risingEdge", "fallingEdge")
        )
        series_exprs: list[str] = []
        for c in series:
            if c.variant in ("risingEdge", "fallingEdge"):
                local_trig += 1
            series_exprs.append(_contact_expr(c, var_map, helper_decls, local_trig))

        or_exprs: list[str] = []
        for b_idx in sorted(branches):
            parts: list[str] = []
            for c in branches[b_idx]:
                if c.variant in ("risingEdge", "fallingEdge"):
                    local_trig += 1
                parts.append(_contact_expr(c, var_map, helper_decls, local_trig))
            if parts:
                or_exprs.append(" AND ".join(parts))

        if series_exprs and or_exprs:
            rung_expr = "(" + " AND ".join(series_exprs) + ") OR " + " OR ".join(f"({o})" for o in or_exprs)
        elif series_exprs:
            rung_expr = " AND ".join(series_exprs)
        elif or_exprs:
            rung_expr = " OR ".join(f"({o})" for o in or_exprs)
        else:
            rung_expr = "TRUE"

        # Handle comparison blocks in rung power flow
        for blk in blocks:
            mn = blk.mnemonic.strip().upper()
            ops = blk.operands if blk.operands else ([blk.operand] if blk.operand else [])
            for op in ops:
                info = _iec_location_for_operand(op)
                if info is not None:
                    var_map[info[0]] = info
            if mn in ("GT", "LT", "EQ") and len(ops) >= 2:
                sym = {"GT": ">", "LT": "<", "EQ": "="}[mn]
                op0 = (_iec_location_for_operand(ops[0]) or (_sanitize_ident(ops[0]), "", ""))[0] if not ops[0].lstrip("-").isdigit() else ops[0]
                op1 = (_iec_location_for_operand(ops[1]) or (_sanitize_ident(ops[1]), "", ""))[0] if not ops[1].lstrip("-").isdigit() else ops[1]
                rung_expr = f"({rung_expr}) AND ({op0} {sym} {op1})"

        if rung.comment:
            body_lines.append(f"  (* Rung {rung.index + 1}: {rung.comment} *)")

        for blk in blocks:
            mn = blk.mnemonic.strip().upper()
            ops = blk.operands if blk.operands else ([blk.operand] if blk.operand else [])
            if mn in ("TON", "TOF", "CTU", "CTD"):
                inst = _sanitize_ident(ops[0] if ops else f"{mn}_{rung.index}")
                preset = ops[1] if len(ops) > 1 else ("T#1000ms" if mn in ("TON", "TOF") else "10")
                helper_decls.append(f"  {inst} : {mn};")
                if mn in ("TON", "TOF"):
                    body_lines.append(f"  {inst}(IN := {rung_expr}, PT := {preset});")
                else:
                    body_lines.append(f"  {inst}(CU := {rung_expr}, R := FALSE, PV := {preset});")
                rung_expr = f"{inst}.Q"
            elif mn == "MOV" and len(ops) >= 2:
                src = (_iec_location_for_operand(ops[0]) or (_sanitize_ident(ops[0]), "", ""))[0] if not ops[0].lstrip("-").isdigit() else ops[0]
                dst = (_iec_location_for_operand(ops[1]) or (_sanitize_ident(ops[1]), "", ""))[0]
                body_lines.append(f"  IF {rung_expr} THEN {dst} := {src}; END_IF;")
            elif mn in ("ADD", "SUB") and len(ops) >= 3:
                sym = "+" if mn == "ADD" else "-"
                s1 = (_iec_location_for_operand(ops[0]) or (_sanitize_ident(ops[0]), "", ""))[0] if not ops[0].lstrip("-").isdigit() else ops[0]
                s2 = (_iec_location_for_operand(ops[1]) or (_sanitize_ident(ops[1]), "", ""))[0] if not ops[1].lstrip("-").isdigit() else ops[1]
                dst = (_iec_location_for_operand(ops[2]) or (_sanitize_ident(ops[2]), "", ""))[0]
                body_lines.append(f"  IF {rung_expr} THEN {dst} := {s1} {sym} {s2}; END_IF;")

        for coil in coils:
            if not coil.operand.strip():
                raise PlcProtocolError(f"Coil node '{coil.id}' is missing an operand.")
            cinfo = _iec_location_for_operand(coil.operand)
            if cinfo is not None:
                cname = cinfo[0]
                var_map[cname] = cinfo
            else:
                cname = _sanitize_ident(coil.operand)
                var_map.setdefault(cname, (cname, "BOOL", ""))

            if coil.variant == "negated":
                body_lines.append(f"  {cname} := NOT ({rung_expr});")
            elif coil.variant == "set":
                body_lines.append(f"  IF {rung_expr} THEN {cname} := TRUE; END_IF;")
            elif coil.variant == "reset":
                body_lines.append(f"  IF {rung_expr} THEN {cname} := FALSE; END_IF;")
            else:
                body_lines.append(f"  {cname} := {rung_expr};")

    prog_name = _sanitize_ident(program.program_name or "main") or "MAIN"
    lines = [f"PROGRAM {prog_name}", "VAR"]
    for vname, vtype, loc in sorted(var_map.values()):
        if loc:
            lines.append(f"  {vname} AT {loc} : {vtype};")
        else:
            lines.append(f"  {vname} : {vtype};")
    for decl in sorted(set(helper_decls)):
        lines.append(decl)
    lines.append("END_VAR")
    lines.append("")
    if body_lines:
        lines.extend(body_lines)
    else:
        lines.append("  (* Empty ladder *)")
    lines.append("")
    lines.append("END_PROGRAM")
    return "\n".join(lines)


def parse_st_or_json_to_ladder(source: str) -> LadderProgram:
    """Parse either a saved LadderProgram JSON string or simple ST boolean rungs back into IR."""
    stripped = source.strip()
    if stripped.startswith("{"):
        return LadderProgram.model_validate(json.loads(stripped))

    # Simple ST `AT` var table + `TARGET := EXPR;` parser
    loc_by_var: dict[str, str] = {}
    for match in re.finditer(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s+AT\s+(%[A-Z0-9_.]+)\s*:", source, re.MULTILINE):
        loc_by_var[match.group(1)] = match.group(2)

    rungs: list[LadderRung] = []
    for match in re.finditer(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*:=\s*([^;]+);", source, re.MULTILINE):
        target_var = match.group(1)
        expr = match.group(2).strip()
        coil_op = loc_by_var.get(target_var, target_var)
        nodes: list[LadderNode] = []
        idx = len(rungs)
        for p_idx, term in enumerate(re.split(r"\s+AND\s+", expr, flags=re.IGNORECASE)):
            clean = term.strip("() ")
            neg = False
            if clean.upper().startswith("NOT "):
                neg = True
                clean = clean[4:].strip()
            op = loc_by_var.get(clean, clean)
            nodes.append(
                LadderNode(
                    id=f"st-{idx}-{p_idx}",
                    kind="contact",
                    variant="negated" if neg else "default",
                    mnemonic="CONTACT_NC" if neg else "CONTACT_NO",
                    operand=op,
                )
            )
        nodes.append(
            LadderNode(
                id=f"st-{idx}-coil",
                kind="coil",
                variant="default",
                mnemonic="COIL",
                operand=coil_op,
            )
        )
        rungs.append(LadderRung(id=f"rung-{idx}", index=idx, nodes=nodes))

    return LadderProgram(driver="openplc", program_name="main", rungs=rungs, editable=True)


def evaluate_ladder_once(
    program: LadderProgram,
    read_bit_fn: Callable[[str], bool],
    write_bit_fn: Callable[[str, bool], None],
) -> dict[str, bool]:
    """Evaluate basic boolean rungs once against live read/write callbacks and return operand states."""
    states: dict[str, bool] = {}
    for rung in program.rungs:
        contacts = [n for n in rung.nodes if n.kind == "contact"]
        coils = [n for n in rung.nodes if n.kind == "coil"]
        series = [c for c in contacts if c.branch == 0]
        branches: dict[int, list[LadderNode]] = {}
        for c in contacts:
            if c.branch > 0:
                branches.setdefault(c.branch, []).append(c)

        def eval_contact(node: LadderNode) -> bool:
            val = bool(read_bit_fn(node.operand))
            states[node.operand] = val
            return (not val) if node.variant == "negated" else val

        power = all(eval_contact(c) for c in series) if series else True
        if branches:
            branch_power = any(all(eval_contact(c) for c in bnodes) for bnodes in branches.values())
            power = power or branch_power if series else branch_power

        for coil in coils:
            if coil.variant == "negated":
                write_bit_fn(coil.operand, not power)
                states[coil.operand] = not power
            elif coil.variant == "set":
                if power:
                    write_bit_fn(coil.operand, True)
                    states[coil.operand] = True
            elif coil.variant == "reset":
                if power:
                    write_bit_fn(coil.operand, False)
                    states[coil.operand] = False
            else:
                write_bit_fn(coil.operand, power)
                states[coil.operand] = power
    return states
