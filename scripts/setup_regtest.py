"""Create a fresh regtest node + test wallet with two accounts ("Default account" and "B"), ready for gen_history.py.
Transcribed from the commands used for the published runs (2026-12-10). Never prints secrets: the CLI output of the identity/mnemonic steps is discarded, and the RPC
password is generated into $ZLB_RT/rpc-test-password.txt (mode 600).
usage: setup_regtest.py      (needs ZLB_ROOT, ZLB_ZEBRAD, ZLB_ZALLET_BIN; optional ZLB_RT, ZLB_PORT_BASE)"""
import sys, os, secrets, subprocess
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import zlb as zp
assert not os.path.exists(os.path.join(zp.ZALLET_DIR, "wallet.db")), f"wallet already exists in {zp.ZALLET_DIR}"
os.umask(0o077)
os.makedirs(zp.ZALLET_DIR, exist_ok=True); os.makedirs(zp.ZEBRA_STATE, exist_ok=True)
pwf = os.path.join(zp.RT, "rpc-test-password.txt")
if not os.path.exists(pwf): zp.write_private(pwf, secrets.token_hex(16) + "\n")
zp.write_private(os.path.join(zp.ZALLET_DIR, "zallet.toml"), zp.zallet_conf())   # contains the RPC password
launcher, env = zp.zallet_bin()
def cli(*args, stdout=subprocess.DEVNULL):
    r = subprocess.run([launcher, "-d=" + zp.ZALLET_DIR, *args], stdout=stdout, stderr=subprocess.DEVNULL, env=env)
    assert r.returncode == 0, f"zallet {' '.join(args)} failed with exit {r.returncode}"
    return r
cli("generate-encryption-identity")          # output may contain the age secret: discarded
cli("init-wallet-encryption")
cli("generate-mnemonic")                     # output may contain the mnemonic: discarded
with open(os.path.join(zp.RT, "miner-address.txt"), "w") as f:
    cli("regtest", "generate-account-and-miner-address", stdout=f)
miner = open(os.path.join(zp.RT, "miner-address.txt")).read().strip()
open(os.path.join(zp.RT, "zebrad.toml"), "w").write(zp.zebrad_conf(miner))
assert zp.BIN_ZEBRAD and os.path.isfile(zp.BIN_ZEBRAD), "set ZLB_ZEBRAD"
zp.start("zebrad", [zp.BIN_ZEBRAD, "-c", os.path.join(zp.RT, "zebrad.toml"), "start"])
zp.wait_until(lambda: str(zp.zebra("getblockcount")), timeout=120, what="zebrad rpc")
zp.zebra("generate", [1])
zp.start("zallet", [launcher, "-d=" + zp.ZALLET_DIR, "start"], env=env)
zp.wait_until(lambda: zp.zallet("getwalletstatus"), timeout=180, every=2, what="zallet rpc")
zp.zebra("generate", [110])                 # coinbase maturity for the miner account
tip = zp.zebra("getblockcount")
zp.wait_until(lambda: zp.zallet("getwalletstatus").get("fully_synced_height") == tip, timeout=180, what="wallet sync")
zp.zallet("z_getnewaccount", ["B"])
zp.account_uuid("Default account"); zp.account_uuid("B")   # exactly one of each
print("regtest ready:", zp.RT, "tip", tip, "accounts", [a["name"] for a in zp.zallet("z_listaccounts")])
