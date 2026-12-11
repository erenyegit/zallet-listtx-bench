//! Replays Zallet's z_listtransactions SQL (verbatim text, same rusqlite 0.37.0 / bundled SQLite 3.50.2,
//! default connection settings like deadpool_sqlite, one deferred transaction per call like the handler).
//! usage: sqlbench2 <db> <limit|-1> <offset> <repeats> <fresh|reuse> [account_uuid]
//! fresh = new connection per call (cold SQLite page cache); reuse = one connection for all calls.
mod sql;
use rusqlite::{named_params, Connection, OpenFlags};
use std::time::Instant;

fn main() {
    let a: Vec<String> = std::env::args().collect();
    let db = a[1].clone();
    let limit: i64 = a[2].parse().unwrap();
    let offset: i64 = a[3].parse().unwrap();
    let reps: usize = a[4].parse().unwrap();
    let fresh = a[5] == "fresh";
    let acct: Option<Vec<u8>> = a.get(6).map(|u| hex_uuid(u));
    let open = || Connection::open_with_flags(&db, OpenFlags::SQLITE_OPEN_READ_ONLY | OpenFlags::SQLITE_OPEN_NO_MUTEX | OpenFlags::SQLITE_OPEN_URI).unwrap();
    let mut conn = open();
    let ver: String = conn.query_row("select sqlite_version()", [], |r| r.get(0)).unwrap();
    let cache: i64 = conn.query_row("pragma cache_size", [], |r| r.get(0)).unwrap();
    let jm: String = conn.query_row("pragma journal_mode", [], |r| r.get(0)).unwrap();
    let (mut tot, mut page, mut outs_t) = (vec![], vec![], vec![]);
    let (mut rows, mut outs) = (0usize, 0usize);
    for _ in 0..reps {
        if fresh { conn = open(); }
        let t0 = Instant::now();
        let tx = conn.transaction().unwrap();
        let mut st = tx.prepare(sql::Q_TXS).unwrap();
        let mut so = tx.prepare(sql::Q_OUT).unwrap();
        let txids: Vec<Vec<u8>> = st.query_map(named_params! {
            ":account_uuid": acct, ":start_height": None::<u32>, ":end_height": None::<u32>,
            ":limit": limit, ":offset": offset }, |r| r.get::<_, Vec<u8>>("txid")).unwrap().map(|x| x.unwrap()).collect();
        let t1 = Instant::now();
        let mut n = 0usize;
        for t in &txids {
            let v: Vec<(i64, i64, Option<i64>)> = so.query_map(named_params![":txid": t], |r| Ok((r.get("output_pool")?, r.get("output_index")?, r.get("value")?))).unwrap().map(|x| x.unwrap()).collect();
            n += v.len();
        }
        drop(st); drop(so); tx.commit().unwrap();
        let t2 = Instant::now();
        tot.push((t2 - t0).as_secs_f64()); page.push((t1 - t0).as_secs_f64()); outs_t.push((t2 - t1).as_secs_f64());
        rows = txids.len(); outs = n;
    }
    println!("{}", serde_json::json!({"sqlite": ver, "cache_size": cache, "journal_mode": jm, "mode": if fresh {"fresh"} else {"reuse"},
        "limit": limit, "offset": offset, "account": a.get(6), "rows": rows, "outputs": outs,
        "total_s": tot, "page_query_s": page, "output_lookups_s": outs_t}));
}

fn hex_uuid(u: &str) -> Vec<u8> {
    let h: String = u.chars().filter(|c| *c != '-').collect();
    (0..16).map(|i| u8::from_str_radix(&h[2 * i..2 * i + 2], 16).unwrap()).collect()
}
