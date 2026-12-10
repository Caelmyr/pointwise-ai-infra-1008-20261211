from itertools import permutations
from unittest import TestCase

from quarry.workspace import dispatch, open_store
from support import CHANNEL, COHORT, sample


class TestReceiptOrder(TestCase):
    def test_revision_order_does_not_change_report_or_diagnostics(self):
        batches = [
            [{'probe': 'e1', 'revision': 2, 'retrieved': ['other', 'doc-e1']},
             {'probe': 'j2', 'revision': 1, 'retrieved': ['doc-j2']}],
            [{'probe': 'e1', 'revision': 1, 'retrieved': []}],
            [{'probe': 'e2', 'revision': 1, 'retrieved': ['doc-e2']},
             {'probe': 'j1', 'revision': 1, 'retrieved': ['doc-j1']}],
        ]
        observations = []
        body = {'cohort': COHORT, 'edition': 'spring', 'depth': 1}
        for itinerary in permutations(batches):
            with open_store(':memory:') as conn:
                dispatch(conn, 'register-roster', sample('roster'))
                dispatch(conn, 'register-edition', sample('spring-index'))
                for step in itinerary:
                    dispatch(conn, 'receive', {'cohort': COHORT, 'edition': 'spring', 'receipts': step})
                measurements = dispatch(conn, 'report', body)
                diagnosis = dispatch(conn, 'investigate', body)
                observations.append((measurements, diagnosis))
        for report, diagnosis in observations:
            self.assertEqual((report, diagnosis), observations[0])
            self.assertEqual(report['aggregate']['matches'], 3)
            self.assertEqual(diagnosis['misses'], [{'probe': 'e1', 'locale': 'en', 'revision': 2}])
            self.assertEqual(diagnosis['awaiting'], [])

    def test_batches_do_not_cross_contaminate_cohorts(self):
        setup = sample('roster')
        neighbor = {**setup, 'cohort': 'control'}
        complete = sample('spring-results')
        unknown = {'cohort': 'control', 'edition': 'spring', 'receipts': []}
        with open_store(':memory:') as conn:
            dispatch(conn, 'register-roster', setup)
            dispatch(conn, 'register-roster', neighbor)
            dispatch(conn, 'register-edition', sample('spring-index'))
            dispatch(conn, 'receive', complete)
            dispatch(conn, 'receive', unknown)
            original = dispatch(conn, 'report', complete)
            isolated = dispatch(conn, 'report', unknown)
        self.assertNotEqual(original['fingerprint'], isolated['fingerprint'])
        self.assertEqual(original['aggregate']['matches'], 4)
        self.assertEqual(isolated['aggregate']['matches'], 0)


class TestSearchContinuity(TestCase):
    def test_four_one_item_pages_cover_index_exactly_once(self):
        with open_store(':memory:') as conn:
            dispatch(conn, 'register-roster', sample('roster'))
            dispatch(conn, 'register-edition', sample('spring-index'))
            dispatch(conn, 'receive', sample('spring-results'))
            dispatch(conn, 'activate', {'cohort': COHORT, 'edition': 'spring',
                                       'channel': CHANNEL, 'release': 'morning'})
            params = {'query': 'atlas', 'scope': ['ja', 'en'], 'channel': CHANNEL, 'limit': 1}
            first = dispatch(conn, 'search', params)
            pages = [first]
            issued = []
            for _ in range(3):
                issued.append(pages[-1]['next'])
                pages.append(dispatch(conn, 'resume', {'token': issued[-1]}))
            path = dispatch(conn, 'cursor-root', {'token': issued[-1]})
            self.assertEqual(path, {'token': issued[0], 'page_depth': 2, 'issued_release': 'morning'})
            self.assertIsNone(pages[3]['next'])
            self.assertEqual([page['items'][0]['key'] for page in pages], ['doc-e1', 'doc-e2', 'doc-j1', 'doc-j2'])
            self.assertTrue(all(page['release'] == 'morning' for page in pages))
            denied = dispatch(conn, 'cursor-check', {'token': issued[0], 'scope': ['en']})
            self.assertFalse(denied['matches_saved_search'])

    def test_catalogs_serve_index_state_independently(self):
        with open_store(':memory:') as conn:
            dispatch(conn, 'register-roster', sample('roster'))
            for edition in ('spring', 'summer'):
                suffix = 'results' if edition == 'spring' else 'full'
                dispatch(conn, 'register-edition', sample(f'{edition}-index'))
                dispatch(conn, 'receive', sample(f'{edition}-{suffix}'))
                dispatch(conn, 'activate', {'cohort': COHORT, 'edition': edition,
                                            'channel': edition, 'release': 'local'})
            query = {'scope': ['en'], 'query': 'atlas', 'limit': 5}
            spring = dispatch(conn, 'search', {**query, 'channel': 'spring'})
            summer = dispatch(conn, 'search', {**query, 'channel': 'summer'})
        self.assertEqual(spring['edition'], 'spring')
        self.assertEqual(summer['edition'], 'summer')
        self.assertEqual(spring['release'], summer['release'])
        self.assertEqual([row['key'] for row in spring['items']], [row['key'] for row in summer['items']])
        self.assertNotEqual([row['title'] for row in spring['items']], [row['title'] for row in summer['items']])
