from collections import Counter
from dataclasses import asdict

from .contracts import Roster, label
from .records import DDL, get, save


def register(conn, data):
    roster = Roster.read(data)
    fingerprint, created = save(conn, roster)
    return {'cohort': roster.cohort, 'fingerprint': fingerprint, 'created': created,
            'locales': list(roster.locales), 'probes': len(roster.probes)}


def snapshot(conn, cohort):
    return get(conn, label(cohort))


def describe(conn, cohort):
    roster, fingerprint = snapshot(conn, cohort)
    counts = Counter(probe.locale for probe in roster.probes)
    return {'cohort': cohort, 'fingerprint': fingerprint,
            'coverage_plan': {locale: counts[locale] for locale in roster.locales},
            'probes': [asdict(probe) for probe in roster.probes]}


def assignments(conn, cohort, locale=None):
    roster, fingerprint = snapshot(conn, cohort)
    if locale is not None and locale not in roster.locales:
        raise KeyError('locale has no assignments in this roster')
    return {'fingerprint': fingerprint, 'cohort': cohort, 'jobs': [
        {'probe': probe.key, 'query': probe.query, 'locale': probe.locale, 'targets': list(probe.targets)}
        for probe in roster.probes if locale is None or probe.locale == locale
    ]}


def compare(conn, left, right):
    old, original = snapshot(conn, left)
    new, successor = snapshot(conn, right)
    before = {row.key: row for row in old.probes}
    after = {row.key: row for row in new.probes}
    additions = sorted(after.keys() - before.keys())
    removals = sorted(before.keys() - after.keys())
    moves = []
    revised = []
    for key in sorted(before.keys() & after.keys()):
        previous, current = before[key], after[key]
        if previous.locale != current.locale:
            moves.append({'probe': key, 'from': previous.locale, 'to': current.locale})
        if (previous.query, previous.targets) != (current.query, current.targets):
            revised.append(key)
    return {'left': original, 'right': successor, 'added_locales': sorted(set(new.locales) - set(old.locales)),
            'removed_locales': sorted(set(old.locales) - set(new.locales)), 'added_probes': additions,
            'removed_probes': removals, 'moved_probes': moves, 'changed_queries_or_targets': revised}


def read_probe(conn, cohort, key):
    roster, _ = snapshot(conn, cohort)
    key = label(key)
    for probe in roster.probes:
        if probe.key == key:
            return asdict(probe)
    raise KeyError('probe absent from roster')


def target_inventory(conn, cohort):
    roster, digest = snapshot(conn, cohort)
    mapping = {locale: Counter() for locale in roster.locales}
    for probe in roster.probes:
        mapping[probe.locale].update(probe.targets)
    return {'cohort': cohort, 'fingerprint': digest, 'target_inventory': {
        locale: [{'key': key, 'probes': amount} for key, amount in sorted(totals.items())]
        for locale, totals in mapping.items()}}
