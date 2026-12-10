from dataclasses import asdict

from ..catalogs.service import selected
from ..indexes.service import available, lookup
from .contracts import Search
from .ranker import highlight, rank


def window(conn, request, after=None, release=None):
    # New searches read the channel's current catalog. Continuation tokens pin
    # the release they were issued under so a later switchover cannot move an
    # in-flight query onto another index generation.
    if release is None:
        release = selected(conn, request.channel)
    if not set(request.scope).issubset(release.scope):
        return {'status': 'scope_unavailable', 'release': release.release, 'edition': release.edition,
                'requested_scope': list(request.scope),
                'available_scope': list(release.scope), 'items': [], 'more': False}, None
    docs = available(conn, release.edition, request.scope)
    hits, more = rank(docs, request.query, after=after, limit=request.limit)
    last = hits[-1].order if more else None
    return {'status': 'ok', 'release': release.release, 'edition': release.edition,
            'scope': list(request.scope), 'items': [asdict(hit) for hit in hits], 'more': more}, last


def preview(conn, params):
    request = Search.read(params)
    contents, _ = window(conn, request)
    return contents


def inspect_document(conn, raw):
    request = Search.read(raw)
    selected_release = selected(conn, request.channel)
    if not set(request.scope) <= set(selected_release.scope):
        raise ValueError('requested locale is absent from this release')
    item = lookup(conn, selected_release.edition, raw['key'])
    if item['locale'] not in request.scope:
        raise KeyError('document is outside query scope')
    return {'release': selected_release.release, 'edition': selected_release.edition, **item,
            'title_matches': highlight(request.query, item['title']),
            'body_matches': highlight(request.query, item['body'])}


def audit_probe(conn, data):
    from ..rosters.service import read_probe

    plan = read_probe(conn, data['cohort'], data['probe'])
    request = Search.read({'channel': data['channel'], 'query': plan['query'],
                           'scope': [plan['locale']], 'limit': data.get('limit', 5)})
    response, _ = window(conn, request)
    targets = set(plan['targets'])
    positions = [index for index, row in enumerate(response['items'], 1) if row['key'] in targets]
    return {'probe': data['probe'], 'matched_rank': min(positions) if positions else None, **response}


def check_links(conn, data):
    request = Search.read(data)
    release = selected(conn, request.channel)
    if not set(request.scope) <= set(release.scope):
        raise ValueError('link check would exceed channel scope')
    keys = data['keys']
    if not isinstance(keys, list) or len(keys) > 100:
        raise ValueError('link check accepts up to 100 keys')
    checked = []
    for key in keys:
        try:
            item = lookup(conn, release.edition, key)
        except KeyError:
            checked.append({'key': key, 'status': 'missing'})
            continue
        status = 'available' if item['locale'] in request.scope else 'outside_scope'
        checked.append({'key': key, 'status': status})
    return {'release': release.release, 'edition': release.edition, 'links': checked}


def sample_snippet(text, query, width=60):
    if not 1 <= width <= 500:
        raise ValueError('snippet width out of bounds')
    matches = highlight(query, text)
    offset = max(0, matches[0]['start'] - width // 3) if matches else 0
    end = min(len(text), offset + width)
    return {'value': text[offset:end], 'start': offset, 'end': end,
            'matches': [{'start': max(0, item['start'] - offset), 'end': min(end, item['end']) - offset}
                        for item in matches if item['start'] < end and item['end'] > offset]}


def excerpt(conn, data):
    document = inspect_document(conn, data)
    width = data.get('width', 60)
    if type(width) is not int:
        raise ValueError('excerpt width must be an integer')
    return {'key': document['key'], 'title': document['title'], 'edition': document['edition'],
            'body_excerpt': sample_snippet(document['body'], data['query'], width)}


def explain(conn, data):
    from .ranker import relevance, tokens

    document = inspect_document(conn, data)
    terms = set(tokens(data['query']))
    contributions = {term: relevance({term}, document['title'], document['body']) for term in sorted(terms)}
    return {'key': document['key'], 'edition': document['edition'], 'terms': contributions,
            'sum': sum(contributions.values())}
