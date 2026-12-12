use rusqlite::{params, Connection};
use serde_json::json;
use xcli_panel_operations::{Error, History};

#[test]
fn history_accepts_the_optional_brutal_transport() {
    let temp = tempfile::tempdir().unwrap();
    let path = temp.path().join("panel.sqlite");
    Connection::open(&path).unwrap();
    let mut history = History::open(&path, vec!["hysteria2-brutal".into()]).unwrap();
    let now = 2_000_100;
    let report = json!({"status":"healthy","updated":now,"checks":[
        {"transport":"hysteria2-brutal","status":"healthy","https_ms":20,"udp_ms":30}]});
    history.collect(&report, now).unwrap();
    let result = history.query("1h", now).unwrap();
    assert_eq!(result["summary"][0]["transport"], "hysteria2-brutal");
    assert_eq!(result["summary"][0]["healthy"], 1);
}

#[test]
fn history_preserves_existing_data_deduplicates_reports_and_excludes_unknown_from_success_rate() {
    let temp = tempfile::tempdir().unwrap();
    let path = temp.path().join("panel.sqlite");
    Connection::open(&path).unwrap();
    let mut history = History::open(&path, vec!["reality".into(), "websocket".into()]).unwrap();
    let db = Connection::open(&path).unwrap();
    let now = 2_000_100i64;
    db.execute(
        "INSERT INTO traffic_history VALUES(?,?,?)",
        params![now - 60, 11, 22],
    )
    .unwrap();
    db.execute(
        "INSERT INTO probe_history VALUES(?,?,?,?,?)",
        params![now - 70, "reality", "failed", None::<f64>, None::<f64>],
    )
    .unwrap();
    db.execute(
        "INSERT INTO probe_history VALUES(?,?,?,?,?)",
        params![
            now - 30 * 86400 - 1,
            "reality",
            "failed",
            None::<f64>,
            None::<f64>
        ],
    )
    .unwrap();
    let report = json!({"status":"healthy","updated":now-10,"checks":[
        {"transport":"reality","status":"healthy","https_ms":20,"udp_ms":30,"credential":"never-store"},
        {"transport":"websocket","status":"healthy","https_ms":40,"udp_ms":50}]});
    history.collect(&report, now).unwrap();
    history.collect(&report, now + 10).unwrap();
    let count: i64 = db
        .query_row(
            "SELECT COUNT(*) FROM probe_history WHERE ts=?",
            [now - 10],
            |row| row.get(0),
        )
        .unwrap();
    assert_eq!(
        count, 2,
        "polling the same report must not multiply observations"
    );
    history.collect(&report, now + 240).unwrap();
    let result = history.query("1h", now + 240).unwrap();
    let reality = result["summary"]
        .as_array()
        .unwrap()
        .iter()
        .find(|row| row["transport"] == "reality")
        .unwrap();
    assert_eq!(
        (
            reality["healthy"].as_i64(),
            reality["failed"].as_i64(),
            reality["unknown"].as_i64()
        ),
        (Some(1), Some(1), Some(1))
    );
    assert_eq!(reality["success_percent"], 50.0);
    assert_eq!(result["traffic"][0]["upload"], 11);
    assert_eq!(result["traffic"][0]["download"], 22);
    assert!(!result.to_string().contains("never-store"));
    let old: i64 = db
        .query_row(
            "SELECT COUNT(*) FROM probe_history WHERE ts<?",
            [now - 30 * 86400],
            |row| row.get(0),
        )
        .unwrap();
    assert_eq!(old, 0);
    assert_eq!(history.query("invalid", now), Err(Error::Invalid));
}

#[test]
fn duplicate_or_missing_transports_are_unknown_and_future_reports_are_not_recorded_as_healthy() {
    let temp = tempfile::tempdir().unwrap();
    let path = temp.path().join("panel.sqlite");
    Connection::open(&path).unwrap();
    assert!(matches!(
        History::open(&path, vec!["reality".into(), "reality".into()]),
        Err(Error::Invalid)
    ));
    assert!(matches!(
        History::open(&path, vec!["untrusted".into()]),
        Err(Error::Invalid)
    ));
    let mut history = History::open(&path, vec!["reality".into(), "websocket".into()]).unwrap();
    let now = 2_000_100;
    let duplicate = json!({"status":"healthy","updated":now,"checks":[
        {"transport":"reality","status":"healthy","https_ms":1,"udp_ms":1},
        {"transport":"reality","status":"healthy","https_ms":1,"udp_ms":1}]});
    history.collect(&duplicate, now).unwrap();
    let future = json!({"status":"healthy","updated":now+301,"checks":[
        {"transport":"reality","status":"healthy","https_ms":1,"udp_ms":1}]});
    history.collect(&future, now + 60).unwrap();
    let result = history.query("1h", now + 60).unwrap();
    assert!(result["summary"]
        .as_array()
        .unwrap()
        .iter()
        .all(|row| row["healthy"] == 0
            && row["failed"] == 0
            && row["unknown"] == 2
            && row["success_percent"].is_null()));
}

#[test]
fn summary_weights_samples_and_preserves_nulls_and_missing_buckets() {
    let temp = tempfile::tempdir().unwrap();
    let path = temp.path().join("history.sqlite");
    let db = Connection::open(&path).unwrap();
    let mut history = History::open(&path, vec!["reality".into()]).unwrap();
    db.execute_batch(
        "INSERT INTO probe_history VALUES
         (3600,'reality','healthy',10,NULL),
         (3601,'reality','failed',20,9),
         (3900,'reality','healthy',60,NULL),
         (3900,'websocket','unknown',NULL,NULL),
         (7201,'reality','failed',999,999);",
    ).unwrap();
    let result = history.query("1h", 7200).unwrap();
    assert_eq!(result["probes"].as_array().unwrap().len(), 3);
    assert_eq!(result["probes"][0]["https_ms"], 15.0);
    assert_eq!(result["probes"][1]["ts"], 3900);
    assert_eq!(result["summary"][0]["https_ms"], 30.0);
    assert_eq!(result["summary"][0]["udp_ms"], 9.0);
    assert_eq!(result["summary"][1]["transport"], "websocket");
    assert!(result["summary"][1]["https_ms"].is_null());
    assert!(result["summary"][1]["success_percent"].is_null());
}

#[test]
fn encoded_history_tracks_writes_time_bounds_and_clock_changes() {
    let temp = tempfile::tempdir().unwrap();
    let path = temp.path().join("panel.sqlite");
    let db = Connection::open(&path).unwrap();
    db.execute_batch("PRAGMA journal_mode=WAL").unwrap();
    let mut history = History::open(&path, vec!["reality".into()]).unwrap();
    let now = 3_000_000;
    db.execute_batch(
        "INSERT INTO traffic_history VALUES (2996400,1,2),(3000005,3,4);
         INSERT INTO probe_history VALUES (3000010,'reality','healthy',1,2);",
    )
    .unwrap();
    let check = |history: &mut History, timestamp| {
        let bytes = history.query_json("1h", timestamp).unwrap();
        let actual: serde_json::Value = serde_json::from_slice(&bytes).unwrap();
        assert_eq!(actual, history.query("1h", timestamp).unwrap());
    };
    for offset in [0, 1, 5, 9, 10, 59, 60, 1] {
        check(&mut history, now + offset);
    }
    db.execute("UPDATE traffic_history SET upload=99", []).unwrap();
    check(&mut history, now + 1);
    db.execute("DELETE FROM traffic_history", []).unwrap();
    check(&mut history, now + 1);
    history.collect(&json!({}), now).unwrap();
    check(&mut history, now + 1);
    assert_eq!(history.query_json("1h", -1), Err(Error::Invalid));
    assert_eq!(history.query_json("bad", now), Err(Error::Invalid));
}

#[test]
fn tracked_history_matches_full_scan_after_tail_and_historical_edits() {
    let temp = tempfile::tempdir().unwrap();
    let path = temp.path().join("panel.sqlite");
    let db = Connection::open(&path).unwrap();
    db.execute_batch("PRAGMA journal_mode=WAL").unwrap();
    drop(History::open(&path, vec![]).unwrap());
    db.execute_batch(include_str!("../sql/history-cache.sql")).unwrap();
    let mut history = History::open(&path, vec![]).unwrap();
    for sql in [
        "SELECT 1",
        "INSERT INTO traffic_history VALUES(2997000,1,2),(2998000,2,3),(2999900,3,4)",
        "INSERT OR REPLACE INTO traffic_history VALUES(2999900,7,8)",
        "INSERT INTO traffic_history VALUES(2999960,4,5)",
        "INSERT OR REPLACE INTO traffic_history VALUES(2997000,9,10)",
        "UPDATE traffic_history SET upload=11 WHERE ts=2997000",
        "DELETE FROM traffic_history WHERE ts=2998000",
        "INSERT INTO probe_history VALUES(2999900,'reality','healthy',5,8)",
        "UPDATE probe_history SET status='failed'",
        "DELETE FROM probe_history",
        "DROP TRIGGER hc_traffic_update; UPDATE traffic_history SET download=8",
        "UPDATE traffic_history SET download=12",
    ] {
        db.execute_batch(sql).unwrap();
        for range in ["1h", "24h", "7d", "30d"] {
            let bytes = history.query_json(range, 3_000_000).unwrap();
            let actual: serde_json::Value = serde_json::from_slice(&bytes).unwrap();
            assert_eq!(actual, history.query(range, 3_000_000).unwrap(), "{sql}");
        }
    }
}

#[test]
fn rolling_month_matches_full_scan_across_retention_edits_and_clock_changes() {
    let temp = tempfile::tempdir().unwrap();
    let path = temp.path().join("panel.sqlite");
    let db = Connection::open(&path).unwrap();
    db.execute_batch("PRAGMA journal_mode=WAL").unwrap();
    drop(History::open(&path, vec![]).unwrap());
    db.execute_batch(include_str!("../sql/history-cache.sql")).unwrap();
    db.execute_batch(include_str!("../sql/history-buckets.sql")).unwrap();
    let mut history = History::open(&path, vec!["reality".into()]).unwrap();
    let now = 7_200_000;
    let check = |h: &mut History, at| {
        let bytes = h.query_json("30d", at).unwrap();
        let actual: serde_json::Value = serde_json::from_slice(&bytes).unwrap();
        assert_eq!(actual, h.query("30d", at).unwrap());
    };
    for sql in [
        "SELECT 1",
        "INSERT INTO probe_history VALUES(4608000,'reality','healthy',8,9),
           (5000000,'other','failed',2,NULL),(7200005,'reality','unknown',NULL,NULL)",
        "INSERT INTO traffic_history VALUES(4608000,1,2),(5000000,3,4),(7200006,11,12)",
        "DELETE FROM probe_history WHERE ts=4608000; DELETE FROM traffic_history WHERE ts=4608000",
        "UPDATE probe_history SET ts=6000000 WHERE ts=5000000",
        "UPDATE traffic_history SET ts=6500000 WHERE ts=5000000",
        "INSERT OR REPLACE INTO probe_history(rowid,ts,transport,status,https_ms,udp_ms)
         SELECT rowid,6100000,'reality','healthy',1,2 FROM probe_history WHERE ts=6000000",
        "INSERT OR REPLACE INTO traffic_history VALUES(6500000,23,45)",
    ] {
        db.execute_batch(sql).unwrap();
        for offset in [0, 1, 5, 6, 2, 7200, -1, 0] {
            check(&mut history, now + offset);
        }
    }
    db.execute("UPDATE probe_history SET https_ms=1.75", []).unwrap();
    check(&mut history, now);
    db.execute("DELETE FROM probe_history", []).unwrap();
    check(&mut history, now);
}
