"""Matched RPC vs SQL-replay measurement on the frozen regtest wallet.
usage: measure2.py <label> <binset_label> <rounds>   (Zallet binaries from ZLB_ZALLET_BIN, replay tool from ZLB_SQLBENCH2)
- Freeze check: chain tip/hash, mempool, wallet status and a logical DB fingerprint before and after; must be equal.
- Quiet check after Zallet (re)start: synced (wallet_tip == node_tip == fully_synced_height), z_viewtransaction answers,
  then Zallet process CPU < 2% of one core in 5 consecutive 2-second windows (max 300 s).
- Rounds interleave, per case: RPC call, then SQL replay (sqlbench2, fresh connection) on the SAME wallet.db file (read-only).
  Round 1 RPC = first call of a fresh Zallet process; SQL fresh = new connection (cold SQLite page cache). OS page cache warm in both.
- SQL share here = replay time / RPC time. It is an estimate from replaying the same SQL outside Zallet, not an in-process profile
  (on the original host in-process profiling was unavailable without root)."""
import sys, os, json, time, statistics, sqlite3, hashlib, subprocess
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import zlb as zp
label, binset, ROUNDS = sys.argv[1], sys.argv[2], int(sys.argv[3])
OUT = os.path.join(zp.ZP, "results", label); os.makedirs(OUT, exist_ok=False)
SQLB = os.environ["ZLB_SQLBENCH2"]
DB = os.path.join(zp.ZALLET_DIR, "wallet.db")
A = zp.account_uuid("Default account")
S = {"label": label, "binset": binset, "rounds": ROUNDS, "started": time.strftime("%F %T")}

def pidof(name): return int(open(os.path.join(zp.RT, f"{name}.pid")).read())
def cpu_s(p):
    f = open(f"/proc/{p}/stat").read().rsplit(")", 1)[1].split(); return (int(f[11]) + int(f[12])) / os.sysconf("SC_CLK_TCK")
def hoststat():
    v = list(map(int, open("/proc/stat").readline().split()[1:])); return {"busy": sum(v) - v[3] - v[4], "total": sum(v), "steal": v[7]}
def fingerprint():
    c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    tabs = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
    counts = {t: c.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tabs}
    h = hashlib.sha256()
    for r in c.execute("SELECT txid, mined_height, block FROM transactions ORDER BY txid"): h.update(repr(r).encode())
    jm = c.execute("PRAGMA journal_mode").fetchone()[0]; c.close()
    st = zp.zallet("getwalletstatus")
    return {"zebra_tip": zp.zebra("getblockcount"), "zebra_best": zp.zebra("getbestblockhash"), "mempool": len(zp.zebra("getrawmempool")),
            "wallet_status": st, "table_counts": counts, "transactions_sha": h.hexdigest(), "journal_mode": jm,
            "zebrad_cpu_s": cpu_s(pidof("zebrad"))}

def other_writers():
    out = subprocess.run(["pgrep", "-af", "gen_history.py|measure.py "], capture_output=True, text=True).stdout.strip()
    return [l for l in out.splitlines() if "pgrep" not in l]

def restart():
    try: zp.zallet("stop")
    except Exception: pass
    p = pidof("zallet")
    def gone():
        try: os.waitpid(p, os.WNOHANG)
        except ChildProcessError: pass
        try: return open(f"/proc/{p}/stat").read().rsplit(")", 1)[1].split()[0] == "Z"
        except FileNotFoundError: return True
    zp.wait_until(gone, timeout=60, what="zallet exit")
    launcher, env = zp.zallet_bin()
    zp.start("zallet", [launcher, "-d=" + zp.ZALLET_DIR, "start"], env=env)
    t0 = time.time(); tip = zp.zebra("getblockcount")
    def synced():
        s = zp.zallet("getwalletstatus")
        return s.get("fully_synced_height") == tip and s["wallet_tip"]["height"] == tip and s["node_tip"]["height"] == tip
    zp.wait_until(synced, timeout=180, every=0.5, what="sync"); t_sync = time.time() - t0
    some = zp.zallet("z_listtransactions", [None, None, None, 0, 1])[0]["txid"]
    zp.wait_until(lambda: zp.zallet("z_viewtransaction", [some]), timeout=120, every=0.5, what="viewtx"); t_view = time.time() - t0
    p = pidof("zallet"); series = []; quiet = 0
    while quiet < 5:
        c0 = cpu_s(p); time.sleep(2); d = cpu_s(p) - c0; series.append(round(d, 3))
        quiet = quiet + 1 if d < 0.04 else 0
        if time.time() - t0 > 300: raise TimeoutError(f"not quiet: {series}")
    exe = os.readlink(f"/proc/{p}/exe")
    return {"secs_to_synced": round(t_sync, 2), "secs_to_viewtx": round(t_view, 2), "secs_to_quiet": round(time.time() - t0, 2),
            "cpu_per_2s_window": series, "zallet_exe": exe}

def rpc_call(params):
    p = pidof("zallet"); c0 = cpu_s(p)
    res, dt, nbytes = zp.zallet("z_listtransactions", params, timed=True)
    return {"secs": round(dt, 4), "cpu_s": round(cpu_s(p) - c0, 3), "rows": len(res), "bytes": nbytes}
def sql_call(limit, offset, mode, reps=1, acct=None):
    args = [SQLB, DB, str(limit), str(offset), str(reps), mode] + ([acct] if acct else [])
    return json.loads(subprocess.run(args, capture_output=True, text=True, check=True).stdout)

assert not other_writers(), other_writers()
CASES = [("all", [], (-1, 0, None)), ("limit100_off0", [None, None, None, 0, 100], (100, 0, None)),
         ("limit100_off500", [None, None, None, 500, 100], (100, 500, None)), ("accountA_all", [A], (-1, 0, A))]
# fixed 2026-12-10: the freeze baseline is taken AFTER restart + quiet (a restart rescans recent blocks and fills
# internal tables such as nullifier_map); the pre-restart state is kept separately for reference.
F_pre = fingerprint()
S["restart"] = restart()
F0 = fingerprint(); h0 = hoststat(); la0 = os.getloadavg()
S["pre_restart_vs_post_quiet_table_diffs"] = {t: (F_pre["table_counts"][t], F0["table_counts"].get(t)) for t in F_pre["table_counts"] if F_pre["table_counts"][t] != F0["table_counts"].get(t)}
rows = []
for r in range(1, ROUNDS + 1):
    for name, rp, (lim, off, acct) in CASES:
        rec = {"round": r, "case": name, "rpc": rpc_call(rp)}
        s = sql_call(lim, off, "fresh", 1, acct)
        rec["sql_fresh"] = {"total_s": s["total_s"][0], "page_s": s["page_query_s"][0], "lookups_s": s["output_lookups_s"][0], "rows": s["rows"]}
        rec["ratio"] = round(rec["sql_fresh"]["total_s"] / rec["rpc"]["secs"], 3)
        rows.append(rec); print(json.dumps(rec), flush=True)
        time.sleep(1)
reuse = {name: sql_call(lim, off, "reuse", ROUNDS, acct) for name, _, (lim, off, acct) in CASES}
h1 = hoststat(); la1 = os.getloadavg(); F1 = fingerprint()
S["sqlite_meta"] = {k: reuse["all"][k] for k in ("sqlite", "cache_size", "journal_mode")}
S["freeze"] = {"before": F0, "after": F1,
    "equal_tip_hash_mempool_db": all(F0[k] == F1[k] for k in ("zebra_tip", "zebra_best", "mempool", "table_counts", "transactions_sha")),
    "wallet_tip_equal": F0["wallet_status"]["wallet_tip"] == F1["wallet_status"]["wallet_tip"],
    "zebrad_cpu_s_during": round(F1["zebrad_cpu_s"] - F0["zebrad_cpu_s"], 2), "other_writers_after": other_writers()}
dt = h1["total"] - h0["total"]
S["host"] = {"busy_pct_all_cpus": round(100 * (h1["busy"] - h0["busy"]) / dt, 2), "steal_pct": round(100 * (h1["steal"] - h0["steal"]) / dt, 3),
             "loadavg_before": la0, "loadavg_after": la1, "nproc": os.cpu_count(),
             "note": "KVM shared vCPU; steal counter may not reflect neighbour load"}
summ = {}
for name, *_ in CASES:
    rr = [x for x in rows if x["case"] == name]
    first, rest = rr[0], rr[1:]
    med = lambda k, sub: round(statistics.median(x[k][sub] for x in rest), 4)
    summ[name] = {"rows": first["rpc"]["rows"], "bytes": first["rpc"]["bytes"],
        "rpc_first_after_restart_s": first["rpc"]["secs"], "rpc_warm_median_s": med("rpc", "secs"),
        "rpc_warm_min_max": [min(x["rpc"]["secs"] for x in rest), max(x["rpc"]["secs"] for x in rest)],
        "sql_fresh_first_s": first["sql_fresh"]["total_s"], "sql_fresh_median_s": med("sql_fresh", "total_s"),
        "sql_reuse_median_s": round(statistics.median(reuse[name]["total_s"][1:]), 4), "sql_reuse_first_s": round(reuse[name]["total_s"][0], 4),
        "sql_page_median_s": med("sql_fresh", "page_s"), "sql_lookups_median_s": med("sql_fresh", "lookups_s"),
        "paired_ratio_median": round(statistics.median(x["ratio"] for x in rest), 3),
        "paired_ratio_min_max": [min(x["ratio"] for x in rest), max(x["ratio"] for x in rest)],
        "rpc_cpu_median_s": med("rpc", "cpu_s"), "sql_rows_match_rpc": all(x["sql_fresh"]["rows"] == x["rpc"]["rows"] for x in rr)}
S["summary"] = summ; S["rounds_raw"] = rows; S["reuse_raw"] = reuse; S["finished"] = time.strftime("%F %T")
json.dump(S, open(os.path.join(OUT, "summary.json"), "w"), indent=1)
print(json.dumps({"restart": S["restart"], "freeze_ok": S["freeze"]["equal_tip_hash_mempool_db"], "wallet_tip_equal": S["freeze"]["wallet_tip_equal"],
                  "zebrad_cpu": S["freeze"]["zebrad_cpu_s_during"], "host": S["host"], "sqlite": S["sqlite_meta"], "summary": summ}, indent=1))
