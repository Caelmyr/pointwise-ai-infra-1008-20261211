from dataclasses import dataclass

from ..rosters.contracts import label

MAX_PAGE = 50


@dataclass(frozen=True, slots=True)
class Search:
    channel: str
    query: str
    scope: tuple[str, ...]
    limit: int

    @classmethod
    def read(cls, data):
        query = data['query']
        if not isinstance(query, str) or not 1 <= len(query.strip()) <= 200:
            raise ValueError('invalid search query')
        raw_scope = data['scope']
        if not isinstance(raw_scope, list) or not 1 <= len(raw_scope) <= 64:
            raise ValueError('invalid search scope')
        limit = data.get('limit', 10)
        if type(limit) is not int or not 1 <= limit <= MAX_PAGE:
            raise ValueError('page size lies outside of 1..50')
        return cls(label(data['channel']), query.strip(), tuple(sorted({label(row) for row in raw_scope})), limit)


@dataclass(frozen=True, slots=True)
class Hit:
    key: str
    locale: str
    title: str
    score: int

    @property
    def order(self):
        return -self.score, self.key
