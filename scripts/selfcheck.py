"""Offline checks for the package scripts (no node, no wallet, writes nothing):
syntax of every script, zlb import/config resolution, and the output comparator against synthetic faults."""
import ast, os, sys, json
D = os.path.dirname(os.path.abspath(__file__))
for f in sorted(os.listdir(D)):
    if f.endswith(".py"): ast.parse(open(os.path.join(D, f)).read(), f)
print("syntax ok")
os.environ.setdefault("ZLB_ROOT", "/nonexistent/zlb-selfcheck")
sys.path.insert(0, D); import zlb, outcmp
conf = zlb.zebrad_conf("tmSelfcheckMinerAddress")
assert f"127.0.0.1:{zlb.PORTS['zebra_rpc']}" in conf and zlb.ZEBRA_STATE in conf
print("zlb config ok:", json.dumps({"root": zlb.ZP, "rt": zlb.RT, "ports": zlb.PORTS}))
view = {"outputs": [{"pool": "orchard", "action": 0, "valueZat": 10000}, {"pool": "orchard", "action": 1, "valueZat": 5000},
                    {"pool": "transparent", "tOut": 0, "valueZat": 625000000}]}
def row(acct): return {"account_uuid": acct, "outputs": [{"pool": "orchard", "output_index": 0, "value": 10000},
    {"pool": "orchard", "output_index": 1, "value": 5000}, {"pool": "transparent", "output_index": 0, "value": 625000000}]}
r = outcmp.selftest([(view, [row("a"), row("b")]), (view, [row("a")])])
assert r["unmodified"]["new_false_alarm"] == 0, r
missed = {k: v for k, v in r["mutations"].items() if v["new_detected"] != v["cases"]}
assert not missed, missed
print("outcmp ok:", len(r["mutations"]), "fault kinds detected in all cases, 0 false alarms")
accs = [{"name": "Default account", "account_uuid": "u1"}, {"name": "B", "account_uuid": "u2"}, {"name": "B", "account_uuid": "u3"}]
assert zlb.account_uuid("Default account", accs) == "u1"
for bad, n in (("missing", 0), ("B", 2)):
    try: zlb.account_uuid(bad, accs); raise AssertionError(f"no error for {bad}")
    except RuntimeError as e: assert f"found {n}" in str(e), e
import sqlite3, uuid, account_from_db
c = sqlite3.connect(":memory:"); c.execute("CREATE TABLE accounts (name TEXT, uuid BLOB)")
u = uuid.uuid4(); c.execute("INSERT INTO accounts VALUES ('Default account', ?), ('B', ?), ('B', ?)", (u.bytes, uuid.uuid4().bytes, uuid.uuid4().bytes))
assert account_from_db.lookup(c, "Default account") == str(u)
for bad, n in (("missing", 0), ("B", 2)):
    try: account_from_db.lookup(c, bad); raise AssertionError(f"no error for {bad}")
    except SystemExit as e: assert f"found {n}" in str(e), e
print("account lookup ok: one match returned; zero and two matches rejected (RPC list and wallet.db)")
