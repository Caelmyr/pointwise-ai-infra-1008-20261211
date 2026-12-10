from hashlib import sha256
from json import dumps

from ..indexes.service import describe
from ..rosters.contracts import label
from ..scoring.contracts import COMMITTED
from ..scoring.service import report
from .contracts import POLICY_FULL, Activation, Release
from .registry import DDL, all_releases, current, fetch, place


def _locale_decisions(candidate, locale_sizes):
    """Join report verdicts with the candidate index's actual locale coverage.

    A day catalog may declare only locales whose probes are guaranteed by the
    frozen evidence AND whose documents the sealed edition actually serves.
    The edition itself is never spliced: one release carries one edition.
    """
    decisions = []
    blocked = []
    for row in candidate['locales']:
        locale = row['locale']
        indexed = locale_sizes.get(locale, 0) > 0
        reasons = []
        if row['commit_status'] != COMMITTED:
            reasons.append(row['commit_status'])
        if not indexed:
            reasons.append('absent_from_index')
        publish = not reasons
        decision = {
            'locale': locale,
            'commit_status': row['commit_status'],
            'scheduled': row['scheduled'],
            'observed': row['observed'],
            'unobserved': row['unobserved'],
            'hits': row['hits'],
            'lower_rate': row['lower_rate'],
            'upper_rate': row['upper_rate'],
            'indexed_documents': locale_sizes.get(locale, 0),
            'publish': publish,
            'reasons': reasons,
        }
        decisions.append(decision)
        if reasons:
            blocked.append(decision)
    return decisions, blocked


def _contraction_cost(previous, scope):
    if previous is None:
        return None
    previous_scope = tuple(previous.scope)
    dropped = [locale for locale in previous_scope if locale not in scope]
    if not dropped:
        return None
    return {
        'kind': 'scope_contraction',
        'previous_release': previous.release,
        'previous_edition': previous.edition,
        'previous_scope': list(previous_scope),
        'published_scope': list(scope),
        'dropped_locales': dropped,
        'effect': ('New queries whose scope includes a dropped locale receive '
                   'status scope_unavailable from this release; the previous '
                   'full-scope release stays in the channel timeline and can '
                   'be restored with restore.'),
    }


def activate(conn, data):
    activation = Activation.read(data)
    channel = activation.channel
    previous_name = current(conn, channel)
    previous = fetch(conn, channel, previous_name) if previous_name else None
    candidate = report(conn, activation.scoring_body())
    evidence = sha256(dumps(candidate, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()
    locale_sizes = describe(conn, candidate['edition'])['locale_sizes']
    decisions, blocked_details = _locale_decisions(candidate, locale_sizes)
    roster_order = [row['locale'] for row in candidate['locales']]

    if activation.policy == POLICY_FULL:
        # Strict day catalog: every checklist locale must be guaranteed and
        # present, so the declared scope is the whole roster scope.
        wanted_scope = tuple(roster_order)
        held_reason = 'full_scope_not_covered' if blocked_details else None
    else:
        # Default safe policy: ship the single candidate edition at the exact
        # scope the evidence guarantees and the index can serve.
        wanted_scope = tuple(item['locale'] for item in decisions if item['publish'])
        held_reason = 'no_safe_candidate_scope' if not wanted_scope else None

    proposed = Release(channel, activation.release, candidate['edition'], candidate['cohort'],
                       wanted_scope, evidence)
    existing = fetch(conn, channel, activation.release)
    if existing:
        if existing != proposed:
            raise ValueError('release identifier already describes another decision')
        return {'action': 'existing', 'active': previous_name, 'policy': activation.policy,
                'locale_decisions': decisions, **existing.public()}
    if previous_name != activation.expected:
        raise ValueError('channel changed before activation')
    if held_reason is not None:
        # No publishable decision for this policy; the current catalog (if any)
        # stays the serving catalog and no new release row is written.
        return {'action': 'held', 'active': previous_name, 'policy': activation.policy,
                'reason': held_reason,
                'blocked': sorted(item['locale'] for item in blocked_details),
                'blocked_details': blocked_details,
                'safe_scope': [item['locale'] for item in decisions if item['publish']]}

    place(conn, proposed)
    response = {'action': 'activated', 'active': proposed.release, 'policy': activation.policy,
                'locale_decisions': decisions,
                'blocked': sorted(item['locale'] for item in blocked_details),
                'excluded': blocked_details,
                'cost': _contraction_cost(previous, wanted_scope),
                **proposed.public()}
    return response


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
