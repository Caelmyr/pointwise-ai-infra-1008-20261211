import json

from .contracts import Receipt

DDL = '''
CREATE TABLE IF NOT EXISTS receipts(
    cohort TEXT NOT NULL REFERENCES rosters(cohort),
    edition TEXT NOT NULL REFERENCES editions(edition),
    probe TEXT NOT NULL,
    revision INTEGER NOT NULL,
    retrieved TEXT NOT NULL,
    PRIMARY KEY(cohort, edition, probe, revision)
);
CREATE TABLE IF NOT EXISTS current_receipts(
    cohort TEXT NOT NULL,
    edition TEXT NOT NULL,
    probe TEXT NOT NULL,
    revision INTEGER NOT NULL,
    PRIMARY KEY(cohort, edition, probe),
    FOREIGN KEY(cohort, edition, probe, revision)
      REFERENCES receipts(cohort, edition, probe, revision)
);
'''


def append(conn, batch):
    inserted = repeats = 0
    for receipt in batch.rows:
        identity = batch.cohort, batch.edition, receipt.probe, receipt.revision
        result = json.dumps(receipt.retrieved, separators=(',', ':'))
        old = conn.execute('SELECT retrieved FROM receipts WHERE cohort=? AND edition=? AND probe=? AND revision=?',
                           identity).fetchone()
        if old is not None:
            if old[0] != result:
                raise ValueError(f'conflicting results for revision {receipt.revision} of {receipt.probe}')
            repeats += 1
            continue
        conn.execute('INSERT INTO receipts VALUES (?,?,?,?,?)', (*identity, result))
        conn.execute('''INSERT INTO current_receipts VALUES (?,?,?,?)
                        ON CONFLICT(cohort, edition, probe) DO UPDATE SET revision=excluded.revision
                        WHERE excluded.revision>current_receipts.revision''', identity)
        inserted += 1
    return inserted, repeats


def heads(conn, cohort, edition):
    rows = conn.execute('''SELECT r.probe, r.revision, r.retrieved
                           FROM current_receipts h JOIN receipts r USING (cohort, edition, probe, revision)
                           WHERE h.cohort=? AND h.edition=? ORDER BY r.probe''', (cohort, edition))
    return [Receipt(probe, revision, tuple(json.loads(value))) for probe, revision, value in rows]


def history(conn, cohort, edition, probe):
    rows = conn.execute('''SELECT revision,retrieved FROM receipts
                           WHERE cohort=? AND edition=? AND probe=? ORDER BY revision DESC''',
                        (cohort, edition, probe))
    return [{'revision': revision, 'retrieved': json.loads(value)} for revision, value in rows]
