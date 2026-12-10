import hashlib
import json
from collections import Counter
from dataclasses import asdict

from .contracts import Document

DDL = '''
CREATE TABLE IF NOT EXISTS editions(
    edition TEXT PRIMARY KEY,
    description TEXT NOT NULL,
    digest TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS documents(
    edition TEXT NOT NULL REFERENCES editions(edition),
    doc_key TEXT NOT NULL,
    locale TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    PRIMARY KEY(edition, doc_key)
);
CREATE INDEX IF NOT EXISTS documents_by_locale ON documents(edition, locale, doc_key);
'''


def install(conn, edition):
    payload = json.dumps(asdict(edition), ensure_ascii=False, separators=(',', ':'))
    digest = hashlib.sha256(payload.encode()).hexdigest()
    current = conn.execute('SELECT digest FROM editions WHERE edition=?', (edition.name,)).fetchone()
    if current:
        if current[0] != digest:
            raise ValueError('index identifier is already sealed')
        return digest, False
    conn.execute('INSERT INTO editions VALUES (?,?,?)', (edition.name, edition.description, digest))
    conn.executemany('INSERT INTO documents VALUES (?,?,?,?,?)', (
        (edition.name, doc.key, doc.locale, doc.title, doc.body) for doc in edition.documents
    ))
    return digest, True


def details(conn, edition):
    row = conn.execute('SELECT description,digest FROM editions WHERE edition=?', (edition,)).fetchone()
    if row is None:
        raise KeyError('unknown index edition')
    counts = Counter(dict(conn.execute('SELECT locale,count(*) FROM documents WHERE edition=? GROUP BY locale',
                                       (edition,))))
    return {'edition': edition, 'description': row[0], 'digest': row[1],
            'locale_sizes': dict(counts), 'documents': counts.total()}


def select(conn, edition, scope):
    slots = ','.join('?' for _ in scope)
    sql = f'''SELECT doc_key,locale,title,body FROM documents
              WHERE edition=? AND locale IN ({slots}) ORDER BY doc_key'''
    return (Document(*row) for row in conn.execute(sql, (edition, *scope)))
