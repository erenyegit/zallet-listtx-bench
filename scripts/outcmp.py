"""Output comparator: z_viewtransaction outputs vs z_listtransactions rows of the same txid.
Normalisation: each output -> (pool, output index, value in zat). Multisets (Counter), never sets, so duplicates count.
Issues reported: dup_in_view, dup_in_row, rows_disagree (rows of one txid carry different output multisets),
missing (in view, not in list), extra (in list, not in view), changed (same (pool, index), different value)."""
import collections, copy

def view_idx(o):
    for k in ("action", "output", "tOut", "spend", "index"):
        if k in o: return o[k]
    return None

def compare(view, rows):
    issues = []
    V = collections.Counter((o["pool"], view_idx(o), o["valueZat"]) for o in view.get("outputs", []))
    for k, n in V.items():
        if n > 1: issues.append(("dup_in_view", k, n))
    ms = []
    for r in rows:
        R = collections.Counter((o["pool"], o["output_index"], o["value"]) for o in r["outputs"])
        for k, n in R.items():
            if n > 1: issues.append(("dup_in_row", r["account_uuid"], k, n))
        ms.append(R)
    if any(m != ms[0] for m in ms[1:]): issues.append(("rows_disagree", len(ms)))
    L = collections.Counter()
    for m in ms: L |= m  # union keeps max count: a legit repeat across rows is not a duplicate
    vk = {(p, i): v for (p, i, v) in V}; lk = {(p, i): v for (p, i, v) in L}
    for key in vk.keys() - lk.keys(): issues.append(("missing", key))
    for key in lk.keys() - vk.keys(): issues.append(("extra", key))
    for key in vk.keys() & lk.keys():
        if vk[key] != lk[key]: issues.append(("changed", key, vk[key], lk[key]))
    if not issues and V != L: issues.append(("multiset_differs",))
    return issues

def old_compare(view, rows):
    """The first verify_tier.py check (kept only to document what it could miss). True = 'mismatch'."""
    a = sorted(o["valueZat"] for o in view.get("outputs", []))
    b = sorted({(o["pool"], o["output_index"], o["value"]) for r in rows for o in r["outputs"]})
    return [v for *_, v in b] != a

def mutations(view, rows):
    """Yield (name, view', rows', side) for synthetic faults. Needs a tx with >= 2 outputs for some cases."""
    outs = rows[0]["outputs"]
    def mrow(f):
        rr = copy.deepcopy(rows); f(rr); return rr
    def mview(f):
        vv = copy.deepcopy(view); f(vv); return vv
    yield "list_missing_output_all_rows", view, mrow(lambda rr: [r["outputs"].pop() for r in rr]), "list"
    yield "list_missing_output_one_row", view, mrow(lambda rr: rr[0]["outputs"].pop()), "list"
    yield "list_extra_output", view, mrow(lambda rr: [r["outputs"].append({**r["outputs"][0], "output_index": 999}) for r in rr]), "list"
    yield "list_changed_value", view, mrow(lambda rr: [r["outputs"][0].__setitem__("value", r["outputs"][0]["value"] + 1) for r in rr]), "list"
    yield "list_changed_index", view, mrow(lambda rr: [r["outputs"][0].__setitem__("output_index", 777) for r in rr]), "list"
    yield "list_duplicated_output", view, mrow(lambda rr: [r["outputs"].append(dict(r["outputs"][0])) for r in rr]), "list"
    if len(outs) >= 2 and outs[0]["value"] != outs[1]["value"]:
        def swap(rr):
            for r in rr:
                a, b = r["outputs"][0]["value"], r["outputs"][1]["value"]; r["outputs"][0]["value"], r["outputs"][1]["value"] = b, a
        yield "list_swapped_values", view, mrow(swap), "list"
    yield "view_missing_output", mview(lambda vv: vv["outputs"].pop()), rows, "view"
    yield "view_duplicated_output", mview(lambda vv: vv["outputs"].append(dict(vv["outputs"][0]))), rows, "view"
    yield "view_changed_value", mview(lambda vv: vv["outputs"][0].__setitem__("valueZat", vv["outputs"][0]["valueZat"] + 1)), rows, "view"

def selftest(cases):
    """cases: list of (view, rows) from real data. Returns per-mutation detection counts for new and old comparator."""
    res = collections.defaultdict(lambda: {"cases": 0, "new_detected": 0, "old_detected": 0})
    clean = {"cases": 0, "new_false_alarm": 0, "old_false_alarm": 0}
    for view, rows in cases:
        clean["cases"] += 1; clean["new_false_alarm"] += bool(compare(view, rows)); clean["old_false_alarm"] += old_compare(view, rows)
        for name, v2, r2, _ in mutations(view, rows):
            d = res[name]; d["cases"] += 1; d["new_detected"] += bool(compare(v2, r2)); d["old_detected"] += old_compare(v2, r2)
    return {"unmodified": clean, "mutations": dict(res)}
