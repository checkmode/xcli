//! Incremental 30-day reads. Each entry and its revision come from one SQLite snapshot.
use super::*;

const WIDTH: i64 = 7200;
const SLOTS: usize = 512;

pub(super) fn installed(tx: &Transaction<'_>) -> rusqlite::Result<bool> {
    let mut stmt = tx.prepare(
        "SELECT sql FROM sqlite_schema WHERE type='trigger' AND name IN
        ('hr_probe_rowid','hr_probe_insert','hr_probe_update','hr_probe_delete',
         'hr_traffic_insert','hr_traffic_update','hr_traffic_delete')",
    )?;
    let mut n = 0;
    for sql in stmt.query_map([], |r| r.get::<_, String>(0))? {
        if !include_str!("../sql/history-buckets.sql").contains(&sql?) {
            return Ok(false);
        }
        n += 1;
    }
    Ok(n == 7)
}

#[derive(Default)]
pub(super) struct Month {
    entries: BTreeMap<i64, Block>,
}

struct Block {
    revision: i64,
    traffic_revision: i64,
    sampled: i64,
    until: i64,
    probes: Vec<u8>,
    traffic: Vec<u8>,
    series: BTreeMap<String, Series>,
}

fn encode(rows: &[Value]) -> Result<Vec<u8>> {
    let mut bytes = Vec::new();
    for row in rows {
        if !bytes.is_empty() {
            bytes.push(b',');
        }
        serde_json::to_writer(&mut bytes, row).map_err(|_| Error::Unavailable)?;
    }
    Ok(bytes)
}

impl Timing {
    fn merge_exact(&mut self, other: &Timing) -> bool {
        self.sum += other.sum;
        self.count += other.count;
        !other.inexact && self.sum < (1_u64 << 53) as f64
    }
}

impl Month {
    pub(super) fn response(
        &mut self,
        tx: &Transaction<'_>,
        transports: &[String],
        start: i64,
        now: i64,
    ) -> Result<Option<Vec<u8>>> {
        let mut revisions = [None; SLOTS];
        let mut stmt = tx
            .prepare_cached("SELECT slot,rev,traffic_rev FROM history_bucket_revision")
            .map_err(|_| Error::Unavailable)?;
        let rows = stmt
            .query_map([], |r| {
                Ok((
                    r.get::<_, u16>(0)? as usize,
                    r.get::<_, i64>(1)?,
                    r.get::<_, i64>(2)?,
                ))
            })
            .map_err(|_| Error::Unavailable)?;
        for row in rows {
            let (slot, revision, traffic_revision) = row.map_err(|_| Error::Unavailable)?;
            if slot >= SLOTS {
                return Ok(None);
            }
            revisions[slot] = Some((revision, traffic_revision));
        }
        self.entries.retain(|&ts, _| ts >= start && ts <= now);
        let mut totals = BTreeMap::<String, Series>::new();
        let mut size = 0;
        for ts in (start..=now).step_by(WIDTH as usize) {
            let end = ts.saturating_add(WIDTH - 1).min(now);
            let Some((revision,traffic_revision)) = revisions[(ts/WIDTH).rem_euclid(SLOTS as i64) as usize] else { return Ok(None) };
            let old = self.entries.get(&ts);
            if old.is_none_or(|b| b.revision != revision || end < b.sampled || end > b.until) {
                let (probes, series) =
                    probe_stats(tx, ts, end, WIDTH).map_err(|_| Error::Unavailable)?;
                let traffic = traffic_stats(tx, WIDTH, ts, end)?;
                let limit = ts.saturating_add(WIDTH - 1);
                let until = if end < limit {
                    let future: Option<i64> = tx
                        .query_row(
                            "SELECT MIN(ts) FROM probe_history WHERE ts>? AND ts<=?",
                            [end, limit],
                            |row| row.get(0),
                        )
                        .map_err(|_| Error::Unavailable)?;
                    future.map_or(limit, |next| next - 1)
                } else {
                    limit
                };
                self.entries.insert(
                    ts,
                    Block {
                        revision,
                        traffic_revision,
                        sampled: end,
                        until,
                        probes: encode(&probes)?,
                        traffic: encode(&traffic)?,
                        series,
                    },
                );
            } else if let Some(block) = self.entries.get_mut(&ts) {
                if block.traffic_revision != traffic_revision || end != block.sampled {
                    block.traffic = encode(&traffic_stats(tx, WIDTH, ts, end)?)?;
                    block.traffic_revision = traffic_revision;
                    // Never reuse the newer traffic payload after a clock rollback.
                    block.sampled = end;
                }
            }
            let block = &self.entries[&ts];
            size += block.probes.capacity() + block.traffic.capacity();
            if size > 2 * 1024 * 1024 || block.series.len() > 45 {
                return Ok(None);
            }
            for (name, item) in &block.series {
                let target = match totals.get_mut(name) {
                    Some(t) => t,
                    None => totals.entry(name.clone()).or_default(),
                };
                let a = &mut target.total;
                let b = &item.total;
                a.healthy += b.healthy;
                a.failed += b.failed;
                a.unknown += b.unknown;
                if !a.https.merge_exact(&b.https) || !a.udp.merge_exact(&b.udp) {
                    return Ok(None);
                }
            }
        }
        let first: Option<i64> = tx
            .query_row("SELECT MIN(ts) FROM probe_history", [], |r| r.get(0))
            .map_err(|_| Error::Unavailable)?;
        let header = json!({"range":"30d","start":start,"end":now,"bucket_seconds":WIDTH,"retention_days":30,
            "transports":transports,"first_probe":first,"summary":summaries(totals)});
        let mut bytes = Vec::with_capacity(size + 4096);
        serde_json::to_writer(&mut bytes, &header).map_err(|_| Error::Unavailable)?;
        bytes.pop();
        for key in ["probes", "traffic"] {
            bytes.extend_from_slice(format!(",\"{key}\":[").as_bytes());
            let mut comma = false;
            for block in self.entries.values() {
                let data = if key == "probes" {
                    &block.probes
                } else {
                    &block.traffic
                };
                if data.is_empty() {
                    continue;
                }
                if comma {
                    bytes.push(b',');
                }
                bytes.extend_from_slice(data);
                comma = true;
            }
            bytes.push(b']');
        }
        bytes.push(b'}');
        Ok(Some(bytes))
    }
}
