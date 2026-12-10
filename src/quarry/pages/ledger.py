import json
from uuid import uuid4

from .contracts import Cursor

DDL = '''
CREATE TABLE IF NOT EXISTS cursors(
    token TEXT PRIMARY KEY,
    query_spec TEXT NOT NULL,
    anchor TEXT NOT NULL,
    issued_release TEXT NOT NULL,
    parent TEXT UNIQUE REFERENCES cursors(token),
    revoked INTEGER NOT NULL DEFAULT 0
);
'''


def store(conn, request, point, release, parent):
    token = uuid4().hex
    query = {'channel': request.channel, 'query': request.query,
             'scope': list(request.scope), 'limit': request.limit}
    conn.execute('INSERT INTO cursors (token,query_spec,anchor,issued_release,parent) VALUES (?,?,?,?,?)',
                 (token, json.dumps(query), json.dumps(point), release, parent))
    return token


def read(conn, token):
    row = conn.execute('SELECT token,query_spec,anchor,issued_release,parent,revoked FROM cursors WHERE token=?',
                       (token,)).fetchone()
    if row is None:
        raise KeyError('continuation token does not exist')
    if row[-1]:
        raise KeyError('continuation token has been revoked')
    return Cursor.decode(row[:-1])


def child(conn, token):
    row = conn.execute('SELECT token,revoked FROM cursors WHERE parent=?', (token,)).fetchone()
    if row is None:
        return None
    if row[1]:
        raise KeyError('continuation branch has been revoked')
    return row[0]


def revoke(conn, token):
    target = conn.execute('SELECT 1 FROM cursors WHERE token=?', (token,)).fetchone()
    if target is None:
        raise KeyError('continuation token does not exist')
    result = conn.execute('''WITH RECURSIVE chain(token) AS (
                                 VALUES (?)
                                 UNION ALL SELECT c.token FROM cursors c JOIN chain p ON c.parent=p.token
                             ) UPDATE cursors SET revoked=1
                               WHERE token IN (SELECT token FROM chain) AND revoked=0 RETURNING token''', (token,))
    return sum(1 for _ in result)
