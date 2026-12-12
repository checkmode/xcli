//! Experimental, legacy-compatible history sampling and queries.
//!
//! The owning panel must authorize reads and serialize collection against
//! mutations. The webhook transport is separate and is not yet scheduled by
//! the panel; these components do not control Xray.
pub mod alarm;
pub mod notifications;
mod rolling;
pub mod sender;
pub mod webhook;
use rusqlite::{params, Connection, OpenFlags, Transaction, TransactionBehavior};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};
use std::path::Path;
use std::time::Duration;

#[derive(Debug, PartialEq, Eq)]
pub enum Error {
    Invalid,
    Unavailable,
}
type Result<T> = std::result::Result<T, Error>;
const RETENTION: i64 = 30 * 86_400;

fn open_db(path: &Path) -> Result<Connection> {
    if std::fs::symlink_metadata(path)
        .map_err(|_| Error::Unavailable)?
        .file_type()
        .is_symlink()
    {
        return Err(Error::Unavailable);
    }
    let name = path.file_name().ok_or(Error::Unavailable)?;
    let parent = path
        .parent()
        .filter(|p| !p.as_os_str().is_empty())
        .unwrap_or(Path::new("."));
    let resolved = std::fs::canonicalize(parent)
        .map_err(|_| Error::Unavailable)?
        .join(name);
    let db = Connection::open_with_flags(
        resolved,
        OpenFlags::SQLITE_OPEN_READ_WRITE
            | OpenFlags::SQLITE_OPEN_NO_MUTEX
            | OpenFlags::SQLITE_OPEN_NOFOLLOW,
    )
    .map_err(|_| Error::Unavailable)?;
    db.busy_timeout(Duration::from_secs(15))
        .map_err(|_| Error::Unavailable)?;
    db.execute_batch("PRAGMA trusted_schema=OFF;")
        .map_err(|_| Error::Unavailable)?;
    Ok(db)
}

fn window(range: &str, now: i64) -> Result<(i64, i64)> {
    let (duration, bucket) = match range {
        "1h" => (3600, 60),
        "24h" => (86_400, 300),
        "7d" => (7 * 86_400, 1800),
        "30d" => (RETENTION, 7200),
        _ => return Err(Error::Invalid),
    };
    if now < 0 {
        return Err(Error::Invalid);
    }
    let start = (now - duration) / bucket * bucket;
    Ok((start, bucket))
}

// Existing databases keep the conservative whole-database cache key.
// Opt in only when the complete migration is present and unchanged.
fn tracked_schema(db: &Connection) -> rusqlite::Result<Option<i64>> {
    let mut statement = db.prepare(
        "SELECT sql FROM sqlite_schema WHERE type='trigger' AND name IN
        ('hc_probe_insert','hc_probe_update','hc_probe_delete',
         'hc_traffic_insert','hc_traffic_update','hc_traffic_delete')",
    )?;
    let mut count = 0;
    for sql in statement.query_map([], |row| row.get::<_, String>(0))? {
        if !include_str!("../sql/history-cache.sql").contains(&sql?) {
            return Ok(None);
        }
        count += 1;
    }
    if count != 6 {
        return Ok(None);
    }
    db.query_row("PRAGMA schema_version", [], |r| r.get(0))
        .map(Some)
}

#[derive(PartialEq)]
enum Version {
    Database(i64, u64),
    History(i64),
}

struct CachedHistory {
    version: Version,
    tail: Option<(i64, bool)>,
    start: i64,
    sampled: i64,
    next_sample: Option<i64>,
    prefix: Vec<u8>,
}

impl CachedHistory {
    fn response(&self, tx: &Transaction, bucket: i64, now: i64) -> Result<Vec<u8>> {
        let mut bytes = Vec::with_capacity(self.prefix.len() + 32);
        bytes.extend_from_slice(&self.prefix);
        if let Some((from, has_prior)) = self.tail {
            let mut comma = has_prior;
            for row in traffic_stats(tx, bucket, from, now)? {
                if comma {
                    bytes.push(b',');
                }
                serde_json::to_writer(&mut bytes, &row).map_err(|_| Error::Unavailable)?;
                comma = true;
            }
            bytes.push(b']');
        }
        bytes.extend_from_slice(format!(",\"end\":{now}}}").as_bytes());
        Ok(bytes)
    }
}

pub struct History {
    rolling: Option<rolling::Month>,
    tracked: Option<i64>,
    cache: BTreeMap<String, CachedHistory>,
    db: Connection,
    transports: Vec<String>,
}
impl History {
    pub fn open(path: &Path, transports: Vec<String>) -> Result<Self> {
        if transports.len() > 45
            || transports.iter().any(|value| !valid_transport(value))
            || transports.iter().collect::<BTreeSet<_>>().len() != transports.len()
        {
            return Err(Error::Invalid);
        }
        let db = open_db(path)?;
        db.execute_batch("CREATE TABLE IF NOT EXISTS traffic_history(ts INTEGER PRIMARY KEY,upload INTEGER NOT NULL,download INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS probe_history(ts INTEGER NOT NULL,transport TEXT NOT NULL,status TEXT NOT NULL,
                https_ms REAL,udp_ms REAL,PRIMARY KEY(ts,transport));")
            .map_err(|_| Error::Unavailable)?;
        let tx = db.unchecked_transaction().map_err(|_| Error::Unavailable)?;
        let tracked = tracked_schema(&tx).map_err(|_| Error::Unavailable)?;
        let rolling =
            if tracked.is_some() && rolling::installed(&tx).map_err(|_| Error::Unavailable)? {
                Some(rolling::Month::default())
            } else {
                None
            };
        tx.commit().map_err(|_| Error::Unavailable)?;
        Ok(Self {
            rolling,
            tracked,
            db,
            transports,
            cache: BTreeMap::new(),
        })
    }

    /// Store one sanitized monitor observation. Re-reading one report never
    /// creates extra healthy/failure samples. A stale or unavailable report
    /// contributes at most one unknown sample per minute and transport.
    pub fn collect(&mut self, report: &Value, now: i64) -> Result<()> {
        let tx = self
            .db
            .transaction_with_behavior(TransactionBehavior::Immediate)
            .map_err(|_| Error::Unavailable)?;
        record_history(&tx, &self.transports, report, now)?;
        tx.commit().map_err(|_| Error::Unavailable)
    }

    /// Authorize before calling. Read the revision, aggregates and mutable
    /// traffic tail in one snapshot, including when another writer commits.
    pub fn query_json(&mut self, range: &str, now: i64) -> Result<Vec<u8>> {
        let (start, bucket) = window(range, now)?;
        let tx = self.db.transaction().map_err(|_| Error::Unavailable)?;
        let schema = tx
            .query_row("PRAGMA schema_version", [], |r| r.get::<_, i64>(0))
            .map_err(|_| Error::Unavailable)?;
        if range == "30d" && start >= 0 && self.tracked == Some(schema) {
            if let Some(month) = &mut self.rolling {
                if let Some(bytes) = month.response(&tx, &self.transports, start, now)? {
                    return Ok(bytes);
                }
                // Non-integral timings require the original sample order.
                self.rolling = None;
            }
        }
        let version = if self.tracked == Some(schema) {
            Version::History(
                tx.query_row(
                    "SELECT rev FROM history_cache_revision WHERE id=1",
                    [],
                    |r| r.get(0),
                )
                .map_err(|_| Error::Unavailable)?,
            )
        } else {
            Version::Database(
                tx.query_row("PRAGMA data_version", [], |r| r.get(0))
                    .map_err(|_| Error::Unavailable)?,
                tx.total_changes(),
            )
        };
        if let Some(entry) = self.cache.get(range) {
            if entry.version == version
                && entry.start == start
                && now >= entry.sampled
                && entry.next_sample.is_none_or(|ts| now < ts)
            {
                return entry.response(&tx, bucket, now);
            }
        }
        let mut value = snapshot(&tx, &self.transports, range, start, bucket, now)?;
        // A clock adjustment or imported data can leave future rows in either table.
        let next_sample = tx
            .query_row(
                "SELECT MIN(ts) FROM (SELECT MIN(ts) AS ts FROM traffic_history WHERE ts>?1
             UNION ALL SELECT MIN(ts) FROM probe_history WHERE ts>?1)",
                [now],
                |r| r.get(0),
            )
            .map_err(|_| Error::Unavailable)?;
        value
            .as_object_mut()
            .ok_or(Error::Unavailable)?
            .remove("end");
        // The newest traffic bucket can be replaced every few seconds.
        // Cache all preceding buckets and re-read only this suffix on hits.
        let tail = if matches!(version, Version::History(_)) {
            let rows = value["traffic"].as_array_mut().ok_or(Error::Unavailable)?;
            let from = rows
                .pop()
                .and_then(|row| row["ts"].as_i64())
                .unwrap_or(start);
            Some((from, !rows.is_empty()))
        } else {
            None
        };
        let traffic = if tail.is_some() {
            Some(
                value
                    .as_object_mut()
                    .and_then(|o| o.remove("traffic"))
                    .ok_or(Error::Unavailable)?,
            )
        } else {
            None
        };
        let mut prefix = serde_json::to_vec(&value).map_err(|_| Error::Unavailable)?;
        if prefix.pop() != Some(b'}') {
            return Err(Error::Unavailable);
        }
        if let Some(traffic) = traffic {
            prefix.extend_from_slice(br#","traffic":"#);
            serde_json::to_writer(&mut prefix, &traffic).map_err(|_| Error::Unavailable)?;
            prefix.pop();
        }
        let entry = CachedHistory {
            tail,
            version,
            start,
            sampled: now,
            next_sample,
            prefix,
        };
        let bytes = entry.response(&tx, bucket, now)?;
        tx.commit().map_err(|_| Error::Unavailable)?;
        // Four validated windows, at most 8 MiB of retained response data.
        if entry.prefix.capacity() <= 2 * 1024 * 1024 {
            self.cache.insert(range.to_owned(), entry);
        }
        Ok(bytes)
    }

    /// Return the legacy bucket and summary shape, preserving missing buckets
    /// rather than fabricating zeroes for periods without data.
    pub fn query(&mut self, range: &str, now: i64) -> Result<Value> {
        let (start, bucket) = window(range, now)?;
        let tx = self.db.transaction().map_err(|_| Error::Unavailable)?;
        let result = snapshot(&tx, &self.transports, range, start, bucket, now)?;
        tx.commit().map_err(|_| Error::Unavailable)?;
        Ok(result)
    }
}

fn traffic_stats(tx: &Transaction, bucket: i64, start: i64, now: i64) -> Result<Vec<Value>> {
    let mut statement = tx.prepare_cached("SELECT (ts/?1)*?1,SUM(upload),SUM(download),COUNT(*) FROM traffic_history WHERE ts>=?2 AND ts<=?3 GROUP BY ts/?1 ORDER BY ts/?1").map_err(|_| Error::Unavailable)?;
    let rows = statement.query_map(params![bucket,start,now], |row| Ok(json!({"ts":row.get::<_,i64>(0)?,"upload":row.get::<_,i64>(1)?,"download":row.get::<_,i64>(2)?,"minutes":row.get::<_,i64>(3)?}))).map_err(|_| Error::Unavailable)?;
    rows.collect::<std::result::Result<Vec<_>, _>>()
        .map_err(|_| Error::Unavailable)
}

fn snapshot(
    tx: &Transaction,
    transports: &[String],
    range: &str,
    start: i64,
    bucket: i64,
    now: i64,
) -> Result<Value> {
    let traffic = traffic_stats(tx, bucket, start, now)?;
    let (probes, series) = probe_stats(tx, start, now, bucket).map_err(|_| Error::Unavailable)?;
    let summary = summaries(series);
    let first: Option<i64> = tx
        .query_row("SELECT MIN(ts) FROM probe_history", [], |row| row.get(0))
        .map_err(|_| Error::Unavailable)?;
    Ok(
        json!({"range":range,"start":start,"end":now,"bucket_seconds":bucket,"retention_days":30,
            "transports":transports,"first_probe":first,"traffic":traffic,"probes":probes,"summary":summary}),
    )
}
#[derive(Default)]
struct Timing {
    inexact: bool,
    sum: f64,
    count: u64,
}

impl Timing {
    fn add(&mut self, value: Option<f64>) {
        if let Some(ms) = value {
            self.inexact |= ms.fract() != 0.0 || ms < 0.0;
            self.sum += ms;
            self.count += 1;
        }
    }

    fn average(&self) -> Option<f64> {
        (self.count > 0).then(|| self.sum / self.count as f64)
    }
}

#[derive(Default)]
struct ProbeStats {
    healthy: u64,
    failed: u64,
    unknown: u64,
    https: Timing,
    udp: Timing,
}

impl ProbeStats {
    fn record(&mut self, status: &str, https: Option<f64>, udp: Option<f64>) {
        match status {
            "healthy" => self.healthy += 1,
            "failed" => self.failed += 1,
            "unknown" => self.unknown += 1,
            _ => {}
        }
        self.https.add(https);
        self.udp.add(udp);
    }

    fn fields(&self, transport: &str) -> Value {
        json!({"transport":transport, "healthy":self.healthy, "failed":self.failed,
            "unknown":self.unknown, "https_ms":self.https.average(), "udp_ms":self.udp.average()})
    }
}

#[derive(Default)]
struct Series {
    current: Option<ProbeStats>,
    total: ProbeStats,
}

// The primary key orders samples by time. Accumulate both views in one scan,
// flushing each bucket before starting the next one, without temporary sorts.
fn probe_stats(
    tx: &Transaction<'_>,
    start: i64,
    now: i64,
    bucket: i64,
) -> rusqlite::Result<(Vec<Value>, BTreeMap<String, Series>)> {
    let mut statement = tx.prepare_cached(
        "SELECT ts,transport,status,https_ms,udp_ms FROM probe_history
         WHERE ts>=? AND ts<=? ORDER BY ts",
    )?;
    let mut rows = statement.query(params![start, now])?;
    // Keep both accumulators together for one lookup per sample. Updating
    // totals in sample order also preserves floating point rounding.
    let mut series = BTreeMap::<String, Series>::new();
    let mut probes = Vec::new();
    let mut timestamp = start;
    let mut flush = |ts, stats: &mut BTreeMap<String, Series>| {
        for (transport, series) in stats {
            if let Some(row) = series.current.take() {
                let mut value = row.fields(transport);
                value["ts"] = json!(ts);
                probes.push(value);
            }
        }
    };
    while let Some(row) = rows.next()? {
        let ts = row.get::<_, i64>(0)? / bucket * bucket;
        if ts != timestamp {
            flush(timestamp, &mut series);
            timestamp = ts;
        }
        let transport = row
            .get_ref(1)?
            .as_str()
            .map_err(|_| rusqlite::Error::InvalidQuery)?;
        let status = row
            .get_ref(2)?
            .as_str()
            .map_err(|_| rusqlite::Error::InvalidQuery)?;
        let https = row.get(3)?;
        let udp = row.get(4)?;
        let item = match series.get_mut(transport) {
            Some(item) => item,
            None => series.entry(transport.to_owned()).or_default(),
        };
        item.current
            .get_or_insert_default()
            .record(status, https, udp);
        item.total.record(status, https, udp);
    }
    flush(timestamp, &mut series);
    Ok((probes, series))
}

fn summaries(series: BTreeMap<String, Series>) -> Vec<Value> {
    series
        .into_iter()
        .map(|(transport, item)| {
            let row = item.total;
            let mut value = row.fields(&transport);
            let total = row.healthy + row.failed;
            value["success_percent"] =
                json!((total > 0).then(|| 100.0 * row.healthy as f64 / total as f64));
            value
        })
        .collect()
}

fn record_history(
    tx: &Transaction<'_>,
    transports: &[String],
    report: &Value,
    now: i64,
) -> Result<()> {
    if now < 0 || !report.is_object() {
        return Err(Error::Invalid);
    }
    let state = report["status"].as_str().unwrap_or("unknown");
    let updated = report["updated"].as_i64().unwrap_or(-1);
    let rows = report["checks"].as_array();
    let fresh = updated >= 0
        && matches!(state, "healthy" | "failed")
        && (-60..=180).contains(&now.saturating_sub(updated));
    for transport in transports {
        let found = rows
            .and_then(|rows| {
                let mut matches = rows
                    .iter()
                    .filter(|row| row["transport"].as_str() == Some(transport));
                let first = matches.next()?;
                if matches.next().is_none() {
                    Some(first)
                } else {
                    None
                }
            })
            .filter(|row| fresh && matches!(row["status"].as_str(), Some("healthy" | "failed")));
        let sampled = if found.is_some() {
            updated
        } else {
            now / 60 * 60
        };
        let status = found
            .and_then(|row| row["status"].as_str())
            .unwrap_or("unknown");
        let metric = |key: &str| {
            found
                .and_then(|row| row[key].as_f64())
                .filter(|n| n.is_finite() && (0.0..=300_000.0).contains(n))
        };
        tx.execute("INSERT OR IGNORE INTO probe_history(ts,transport,status,https_ms,udp_ms) VALUES(?,?,?,?,?)",
            params![sampled,transport,status,metric("https_ms"),metric("udp_ms")]).map_err(|_|Error::Unavailable)?;
    }
    tx.execute(
        "DELETE FROM traffic_history WHERE ts<?",
        [now.saturating_sub(RETENTION)],
    )
    .map_err(|_| Error::Unavailable)?;
    tx.execute(
        "DELETE FROM probe_history WHERE ts<?",
        [now.saturating_sub(RETENTION)],
    )
    .map_err(|_| Error::Unavailable)?;
    Ok(())
}
fn valid_transport(tag: &str) -> bool {
    matches!(
        tag,
        "reality" | "websocket" | "hysteria2" | "hysteria2-brutal" | "vmess"
    ) || tag
        .strip_prefix("residential-")
        .is_some_and(|suffix| suffix.len() == 2 && suffix.bytes().all(|c| c.is_ascii_digit()))
}
