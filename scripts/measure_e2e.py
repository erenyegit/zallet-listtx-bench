"""End-to-end z_listtransactions: baseline vs experimental Zallet on two byte-identical copies of one frozen tier,
both running at once, calls alternated (even round: base first; odd: exp first). Raw HTTP bodies compared.
usage: measure_e2e.py <out_name> <rt_base> <portbase_base> <rt_exp> <portbase_exp> <rounds>"""
import sys, os, json, time, base64, hashlib, sqlite3, statistics, collections, urllib.request
ZP = os.environ["ZLB_ROOT"]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import zlb
out_name, rtb, pbb, rte, pbe, R = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4], int(sys.argv[5]), int(sys.argv[6])
OUT = os.path.join(ZP, "results", out_name); os.makedirs(OUT, exist_ok=False)
I = {}
for name, rt, pb in (("base", rtb, pbb), ("exp", rte, pbe)):
    I[name] = {"rt": rt, "zallet_port": pb + 4, "zebra_port": pb + 2, "pw": open(os.path.join(rt, "rpc-test-password.txt")).read().strip(),
               "pid": int(open(os.path.join(rt, "zallet.pid")).read()), "db": os.path.join(rt, "zallet", "wallet.db")}
def raw(inst, method, params=None, timeout=1800):
    i = I[inst]; body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or []}).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{i['zallet_port']}/", data=body, headers={"Content-Type": "application/json",
          "Authorization": "Basic " + base64.b64encode(f"{zlb.RPC_USER}:{i['pw']}".encode()).decode()})
    c0 = cpu(i["pid"]); t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout) as r: b = r.read()
    dt = time.perf_counter() - t0; dc = cpu(i["pid"]) - c0
    j = json.loads(b)
    if j.get("error"): raise RuntimeError(f"{inst} {method} {params}: {j['error']}")
    return b, j["result"], dt, dc
def zebra(inst, method, params=None):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or []}).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{I[inst]['zebra_port']}/", data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r: return json.loads(r.read())["result"]
def cpu(p):
    f = open(f"/proc/{p}/stat").read().rsplit(")", 1)[1].split(); return (int(f[11]) + int(f[12])) / os.sysconf("SC_CLK_TCK")
def hoststat():
    v = list(map(int, open("/proc/stat").readline().split()[1:])); return {"busy": sum(v) - v[3] - v[4], "total": sum(v), "steal": v[7]}
def fingerprint(inst):
    c = sqlite3.connect(f"file:{I[inst]['db']}?mode=ro", uri=True)
    tabs = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
    counts = {t: c.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tabs}
    h = hashlib.sha256()
    for r in c.execute("SELECT txid, mined_height, block FROM transactions ORDER BY txid"): h.update(repr(r).encode())
    c.close()
    return {"tip": zebra(inst, "getblockcount"), "best": zebra(inst, "getbestblockhash"), "mempool": len(zebra(inst, "getrawmempool")),
            "wallet_status": raw(inst, "getwalletstatus")[1], "table_counts": counts, "transactions_sha": h.hexdigest()}
S = {"rounds": R, "instances": {k: {"rt": v["rt"], "exe": os.readlink(f"/proc/{v['pid']}/exe")} for k, v in I.items()}}
# 1. sync + quiet (both processes)
t0 = time.time()
for k in I:
    tip = zebra(k, "getblockcount")
    while True:
        st = raw(k, "getwalletstatus")[1]
        if st.get("fully_synced_height") == tip and st["wallet_tip"]["height"] == tip: break
        if time.time() - t0 > 300: raise SystemExit(f"{k} not synced")
        time.sleep(1)
q = 0
while q < 5:
    c0 = {k: cpu(v["pid"]) for k, v in I.items()}; time.sleep(2)
    q = q + 1 if all(cpu(v["pid"]) - c0[k] < 0.04 for k, v in I.items()) else 0
    if time.time() - t0 > 600: raise SystemExit("not quiet")
S["quiet_after_s"] = round(time.time() - t0, 1)
_accs = raw("base", "z_listaccounts")[1]
A, B = zlb.account_uuid("Default account", _accs), zlb.account_uuid("B", _accs)
F0 = {k: fingerprint(k) for k in I}
S["copies_identical_at_start"] = {x: F0["base"][x] == F0["exp"][x] for x in ("tip", "best", "table_counts", "transactions_sha")}
# 2. equivalence suite (untimed)
def analyse(jb, je):
    """Compare two z_listtransactions results without hiding order differences."""
    kb = [(r["account_uuid"], r["txid"]) for r in jb]; ke = [(r["account_uuid"], r["txid"]) for r in je]
    d = {"rows": [len(jb), len(je)], "row_keys_same_order": kb == ke, "row_keys_same_set": sorted(kb) == sorted(ke)}
    if not d["row_keys_same_set"]: return d
    mb = {k: r for k, r in zip(kb, jb)}; me = {k: r for k, r in zip(ke, je)}
    strip = lambda r: {x: y for x, y in r.items() if x != "outputs"}
    d["rows_fields_differ"] = sum(strip(mb[k]) != strip(me[k]) for k in kb)
    norm = lambda os_: collections.Counter(json.dumps(o, sort_keys=True) for o in os_)
    d["rows_outputs_content_differ"] = sum(norm(mb[k]["outputs"]) != norm(me[k]["outputs"]) for k in kb)
    d["rows_outputs_order_differ_only"] = sum(norm(mb[k]["outputs"]) == norm(me[k]["outputs"]) and mb[k]["outputs"] != me[k]["outputs"] for k in kb)
    d["dup_outputs_in_row"] = {n: sum(len(r["outputs"]) - len({(o["pool"], o["output_index"]) for o in r["outputs"]}) for r in j) for n, j in (("base", jb), ("exp", je))}
    d["output_entries"] = [sum(len(r["outputs"]) for r in jb), sum(len(r["outputs"]) for r in je)]
    d["value_sum"] = [sum(o["value"] for r in jb for o in r["outputs"]), sum(o["value"] for r in je for o in r["outputs"])]
    d["delta_sum"] = [sum(r["account_balance_delta"] for r in jb), sum(r["account_balance_delta"] for r in je)]
    return d
full_b = raw("base", "z_listtransactions")[1]; N = len(full_b)
hs = sorted({r["mined_height"] for r in full_b if r["mined_height"] is not None}); hmid = hs[len(hs) // 2]; hlo = hs[len(hs) // 4]; tip = F0["base"]["tip"]
cases = {"all": [], "limit100_off0": [None, None, None, 0, 100], "limit100_mid": [None, None, None, N // 2, 100],
         "limit100_last_partial": [None, None, None, N - 37, 100], "offset_eq_rows_empty": [None, None, None, N, 100],
         "offset_gt_rows_empty": [None, None, None, N + 500, 100], "limit0_empty": [None, None, None, 0, 0],
         "accountA_all": [A], "accountB_all": [B], "accountA_limit100_off100": [A, None, None, 100, 100],
         "start_mid": [None, hmid], "end_mid": [None, None, hmid], "range_lo_mid": [None, hlo, hmid], "start_gt_tip_empty": [None, tip + 10],
         "accountB_range_lo_mid": [B, hlo, hmid], "accountA_range_lo_mid_limit50_off10": [A, hlo, hmid, 10, 50]}
EQ = {}
for n, (cname, params) in enumerate(cases.items()):
    order = ("base", "exp") if n % 2 == 0 else ("exp", "base"); res = {}
    for k in order: res[k] = raw(k, "z_listtransactions", params)
    d = {"params": params, "raw_bytes_equal": res["base"][0] == res["exp"][0], "bytes": [len(res["base"][0]), len(res["exp"][0])]}
    if not d["raw_bytes_equal"]: d.update(analyse(res["base"][1], res["exp"][1]))
    else: d["rows"] = len(res["base"][1])
    EQ[cname] = d
S["equivalence"] = EQ
# page walk (limit 100) per binary vs own full and vs base full
def walk(k):
    pages = []; off = 0
    while True:
        pg = raw(k, "z_listtransactions", [None, None, None, off, 100])[1]; pages += pg; off += 100
        if len(pg) < 100: return pages
fulls = {k: raw(k, "z_listtransactions")[1] for k in I}
PW = {}
for k in I:
    pw = walk(k); pk = [(r["account_uuid"], r["txid"]) for r in pw]; fk = [(r["account_uuid"], r["txid"]) for r in fulls[k]]
    PW[k] = {"rows": len(pk), "duplicates": len(pk) - len(set(pk)), "missing": len(set(fk) - set(pk)), "extra": len(set(pk) - set(fk)),
             "equal_to_own_full": json.dumps(pw) == json.dumps(fulls[k]), "equal_to_base_full": json.dumps(pw) == json.dumps(fulls["base"])}
S["pagewalk"] = PW
# 3. timed rounds
TC = {"all": [], "limit100_off0": [None, None, None, 0, 100], "limit100_mid": [None, None, None, N // 2, 100], "accountA_all": [A]}
T = {c: {"base": [], "exp": [], "base_cpu": [], "exp_cpu": [], "pos": {"base": [], "exp": []}, "pair_equal": []} for c in TC}
h0 = hoststat(); la0 = os.getloadavg(); first = {}
for r in range(R):
    for cname, params in TC.items():
        order = ("base", "exp") if r % 2 == 0 else ("exp", "base"); bodies = {}
        for pos, k in enumerate(order):
            b, _, dt, dc = raw(k, "z_listtransactions", params)
            T[cname][k].append(round(dt, 4)); T[cname][f"{k}_cpu"].append(round(dc, 3)); T[cname]["pos"][k].append(pos); bodies[k] = b
            first.setdefault((cname, k), hashlib.sha256(b).hexdigest())
            if hashlib.sha256(b).hexdigest() != first[(cname, k)]: T[cname].setdefault("nondeterministic", []).append([r, k])
        T[cname]["pair_equal"].append(bodies["base"] == bodies["exp"])
    print("round", r, {c: (T[c]["base"][-1], T[c]["exp"][-1]) for c in TC}, flush=True)
h1 = hoststat(); la1 = os.getloadavg()
S["host"] = {"busy_pct": round(100 * (h1["busy"] - h0["busy"]) / max(1, h1["total"] - h0["total"]), 2), "steal_ticks": h1["steal"] - h0["steal"], "loadavg_before": la0, "loadavg_after": la1}
def st(v): return {"median": statistics.median(v), "min": min(v), "max": max(v)}
SUM = {}
for c, d in T.items():
    b, e = d["base"][1:], d["exp"][1:]
    SUM[c] = {"base_first": d["base"][0], "exp_first": d["exp"][0], "base_rounds2n": st(b), "exp_rounds2n": st(e),
              "base_cpu_median": statistics.median(d["base_cpu"][1:]), "exp_cpu_median": statistics.median(d["exp_cpu"][1:]),
              "paired_speedup_base_over_exp": st([x / y for x, y in zip(b, e)]), "pair_bytes_equal": f"{sum(d['pair_equal'])}/{len(d['pair_equal'])}",
              "base_median_by_position": {p: statistics.median([t for t, q in zip(d['base'][1:], d['pos']['base'][1:]) if q == p] or [float('nan')]) for p in (0, 1)},
              "exp_median_by_position": {p: statistics.median([t for t, q in zip(d['exp'][1:], d['pos']['exp'][1:]) if q == p] or [float('nan')]) for p in (0, 1)},
              "nondeterministic": d.get("nondeterministic", [])}
S["summary"] = SUM; S["raw_times"] = T
F1 = {k: fingerprint(k) for k in I}
S["freeze"] = {k: {x: F0[k][x] == F1[k][x] for x in F0[k]} for k in I}
S["freeze_diffs"] = {k: {t: [F0[k]["table_counts"].get(t), F1[k]["table_counts"].get(t)] for t in set(F0[k]["table_counts"]) | set(F1[k]["table_counts"]) if F0[k]["table_counts"].get(t) != F1[k]["table_counts"].get(t)} for k in I}
json.dump(S, open(os.path.join(OUT, "e2e.json"), "w"), indent=1)
print(json.dumps({x: S[x] for x in ("instances", "quiet_after_s", "copies_identical_at_start", "pagewalk", "summary", "freeze", "freeze_diffs", "host")}, indent=1))
print(json.dumps(EQ, indent=1))
