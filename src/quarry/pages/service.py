from ..catalogs.registry import fetch as fetch_release
from ..retrieval.contracts import Search
from ..retrieval.service import window
from .contracts import token_value
from .ledger import DDL, child, read, revoke, store


def begin(conn, params):
    request = Search.read(params)
    result, last = window(conn, request)
    result['next'] = store(conn, request, last, result['release'], None) if last else None
    return result


def resume(conn, params):
    if set(params) != {'token'}:
        raise ValueError('continuation accepts the token alone')
    cursor = read(conn, token_value(params['token']))
    # Continue the query under the publish record the credential was issued
    # against, never under whatever release is active now. The saved request
    # already carries the original channel/query/scope/page size.
    pinned = fetch_release(conn, cursor.request.channel, cursor.issued_release)
    if pinned is None:
        raise KeyError('continuation token is bound to a release record that is unavailable')
    result, last = window(conn, cursor.request, cursor.last, release=pinned)
    next_token = None
    if last:
        next_token = child(conn, cursor.token)
        if next_token is None:
            next_token = store(conn, cursor.request, last, result['release'], cursor.token)
    result['next'] = next_token
    return result


def inspect(conn, token):
    cursor = read(conn, token_value(token))
    return {'issued_release': cursor.issued_release, 'channel': cursor.request.channel,
            'scope': list(cursor.request.scope), 'anchor': list(cursor.last),
            'page_size': cursor.request.limit, 'has_parent': cursor.parent is not None}


def discard(conn, token):
    return {'revoked': revoke(conn, token_value(token))}


def check(conn, params):
    cursor = read(conn, token_value(params['token']))
    matched = True
    for field in ('channel', 'query', 'limit'):
        if field in params and params[field] != getattr(cursor.request, field):
            matched = False
    if 'scope' in params:
        passed = params['scope']
        if not isinstance(passed, list) or any(not isinstance(locale, str) for locale in passed):
            raise ValueError('scope must be a list of locales')
        matched &= set(passed) == set(cursor.request.scope)
    return {'matches_saved_search': matched, 'cursor': inspect(conn, cursor.token)}


def lineage(conn, params):
    token = token_value(params['token'])
    cap = params.get('limit', 16)
    if type(cap) is not int or not 1 <= cap <= 100:
        raise ValueError('lineage limit must be within 1..100')
    prior = []
    cursor = read(conn, token)
    while cursor.parent is not None and len(prior) < cap:
        cursor = read(conn, cursor.parent)
        prior.append({'token': cursor.token, 'issued_release': cursor.issued_release,
                      'anchor': list(cursor.last)})
    return {'token': token, 'parents': prior, 'truncated': cursor.parent is not None}


def measure(conn, channel):
    from ..rosters.contracts import label

    channel = label(channel)
    counts = conn.execute('''SELECT issued_release,count(*),sum(revoked) FROM cursors
                             WHERE json_extract(query_spec, '$.channel')=? GROUP BY issued_release
                             ORDER BY issued_release''', (channel,))
    return {'channel': channel, 'issued': [{'release': release, 'open': count - closed, 'revoked': closed}
                                         for release, count, closed in counts]}


def audit_release(conn, params):
    from ..rosters.contracts import label

    channel = label(params['channel'])
    release = label(params['release'])
    rows = conn.execute('''SELECT revoked,parent FROM cursors WHERE issued_release=?
                           AND json_extract(query_spec, '$.channel')=? ORDER BY rowid''', (release, channel))
    by_branch = {'roots_open': 0, 'roots_revoked': 0, 'children_open': 0, 'children_revoked': 0}
    for closed, parent in rows:
        where = 'roots' if parent is None else 'children'
        state = 'revoked' if closed else 'open'
        by_branch[f'{where}_{state}'] += 1
    return {'channel': channel, 'release': release, **by_branch}


def root(conn, params):
    cursor = read(conn, token_value(params['token']))
    steps = 0
    while cursor.parent is not None:
        cursor = read(conn, cursor.parent)
        steps += 1
    return {'token': cursor.token, 'page_depth': steps, 'issued_release': cursor.issued_release}
