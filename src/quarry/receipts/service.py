from ..rosters.contracts import label
from ..rosters.service import snapshot
from .contracts import ReceiptBatch
from .journal import DDL, append, heads, history


def accept(conn, mapping):
    batch = ReceiptBatch.read(mapping)
    roster, _ = snapshot(conn, batch.cohort)
    scheduled = {probe.key for probe in roster.probes}
    extras = sorted({receipt.probe for receipt in batch.rows if receipt.probe not in scheduled})
    if not conn.execute('SELECT 1 FROM editions WHERE edition=?', (batch.edition,)).fetchone():
        raise KeyError('unknown index edition')
    inserted, repeats = append(conn, batch)
    return {'edition': batch.edition, 'cohort': batch.cohort, 'inserted': inserted,
            'repeated': repeats, 'off_roster': extras}


def latest(conn, cohort, edition):
    return heads(conn, label(cohort), label(edition))


def trace(conn, cohort, edition, probe):
    rows = history(conn, label(cohort), label(edition), label(probe))
    if not rows:
        raise KeyError('no receipt history for probe')
    return {'edition': edition, 'cohort': cohort, 'probe': probe, 'head': rows[0]['revision'],
            'history': rows}


def progress(conn, cohort, edition):
    from collections import Counter

    cohort = label(cohort)
    edition = label(edition)
    roster, digest = snapshot(conn, cohort)
    expected = Counter(probe.locale for probe in roster.probes)
    by_probe = {probe.key: probe.locale for probe in roster.probes}
    observed = Counter()
    retries = Counter()
    outstanding = set(by_probe)
    extras = []
    for probe, count in conn.execute('''SELECT probe,count(*) FROM receipts
                                          WHERE cohort=? AND edition=? GROUP BY probe ORDER BY probe''',
                                       (cohort, edition)):
        if probe not in by_probe:
            extras.append({'probe': probe, 'revisions': count})
            continue
        locale = by_probe[probe]
        observed[locale] += 1
        retries[locale] += count - 1
        outstanding.discard(probe)
    return {'cohort': cohort, 'edition': edition, 'fingerprint': digest,
            'off_roster': extras, 'outstanding': sorted(outstanding), 'by_locale': [
                {'locale': locale, 'expected': expected[locale], 'observed': observed[locale],
                 'older_revisions': retries[locale]} for locale in roster.locales]}


def collisions(conn, cohort, edition, probe_a, probe_b):
    left = trace(conn, cohort, edition, probe_a)['history'][0]['retrieved']
    right = trace(conn, cohort, edition, probe_b)['history'][0]['retrieved']
    positions = {key: index for index, key in enumerate(right, 1)}
    return {'common_results': [{'key': key, 'left_rank': index, 'right_rank': positions[key]}
                               for index, key in enumerate(left, 1) if key in positions]}


def revision_impact(conn, cohort, edition, probe):
    versions = trace(conn, cohort, edition, probe)['history']
    newest = versions[0]['retrieved']
    baseline = versions[-1]['retrieved']
    now = {key: position for position, key in enumerate(newest, 1)}
    before = {key: position for position, key in enumerate(baseline, 1)}
    return {'from_revision': versions[-1]['revision'], 'to_revision': versions[0]['revision'],
            'introduced': [key for key in newest if key not in before],
            'removed': [key for key in baseline if key not in now], 'moved': [
                {'key': key, 'from': before[key], 'to': now[key]}
                for key in newest if key in before and before[key] != now[key]]}
