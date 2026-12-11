"""zallet-listtx-bench helpers (stdlib only). Regtest, loopback only, test credentials only.
Configuration (environment):
  ZLB_ROOT        work directory: results/ and logs/ are written under it (required)
  ZLB_RT          regtest directory holding zebra/ and zallet/ (default: $ZLB_ROOT/regtest)
  ZLB_PORT_BASE   loopback port base; uses base+0 (indexer gRPC), +2 (zebrad RPC), +3 (p2p), +4 (Zallet RPC) (default 38230)
  ZLB_LOG_PREFIX  prefix for process log file names (default empty)
  ZLB_ZEBRAD      path to the zebrad binary (needed to start a node)
  ZLB_ZALLET_BIN  directory containing the `zallet` and `zallet-zebra` binaries (needed to start a wallet)
  ZLB_RPC_USER    Zallet RPC user written into zallet.toml (default "perf"); the password is generated per regtest
                  into $ZLB_RT/rpc-test-password.txt and never printed."""
import json, os, subprocess, time, urllib.request, base64
ZP = os.environ.get("ZLB_ROOT", "")
assert ZP, "set ZLB_ROOT (see config.example.env)"
RT = os.environ.get("ZLB_RT", os.path.join(ZP, "regtest"))
_PB = int(os.environ.get("ZLB_PORT_BASE", "38230"))
LOGP = os.environ.get("ZLB_LOG_PREFIX", "")
RPC_USER = os.environ.get("ZLB_RPC_USER", "perf")
ZEBRA_STATE = os.path.join(RT, "zebra")
ZALLET_DIR = os.path.join(RT, "zallet")
BIN_ZEBRAD = os.environ.get("ZLB_ZEBRAD", "")
ZALLET_BIN = os.environ.get("ZLB_ZALLET_BIN", "")

def zallet_bin():
    """(launcher path, env with PATH so the launcher finds zallet-zebra)."""
    assert ZALLET_BIN and os.path.isfile(os.path.join(ZALLET_BIN, "zallet")), "set ZLB_ZALLET_BIN to the directory with zallet and zallet-zebra"
    env = dict(os.environ); env["PATH"] = ZALLET_BIN + ":" + env["PATH"]
    return os.path.join(ZALLET_BIN, "zallet"), env
PORTS = dict(zebra_rpc=_PB + 2, zebra_p2p=_PB + 3, zebra_indexer=_PB, zallet_rpc=_PB + 4)
PLACEHOLDER_MINER = "tmSRd1r8gs77Ja67Fw1JcdoXytxsyrLTPJm"  # integration-tests default regtest t-addr
NUPARAMS = ["5ba81b19:1","76b809bb:1","2bb40e60:1","f5b9230b:1","e9ff75a6:1","c2d6d0b4:1","c8e71055:1","4dec4df0:1","5437f330:1"]

def rpc(port, method, params=None, user=None, pw=None, timeout=600):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or []}).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{port}/", data=body, headers={"Content-Type": "application/json"})
    if user:
        req.add_header("Authorization", "Basic " + base64.b64encode(f"{user}:{pw}".encode()).decode())
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
    dt = time.perf_counter() - t0
    resp = json.loads(raw)
    if resp.get("error"):
        raise RuntimeError(f"{method}: {resp['error']}")
    return resp["result"], dt, len(raw)

def zebra(method, params=None, **kw):
    return rpc(PORTS["zebra_rpc"], method, params, **kw)[0]

def wallet_pw():
    return open(os.path.join(RT, "rpc-test-password.txt")).read().strip()

def zallet(method, params=None, timed=False, **kw):
    r = rpc(PORTS["zallet_rpc"], method, params, user=RPC_USER, pw=wallet_pw(), **kw)
    return r if timed else r[0]

def zebrad_conf(miner):
    return f'''[mining]
miner_address = "{miner}"

[network]
listen_addr = "127.0.0.1:{PORTS['zebra_p2p']}"
network = "Regtest"
max_connections_per_ip = 10
cache_dir = false
crawl_new_peer_interval = "5 seconds"
initial_mainnet_peers = []
initial_testnet_peers = []

[network.testnet_parameters]
funding_streams = []
lockbox_disbursements = []

[network.testnet_parameters.activation_heights]
NU5 = 1
NU6 = 1
"NU6.1" = 1
"NU6.2" = 1

[rpc]
listen_addr = "127.0.0.1:{PORTS['zebra_rpc']}"
enable_cookie_auth = false
indexer_listen_addr = "127.0.0.1:{PORTS['zebra_indexer']}"

[state]
cache_dir = "{ZEBRA_STATE}"
'''

def zallet_conf():
    nup = ",\n    ".join(f'"{x}"' for x in NUPARAMS)
    return f'''backend = "zebra"

[builder.limits]
orchard_actions = 250

[consensus]
network = "regtest"
regtest_nuparams = [
    {nup},
]

[database]

[external]

[features]
as_of_version = "0.0.0"

[features.deprecated]

[features.experimental]

[indexer]
validator_address = "127.0.0.1:{PORTS['zebra_rpc']}"
validator_user = ".."
validator_password = ".."

[indexer.read_state_service]
grpc_address = "127.0.0.1:{PORTS['zebra_indexer']}"
zebra_state_path = "{ZEBRA_STATE}"

[keystore]

[note_management]

[rpc]
bind = ["127.0.0.1:{PORTS['zallet_rpc']}"]

[[rpc.auth]]
user = "{RPC_USER}"
password = "{wallet_pw()}"
'''

def account_uuid(name, accounts=None):
    """UUID of the single account with this name; a clear error on zero or several matches."""
    accs = accounts if accounts is not None else zallet("z_listaccounts")
    m = [a["account_uuid"] for a in accs if a.get("name") == name]
    if len(m) != 1:
        raise RuntimeError(f"expected exactly one account named {name!r}, found {len(m)}")
    return m[0]

def first_address(account, start=0):
    """Unified address at the first diversifier index >= start that yields one with the default receivers
    (some indices have no valid Sapling receiver; which ones depends on the wallet's keys)."""
    i = start
    while True:
        try: return zallet("z_getaddressforaccount", [account, None, i])["address"]
        except RuntimeError as e:
            if "cannot generate an address" not in str(e): raise
        i += 1

def write_private(path, text):
    """Create or overwrite a file readable only by its owner (mode 600), whatever the umask."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(fd, 0o600)
    with os.fdopen(fd, "w") as f: f.write(text)

def start(name, argv, env=None):
    os.makedirs(os.path.join(ZP, "logs"), exist_ok=True)
    log = open(os.path.join(ZP, "logs", f"{LOGP}{name}.log"), "a")
    log.write(f"\n=== start {time.strftime('%F %T')} {' '.join(argv)}\n"); log.flush()
    p = subprocess.Popen(argv, stdout=log, stderr=subprocess.STDOUT, env=env, start_new_session=True)
    open(os.path.join(RT, f"{name}.pid"), "w").write(str(p.pid))
    return p

def wait_until(fn, timeout=600, every=1.0, what=""):
    t0 = time.time(); last = None
    while time.time() - t0 < timeout:
        try:
            v = fn()
            if v: return v
        except Exception as e:
            last = e
        time.sleep(every)
    raise TimeoutError(f"timeout waiting {what}: {last}")
