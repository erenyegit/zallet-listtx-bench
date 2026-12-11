#!/usr/bin/env bash
# End-to-end baseline vs patched Zallet on fresh copies of frozen tiers. The source tiers are only read (sha256 before/after).
# usage: run_e2e.sh <src_regtest_dir> <tag> <port_base_base> <port_base_patched> [rounds]
# env: ZLB_ROOT, ZLB_ZEBRAD, ZLB_ZALLET_BIN_BASE, ZLB_ZALLET_BIN_PATCHED (each a directory with zallet + zallet-zebra)
set -u
D=$(cd "$(dirname "$0")" && pwd)
src=$1 tag=$2 pbb=$3 pbe=$4 rounds=${5:-10}
: "${ZLB_ROOT:?}" "${ZLB_ZEBRAD:?}" "${ZLB_ZALLET_BIN_BASE:?}" "${ZLB_ZALLET_BIN_PATCHED:?}"
mkdir -p "$ZLB_ROOT/results" "$ZLB_ROOT/logs"
for pb in $pbb $pbe; do for o in 0 2 3 4; do ss -ltn | grep -q ":$((pb+o)) " && { echo "port $((pb+o)) busy"; exit 1; }; done; done
(cd "$src" && find . -type f -print0 | sort -z | xargs -0 sha256sum) > "$ZLB_ROOT/results/$tag-src-before-e2e.sha256"
for v in base exp; do d="$ZLB_ROOT/regtest-$tag-e2e-$v"; [ -e "$d" ] && { echo "exists $d"; exit 1; }; cp -a "$src" "$d"; done
inst(){ v=$1 pb=$2 bin=$3; shift 3; env ZLB_RT="$ZLB_ROOT/regtest-$tag-e2e-$v" ZLB_PORT_BASE=$pb ZLB_LOG_PREFIX=$tag-e2e-$v- ZLB_ZALLET_BIN="$bin" python3 -I "$D/lifecycle.py" "$@"; }
inst base $pbb "$ZLB_ZALLET_BIN_BASE" configure && inst base $pbb "$ZLB_ZALLET_BIN_BASE" start || { echo "START-FAIL base"; inst base $pbb "$ZLB_ZALLET_BIN_BASE" stop; exit 1; }
inst exp $pbe "$ZLB_ZALLET_BIN_PATCHED" configure && inst exp $pbe "$ZLB_ZALLET_BIN_PATCHED" start || { echo "START-FAIL patched"; inst base $pbb "$ZLB_ZALLET_BIN_BASE" stop; inst exp $pbe "$ZLB_ZALLET_BIN_PATCHED" stop; exit 1; }
python3 -I "$D/measure_e2e.py" e2e-$tag "$ZLB_ROOT/regtest-$tag-e2e-base" $pbb "$ZLB_ROOT/regtest-$tag-e2e-exp" $pbe $rounds > "$ZLB_ROOT/logs/e2e-$tag.log" 2>&1; echo "E2E $tag rc=$?"
env ZLB_RT="$ZLB_ROOT/regtest-$tag-e2e-exp" ZLB_PORT_BASE=$pbe python3 -I "$D/verify_v2.py" verify-v2-$tag-exp > "$ZLB_ROOT/logs/verify-v2-$tag-exp.log" 2>&1; echo "VERIFY-PATCHED $tag rc=$?"
inst base $pbb "$ZLB_ZALLET_BIN_BASE" stop; inst exp $pbe "$ZLB_ZALLET_BIN_PATCHED" stop
(cd "$src" && find . -type f -print0 | sort -z | xargs -0 sha256sum) | diff -q - "$ZLB_ROOT/results/$tag-src-before-e2e.sha256" && echo "$tag source unchanged"
