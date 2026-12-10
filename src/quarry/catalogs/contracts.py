from dataclasses import dataclass

from ..rosters.contracts import label
from ..scoring.contracts import ScoreRequest

# Default day-catalog policy: adopt the candidate edition once at the scope
# that existing evidence can guarantee AND the index actually serves.
POLICY_SAFE = 'safe'
# Strict legacy policy: publish only when every roster locale is committed and
# present in the candidate index (an all-or-nothing full-scope catalog).
POLICY_FULL = 'full'
POLICIES = (POLICY_SAFE, POLICY_FULL)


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
    policy: str = POLICY_SAFE

    @classmethod
    def read(cls, data):
        expected = data.get('expected')
        policy = data.get('policy', POLICY_SAFE)
        if not isinstance(policy, str) or policy not in POLICIES:
            raise ValueError(f'unknown activation policy: {policy!r}')
        return cls(label(data['channel']), label(data['release']), label(expected) if expected else None,
                   ScoreRequest.read(data), policy)

    def scoring_body(self):
        return {'edition': self.report.edition, 'cohort': self.report.cohort,
                'depth': self.report.depth, 'floor': str(self.report.floor)}
