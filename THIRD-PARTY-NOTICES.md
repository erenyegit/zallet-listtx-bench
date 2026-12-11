# Third-party notices

## Zallet

Source: https://github.com/zcash/zallet, commit `7a6ac77f163caa76a58121769fb6ceadb208085d`.
Licence: MIT OR Apache-2.0. Copyright notice in Zallet's `LICENSE-MIT`: "Copyright (c) 2024 The Electric Coin Company".
Both licence texts are copied unchanged in `third_party/zallet/` (`LICENSE-MIT`, `LICENSE-APACHE`).

Files in this package that contain Zallet material:

- `sqlbench2/src/sql.rs` and `sqlbench3/src/sql.rs`: SQL text copied verbatim from
  `zallet-core/src/components/json_rpc/methods/list_transactions.rs`.
- `patch/batch-tx-outputs.diff`: a diff against Zallet source (the change measured, as in zcash/zallet PR #1009).
  It contains Zallet context lines as well as the changed lines.

## Rust crates used by the sqlbench tools

Cargo fetches them at build time; no crate source is vendored in this package. Each `Cargo.lock` lists them.
The main ones are rusqlite 0.37.0 and libsqlite3-sys 0.35.0 (both `license = "MIT"` in their crate metadata).
libsqlite3-sys builds the SQLite library it bundles; SQLite is in the public domain.

## This package

This package's own files are licensed under MIT OR Apache-2.0 (`LICENSE-MIT`, `LICENSE-APACHE`).
The Zallet material listed above stays under Zallet's licence and copyright notice.
