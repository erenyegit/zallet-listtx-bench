# Testing status (0.2.3)

0.2.3 adds the licence files for this package's own files (`LICENSE-MIT`, `LICENSE-APACHE`) and updates the README
and `THIRD-PARTY-NOTICES.md` to match.

0.2.1 changed documentation only (`README.md`, `TESTING.md`, `VERSION`). 0.2.2 adds Zallet's licence texts
(`third_party/zallet/`), a more precise `THIRD-PARTY-NOTICES.md`, a `.gitignore` and a Licence section in the README.
Scripts, tools, patch and results are the same as in 0.2.0 and in the tested candidate below.

## Smoke test, 2026-12-11

**Package tested.** Release candidate `zallet-listtx-bench-v2-rc2.tar.gz`
(sha256 `68f52f6afc8a5507f8ec1b25d51e2f9850fec763bbf2c328e041bccd3edcf17d`). 0.2.0 differed from it only in
this file and `SHA256SUMS`; 0.2.1–0.2.3 change only documentation, licence files, notices and `.gitignore` (listed above).

**Host and tools.** One Linux x86_64 KVM host (12 vCPU) with Python 3.12.3. The binaries were the existing builds
listed in `BUILD-RECORD.txt`; nothing was rebuilt for the test:

- unpatched Zallet 7a6ac77 and patched Zallet 7a6ac77 + `patch/`, both built with Rust 1.95.0;
- zebrad v7.0.0, built with Rust 1.91.0;
- sqlbench2 and sqlbench3.

**Method.**

- The tarball was extracted into a new directory and checked against `SHA256SUMS`.
- `config.env` was generated from `config.example.env`, with paths filled in. `ZLB_ZALLET_BIN*` pointed at directories
  of symlinks to the build outputs.
- Every command ran under `env -i` with only `config.env` sourced, in a new work directory, on loopback ports
  38400–38434.
- A host-specific wrapper ran the steps below. It is not part of this package. It checked the host name and user,
  free disk space against an estimate plus a 2 GiB floor, and that the ports were free.

**Results.**

| Step | Result |
|---|---|
| `selfcheck.py` | pass |
| `setup_regtest.py`, run in full on an empty directory | pass. Tip 111, accounts "Default account" and "B" |
| Secret file modes | `rpc-test-password.txt`, `zallet.toml`, `encryption-identity.txt`, `wallet.db` (+ journal), `miner-address.txt` and `zebrad.toml` are 600; the regtest and wallet directories are 700. The same holds in the e2e copies. |
| Secrets in logs and outputs | The RPC password and the age secret key were each found in 0 files other than their own. No `AGE-SECRET-KEY` string appeared elsewhere. No mnemonic-like word runs appeared in any log or output. |
| Account lookup, 0 matches | clear error: `expected exactly one account named 'NoSuchAccount', found 0` |
| Account lookup, 2 matches | Zallet accepted a second account named "B" via `z_getnewaccount`. The RPC path then failed with `... named 'B', found 2`, and `account_from_db.py` failed the same way with exit 1. This was the last step, on the throwaway wallet. |
| `gen_history.py` | Funding (shield, two fan-outs) plus 3 sends, all mined: 111 → 126 rows |
| `gen_tier.py` | 2 sends. Pre-mine and post-mine checks all true; balances equal the expected values; 126 → 131 rows |
| `verify_v2.py` (unpatched) | 124 txids checked: 0 output issues, 0 account delta mismatches. Balance equals the sum of deltas; the page walk is complete. |
| Stop and reopen | Exit codes were not recorded: the processes run detached, so the init process reaps them. What was observed: Zallet was stopped 4 times through the `stop` RPC, which raises SIGINT inside Zallet. zebrad was stopped 3 times with SIGTERM, each time only after the Zallet process had left `/proc`. The two e2e copies were stopped the same way, once each. Every start has a later shutdown line: Zallet logs `Received SIGINT, starting shutdown`, and zebrad logs `received SIGTERM, starting shutdown` … `stopping zebrad`. The logs have no panic, ERROR or flush-error lines. Each process left `/proc` (or was a zombie) within its wait limit: 90 s in `lifecycle.py`, 60 s for the Zallet restart in `measure2.py`. After reopening, the full list (131 rows, content hash) and the tip were identical. |
| `measure2.py`, 2 rounds | pass. Freeze check equal; SQL replay rows match RPC |
| `run_e2e.sh`, 3 rounds | 16/16 cases byte-identical between the builds. For all 12 timed calls (4 calls × 3 rounds), the two builds' response bodies were byte-identical, and each build returned the same bytes in every round. This compares responses, not times. Freeze check equal on both instances; source tier unchanged. `verify_v2.py` on the patched copy found 0 issues. |
| `run_sqlbench3.sh` | 4 cases run; the database was unchanged |

**Timings are not performance results.** The smoke wallet has 131 rows. Times measured on it say nothing about the
1k/2k tiers.

## Found and fixed during the test

- The first candidate (rc1) stopped in `gen_tier.py`. It asked for the address at diversifier index 0, which has no
  valid Sapling receiver in a new wallet. It only worked before because index 0 was valid for the published wallet.
  `gen_tier.py` now uses the first valid index from 0 upward, so on the published tier it still picks index 0.

## Notes

- On each shutdown, zebrad logs `forcing shutdown of a state database with multiple active instances` twice, at
  INFO level. The line comes from Zebra v7.0.0 `zebra-state` (`DiskDb::shutdown`, `disk_db.rs`). It is written
  when a forced shutdown starts while the same RocksDB handle (`Arc<DB>`) still has other owners **inside the
  zebrad process**. zebrad forces this shutdown in its block write task (`write.rs`) and in
  `ReadStateService::drop` (`service.rs`). The last owner then shuts down unforced, without the message.
- Zallet is not one of these owners. It opens Zebra's state as a read-only RocksDB secondary in its own process,
  which zebrad's reference counts do not include. Zallet had also already exited when zebrad got SIGTERM.
- In the 5 zebrad shutdowns, the log lines from SIGTERM to `stopping zebrad` spanned 3.9–8.2 ms. The moment the process
  exited was not recorded. Tokio's shutdown timeout is 20 s. No errors followed. The same lines appear in the logs
  of the original measurement runs. They are not counted as errors.
- Process logs created by `setup_regtest.py` inherit its 077 umask, giving mode 600. Logs from other scripts follow
  the caller's umask. None contained secrets.

## Not tested

- Full 1k/2k generation, and the published measurements at their original size.
- Building the binaries from scratch with the commands in the README, and the `BINDGEN_EXTRA_CLANG_ARGS` workaround.
- Any other host, Linux distribution, Python version or Zallet/Zebra version.
