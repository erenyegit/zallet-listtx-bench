# zallet-listtx-bench (version 0.2.3)

Benchmark and verification harness for `z_listtransactions` in Zallet, used for the measurements in
zcash/zallet PR #1009 (batched `v_tx_outputs` lookups). The cause and the batched-query fix were
identified in zcash/zallet issue #984; this package measures that fix end to end.

Everything here runs on a local **regtest** chain with a **test wallet of two shielded accounts**.
It contains no wallet files, keys, seeds or passwords. The results include regtest-only identifiers
(txids, account UUIDs, addresses).

## Contents

| Path | Purpose |
|---|---|
| `config.example.env` | All paths and ports as environment variables (`ZLB_*`) |
| `scripts/zlb.py` | Shared helpers: config, JSON-RPC, `zebrad.toml` / `zallet.toml` generation, process start |
| `scripts/setup_regtest.py` | New regtest node + test wallet with accounts "Default account" and "B" |
| `scripts/gen_history.py` | Grows the history with sequential A↔B shielded sends (used for the 1,027-row tier) |
| `scripts/gen_tier.py` | Grows a copy further, one send at a time, stopping on any unclean send or failed check (used for the 1,999-row tier) |
| `scripts/lifecycle.py` | configure / start / stop one regtest instance (stop: Zallet's `stop` RPC, then SIGTERM to zebrad; never SIGKILL) |
| `scripts/outcmp.py` | Compares `z_listtransactions` outputs with `z_viewtransaction` (multisets; includes a mutation self-test) |
| `scripts/verify_v2.py` | Correctness checks on a running tier: counts, mining, balances, paging, outputs vs `z_viewtransaction` |
| `scripts/measure_e2e.py`, `scripts/run_e2e.sh` | End-to-end comparison of two Zallet builds on byte-identical wallet copies, calls alternated |
| `scripts/measure2.py` + `sqlbench2/` | Supplementary: RPC time vs a replay of the same SQL outside Zallet (not a profile) |
| `scripts/run_sqlbench3.sh` + `sqlbench3/` | Supplementary: SQL-level per-row vs batched lookup on a frozen `wallet.db` |
| `scripts/account_from_db.py` | Account UUID by name from a stopped `wallet.db` (exactly one match, else an error) |
| `scripts/selfcheck.py` | Offline checks of the scripts (syntax, config, comparator, account lookup) |
| `patch/batch-tx-outputs.diff` | The change measured (same as PR #1009 at bb792aa, on main 7a6ac77) |
| `results/verified/` | Edited copies for sharing of the raw results the numbers below come from (see `results/README.md`) |
| `results/raw-evidence/` | Edited copy for sharing of a run kept for the record but not used for numbers (see below) |
| `results/ORIGINAL-SHA256` | sha256 of the original, unedited result files |
| `BUILD-RECORD.txt` | Toolchain versions, build commands, durations and check results, extracted from the build logs |
| `TESTING.md` | What was tested on this package version, and how |
| `LICENSE-MIT`, `LICENSE-APACHE` | Licence texts for this package's own files (MIT OR Apache-2.0) |
| `THIRD-PARTY-NOTICES.md` | Third-party material and licences |
| `third_party/zallet/` | Zallet's licence texts (`LICENSE-MIT`, `LICENSE-APACHE`), copied unchanged |

## Versions and builds

- Zallet `7a6ac77f163caa76a58121769fb6ceadb208085d` (main, 2026-12-06), `zallet` + `zallet-zebra`; patched build = same commit + `patch/batch-tx-outputs.diff`.
- Zebra v7.0.0 `e8db87eb69254e0d4eedd058eadd48bdfa09065a`, built with `--features indexer` (Zallet's Zebra backend reads its state).
- Rust 1.95.0 for Zallet and the sqlbench tools (Zallet's `rust-toolchain.toml`); 1.91.0 for zebrad (Zebra's pin).
- Zallet's SQLite stack: zcash_client_sqlite 0.23.0, rusqlite 0.37.0, bundled SQLite 3.50.2. The sqlbench tools pin the same rusqlite.
- All builds: `cargo build --release --locked`, `CARGO_INCREMENTAL=0`, 4 jobs.

```bash
cargo +1.91.0 build --release --locked --features indexer --bin zebrad                                   # in zebra/
cargo +1.95.0 build --release --locked --bin zallet                                                      # in zallet/
cargo +1.95.0 build --release --locked --manifest-path backends/zebra/Cargo.toml --bin zallet-zebra      # in zallet/
cargo +1.95.0 build --release --offline --locked                                                         # in sqlbench2/ and sqlbench3/
```

On a host with libclang but without clang's resource headers, zebrad's `librocksdb-sys` fails with
`'stdbool.h' file not found`. The original host worked around this with
`BINDGEN_EXTRA_CLANG_ARGS=-I/usr/lib/gcc/x86_64-linux-gnu/13/include`; installing the clang headers also fixes it.

## Reproduction

Requirements: Linux (the scripts read `/proc`), Python 3 (standard library only), `ss`, `sha256sum`, the binaries above.
`ZLB_ZALLET_BIN` (and the `_BASE` / `_PATCHED` variants) must each be one directory holding both `zallet` and
`zallet-zebra`; symlinks to the two build outputs are fine. All scripts refuse to run without `ZLB_ROOT`.
Accounts are looked up by name and must match exactly one account each ("Default account", "B").

```bash
cp config.example.env config.env && $EDITOR config.env && set -a && . ./config.env && set +a
python3 -I scripts/selfcheck.py
# 1. regtest + test wallet, then the 1,027-row tier (the published tier was grown in two steps: 513, then 1025)
python3 -I scripts/setup_regtest.py
python3 -I scripts/gen_history.py 513 && python3 -I scripts/gen_history.py 1025
python3 -I scripts/lifecycle.py stop
# 2. the 1,999-row tier, from a copy (the 1,027-row tier stays untouched)
cp -a "$ZLB_ROOT/regtest" "$ZLB_ROOT/regtest-r2000"
ZLB_RT="$ZLB_ROOT/regtest-r2000" ZLB_PORT_BASE=38250 python3 -I scripts/lifecycle.py configure
ZLB_RT="$ZLB_ROOT/regtest-r2000" ZLB_PORT_BASE=38250 python3 -I scripts/lifecycle.py start
ZLB_RT="$ZLB_ROOT/regtest-r2000" ZLB_PORT_BASE=38250 python3 -I scripts/gen_tier.py r2000-gen 2000
ZLB_RT="$ZLB_ROOT/regtest-r2000" ZLB_PORT_BASE=38250 python3 -I scripts/lifecycle.py stop
# 3. end to end, unpatched vs patched, on fresh copies of each tier (also runs verify_v2 on the patched copy)
scripts/run_e2e.sh "$ZLB_ROOT/regtest" r1027 38280 38290 10
scripts/run_e2e.sh "$ZLB_ROOT/regtest-r2000" r2000 38300 38310 10
# optional, SQL level only, with the wallet stopped
scripts/run_sqlbench3.sh r2000 "$ZLB_ROOT/regtest-r2000/zallet/wallet.db" 1000
```

A new run produces a different chain and wallet (fresh keys, txids and timing), so row counts land near,
not exactly on, the published ones. Compare the shapes (`rows`, `unique_txids`, `unique_outputs`) and the
paired ratios, not the txids.

## Published runs

| Tier | Rows | Unique txs | Unique outputs | Tip |
|---|---:|---:|---:|---:|
| 1,027 | 1,027 | 577 | 1,088 | 126 |
| 1,999 | 1,999 | 1,069 | 2,060 | 138 |

End-to-end `z_listtransactions` wall time (`results/verified/e2e-*`, computed by `scripts/measure_e2e.py`):

- Both builds ran at once on byte-identical copies of the tier. In each of 10 rounds, every timed call went to
  both builds, one after the other. The order alternated: the unpatched build went first in rounds 1, 3, 5, 7
  and 9.
- One time = client-side wall time of one JSON-RPC call, from sending the request until the whole response body
  is read (JSON parsing excluded).
- Round 1 is excluded from the table (it is stored separately as `base_first` / `exp_first`), so every figure
  comes from **9 measurements per build and call** (rounds 2–10). In those 9 rounds, the unpatched build went
  first in 4 and second in 5.
- **Time columns:** the median of that build's 9 times.
- **Ratio column:** computed per round as unpatched time ÷ patched time; the median of those 9 per-round ratios.
  This is not the ratio of the two medians. For example, for the 1,999-row full list: 121 paired, 128 from the medians.
- The figures below were recomputed from `raw_times` in the result files and match the stored `summary`.

| Tier | Call | Unpatched | Patched | Ratio |
|---|---|---:|---:|---:|
| 1,027 | all rows | 7.97 s | 0.116 s | 68 |
| 1,027 | `limit=100` | 0.84 s | 0.083 s | 9.7 |
| 1,999 | all rows | 25.78 s | 0.201 s | 121 |
| 1,999 | `limit=100` | 1.38 s | 0.151 s | 9.0 |

Correctness (`results/verified/e2e-*`, `verify-v2-*`): 16 parameter combinations per tier returned
byte-identical raw HTTP responses from both builds. Every timed call was checked the same way: in each round
the two builds' response bodies were byte-identical (40/40 per tier, 4 calls × 10 rounds; `pair_bytes_equal`),
and each build returned the same bytes in every round. This compares responses, not times. Paging reproduced the full list. Outputs and account
deltas matched `z_viewtransaction` for every txid, and balances equal the sum of deltas. The comparator
caught every synthetic fault with 0 false alarms.

Supplementary: `m2-*` (RPC vs SQL replay, unpatched only) and `sqlbench3/` (SQL-level per-row vs batched).
The SQL-level numbers are not end-to-end speedups.

`results/raw-evidence/m2-r2000-tc195` is a first matched run whose freeze check failed. Two internal tables
changed while Zallet rescanned after its restart, before it went idle. Its times are not used; the script
was fixed to take the freeze baseline after the restart, and `m2-r2000-tc195-b` is the re-run. All result files in
this package are edited copies for sharing: the only edit is that the original work-directory path was
replaced by `$ZLB_ROOT`; `results/ORIGINAL-SHA256` holds the hashes of the unedited originals.

## Licence

This package's own files are licensed under either of

- Apache License, Version 2.0 (`LICENSE-APACHE`), or
- MIT license (`LICENSE-MIT`)

at your option.

Third-party material keeps its own licence and copyright notice. The Zallet SQL text in `sqlbench*/src/sql.rs`
and the Zallet diff in `patch/` are covered by Zallet's licence; see `THIRD-PARTY-NOTICES.md`.

## Limitations

- Regtest only: two accounts, Orchard-heavy history, small amounts, 1k and 2k rows. Not measured on a large
  real wallet. The ratio grows with history size, so no single speedup figure generalises.
- One shared-vCPU KVM host (12 vCPU). Run-to-run variation was visible: the unpatched 1,027-row full list
  measured 6.67 s in another session and 7.97 s in the e2e run. Ratios come from paired calls within one run.
- Memory was not measured. No in-process profiler was available.
- The 1,027-row tier was generated with Rust 1.97.0 builds of the same Zallet commit; every measurement used
  1.95.0 builds.
- The scripts are the ones that produced the results, with paths made configurable, accounts looked up by name,
  and `setup_regtest.py` added. The published numbers were not re-measured with this package; see `TESTING.md`
  for what was run on it.
- `sqlbench2/src/sql.rs` and `sqlbench3/src/sql.rs` contain SQL text copied from Zallet
  (`zallet-core/.../list_transactions.rs` at 7a6ac77; Zallet is licensed MIT OR Apache-2.0); see `THIRD-PARTY-NOTICES.md`.
