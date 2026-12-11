//! Per-row vs batched v_tx_outputs lookup on the same wallet.db, outside Zallet (no production code touched).
//! Same rusqlite 0.37.0 / bundled SQLite 3.50.2, verbatim handler SQL, one deferred transaction per method run,
//! fresh read-only connection per method run, method order alternates every repetition.
//! usage: sqlbench3 <db> <limit|-1> <offset> <reps> [account_uuid]
mod sql;
use rusqlite::{named_params, params_from_iter, Connection, OpenFlags};
use std::collections::HashMap;
use std::time::Instant;

type Out = (i64, i64, Option<Vec<u8>>, Option<Vec<u8>>, Option<String>, i64, bool, Option<Vec<u8>>);
type Page = Vec<(Vec<u8>, Vec<u8>)>; // (account_uuid, txid) in page order

fn open(db: &str) -> Connection {
    Connection::open_with_flags(db, OpenFlags::SQLITE_OPEN_READ_ONLY | OpenFlags::SQLITE_OPEN_NO_MUTEX).unwrap()
}
fn page(c: &Connection, limit: i64, offset: i64, acct: &Option<Vec<u8>>) -> Page {
    let mut st = c.prepare(sql::Q_TXS).unwrap();
    st.query_map(named_params! {":account_uuid": acct, ":start_height": None::<u32>, ":end_height": None::<u32>, ":limit": limit, ":offset": offset},
        |r| Ok((r.get::<_, Vec<u8>>("account_uuid")?, r.get::<_, Vec<u8>>("txid")?))).unwrap().map(|x| x.unwrap()).collect()
}
fn row(r: &rusqlite::Row, o: usize) -> rusqlite::Result<Out> {
    Ok((r.get(o)?, r.get(o + 1)?, r.get(o + 2)?, r.get(o + 3)?, r.get(o + 4)?, r.get(o + 5)?, r.get(o + 6)?, r.get(o + 7)?))
}
fn per_row(c: &Connection, p: &Page) -> Vec<Vec<Out>> {
    let mut so = c.prepare(sql::Q_OUT).unwrap();
    p.iter().map(|(_, t)| so.query_map(named_params![":txid": t], |r| row(r, 0)).unwrap().map(|x| x.unwrap()).collect()).collect()
}
fn batched(c: &Connection, p: &Page) -> Vec<Vec<Out>> {
    let mut uniq: Vec<&Vec<u8>> = p.iter().map(|(_, t)| t).collect(); uniq.sort(); uniq.dedup();
    let cols = "output_pool, output_index, from_account_uuid, to_account_uuid, to_address, value, is_change, memo";
    let mut m: HashMap<Vec<u8>, Vec<Out>> = HashMap::new();
    for ch in uniq.chunks(500) {
        let q = format!("SELECT txid, {cols} FROM v_tx_outputs WHERE txid IN ({})", vec!["?"; ch.len()].join(","));
        let mut st = c.prepare(&q).unwrap();
        for x in st.query_map(params_from_iter(ch.iter()), |r| Ok((r.get::<_, Vec<u8>>(0)?, row(r, 1)?))).unwrap() {
            let (t, o) = x.unwrap(); m.entry(t).or_default().push(o);
        }
    }
    p.iter().map(|(_, t)| m.get(t).cloned().unwrap_or_default()).collect()
}
fn timed<T>(f: impl FnOnce() -> T) -> (T, f64) { let t = Instant::now(); let v = f(); (v, t.elapsed().as_secs_f64()) }
fn run(db: &str, method: &str, limit: i64, offset: i64, acct: &Option<Vec<u8>>) -> (Page, Vec<Vec<Out>>, f64, f64) {
    let mut c = open(db);
    let tx = c.transaction().unwrap();
    let (p, tp) = timed(|| page(&tx, limit, offset, acct));
    let (o, tl) = timed(|| if method == "per_row" { per_row(&tx, &p) } else { batched(&tx, &p) });
    tx.commit().unwrap(); (p, o, tp, tl)
}
fn norm(v: &[Vec<Out>]) -> Vec<Vec<Out>> { v.iter().map(|x| { let mut y = x.clone(); y.sort(); y }).collect() }
fn dups(v: &[Vec<Out>]) -> usize {
    v.iter().map(|x| { let mut k: Vec<(i64, i64)> = x.iter().map(|o| (o.0, o.1)).collect(); let n = k.len(); k.sort(); k.dedup(); n - k.len() }).sum()
}
fn med(mut v: Vec<f64>) -> f64 { v.sort_by(|a, b| a.partial_cmp(b).unwrap()); if v.is_empty() { f64::NAN } else { v[v.len() / 2] } }

fn main() {
    let a: Vec<String> = std::env::args().collect();
    let (db, limit, offset, reps) = (a[1].clone(), a[2].parse::<i64>().unwrap(), a[3].parse::<i64>().unwrap(), a[4].parse::<usize>().unwrap());
    let acct: Option<Vec<u8>> = a.get(5).map(|u| { let h: String = u.chars().filter(|c| *c != '-').collect(); (0..16).map(|i| u8::from_str_radix(&h[2 * i..2 * i + 2], 16).unwrap()).collect() });
    let mut t: HashMap<String, Vec<f64>> = HashMap::new();
    let (mut eq_norm, mut eq_raw, mut eq_page, mut runs) = (0usize, 0usize, 0usize, 0usize);
    let (mut dup_pr, mut dup_b, mut rows, mut outs) = (0usize, 0usize, 0usize, 0usize);
    for i in 0..reps {
        let order: [&str; 2] = if i % 2 == 0 { ["per_row", "batched"] } else { ["batched", "per_row"] };
        let mut res: HashMap<&str, (Page, Vec<Vec<Out>>)> = HashMap::new();
        for (pos, m) in order.iter().enumerate() {
            let (p, o, tp, tl) = run(&db, m, limit, offset, &acct);
            t.entry(format!("{m}_lookup")).or_default().push(tl);
            t.entry(format!("{m}_page")).or_default().push(tp);
            t.entry(format!("{m}_lookup_pos{pos}")).or_default().push(tl);
            res.insert(m, (p, o));
        }
        let (pp, po) = &res["per_row"]; let (bp, bo) = &res["batched"];
        runs += 1; eq_page += (pp == bp) as usize; eq_norm += (norm(po) == norm(bo)) as usize; eq_raw += (po == bo) as usize;
        dup_pr = dup_pr.max(dups(po)); dup_b = dup_b.max(dups(bo)); rows = pp.len(); outs = po.iter().map(|x| x.len()).sum();
    }
    // ordering contract probe: same queries with PRAGMA reverse_unordered_selects=ON (SQLite reverses unspecified orders)
    let (p0, o0, _, _) = run(&db, "per_row", limit, offset, &acct);
    let c = open(&db); c.execute_batch("PRAGMA reverse_unordered_selects=ON").unwrap();
    let p1 = page(&c, limit, offset, &acct); let o1 = per_row(&c, &p0);
    let page_pos_diff = p0.iter().zip(p1.iter()).filter(|(x, y)| x != y).count();
    let page_set_same = { let mut x = p0.clone(); let mut y = p1.clone(); x.sort(); y.sort(); x == y };
    let out_raw_order_diff = o0.iter().zip(o1.iter()).filter(|(x, y)| x != y).count();
    let out_norm_same = norm(&o0) == norm(&o1);
    let mut uniq: Vec<&Vec<u8>> = p0.iter().map(|(_, t)| t).collect(); uniq.sort(); uniq.dedup();
    let medians: HashMap<String, f64> = t.iter().map(|(k, v)| (k.clone(), med(v.clone()))).collect();
    println!("{}", serde_json::json!({"limit": limit, "offset": offset, "account": a.get(5), "reps": reps, "page_rows": rows, "unique_txids": uniq.len(), "output_rows": outs,
        "equal_page_both_methods": format!("{eq_page}/{runs}"), "equal_outputs_normalized": format!("{eq_norm}/{runs}"), "equal_outputs_raw_order": format!("{eq_raw}/{runs}"),
        "max_dup_pool_index_in_row": {"per_row": dup_pr, "batched": dup_b},
        "medians_s": medians, "all_s": t,
        "reverse_unordered_selects": {"page_positions_changed": page_pos_diff, "page_same_set": page_set_same, "rows_with_output_order_changed": out_raw_order_diff, "outputs_same_after_normalization": out_norm_same}}));
}
