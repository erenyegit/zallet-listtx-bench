"""Verification v2 on a running tier copy: comparator self-test on real samples, then ALL txids with outcmp,
counts, mining, balances, determinism, pagination. usage: verify_v2.py <out_name>"""
import sys, os, json, time, sqlite3, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import zlb as zp
import outcmp
OUT = os.path.join(zp.ZP, "results", sys.argv[1]); os.makedirs(OUT, exist_ok=False); C = {"rt": zp.RT}
pid = int(open(os.path.join(zp.RT, "zallet.pid")).read())
def cpu_s(p):
    f = open(f"/proc/{p}/stat").read().rsplit(")", 1)[1].split(); return (int(f[11]) + int(f[12])) / os.sysconf("SC_CLK_TCK")
tip = zp.zebra("getblockcount"); t0 = time.time()
zp.wait_until(lambda: (lambda s: s.get("fully_synced_height") == tip and s["wallet_tip"]["height"] == tip)(zp.zallet("getwalletstatus")), timeout=180, what="sync")
q = 0
while q < 5:
    c0 = cpu_s(pid); time.sleep(2); q = q + 1 if cpu_s(pid) - c0 < 0.04 else 0
C["quiet_after_secs"] = round(time.time() - t0, 1); C["tip"] = tip; C["mempool"] = len(zp.zebra("getrawmempool"))
fulls = [zp.zallet("z_listtransactions", timeout=1800) for _ in range(3)]; full = fulls[0]
by = collections.defaultdict(list)
for r in full: by[r["txid"]].append(r)
views = {t: zp.zallet("z_viewtransaction", [t]) for t in by}
# self-test on real data: up to 40 txids with >=2 outputs and differing values, plus 10 single-output ones
multi = [t for t in sorted(by) if len(by[t][0]["outputs"]) >= 2 and len({o["value"] for o in by[t][0]["outputs"]}) > 1][:40]
single = [t for t in sorted(by) if len(by[t][0]["outputs"]) == 1][:10]
C["selftest"] = outcmp.selftest([(views[t], by[t]) for t in multi + single]); C["selftest"]["txids_used"] = {"multi_output": len(multi), "single_output": len(single)}
issues = {t: outcmp.compare(views[t], by[t]) for t in by}
bad = {t: i for t, i in issues.items() if i}
C["outputs_check"] = {"txids_checked": len(by), "txids_with_issues": len(bad), "issue_kinds": dict(collections.Counter(i[0] for v in bad.values() for i in v)),
                      "examples": {t: [list(map(str, x)) for x in v] for t, v in list(bad.items())[:3]},
                      "old_comparator_mismatches_same_data": sum(outcmp.old_compare(views[t], by[t]) for t in by)}
acct_mm = 0
for t, rows in by.items():
    if {k: v["deltaZat"] for k, v in views[t].get("accounts", {}).items()} != {r["account_uuid"]: r["account_balance_delta"] for r in rows}: acct_mm += 1
C["account_delta_mismatches"] = acct_mm
key = lambda r: (r["account_uuid"], r["txid"])
C["rows"] = len(full); C["unique_txids"] = len(by); C["output_entries"] = sum(len(r["outputs"]) for r in full)
C["unique_outputs"] = len({(r["txid"], o["pool"], o["output_index"]) for r in full for o in r["outputs"]})
C["unmined_rows"] = sum(1 for r in full if r["mined_height"] is None)
C["mined_on_chain"] = sum(1 for t in by if zp.zebra("getrawtransaction", [t, 1]).get("height") is not None)
C["repeat_full_byte_identical"] = all(json.dumps(f) == json.dumps(full) for f in fulls)
pages = []; off = 0
while True:
    pg = zp.zallet("z_listtransactions", [None, None, None, off, 100]); pages += pg; off += 100
    if len(pg) < 100: break
pk = list(map(key, pages)); fk = list(map(key, full))
C["pagewalk"] = {"rows": len(pk), "duplicates": len(pk) - len(set(pk)), "missing": len(set(fk) - set(pk)), "extra": len(set(pk) - set(fk)), "byte_identical_to_full": json.dumps(pages) == json.dumps(full)}
h = [r["mined_height"] for r in full]; C["rows_sharing_height"] = sum(c for c in collections.Counter(h).values() if c > 1)
delta = collections.Counter()
for r in full: delta[r["account_uuid"]] += r["account_balance_delta"]
bal = {a["account_uuid"]: sum(v["valueZat"] for v in a["total"].values()) for a in zp.zallet("z_getbalances")["accounts"]}
C["balance_eq_sum_delta"] = {k: [bal.get(k), v, bal.get(k) == v] for k, v in delta.items()}
c = sqlite3.connect(f"file:{os.path.join(zp.ZALLET_DIR, 'wallet.db')}?mode=ro", uri=True)
C["db"] = {"transactions": c.execute("SELECT COUNT(*) FROM transactions").fetchone()[0], "v_tx_outputs": c.execute("SELECT COUNT(*) FROM v_tx_outputs").fetchone()[0],
           "multi_spend_notes": c.execute("SELECT COUNT(*) FROM (SELECT orchard_received_note_id FROM orchard_received_note_spends GROUP BY 1 HAVING COUNT(*)>1)").fetchone()[0]}
c.close()
json.dump(C, open(os.path.join(OUT, "verify.json"), "w"), indent=1); print(json.dumps(C, indent=1))
