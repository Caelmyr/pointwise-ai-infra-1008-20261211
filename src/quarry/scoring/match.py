from collections import Counter
from dataclasses import dataclass
from fractions import Fraction

from .contracts import LocaleScore


@dataclass(frozen=True, slots=True)
class Outcome:
    key: str
    locale: str
    rank: int | None
    revision: int


def rank(targets, retrieved, depth):
    acceptable = set(targets)
    for ordinal, document in enumerate(retrieved[:depth], 1):
        if document in acceptable:
            return ordinal
    return None


def rows(roster, receipts, depth):
    current = {receipt.probe: receipt for receipt in receipts}
    for probe in roster.probes:
        if (receipt := current.get(probe.key)) is not None:
            yield Outcome(probe.key, probe.locale, rank(probe.targets, receipt.retrieved, depth), receipt.revision)


def summarize(roster, outcomes):
    expected = Counter(probe.locale for probe in roster.probes)
    observed = Counter()
    hits = Counter()
    for outcome in outcomes:
        observed[outcome.locale] += 1
        hits[outcome.locale] += outcome.rank is not None
    return [LocaleScore(locale, expected[locale], observed[locale], hits[locale]) for locale in roster.locales]


def aggregate(outcomes):
    observed = len(outcomes)
    hits = [outcome.rank for outcome in outcomes if outcome.rank is not None]
    reciprocal = sum((Fraction(1, value) for value in hits), Fraction(0))
    return {'receipts_used': observed, 'matches': len(hits),
            'mean_reciprocal_rank': str(reciprocal / observed) if observed else None}


def misses(outcomes, *, limit):
    return [{'probe': outcome.key, 'locale': outcome.locale, 'revision': outcome.revision}
            for outcome in outcomes if outcome.rank is None][:limit]
