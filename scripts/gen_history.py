"""Grow a regtest wallet history with A<->B shielded sends until z_listtransactions has >= target rows.
Regtest only, test wallet only. usage: gen_history.py <target_rows>"""
import sys, os, json, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import zlb as zp
target = int(sys.argv[1])
os.makedirs(os.path.join(zp.ZP, "results"), exist_ok=True)
LOG = open(os.path.join(zp.ZP, "results", "gen-log.jsonl"), "a")
def log(**kw):
    kw["t"] = time.strftime("%F %T"); LOG.write(json.dumps(kw) + "\n"); LOG.flush(); print(kw, flush=True)

def mine(n=1):
    zp.zebra("generate", [n]); tip = zp.zebra("getblockcount")
    zp.wait_until(lambda: zp.zallet("getwalletstatus").get("fully_synced_height") == tip, timeout=300, every=0.5, what="sync")
    return tip

def wait_op(opid):
    def done():
        s = zp.zallet("z_getoperationstatus", [[opid]])
        return s[0] if s and s[0]["status"] in ("success", "failed") else None
    s = zp.wait_until(done, timeout=600, every=0.3, what="op")
    if s["status"] != "success": raise RuntimeError(f"op failed: {s}")
    return s["result"]["txid"]

def rows(): return len(zp.zallet("z_listtransactions"))

A = zp.account_uuid("Default account"); B = zp.account_uuid("B")
ua = {}
for name, u in (("A", A), ("B", B)):
    ua[name] = []; i = 0
    while len(ua[name]) < 30:  # some diversifier indices have no valid Sapling receiver: skip them
        i += 1
        try: ua[name].append(zp.zallet("z_getaddressforaccount", [u, None, i])["address"])
        except RuntimeError as e:
            if "cannot generate an address" not in str(e): raise
miner = open(os.path.join(zp.RT, "miner-address.txt")).read().strip()
state_f = os.path.join(zp.RT, "gen-state.json")
state = json.load(open(state_f)) if os.path.exists(state_f) else {"funded": False}

if not state["funded"]:
    opid = zp.zallet("z_shieldcoinbase", [miner, ua["A"][0], None, 50])["opid"]
    log(step="shield", txid=wait_op(opid)); mine()
    opid = zp.zallet("z_sendmany", [ua["A"][0], [{"address": a, "amount": 1} for a in ua["B"]], 1])
    log(step="fanout_A_to_B", txid=wait_op(opid)); mine()
    opid = zp.zallet("z_sendmany", [ua["B"][0], [{"address": a, "amount": 0.2} for a in ua["A"]], 1])
    log(step="fanout_B_to_A", txid=wait_op(opid)); mine()
    state["funded"] = True; json.dump(state, open(state_f, "w"))

r = rows(); log(step="start", rows=r, target=target)
rnd = 0
while r < target:
    rnd += 1; sent = 0; t0 = time.time()
    for i in range(20):
        for src, dst in (("A", "B"), ("B", "A")):
            if r + 2 * sent >= target: break
            try:
                opid = zp.zallet("z_sendmany", [ua[src][0], [{"address": ua[dst][(rnd + i) % 30], "amount": 0.0001}], 1])
                wait_op(opid); sent += 1
            except Exception as e:
                log(step="send_err", src=src, round=rnd, i=i, err=str(e)[:300])
    tip = mine(); r = rows()
    log(step="round", round=rnd, sent=sent, rows=r, tip=tip, secs=round(time.time() - t0, 1))
    if sent == 0: log(step="stuck"); break
log(step="done", rows=r)
