-- Optional second migration after history-cache.sql, with the panel stopped.
-- To undo, drop the seven hr_* triggers and then history_bucket_revision.
-- A 512-slot ring covers all 361 two-hour buckets of the rolling month.
-- Collisions outside this range cause harmless extra reads.
BEGIN IMMEDIATE;
CREATE TABLE history_bucket_revision(slot INTEGER PRIMARY KEY, rev INTEGER NOT NULL, traffic_rev INTEGER NOT NULL DEFAULT 0);
WITH RECURSIVE slots(i) AS (VALUES(0) UNION ALL SELECT i+1 FROM slots WHERE i<511)
INSERT INTO history_bucket_revision SELECT i,0,0 FROM slots;
-- REPLACE can implicitly evict a different timestamp via an explicit rowid.
CREATE TRIGGER hr_probe_rowid BEFORE INSERT ON probe_history
WHEN EXISTS(SELECT 1 FROM probe_history WHERE rowid=NEW.rowid)
BEGIN UPDATE history_bucket_revision SET rev=rev+1 WHERE slot=(SELECT ((ts/7200)%512+512)%512 FROM probe_history WHERE rowid=NEW.rowid); END;
CREATE TRIGGER hr_probe_insert AFTER INSERT ON probe_history
BEGIN UPDATE history_bucket_revision SET rev=rev+1 WHERE slot=((NEW.ts/7200)%512+512)%512; END;
CREATE TRIGGER hr_probe_update AFTER UPDATE ON probe_history
BEGIN UPDATE history_bucket_revision SET rev=rev+1 WHERE slot=((NEW.ts/7200)%512+512)%512 OR slot=((OLD.ts/7200)%512+512)%512; END;
CREATE TRIGGER hr_probe_delete AFTER DELETE ON probe_history
BEGIN UPDATE history_bucket_revision SET rev=rev+1 WHERE slot=((OLD.ts/7200)%512+512)%512; END;
CREATE TRIGGER hr_traffic_insert AFTER INSERT ON traffic_history
BEGIN UPDATE history_bucket_revision SET traffic_rev=traffic_rev+1 WHERE slot=((NEW.ts/7200)%512+512)%512; END;
CREATE TRIGGER hr_traffic_update AFTER UPDATE ON traffic_history
BEGIN UPDATE history_bucket_revision SET traffic_rev=traffic_rev+1 WHERE slot=((NEW.ts/7200)%512+512)%512 OR slot=((OLD.ts/7200)%512+512)%512; END;
CREATE TRIGGER hr_traffic_delete AFTER DELETE ON traffic_history
BEGIN UPDATE history_bucket_revision SET traffic_rev=traffic_rev+1 WHERE slot=((OLD.ts/7200)%512+512)%512; END;
COMMIT;
