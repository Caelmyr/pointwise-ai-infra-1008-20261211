from dataclasses import dataclass

from ..rosters.contracts import label

MAX_RANK = 50


@dataclass(frozen=True, slots=True)
class Receipt:
    probe: str
    revision: int
    retrieved: tuple[str, ...]

    @classmethod
    def read(cls, raw):
        revision = raw['revision']
        if type(revision) is not int or not 1 <= revision <= 2**31-1:
            raise ValueError('receipt revision must be a positive integer')
        rows = raw['retrieved']
        if not isinstance(rows, list) or len(rows) > MAX_RANK:
            raise ValueError('invalid retrieved list')
        ids = tuple(map(label, rows))
        if len(set(ids)) != len(ids):
            raise ValueError('a retrieved document appears twice')
        return cls(label(raw['probe']), revision, ids)


@dataclass(frozen=True, slots=True)
class ReceiptBatch:
    edition: str
    cohort: str
    rows: tuple[Receipt, ...]

    @classmethod
    def read(cls, mapping):
        rows = mapping['receipts']
        if not isinstance(rows, list) or len(rows) > 100_000:
            raise ValueError('invalid receipt batch')
        return cls(label(mapping['edition']), label(mapping['cohort']), tuple(map(Receipt.read, rows)))
