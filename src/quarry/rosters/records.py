import hashlib
import json
from dataclasses import asdict

from .contracts import Probe, Roster

DDL = '''
CREATE TABLE IF NOT EXISTS rosters(
    cohort TEXT PRIMARY KEY,
    fingerprint TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS roster_locales(
    cohort TEXT NOT NULL REFERENCES rosters(cohort),
    locale TEXT NOT NULL,
    PRIMARY KEY(cohort, locale)
);
CREATE TABLE IF NOT EXISTS probes(
    cohort TEXT NOT NULL,
    locale TEXT NOT NULL,
    probe_key TEXT NOT NULL,
    query TEXT NOT NULL,
    targets TEXT NOT NULL,
    PRIMARY KEY(cohort, probe_key),
    FOREIGN KEY(cohort, locale) REFERENCES roster_locales(cohort, locale)
);
'''


def fingerprint(roster):
    body = json.dumps(asdict(roster), ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(body.encode('utf-8')).hexdigest()


def save(conn, roster):
    digest = fingerprint(roster)
    existing = conn.execute('SELECT fingerprint FROM rosters WHERE cohort=?', (roster.cohort,)).fetchone()
    if existing:
        if existing[0] != digest:
            raise ValueError('roster identity already describes another snapshot')
        return digest, False
    conn.execute('INSERT INTO rosters VALUES (?,?)', (roster.cohort, digest))
    conn.executemany('INSERT INTO roster_locales VALUES (?,?)',
                     ((roster.cohort, locale) for locale in roster.locales))
    conn.executemany('INSERT INTO probes VALUES (?,?,?,?,?)', (
        (roster.cohort, probe.locale, probe.key, probe.query, json.dumps(probe.targets))
        for probe in roster.probes
    ))
    return digest, True


def get(conn, cohort):
    header = conn.execute('SELECT fingerprint FROM rosters WHERE cohort=?', (cohort,)).fetchone()
    if header is None:
        raise KeyError('unknown roster')
    locales = tuple(row[0] for row in conn.execute(
        'SELECT locale FROM roster_locales WHERE cohort=? ORDER BY locale', (cohort,)))
    probes = tuple(Probe(key, locale, query, tuple(json.loads(targets))) for key, locale, query, targets
                   in conn.execute('SELECT probe_key,locale,query,targets FROM probes WHERE cohort=? ORDER BY probe_key',
                                   (cohort,)))
    return Roster(cohort, locales, probes), header[0]
