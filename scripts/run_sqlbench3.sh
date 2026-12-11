#!/usr/bin/env bash
# Per-row vs batched SQL microbenchmark on one frozen wallet.db (read-only; sha256 before/after). Stop the wallet first.
# usage: run_sqlbench3.sh <tag> <wallet.db> <mid_offset>      env: ZLB_ROOT, ZLB_SQLBENCH3 (path to the sqlbench3 binary)
set -u
tag=$1 db=$2 mid=$3; : "${ZLB_ROOT:?}" "${ZLB_SQLBENCH3:?}"
O="$ZLB_ROOT/results/sqlbench3"; mkdir -p "$O"
A=$(python3 -I "$(dirname "$0")/account_from_db.py" "$db" "Default account") || exit 1
s0=$(sha256sum "$db" | cut -d" " -f1)
for c in "all:-1:0:10:" "limit100_off0:100:0:20:" "limit100_mid:100:$mid:20:" "accountA_all:-1:0:10:$A"; do
  IFS=: read name lim off reps acct <<< "$c"
  "$ZLB_SQLBENCH3" "$db" $lim $off $reps $acct > "$O/$tag-$name.json" || { echo "FAIL $tag $name"; exit 1; }
  echo "$tag $name done"
done
s1=$(sha256sum "$db" | cut -d" " -f1); [ "$s0" = "$s1" ] && echo "$tag db unchanged" || echo "$tag DB CHANGED"
