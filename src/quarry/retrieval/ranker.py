import heapq
import re
from collections import Counter
from unicodedata import normalize

from .contracts import Hit

WORDS = re.compile(r'[^\W_]+')


def tokens(content):
    return WORDS.findall(normalize('NFKC', content).casefold())


def relevance(needle, title, body):
    headline = Counter(tokens(title))
    material = Counter(tokens(body))
    return sum(3 * min(2, headline[word]) + min(3, material[word]) for word in needle)


def rank(documents, query, *, after, limit):
    needle = set(tokens(query))
    if not needle:
        return [], False

    def eligible():
        for doc in documents:
            score = relevance(needle, doc.title, doc.body)
            if score:
                hit = Hit(doc.key, doc.locale, doc.title, score)
                if after is None or hit.order > after:
                    yield hit

    ordered = heapq.nsmallest(limit + 1, eligible(), key=lambda item: item.order)
    return ordered[:limit], len(ordered) > limit


def highlight(query, text):
    needle = set(tokens(query))
    return [{'start': match.start(), 'end': match.end()}
            for match in WORDS.finditer(text)
            if needle.intersection(tokens(match.group()))]
