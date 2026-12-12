-- Optional, offline migration. Restart the panel after installation.
-- To revert, stop the panel, drop the six triggers below, then drop
-- history_cache_revision. No history data is changed by either operation.
BEGIN IMMEDIATE;
CREATE TABLE history_cache_revision(id INTEGER PRIMARY KEY CHECK(id=1), rev INTEGER NOT NULL);
INSERT INTO history_cache_revision VALUES(1,0);
CREATE TRIGGER hc_probe_insert AFTER INSERT ON probe_history
BEGIN UPDATE history_cache_revision SET rev=rev+1; END;
CREATE TRIGGER hc_probe_update AFTER UPDATE ON probe_history
BEGIN UPDATE history_cache_revision SET rev=rev+1; END;
CREATE TRIGGER hc_probe_delete AFTER DELETE ON probe_history
BEGIN UPDATE history_cache_revision SET rev=rev+1; END;
-- The final traffic bucket is always re-read. Appends and replacements
-- of the latest minute cannot affect any earlier bucket.
CREATE TRIGGER hc_traffic_insert AFTER INSERT ON traffic_history
WHEN NEW.ts < (SELECT MAX(ts) FROM traffic_history)
BEGIN UPDATE history_cache_revision SET rev=rev+1; END;
CREATE TRIGGER hc_traffic_update AFTER UPDATE ON traffic_history
BEGIN UPDATE history_cache_revision SET rev=rev+1; END;
CREATE TRIGGER hc_traffic_delete AFTER DELETE ON traffic_history
BEGIN UPDATE history_cache_revision SET rev=rev+1; END;
COMMIT;
