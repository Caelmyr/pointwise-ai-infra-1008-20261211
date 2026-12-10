from math import ceil
from random import Random
from time import perf_counter
from tracemalloc import get_traced_memory, start, stop

from .workspace import dispatch, open_store


def corpus(count):
    docs = [{'key': f'd{i}', 'locale': ('en', 'ja')[i % 2], 'title': 'Atlas route', 'body': 'release atlas'}
            for i in range(count)]
    roster = {'cohort': 'sweep', 'locales': ['en', 'ja'], 'probes': [
        {'key': f'p{i}', 'locale': doc['locale'], 'query': 'atlas', 'targets': [doc['key']]}
        for i, doc in enumerate(docs)]}
    edition = {'edition': 'route-index', 'documents': docs}
    receipts = [{'probe': f'p{i}', 'revision': 1, 'retrieved': [doc['key']]} for i, doc in enumerate(docs)]
    return roster, edition, receipts


def load(conn, cases):
    roster, edition, receipts = cases
    dispatch(conn, 'register-roster', roster)
    dispatch(conn, 'register-edition', edition)
    return {'cohort': roster['cohort'], 'edition': edition['edition'], 'receipts': receipts}


def demo(conn):
    sample = load(conn, corpus(8))
    received = dispatch(conn, 'receive', sample)
    payload = {key: sample[key] for key in ('cohort', 'edition')}
    timeline = dispatch(conn, 'timeline', {'channel': 'atlas'})
    offered = dispatch(conn, 'activate', {**payload, 'channel': 'atlas', 'release': 'regular',
                                          'expected': timeline['active']})
    search = dispatch(conn, 'search', {'channel': 'atlas', 'query': 'atlas', 'scope': ['en', 'ja'], 'limit': 2})
    second = dispatch(conn, 'resume', {'token': search['next']})
    return {'ingest': received, 'report': dispatch(conn, 'report', payload), 'catalog': offered,
            'first': search, 'second': second}


def bench(count, rounds):
    data = corpus(count)
    durations = []
    with open_store(':memory:') as conn:
        batch = load(conn, data)
        dispatch(conn, 'receive', batch)
        start()
        try:
            for _ in range(rounds):
                begin = perf_counter()
                dispatch(conn, 'report', batch)
                durations.append(perf_counter() - begin)
            _, peak = get_traced_memory()
        finally:
            stop()
    elapsed = sum(durations)
    return {'rows': count, 'rounds': rounds, 'rows_per_s': count * rounds / elapsed,
            'p95_ms': sorted(durations)[ceil(rounds * .95) - 1] * 1000, 'peak_bytes': peak}


def fuzz(seed, trials):
    rng = Random(seed)
    roster, edition, canonical = corpus(12)
    canonical += [{'probe': 'p0', 'revision': 2, 'retrieved': []}, canonical[4]]
    expected = None
    for _ in range(trials):
        rows = canonical.copy()
        rng.shuffle(rows)
        with open_store(':memory:') as conn:
            batch = load(conn, (roster, edition, []))
            cursor = 0
            while cursor < len(rows):
                boundary = cursor + rng.randint(1, 5)
                dispatch(conn, 'receive', {**batch, 'receipts': rows[cursor:boundary]})
                cursor = boundary
            value = dispatch(conn, 'report', batch)
        if expected is None:
            expected = value
        elif value != expected:
            raise RuntimeError('arrival order changed the final report')
    return {'seed': seed, 'rounds': trials, 'invariant': 'chunked arrival yields the same current report'}
