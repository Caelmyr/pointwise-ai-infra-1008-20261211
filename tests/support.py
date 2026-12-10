from json import loads
from pathlib import Path
from unittest import TestCase

from quarry.workspace import dispatch, open_store

ROOT = Path(__file__).resolve().parents[1] / 'samples'
CHANNEL = 'reader'
COHORT = 'latency-canary'


def sample(name):
    return loads((ROOT / (name + '.json')).read_text())


class Scenario(TestCase):
    def setUp(self):
        self.conn = self.enterContext(open_store(':memory:'))
        self.call('register-roster', sample('roster'))
        self.call('register-edition', sample('spring-index'))
        self.call('register-edition', sample('summer-index'))

    def call(self, action, body):
        return dispatch(self.conn, action, body)

    def receive(self, name):
        return self.call('receive', sample(name))

    def activate(self, edition='spring', expected=None, release=None):
        return self.call('activate', {'edition': edition, 'channel': CHANNEL, 'cohort': COHORT,
                                      'release': release or edition, 'expected': expected})

    def serve_spring(self):
        self.receive('spring-results')
        return self.activate()

    def search_request(self, **overrides):
        return {'channel': CHANNEL, 'query': 'atlas', 'scope': ['en', 'ja'], 'limit': 1, **overrides}
