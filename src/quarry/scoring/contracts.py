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


@dataclass(frozen=True, slots=True)
class LocaleScore:
    locale: str
    expected: int
    observed: int
    hit: int

    def payload(self, floor):
        score = Fraction(self.hit, self.observed) if self.observed else None
        return {
            'locale': self.locale, 'scheduled': self.expected, 'observed': self.observed,
            'hits': self.hit, 'hit_rate': str(score) if score is not None else None,
            'status': 'empty' if score is None else ('pass' if score >= floor else 'fail'),
        }
