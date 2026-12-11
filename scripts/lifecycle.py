"""Start/stop the regtest selected by ZLB_RT (zebrad from ZLB_ZEBRAD, Zallet from ZLB_ZALLET_BIN), normal shutdown only.
usage: lifecycle.py start|stop|configure"""
import sys, os, signal
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import zlb as zp
def configure():
    miner = open(os.path.join(zp.RT, "miner-address.txt")).read().strip()
    open(os.path.join(zp.RT, "zebrad.toml"), "w").write(zp.zebrad_conf(miner))
    zp.write_private(os.path.join(zp.ZALLET_DIR, "zallet.toml"), zp.zallet_conf()); print("configured", zp.RT, zp.PORTS)
def start():
    assert zp.BIN_ZEBRAD and os.path.isfile(zp.BIN_ZEBRAD), "set ZLB_ZEBRAD"
    zp.start("zebrad", [zp.BIN_ZEBRAD, "-c", os.path.join(zp.RT, "zebrad.toml"), "start"])
    zp.wait_until(lambda: str(zp.zebra("getblockcount")), timeout=120, what="zebrad")
    launcher, env = zp.zallet_bin()
    zp.start("zallet", [launcher, "-d=" + zp.ZALLET_DIR, "start"], env=env)
    tip = zp.zebra("getblockcount")
    zp.wait_until(lambda: zp.zallet("getwalletstatus").get("fully_synced_height") == tip, timeout=180, every=1, what="sync"); print("started tip", tip)
def gone(p):
    try: os.waitpid(p, os.WNOHANG)
    except ChildProcessError: pass
    try: return open(f"/proc/{p}/stat").read().rsplit(")", 1)[1].split()[0] == "Z"
    except FileNotFoundError: return True
def stop():
    for n in ("zallet", "zebrad"):
        p = int(open(os.path.join(zp.RT, f"{n}.pid")).read())
        if gone(p): print(n, "not running"); continue
        exe = os.readlink(f"/proc/{p}/exe")  # only stop the binaries this config started
        ours = {os.path.realpath(zp.BIN_ZEBRAD)} | {os.path.realpath(os.path.join(zp.ZALLET_BIN, b)) for b in ("zallet", "zallet-zebra")}
        assert exe in ours, f"not ours: {exe}"   # also works when ZLB_ZALLET_BIN holds symlinks
        if n == "zallet": zp.zallet("stop")
        else: os.kill(p, signal.SIGTERM)
        zp.wait_until(lambda: gone(p), timeout=90, what=f"{n} exit"); print(n, "stopped")
{"start": start, "stop": stop, "configure": configure}[sys.argv[1]]()
