from pathlib import Path
from tempfile import TemporaryDirectory

from quarry.workspace import dispatch, open_store
from support import CHANNEL, COHORT, Scenario, sample


class TestPages(Scenario):
    def setUp(self):
        super().setUp()
        self.serve_spring()

    def test_steady_catalog_resumes_in_order(self):
        first = self.call('search', self.search_request(limit=2))
        last = self.call('resume', {'token': first['next']})
        self.assertEqual([item['key'] for item in last['items']], ['doc-j1', 'doc-j2'])
        self.assertIsNone(last['next'])

    def test_continuation_rejects_scope_override(self):
        first = self.call('search', self.search_request())
        with self.assertRaises(ValueError):
            self.call('resume', {'token': first['next'], 'scope': ['ja']})
        state = self.call('cursor', {'token': first['next']})
        self.assertEqual(state['scope'], ['en', 'ja'])

    def test_repeated_request_reuses_child_token(self):
        first = self.call('search', self.search_request())
        action = {'token': first['next']}
        self.assertEqual(self.call('resume', action), self.call('resume', action))

    def test_revoking_parent_revokes_issued_descendants(self):
        first = self.call('search', self.search_request())['next']
        child = self.call('resume', {'token': first})['next']
        result = self.call('cursor-revoke', {'token': first})
        self.assertEqual(result, {'revoked': 2})
        with self.assertRaises(KeyError):
            self.call('resume', {'token': child})

    def test_restart_on_steady_catalog_retains_search_anchor(self):
        with TemporaryDirectory() as directory:
            filename = Path(directory) / 'catalog.sqlite'
            with open_store(filename) as first:
                for action, data in [('register-roster', 'roster'), ('register-edition', 'spring-index'),
                                     ('receive', 'spring-results')]:
                    dispatch(first, action, sample(data))
                dispatch(first, 'activate', {'channel': CHANNEL, 'edition': 'spring', 'release': 'r0', 'cohort': COHORT})
                token = dispatch(first, 'search', self.search_request())['next']
            with open_store(filename) as second:
                outcome = dispatch(second, 'resume', {'token': token})
                self.assertEqual(outcome['edition'], 'spring')
                self.assertEqual(outcome['items'][0]['key'], 'doc-e2')

    def test_cursor_lineage_keeps_original_search_bounds(self):
        root = self.call('search', self.search_request())['next']
        token = self.call('resume', {'token': root})['next']
        history = self.call('cursor-lineage', {'token': token})
        self.assertEqual([entry['token'] for entry in history['parents']], [root])
        self.assertFalse(history['truncated'])
        audited = self.call('cursor-audit', {'channel': CHANNEL, 'release': 'spring'})
        self.assertEqual(audited['roots_open'], 1)
        self.assertEqual(audited['children_open'], 1)

    def test_repeat_revoke_is_idempotent(self):
        first = self.call('search', self.search_request())['next']
        child = self.call('resume', {'token': first})['next']
        self.assertEqual(self.call('cursor-revoke', {'token': child}), {'revoked': 1})
        self.assertEqual(self.call('cursor-revoke', {'token': child}), {'revoked': 0})
        audit = self.call('cursor-audit', {'channel': CHANNEL, 'release': 'spring'})
        self.assertEqual(audit['roots_open'], 1)
        self.assertEqual(audit['children_revoked'], 1)

    def test_no_match_does_not_issue_a_token(self):
        value = self.call('search', self.search_request(query='not-indexed'))
        self.assertEqual(value['items'], [])
        self.assertFalse(value['more'])
        self.assertIsNone(value['next'])
        audit = self.call('cursor-audit', {'channel': CHANNEL, 'release': 'spring'})
        self.assertEqual(audit['roots_open'], 0)
