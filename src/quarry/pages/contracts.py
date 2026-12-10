from dataclasses import dataclass
from re import fullmatch

from ..retrieval.contracts import Search


def token_value(value):
    if not isinstance(value, str) or not fullmatch(r'[0-9a-f]{32}', value):
        raise ValueError('malformed continuation token')
    return value


@dataclass(frozen=True, slots=True)
class Cursor:
    token: str
    request: Search
    last: tuple[int, str]
    issued_release: str
    parent: str | None

    @classmethod
    def decode(cls, row):
        import json

        token, packed, points, marker, parent = row
        request = Search.read(json.loads(packed))
        score, key = json.loads(points)
        return cls(token_value(token), request, (score, key), marker, parent)
