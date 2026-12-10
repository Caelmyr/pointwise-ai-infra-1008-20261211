import json

from .contracts import Release

DDL = '''
CREATE TABLE IF NOT EXISTS releases(
    channel TEXT NOT NULL,
    release TEXT NOT NULL,
    edition TEXT NOT NULL REFERENCES editions(edition),
    cohort TEXT NOT NULL REFERENCES rosters(cohort),
    scope TEXT NOT NULL,
    evidence TEXT NOT NULL,
    PRIMARY KEY(channel, release)
);
CREATE TABLE IF NOT EXISTS channels(
    channel TEXT PRIMARY KEY,
    release TEXT NOT NULL,
    FOREIGN KEY(channel, release) REFERENCES releases(channel, release)
);
'''


def fetch(conn, channel, release):
    row = conn.execute('SELECT edition,cohort,scope,evidence FROM releases WHERE channel=? AND release=?',
                       (channel, release)).fetchone()
    if row is None:
        return None
    edition, cohort, scope, evidence = row
    return Release(channel, release, edition, cohort, tuple(json.loads(scope)), evidence)


def current(conn, channel):
    row = conn.execute('SELECT release FROM channels WHERE channel=?', (channel,)).fetchone()
    return None if row is None else row[0]


def place(conn, release):
    conn.execute('INSERT INTO releases VALUES (?,?,?,?,?,?)',
                 (release.channel, release.release, release.edition, release.cohort,
                  json.dumps(release.scope), release.evidence))
    conn.execute('''INSERT INTO channels VALUES (?,?)
                    ON CONFLICT(channel) DO UPDATE SET release=excluded.release''',
                 (release.channel, release.release))


def all_releases(conn, channel):
    keys = conn.execute('SELECT release FROM releases WHERE channel=? ORDER BY rowid', (channel,))
    return [fetch(conn, channel, row[0]) for row in keys]
