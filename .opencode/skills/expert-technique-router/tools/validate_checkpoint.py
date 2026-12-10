#!/usr/bin/env python3
"""Validate checkpoint structure and completion consistency, not truth or authority."""
import argparse
import json
from pathlib import Path
import sys

STATES = {"PARTIAL", "BLOCKED", "WAITING", "CANCELLED", "FAILED", "COMPLETE"}
CRITERIA = {"PASS", "FAIL", "PENDING", "UNKNOWN"}
OP_STATES = {"INTENDED", "UNCERTAIN", "VERIFIED", "FAILED"}

def unique_pairs(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError(f"duplicate JSON key: {key}")
        out[key] = value
    return out

def reject_constant(value):
    raise ValueError(f"non-finite number: {value}")

def nonempty(x):
    return isinstance(x, str) and bool(x.strip())

def strings(x):
    return isinstance(x, list) and all(nonempty(i) for i in x)

def validate(d):
    errors = []
    def require(ok, label):
        if not ok:
            errors.append(label)
    if not isinstance(d, dict):
        return ["root must be an object"]
    require(type(d.get("schema_version")) is int and d["schema_version"] == 1, "schema_version must equal 1")
    for k in ("task_id", "objective"):
        require(nonempty(d.get(k)), f"{k} must be a nonempty string")
    require(strings(d.get("scope")) and bool(d["scope"]), "scope must be a nonempty string list")
    for k in ("cycle", "units_completed"):
        v = d.get(k)
        require(type(v) is int and v >= 0, f"{k} must be a nonnegative integer")
    status = d.get("status")
    require(isinstance(status, str) and status in STATES, "invalid status")
    require(strings(d.get("blockers")), "blockers must be a string list")
    require(isinstance(d.get("next_action"), str), "next_action must be a string")
    if status == "PARTIAL":
        require(nonempty(d.get("next_action")), "PARTIAL requires next_action")
    if status == "BLOCKED":
        require(strings(d.get("blockers")) and bool(d["blockers"]), "BLOCKED requires a blocker")
    rows = d.get("acceptance")
    require(isinstance(rows, list) and bool(rows), "acceptance must be a nonempty list")
    seen = set()
    all_pass = isinstance(rows, list) and bool(rows)
    for i, row in enumerate(rows if isinstance(rows, list) else []):
        label = f"acceptance[{i}]"
        if not isinstance(row, dict):
            errors.append(label + " must be an object")
            all_pass = False
            continue
        ident = row.get("id")
        require(nonempty(ident), label + " id missing")
        if nonempty(ident):
            require(ident not in seen, label + " duplicate id")
            seen.add(ident)
        require(nonempty(row.get("criterion")), label + " criterion missing")
        state = row.get("status")
        require(isinstance(state, str) and state in CRITERIA, label + " invalid status")
        ev = row.get("evidence")
        require(strings(ev), label + " evidence must be string list")
        if state == "PASS":
            require(strings(ev) and bool(ev), label + " PASS requires evidence references")
        else:
            all_pass = False
    operations = d.get("operations")
    require(isinstance(operations, list), "operations must be a list")
    keys = set()
    for i, op in enumerate(operations if isinstance(operations, list) else []):
        label = f"operations[{i}]"
        if not isinstance(op, dict):
            errors.append(label + " must be an object")
            continue
        key = op.get("key")
        require(nonempty(key), label + " key missing")
        if nonempty(key):
            require(key not in keys, label + " duplicate key")
            keys.add(key)
        require(nonempty(op.get("action")), label + " action missing")
        st = op.get("status")
        require(isinstance(st, str) and st in OP_STATES, label + " invalid status")
        require(strings(op.get("evidence")), label + " evidence must be string list")
        if st == "VERIFIED":
            require(strings(op.get("evidence")) and bool(op["evidence"]), label + " VERIFIED requires evidence")
        if status == "COMPLETE":
            require(st in ("VERIFIED", "FAILED"), label + " unresolved operation")
    if status == "COMPLETE":
        require(all_pass, "COMPLETE requires all acceptance criteria PASS")
        require(d.get("blockers") == [], "COMPLETE cannot have blockers")
        require(d.get("next_action") == "", "COMPLETE cannot have pending next_action")
    return errors

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("checkpoint", type=Path)
    args = p.parse_args()
    try:
        if args.checkpoint.stat().st_size > 1_000_000:
            raise ValueError("checkpoint exceeds 1 MB")
        d = json.loads(args.checkpoint.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_pairs, parse_constant=reject_constant)
        errors = validate(d)
    except (OSError, ValueError, RecursionError) as e:
        errors = [str(e)]
    if errors:
        print("INVALID: " + "; ".join(errors), file=sys.stderr)
        return 1
    print("STRUCTURE_OK — evidence truth, permissions, locking and execution NOT verified")
    return 0

if __name__ == "__main__":
    sys.exit(main())
