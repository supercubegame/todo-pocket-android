-- Opt-in experiment on an isolated copy; NOT a migration entry point.
-- Caller enables foreign_keys and writes cash row + link in ONE transaction.
-- Cash already lives in ledger. A NULL income marks an expiry, never income.
CREATE TABLE r5_links(
 event TEXT PRIMARY KEY NOT NULL CHECK(length(trim(event))>0),
 owner INTEGER NOT NULL REFERENCES activities(id) ON DELETE RESTRICT,
 plan TEXT NOT NULL REFERENCES ledger(id) ON DELETE RESTRICT,
 income TEXT UNIQUE REFERENCES ledger(id) ON DELETE RESTRICT,
 cents INTEGER NOT NULL CHECK(typeof(cents)='integer' AND cents>0)
);
CREATE INDEX r5_links_by_plan ON r5_links(plan);
CREATE TRIGGER r5_validate BEFORE INSERT ON r5_links BEGIN
 SELECT CASE WHEN EXISTS(SELECT 1 FROM r5_links WHERE event=NEW.event OR income=NEW.income)
  THEN RAISE(ABORT,'event or income already allocated') END;
 SELECT CASE WHEN NOT EXISTS(SELECT 1 FROM ledger p WHERE p.id=NEW.plan AND p.kind='PLANNED' AND p.activity_id=NEW.owner
  AND typeof(p.cents)='integer' AND NEW.cents<=p.cents - COALESCE((SELECT SUM(l.cents) FROM r5_links l WHERE l.plan=p.id),0))
  THEN RAISE(ABORT,'wrong plan or insufficient remaining credit') END;
 SELECT CASE WHEN NEW.income IS NOT NULL AND NOT EXISTS(SELECT 1 FROM ledger c WHERE c.id=NEW.income
  AND c.kind='INCOME' AND c.activity_id=NEW.owner AND c.cents=NEW.cents)
  THEN RAISE(ABORT,'wrong receipt') END;
END;
CREATE TRIGGER r5_no_edit BEFORE UPDATE ON r5_links BEGIN SELECT RAISE(ABORT,'immutable link'); END;
CREATE TRIGGER r5_no_delete BEFORE DELETE ON r5_links BEGIN SELECT RAISE(ABORT,'append only'); END;
CREATE TRIGGER r5_protect_amount BEFORE UPDATE OF id,activity_id,cents,kind ON ledger
 WHEN EXISTS(SELECT 1 FROM r5_links WHERE plan=OLD.id OR income=OLD.id)
 BEGIN SELECT RAISE(ABORT,'linked ledger entry'); END;
CREATE VIEW r5_balances AS SELECT owner,plan,planned,received,expired,planned-received-expired AS pending FROM (
 SELECT p.activity_id AS owner,p.id AS plan,p.cents AS planned,
  COALESCE((SELECT SUM(l.cents) FROM r5_links l WHERE l.plan=p.id AND l.income IS NOT NULL),0) AS received,
  COALESCE((SELECT SUM(l.cents) FROM r5_links l WHERE l.plan=p.id AND l.income IS NULL),0) AS expired
 FROM ledger p WHERE p.kind='PLANNED');
