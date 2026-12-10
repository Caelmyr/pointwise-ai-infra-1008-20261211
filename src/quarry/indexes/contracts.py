from dataclasses import dataclass

from ..rosters.contracts import label


@dataclass(frozen=True, slots=True)
class Document:
    key: str
    locale: str
    title: str
    body: str

    @classmethod
    def from_record(cls, data):
        title = data['title']
        body = data['body']
        if not isinstance(title, str) or not 1 <= len(title.strip()) <= 180:
            raise ValueError('title length must be between 1 and 180')
        if not isinstance(body, str) or len(body) > 8192:
            raise ValueError('body must be text of at most 8192 characters')
        return cls(label(data['key']), label(data['locale']), title.strip(), body)


@dataclass(frozen=True, slots=True)
class Edition:
    name: str
    description: str
    documents: tuple[Document, ...]

    @classmethod
    def from_record(cls, data):
        description = data.get('description', '')
        if not isinstance(description, str) or len(description) > 500:
            raise ValueError('invalid edition description')
        source = data['documents']
        if not isinstance(source, list) or not 1 <= len(source) <= 100_000:
            raise ValueError('expected documents in a list')
        documents = tuple(sorted(map(Document.from_record, source), key=lambda doc: doc.key))
        if len({doc.key for doc in documents}) != len(documents):
            raise ValueError('duplicate document key')
        return cls(label(data['edition']), description, documents)
