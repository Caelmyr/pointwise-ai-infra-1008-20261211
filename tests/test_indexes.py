from support import Scenario, sample


class TestEdition(Scenario):
    def test_canonical_seal_is_order_independent(self):
        payload = sample('summer-index')
        initial = self.call('register-edition', payload)
        payload['documents'].reverse()
        self.assertEqual(self.call('register-edition', payload)['digest'], initial['digest'])
        self.assertFalse(initial['created'])

    def test_existing_identifiers_reject_overwrite(self):
        payload = sample('spring-index')
        payload['documents'][0]['title'] = 'A conflicting title'
        with self.assertRaises(ValueError):
            self.call('register-edition', payload)

    def test_nonempty_inventory_outline(self):
        details = self.call('inventory', {'edition': 'spring'})
        self.assertEqual(details['locale_sizes'], {'en': 2, 'ja': 2})
        self.assertEqual(details['documents'], 4)

    def test_inventory_cursor_has_no_duplicate_at_page_boundary(self):
        query = {'edition': 'spring', 'locale': 'ja', 'limit': 1}
        first = self.call('inventory-page', query)
        self.assertEqual(first['keys'][0]['key'], 'doc-j1')
        self.assertEqual(first['after'], 'doc-j1')
        second = self.call('inventory-page', {**query, 'after': first['after']})
        self.assertEqual(second['keys'][0]['key'], 'doc-j2')
        self.assertIsNone(second['after'])

    def test_delta_does_not_count_title_change_as_new_document(self):
        value = self.call('inventory-delta', {'left': 'spring', 'right': 'summer'})
        self.assertEqual(value['new'], [])
        self.assertEqual(value['retired'], [])
        self.assertEqual([entry['key'] for entry in value['changed']], ['doc-e1', 'doc-e2', 'doc-j1', 'doc-j2'])

    def test_target_presence_reveals_missing_key(self):
        value = self.call('target-presence', {'edition': 'summer', 'targets': ['outside', 'doc-e1', 'doc-e1']})
        self.assertEqual(value['targets'], [{'key': 'doc-e1', 'found': True, 'locale': 'en'},
                                            {'key': 'outside', 'found': False, 'locale': None}])
