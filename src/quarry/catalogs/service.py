from hashlib import sha256
from json import dumps

from ..indexes.service import describe
from ..rosters.contracts import label
from ..scoring.service import report
from .contracts import Activation, Release
from .registry import DDL, all_releases, current, fetch, place


def activate(conn, data):
    activation = Activation.read(data)
    channel = activation.channel
    previous = current(conn, channel)
    candidate = report(conn, activation.scoring_body())
    evidence = sha256(dumps(candidate, sort_keys=True).encode()).hexdigest()
    scope = tuple(row['locale'] for row in candidate['locales'])
    proposed = Release(channel, activation.release, candidate['edition'], candidate['cohort'], scope, evidence)
    existing = fetch(conn, channel, activation.release)
    if existing:
        if existing != proposed:
            raise ValueError('release identifier already describes another decision')
        return {'action': 'existing', 'active': previous, **existing.public()}
    if previous != activation.expected:
        raise ValueError('channel changed before activation')
    blockers = [row['locale'] for row in candidate['locales'] if row['status'] != 'pass']
    provided = describe(conn, proposed.edition)['locale_sizes']
    absent = set(scope) - provided.keys()
    if blockers or absent:
        return {'action': 'held', 'active': previous, 'blocked': sorted(set(blockers) | absent)}
    place(conn, proposed)
    return {'action': 'activated', 'active': proposed.release, **proposed.public()}


def selected(conn, channel):
    channel = label(channel)
    release = current(conn, channel)
    if release is None:
        raise KeyError('channel has no active release')
    return fetch(conn, channel, release)


def timeline(conn, channel):
    channel = label(channel)
    return {'channel': channel, 'active': current(conn, channel),
            'releases': [entry.public() for entry in all_releases(conn, channel)]}


def restore(conn, data):
    channel = label(data['channel'])
    target = label(data['release'])
    expected = label(data['expected'])
    previous = current(conn, channel)
    if previous != expected:
        raise ValueError('channel changed before restore')
    details = fetch(conn, channel, target)
    if details is None:
        raise KeyError('restore target is not in channel history')
    changed = target != previous
    if changed:
        conn.execute('UPDATE channels SET release=? WHERE channel=?', (target, channel))
    return {'action': 'restored' if changed else 'existing', 'previous': previous, **details.public()}


def show(conn, channel, release):
    existing = fetch(conn, label(channel), label(release))
    if existing is None:
        raise KeyError('unknown release for channel')
    return {**existing.public(), 'active': release == current(conn, channel)}


def drift(conn, channel):
    live = selected(conn, channel)
    now = describe(conn, live.edition)
    roster_editions = conn.execute('SELECT count(*) FROM releases WHERE cohort=? AND channel=?',
                                   (live.cohort, channel)).fetchone()[0]
    promises = {locale: now['locale_sizes'].get(locale, 0) for locale in live.scope}
    return {'channel': channel, 'release': live.release, 'served_inventory': promises,
            'cohort_publications': roster_editions, 'accessible': all(promises.values())}


def compare_releases(conn, channel, before, after):
    original = show(conn, channel, before)
    updated = show(conn, channel, after)
    old_scope = set(original['scope'])
    new_scope = set(updated['scope'])
    return {'left': before, 'right': after, 'edition_changed': original['edition'] != updated['edition'],
            'cohort_changed': original['cohort'] != updated['cohort'],
            'expansion': sorted(new_scope - old_scope), 'contraction': sorted(old_scope - new_scope),
            'common': sorted(old_scope & new_scope)}
