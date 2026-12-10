from support import CHANNEL, COHORT, Scenario


class TestCatalog(Scenario):
    def test_complete_evidence_activates_and_seals(self):
        result = self.serve_spring()
        self.assertEqual(result['action'], 'activated')
        self.assertEqual(result['scope'], ['en', 'ja'])
        self.assertEqual(result['edition'], 'spring')
        self.assertEqual(len(result['report_digest']), 64)
        repeated = self.activate()
        self.assertEqual(repeated['action'], 'existing')
        self.assertEqual(repeated['report_digest'], result['report_digest'])

    def test_compare_and_swap_detects_intervening_release(self):
        self.serve_spring()
        self.receive('summer-full')
        with self.assertRaises(ValueError):
            self.activate(edition='summer')
        timeline = self.call('timeline', {'channel': CHANNEL})
        self.assertEqual(timeline['active'], 'spring')
        self.assertEqual(len(timeline['releases']), 1)

    def test_empty_candidate_is_held(self):
        self.serve_spring()
        rejected = self.activate(edition='summer', expected='spring')
        self.assertEqual(rejected['active'], 'spring')
        self.assertEqual(rejected['blocked'], ['en', 'ja'])

    def test_restore_can_reuse_existing_seal(self):
        first = self.serve_spring()
        self.receive('summer-full')
        self.activate(edition='summer', expected='spring')
        restored = self.call('restore', {'channel': CHANNEL, 'release': 'spring', 'expected': 'summer'})
        self.assertEqual(restored['previous'], 'summer')
        self.assertEqual(restored['report_digest'], first['report_digest'])
        self.assertEqual(self.call('catalog-inventory', {'channel': CHANNEL})['release'], 'spring')

    def test_channel_local_release_identity(self):
        self.serve_spring()
        history = self.call('timeline', {'channel': 'unpublished'})
        self.assertIsNone(history['active'])
        self.assertEqual(history['releases'], [])
        with self.assertRaises(KeyError):
            self.call('release', {'channel': 'unpublished', 'release': 'spring'})

    def test_served_inventory_and_report_locale_are_distinct(self):
        self.serve_spring()
        self.call('register-edition', {'edition': 'en-only', 'documents': [
            {'key': 'doc-e1', 'locale': 'en', 'title': 'Atlas', 'body': ''}]})
        self.call('receive', {'edition': 'en-only', 'cohort': COHORT, 'receipts': [
            {'probe': key, 'revision': 1, 'retrieved': [f'doc-{key}']} for key in ('e1', 'e2', 'j1', 'j2')]})
        rejected = self.activate(edition='en-only', expected='spring')
        self.assertEqual(rejected['blocked'], ['ja'])

    def test_restore_rejects_release_from_other_channel(self):
        self.serve_spring()
        self.receive('summer-full')
        self.call('activate', {'cohort': COHORT, 'edition': 'summer', 'channel': 'other', 'release': 'other-live'})
        with self.assertRaises(KeyError):
            self.call('restore', {'channel': CHANNEL, 'release': 'other-live', 'expected': 'spring'})
        self.assertEqual(self.call('timeline', {'channel': CHANNEL})['active'], 'spring')
        self.assertEqual(self.call('timeline', {'channel': 'other'})['active'], 'other-live')
