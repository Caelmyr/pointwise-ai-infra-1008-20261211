from dataclasses import asdict

from ..rosters.contracts import label
from .contracts import Document, Edition
from .documents import DDL, details, install, select


def register(conn, data):
    edition = Edition.from_record(data)
    digest, created = install(conn, edition)
    return {'edition': edition.name, 'created': created, 'digest': digest, 'documents': len(edition.documents)}


def describe(conn, name):
    return details(conn, label(name))


def available(conn, edition, scope):
    label(edition)
    for locale in scope:
        label(locale)
    return select(conn, edition, scope)


def lookup(conn, edition, key):
    row = conn.execute('SELECT doc_key,locale,title,body FROM documents WHERE edition=? AND doc_key=?',
                       (label(edition), label(key))).fetchone()
    if row is None:
        raise KeyError('edition has no such document')
    return asdict(Document(*row))


def listing(conn):
    names = [name for name, in conn.execute('SELECT edition FROM editions ORDER BY edition')]
    return [details(conn, name) for name in names]


def inventory_delta(conn, previous, candidate):
    previous = label(previous)
    candidate = label(candidate)
    for edition in (previous, candidate):
        if not conn.execute('SELECT 1 FROM editions WHERE edition=?', (edition,)).fetchone():
            raise KeyError('unknown index edition')
    def load(edition):
        query = 'SELECT doc_key,locale,title,body FROM documents WHERE edition=?'
        return {key: (locale, title, body) for key, locale, title, body in conn.execute(query, (edition,))}
    left = load(previous)
    right = load(candidate)
    changed = []
    unchanged = 0
    for key in sorted(left.keys() & right.keys()):
        if left[key] == right[key]:
            unchanged += 1
        else:
            changed.append({'key': key, 'from_locale': left[key][0], 'to_locale': right[key][0]})
    return {'left': previous, 'right': candidate, 'unchanged': unchanged, 'changed': changed,
            'retired': sorted(left.keys() - right.keys()), 'new': sorted(right.keys() - left.keys())}


def page_documents(conn, edition, locale, after='', limit=20):
    edition = label(edition)
    locale = label(locale)
    if after:
        after = label(after)
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError('inventory page length must be within 1..100')
    rows = conn.execute('''SELECT doc_key,title FROM documents WHERE edition=? AND locale=? AND doc_key>?
                           ORDER BY doc_key LIMIT ?''', (edition, locale, after, limit + 1)).fetchall()
    return {'keys': [{'key': key, 'title': title} for key, title in rows[:limit]],
            'after': rows[limit - 1][0] if len(rows) > limit else None}


def coverage_map(conn, edition, targets):
    edition = label(edition)
    matches = []
    for key in sorted({label(key) for key in targets}):
        row = conn.execute('SELECT locale FROM documents WHERE edition=? AND doc_key=?',
                           (edition, key)).fetchone()
        matches.append({'key': key, 'found': row is not None, 'locale': None if row is None else row[0]})
    return {'edition': edition, 'targets': matches}
