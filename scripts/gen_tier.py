"""Clean intermediate tier, k=1 only: sequential A<->B sends (0.0001 ZEC) until z_listtransactions has ~<target> rows.
usage: ZLB_RT=<copy of the 1,027-row regtest> gen_tier.py <out_name> <target_rows>
STOPS (no further sends, no mining of the current round) on: any send that is not a clean success, any RPC without an
answer (uncertain), or any failed check. Never retries."""
import sys, os, json, time, sqlite3, collections, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import zlb as zp
assert os.environ.get("ZLB_RT"), "set ZLB_RT explicitly to a COPY of the 1,027-row regtest (the source tier stays untouched)"
OUT = os.path.join(zp.ZP, "results", sys.argv[1]); os.makedirs(OUT, exist_ok=False); TARGET = int(sys.argv[2])
PER_BLOCK = 40; AMT = 10000; SUBSIDY = 625000000
JL = open(os.path.join(OUT, "sends.jsonl"), "a"); EV = open(os.path.join(OUT, "events.jsonl"), "a")
def ev(**kw):
    kw["t"] = time.strftime("%F %T"); EV.write(json.dumps(kw) + "\n"); EV.flush(); print(json.dumps(kw), flush=True)
class Stop(Exception): pass
DB = os.path.join(zp.ZALLET_DIR, "wallet.db")
def db_state():
    c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True); q = lambda s: c.execute(s).fetchone()[0]
    r = {"tx_count": q("SELECT COUNT(*) FROM transactions"), "unmined_txs": q("SELECT COUNT(*) FROM transactions WHERE mined_height IS NULL"),
         "locked_orchard_notes": q("SELECT COUNT(*) FROM orchard_received_notes WHERE lock_owner IS NOT NULL"),
         "orchard_notes_with_multiple_spends": q("SELECT COUNT(*) FROM (SELECT orchard_received_note_id FROM orchard_received_note_spends GROUP BY 1 HAVING COUNT(*)>1)"),
         "orchard_nf_duplicates": q("SELECT COUNT(*) FROM (SELECT nf FROM orchard_received_notes WHERE nf IS NOT NULL GROUP BY nf HAVING COUNT(*)>1)")}
    c.close(); return r
def bal():
    out = {}
    for a in zp.zallet("z_getbalances")["accounts"]:
        out[a["account_uuid"]] = {"total": sum(v["valueZat"] for v in a["total"].values()), "detail": {k: v for k, v in a.items() if k != "account_uuid"}}
    return out
def rows(): return len(zp.zallet("z_listtransactions"))

A, B = zp.account_uuid("Default account"), zp.account_uuid("B"); acc = {"A": A, "B": B}
ua = {k: zp.first_address(v) for k, v in acc.items()}   # index 0 when valid (it was for the published tier)
s0 = {"tip": zp.zebra("getblockcount"), "mempool": len(zp.zebra("getrawmempool")), "rows": rows(), "balances": bal(), "db": db_state()}
ev(step="start", target=TARGET, **s0)
if s0["mempool"] or s0["db"]["unmined_txs"] or s0["db"]["orchard_notes_with_multiple_spends"]: raise SystemExit("not clean at start")

all_ok = []; r = s0["rows"]; rnd = 0; t_all = time.time(); stop_reason = None
try:
    while r < TARGET - 1:
        rnd += 1; m = min(PER_BLOCK, math.ceil((TARGET - r - 1) / 2)); ok = []; t_r = time.time()
        for i in range(m):
            src, dst = ("A", "B")[i % 2], ("B", "A")[i % 2]
            job = {"round": rnd, "i": i, "src": src, "dst": dst, "attempts": 1}; t0 = time.time()
            try:
                opid = zp.zallet("z_sendmany", [ua[src], [{"address": ua[dst], "amount": AMT / 1e8}], 1], timeout=120)
            except RuntimeError as e:
                job.update(outcome="rejected", error=str(e)[:300])
            except Exception as e:
                job.update(outcome="uncertain", error=f"{type(e).__name__}: {e}"[:300])
            else:
                job["opid"] = opid
                try:
                    st = zp.wait_until(lambda: (lambda s: s[0] if s and s[0]["status"] in ("success", "failed", "cancelled") else None)(
                        zp.zallet("z_getoperationstatus", [[opid]])), timeout=600, every=0.2, what="op")
                    if st["status"] == "success": job.update(outcome="success", txid=st["result"]["txid"])
                    else: job.update(outcome="op_" + st["status"], error=json.dumps(st.get("error"))[:300])
                except Exception as e:
                    job.update(outcome="uncertain", error=f"op poll: {e}"[:300])
            job["secs"] = round(time.time() - t0, 3); JL.write(json.dumps(job) + "\n"); JL.flush()
            if job["outcome"] != "success": raise Stop(f"send {rnd}/{i}: {job['outcome']}: {job.get('error')}")
            ok.append(job)
        build = time.time() - t_r
        okset = {j["txid"] for j in ok}; mem = set(zp.zebra("getrawmempool")); d = db_state()
        unmined = {x["txid"] for x in zp.zallet("z_listtransactions") if x["mined_height"] is None}
        chk = {"mempool_eq": mem == okset, "unmined_eq": unmined == okset, "no_multi_spend": d["orchard_notes_with_multiple_spends"] == 0, "no_nf_dup": d["orchard_nf_duplicates"] == 0}
        ev(step="pre_mine", round=rnd, sends=m, build_secs=round(build, 1), checks=chk, db=d)
        if not all(chk.values()): raise Stop(f"pre-mine check failed round {rnd}: {chk}")
        zp.zebra("generate", [1]); tip = zp.zebra("getblockcount")
        zp.wait_until(lambda: zp.zallet("getwalletstatus").get("fully_synced_height") == tip, timeout=300, every=0.5, what="sync")
        mined = sum(1 for t in okset if zp.zebra("getrawtransaction", [t, 1]).get("height") == tip)
        d2 = db_state(); r = rows()
        chk2 = {"all_mined_in_tip": mined == len(okset), "mempool_empty": len(zp.zebra("getrawmempool")) == 0, "no_unmined": d2["unmined_txs"] == 0}
        ev(step="post_mine", round=rnd, tip=tip, rows=r, round_secs=round(time.time() - t_r, 1), checks=chk2)
        if not all(chk2.values()): raise Stop(f"post-mine check failed round {rnd}: {chk2}")
        all_ok += ok
except Stop as e:
    stop_reason = str(e); ev(step="STOPPED", reason=stop_reason)

# accounting (also written when stopped)
tip_end = zp.zebra("getblockcount"); blocks = tip_end - s0["tip"]
lt = zp.zallet("z_listtransactions"); fee = {x["txid"]: x["fee_paid"] for x in lt if x["fee_paid"] is not None}
mine = {j["txid"] for j in all_ok}
fee_src = collections.Counter(); moved = collections.Counter()
for j in all_ok: fee_src[j["src"]] += fee.get(j["txid"], 0); moved[(j["src"], j["dst"])] += AMT
fees_total = sum(fee_src.values()); end = bal()
exp = {A: s0["balances"][A]["total"] + SUBSIDY * blocks + fees_total - moved[("A", "B")] + moved[("B", "A")] - fee_src["A"],
       B: s0["balances"][B]["total"] - moved[("B", "A")] + moved[("A", "B")] - fee_src["B"]}
secs = sorted(j["secs"] for j in all_ok)
S = {"stopped": stop_reason, "sends_ok": len(all_ok), "unique_txids": len(mine), "fees_found": sum(1 for t in mine if t in fee),
     "fee_values": dict(collections.Counter(fee.get(t) for t in mine)), "fees_total_zat": fees_total, "blocks": blocks,
     "balance_end": {k: v["total"] for k, v in end.items()}, "balance_expected": exp,
     "balance_match": {k: end[k]["total"] == v for k, v in exp.items()}, "balance_detail_end": {k: v["detail"] for k, v in end.items()},
     "rows_start": s0["rows"], "rows_end": len(lt), "db_end": db_state(), "mempool_end": len(zp.zebra("getrawmempool")),
     "send_secs_median": secs[len(secs) // 2] if secs else None, "send_secs_p90": secs[int(len(secs) * 0.9)] if secs else None,
     "total_secs": round(time.time() - t_all, 1)}
json.dump(S, open(os.path.join(OUT, "summary.json"), "w"), indent=1); ev(step="done", **S)
