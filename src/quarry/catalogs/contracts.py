from dataclasses import dataclass

from ..rosters.contracts import label
from ..scoring.contracts import ScoreRequest


@dataclass(frozen=True, slots=True)
class Release:
    channel: str
    release: str
    edition: str
    cohort: str
    scope: tuple[str, ...]
    evidence: str

    def public(self):
        return {'channel': self.channel, 'release': self.release, 'edition': self.edition,
                'cohort': self.cohort, 'scope': list(self.scope), 'report_digest': self.evidence}


@dataclass(frozen=True, slots=True)
class Activation:
    channel: str
    release: str
    expected: str | None
    report: ScoreRequest

    @classmethod
    def read(cls, data):
        expected = data.get('expected')
        return cls(label(data['channel']), label(data['release']), label(expected) if expected else None,
                   ScoreRequest.read(data))

    def scoring_body(self):
        return {'edition': self.report.edition, 'cohort': self.report.cohort,
                'depth': self.report.depth, 'floor': str(self.report.floor)}
