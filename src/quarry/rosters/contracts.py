from dataclasses import dataclass
from re import fullmatch


def label(raw: object) -> str:
    if not isinstance(raw, str) or not fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", raw):
        raise ValueError(f"invalid identifier: {raw!r}")
    return raw


@dataclass(frozen=True, slots=True)
class Probe:
    key: str
    locale: str
    query: str
    targets: tuple[str, ...]

    @classmethod
    def read(cls, row):
        query = row['query']
        if not isinstance(query, str) or not 1 <= len(query.strip()) <= 200:
            raise ValueError('invalid probe query')
        targets = row['targets']
        if not isinstance(targets, list) or not targets:
            raise ValueError('targets must be a nonempty list')
        canonical = tuple(sorted({label(target) for target in targets}))
        return cls(label(row['key']), label(row['locale']), query.strip(), canonical)


@dataclass(frozen=True, slots=True)
class Roster:
    cohort: str
    locales: tuple[str, ...]
    probes: tuple[Probe, ...]

    @classmethod
    def read(cls, mapping):
        locales = mapping['locales']
        if not isinstance(locales, list) or not locales:
            raise ValueError('declare at least one locale')
        locales = tuple(sorted({label(locale) for locale in locales}))
        probes = tuple(sorted(map(Probe.read, mapping['probes']), key=lambda row: row.key))
        if len({probe.key for probe in probes}) != len(probes):
            raise ValueError('probe keys must be unique within a roster')
        if any(probe.locale not in locales for probe in probes):
            raise ValueError('probe locale is absent from the roster')
        return cls(label(mapping['cohort']), locales, probes)
