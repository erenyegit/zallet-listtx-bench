"""Check the site against the recorded results in a zallet-listtx-bench checkout. Read-only.
usage: python3 -I tools/verify_site.py <site_dir> <repo_dir>"""
import hashlib, html.parser, json, os, re, statistics, subprocess, sys

site, repo = sys.argv[1], sys.argv[2]
fail = []
def fmt_s(v): return (f"{v:.2f}" if v >= 0.5 else f"{v:.3f}") + " s"
def fmt_r(r): return (str(round(r)) if r >= 20 else f"{r:.1f}") + "×"

# 1. recompute from the raw results
exp = {}; recomputed = {}
for t in ("r1027", "r2000"):
    e = json.load(open(os.path.join(repo, f"results/verified/e2e-{t}/e2e.json")))
    v = json.load(open(os.path.join(repo, f"results/verified/verify-v2-{t}/verify.json")))
    for key, src in (("all", "all"), ("limit100", "limit100_off0")):
        b, x = e["raw_times"][src]["base"][1:], e["raw_times"][src]["exp"][1:]
        assert len(b) == len(x) == 9
        mb, mx = statistics.median(b), statistics.median(x); pr = statistics.median([p / q for p, q in zip(b, x)])
        recomputed[(t, key)] = (mb, mx, pr)
        exp[f"{t}.{key}.unpatched"] = fmt_s(mb); exp[f"{t}.{key}.patched"] = fmt_s(mx); exp[f"{t}.{key}.ratio"] = fmt_r(pr)
        if key == "all": exp[f"{t}.all.ratio_of_medians"] = fmt_r(mb / mx)
    exp[f"{t}.equivalence"] = str(sum(q["raw_bytes_equal"] for q in e["equivalence"].values()))
    exp[f"{t}.timed_pairs"] = f"{sum(sum(q['pair_equal']) for q in e['raw_times'].values())}/{sum(len(q['pair_equal']) for q in e['raw_times'].values())}"
    exp[f"{t}.txs"] = f"{v['unique_txids']:,}"
    assert len(e["equivalence"]) == 16 and v["outputs_check"]["txids_with_issues"] == 0

# 2. data.js agrees with the raw results and names the right sources
js = open(os.path.join(site, "assets/data.js")).read()
data = json.loads(js[js.index("=") + 1:].rstrip().rstrip(";"))
commit = subprocess.run(["git", "-C", repo, "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
if data["source"]["commit"] != commit:
    # a later commit (e.g. one that only adds the site) is fine if results/ is unchanged since the data commit
    same = subprocess.run(["git", "-C", repo, "diff", "--quiet", data["source"]["commit"], "HEAD", "--", "results"]).returncode == 0
    anc = subprocess.run(["git", "-C", repo, "merge-base", "--is-ancestor", data["source"]["commit"], "HEAD"]).returncode == 0
    print(f"data commit {data['source']['commit'][:12]} vs HEAD {commit[:12]}: ancestor={anc}, results unchanged={same}")
    if not (same and anc): fail.append("results changed since the data commit; rebuild data.js")
for rel, h in data["source"]["files"].items():
    if hashlib.sha256(open(os.path.join(repo, rel), "rb").read()).hexdigest() != h: fail.append(f"sha mismatch {rel}")
for (t, key), (mb, mx, pr) in recomputed.items():
    c = data["tiers"][t]["cases"][key]
    if (c["unpatched_median"], c["patched_median"]) != (mb, mx) or abs(c["paired_ratio_median"] - pr) > 1e-12:
        fail.append(f"data.js values differ for {t}/{key}")

# 3. every figure marked in the page matches
class P(html.parser.HTMLParser):
    def __init__(s): super().__init__(); s.stack = []; s.checks = []; s.res = []; s.links = []; s.text = []
    def handle_starttag(s, tag, attrs):
        a = dict(attrs)
        if tag in ("script", "img") and a.get("src"): s.res.append((tag, a["src"]))
        if tag == "link" and a.get("href"): s.res.append((tag, a["href"]))
        if tag == "a" and a.get("href"): s.links.append(a["href"])
        if tag not in ("br", "meta", "link", "input", "img"): s.stack.append([a.get("data-check"), ""])
    def handle_endtag(s, tag):
        if tag in ("br", "meta", "link", "input", "img") or not s.stack: return
        k, txt = s.stack.pop()
        if k: s.checks.append((k, txt.strip()))
        if s.stack: s.stack[-1][1] += txt
    def handle_data(s, d):
        s.text.append(d)
        if s.stack: s.stack[-1][1] += d
p = P(); p.feed(open(os.path.join(site, "index.html")).read())
seen = set()
for k, txt in p.checks:
    seen.add(k)
    if k not in exp: fail.append(f"unknown data-check {k}")
    elif txt != exp[k]: fail.append(f"{k}: page '{txt}' != results '{exp[k]}'")
print(f"figures checked: {len(p.checks)} occurrences of {len(seen)} keys; all equal to the recomputed results" if not fail else "")

# 4. nothing loaded from elsewhere; links only to GitHub or in-page
bad_res = [r for r in p.res if re.match(r"^(https?:)?//", r[1])]
if bad_res: fail.append(f"external resources: {bad_res}")
hosts = sorted({re.match(r"https?://([^/]+)", h).group(1) for h in p.links if h.startswith("http")})
other = [h for h in p.links if not (h.startswith("#") or h.startswith("https://github.com/"))]
if other: fail.append(f"unexpected link targets: {other}")
for f in ("assets/chart.js", "assets/style.css", "assets/data.js"):
    s = open(os.path.join(site, f)).read()
    for pat in (r"document\.cookie", r"localStorage", r"sessionStorage", r"\bfetch\(", r"XMLHttpRequest", r"sendBeacon", r"gtag|analytics", r"url\(\s*['\"]?https?:", r"@import"):
        if re.search(pat, s): fail.append(f"{f}: {pat}")

# 5. claims about the pull request
text = re.sub(r"\s+", " ", "".join(p.text))
for w in ("merged", "accepted", "approved", "official", "endorsed"):
    for m in re.finditer(w, text, re.I):
        ctx = text[max(0, m.start() - 60): m.end() + 20]
        ok = re.search(r"\bnot\b[^.]{0,60}" + w, ctx, re.I) is not None
        print(f"claim check '{w}': {'negated' if ok else 'REVIEW'}: ...{ctx}...")
        if not ok: fail.append(f"un-negated '{w}'")
print("link hosts:", hosts)

# 6. wording fixes requested in review stay in place
for phrase in ("grows with history size", "raw results", "The larger tested wallet showed a greater speedup;"):
    if phrase in text: fail.append(f"wording: '{phrase}' is back")
for phrase in ("For full-list calls the larger tested wallet showed a greater speedup (121× vs 68×); with limit=100 it "
               "was similar (9.0× vs 9.7×). Other sizes were not measured.",
               "results with local paths redacted", "The published results also contain"):
    if phrase not in text: fail.append(f"wording: '{phrase}' missing")
if fail:
    print("FAIL"); [print(" -", x) for x in fail]; sys.exit(1)
print("OK")
