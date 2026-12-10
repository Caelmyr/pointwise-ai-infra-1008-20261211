from collections import Counter
from dataclasses import dataclass
from fractions import Fraction

from .contracts import LocaleVerdict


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
    """Outcomes for roster probes that have an adopted head receipt.

    Probes without any receipt are intentionally absent here; callers that
    need the frozen checklist denominator use ``locale_verdicts`` instead.
    """
    current = {receipt.probe: receipt for receipt in receipts}
    for probe in roster.probes:
        if (receipt := current.get(probe.key)) is not None:
            yield Outcome(probe.key, probe.locale,
                          rank(probe.targets, receipt.retrieved, depth), receipt.revision)


def locale_verdicts(roster, receipts, depth, floor):
    """One bounded verdict per declared roster locale, in roster order.

    Each checklist probe contributes exactly once, using the highest effective
    revision head for its (cohort, edition). Resends, older revisions and
    off-roster receipts never create or fill a probe.
    """
    heads = {receipt.probe: receipt for receipt in receipts}
    scheduled = Counter(probe.locale for probe in roster.probes)
    observed = Counter()
    hits = Counter()
    for probe in roster.probes:
        receipt = heads.get(probe.key)
        if receipt is None:
            continue
        observed[probe.locale] += 1
        if rank(probe.targets, receipt.retrieved, depth) is not None:
            hits[probe.locale] += 1
    return [
        LocaleVerdict(
            locale=locale,
            scheduled=scheduled[locale],
            observed=observed[locale],
            unobserved=scheduled[locale] - observed[locale],
            hits=hits[locale],
            misses=observed[locale] - hits[locale],
            floor=floor,
            depth=depth,
        )
        for locale in roster.locales
    ]


def aggregate(outcomes):
    observed = len(outcomes)
    hits = [outcome.rank for outcome in outcomes if outcome.rank is not None]
    reciprocal = sum((Fraction(1, value) for value in hits), Fraction(0))
    return {'receipts_used': observed, 'matches': len(hits),
            'mean_reciprocal_rank': str(reciprocal / observed) if observed else None}


def misses(outcomes, *, limit):
    return [{'probe': outcome.key, 'locale': outcome.locale, 'revision': outcome.revision}
            for outcome in outcomes if outcome.rank is None][:limit]
