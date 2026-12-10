from dataclasses import dataclass
from fractions import Fraction

from ..rosters.contracts import label


@dataclass(frozen=True, slots=True)
class ScoreRequest:
    cohort: str
    edition: str
    depth: int
    floor: Fraction

    @classmethod
    def read(cls, raw):
        depth = raw.get('depth', 5)
        if type(depth) is not int or not 1 <= depth <= 50:
            raise ValueError('depth must be an integer between 1 and 50')
        raw_floor = raw.get('floor', '3/4')
        if not isinstance(raw_floor, str) or len(raw_floor) > 32:
            raise ValueError('floor must be a ratio string')
        try:
            floor = Fraction(raw_floor)
        except (ValueError, ZeroDivisionError) as error:
            raise ValueError('invalid hit floor') from error
        if not 0 < floor <= 1:
            raise ValueError('floor must be positive and at most 1')
        return cls(label(raw['cohort']), label(raw['edition']), depth, floor)


# Acceptance verdicts for a roster locale, decided only from frozen checklist
# evidence (the highest effective revision per probe) and the requested floor.
COMMITTED = 'committed'    # worst case (every missing probe misses) still meets floor
UNPROVEN = 'unproven'      # current evidence is short, but all-missing-hit could still pass
IMPOSSIBLE = 'impossible'  # even every missing probe hitting cannot reach the floor
EMPTY = 'empty'            # the roster declares the locale but schedules no probes

VERDICTS = (COMMITTED, UNPROVEN, IMPOSSIBLE, EMPTY)


def ratio_text(value: Fraction | None) -> str | None:
    return None if value is None else str(value)


@dataclass(frozen=True, slots=True)
class LocaleVerdict:
    locale: str
    scheduled: int
    observed: int
    unobserved: int
    hits: int
    misses: int
    floor: Fraction
    depth: int

    @property
    def observed_rate(self) -> Fraction | None:
        """Hit rate among probes that actually produced an adopted receipt."""
        return Fraction(self.hits, self.observed) if self.observed else None

    @property
    def lower_rate(self) -> Fraction | None:
        """Guaranteed floor-side rate: missing probes are all treated as misses."""
        return Fraction(self.hits, self.scheduled) if self.scheduled else None

    @property
    def upper_rate(self) -> Fraction | None:
        """Best achievable rate: every missing probe is treated as a hit."""
        return Fraction(self.hits + self.unobserved, self.scheduled) if self.scheduled else None

    @property
    def commit_status(self) -> str:
        if self.scheduled == 0:
            return EMPTY
        if self.lower_rate >= self.floor:
            return COMMITTED
        if self.upper_rate < self.floor:
            return IMPOSSIBLE
        return UNPROVEN

    def payload(self) -> dict:
        observed_rate = self.observed_rate
        status = 'empty' if observed_rate is None else (
            'pass' if observed_rate >= self.floor else 'fail')
        verdict = self.commit_status
        return {
            'locale': self.locale,
            # Frozen checklist accounting.
            'scheduled': self.scheduled,
            'observed': self.observed,
            'unobserved': self.unobserved,
            'hits': self.hits,
            'misses': self.misses,
            # Legacy observed-only diagnostics (denominator = observed probes).
            'hit_rate': ratio_text(observed_rate),
            'status': status,
            # Evidence-bounded acceptance decision over the whole checklist.
            'commit_status': verdict,
            'committable': verdict == COMMITTED,
            'lower_rate': ratio_text(self.lower_rate),
            'upper_rate': ratio_text(self.upper_rate),
            'bounds': {
                'floor': str(self.floor),
                'depth': self.depth,
                'missing_all_miss': {
                    'hits': self.hits,
                    'rate': ratio_text(self.lower_rate),
                },
                'missing_all_hit': {
                    'hits': self.hits + self.unobserved,
                    'rate': ratio_text(self.upper_rate),
                },
            },
        }
