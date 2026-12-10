from ..receipts.service import latest
from ..rosters.service import snapshot
from .contracts import COMMITTED, ScoreRequest
from .match import aggregate, locale_verdicts, misses, rows


def report(conn, body):
    request = ScoreRequest.read(body)
    roster, fingerprint = snapshot(conn, request.cohort)
    if not conn.execute('SELECT 1 FROM editions WHERE edition=?', (request.edition,)).fetchone():
        raise KeyError('unknown index edition')
    collected = latest(conn, request.cohort, request.edition)
    outcomes = list(rows(roster, collected, request.depth))
    verdicts = locale_verdicts(roster, collected, request.depth, request.floor)
    locales = [verdict.payload() for verdict in verdicts]
    statuses = {row['locale']: row['commit_status'] for row in locales}
    return {'cohort': request.cohort, 'edition': request.edition, 'fingerprint': fingerprint,
            'depth': request.depth, 'floor': str(request.floor), 'locales': locales,
            'aggregate': aggregate(outcomes), 'off_roster': len(collected) - len(outcomes),
            'acceptance': {
                'floor': str(request.floor),
                'depth': request.depth,
                'committable_locales': [locale for locale in roster.locales
                                        if statuses[locale] == COMMITTED],
                'commit_status': statuses,
            }}


def investigate(conn, body):
    request = ScoreRequest.read(body)
    roster, fingerprint = snapshot(conn, request.cohort)
    count = body.get('limit', 20)
    if type(count) is not int or not 1 <= count <= 100:
        raise ValueError('limit must be within 1..100')
    outcomes = list(rows(roster, latest(conn, request.cohort, request.edition), request.depth))
    seen = {item.key for item in outcomes}
    return {'cohort': request.cohort, 'edition': request.edition, 'fingerprint': fingerprint,
            'misses': misses(outcomes, limit=count),
            'awaiting': [probe.key for probe in roster.probes if probe.key not in seen][:count]}


def compare(conn, body):
    left = ScoreRequest.read(body)
    competitor = ScoreRequest.read({**body, 'edition': body['against']})
    if left.edition == competitor.edition:
        raise ValueError('select two distinct editions')
    roster, digest = snapshot(conn, left.cohort)
    before = {row.key: row for row in rows(roster, latest(conn, left.cohort, left.edition), left.depth)}
    after = {row.key: row for row in rows(roster, latest(conn, left.cohort, competitor.edition), left.depth)}
    grouped = {locale: {'both': 0, 'gain': 0, 'loss': 0, 'same': 0, 'unpaired': 0}
               for locale in roster.locales}
    for probe in roster.probes:
        counts = grouped[probe.locale]
        if probe.key not in before or probe.key not in after:
            counts['unpaired'] += 1
            continue
        counts['both'] += 1
        was_hit = before[probe.key].rank is not None
        is_hit = after[probe.key].rank is not None
        if was_hit == is_hit:
            counts['same'] += 1
        elif is_hit:
            counts['gain'] += 1
        else:
            counts['loss'] += 1
    return {'cohort': left.cohort, 'fingerprint': digest, 'edition': left.edition,
            'against': competitor.edition, 'depth': left.depth, 'paired_changes': grouped}


def depth_profile(conn, body):
    request = ScoreRequest.read(body)
    roster, digest = snapshot(conn, request.cohort)
    outcomes = list(rows(roster, latest(conn, request.cohort, request.edition), request.depth))
    return {'fingerprint': digest, 'observed': len(outcomes), 'ranks': [
        {'depth': degree, 'hits': sum(1 for item in outcomes if item.rank is not None and item.rank <= degree)}
        for degree in range(1, request.depth + 1)
    ]}


def cohort_trace(conn, body):
    request = ScoreRequest.read(body)
    roster, digest = snapshot(conn, request.cohort)
    by_key = {item.key: item for item in rows(roster, latest(conn, request.cohort, request.edition), request.depth)}
    locale = body.get('locale')
    if locale is not None and locale not in roster.locales:
        raise KeyError('unknown roster locale')
    trace = []
    for probe in roster.probes:
        if locale is not None and probe.locale != locale:
            continue
        outcome = by_key.get(probe.key)
        trace.append({'probe': probe.key, 'locale': probe.locale, 'rank': outcome.rank if outcome else None,
                      'revision': outcome.revision if outcome else None})
    return {'fingerprint': digest, 'edition': request.edition, 'trace': trace}
