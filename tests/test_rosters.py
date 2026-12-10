from support import COHORT, Scenario, sample


class TestRoster(Scenario):
    def test_snapshot_is_independent_of_input_order(self):
        payload = sample('roster')
        payload['locales'].reverse()
        payload['probes'].reverse()
        repeated = self.call('register-roster', payload)
        self.assertFalse(repeated['created'])
        actual = self.call('roster', {'cohort': COHORT})
        self.assertEqual(repeated['fingerprint'], actual['fingerprint'])
        self.assertEqual(actual['coverage_plan'], {'en': 2, 'ja': 2})

    def test_revision_cannot_replace_roster(self):
        payload = sample('roster')
        payload['probes'][0]['query'] = 'altered'
        with self.assertRaises(ValueError):
            self.call('register-roster', payload)
        original = self.call('assignments', {'cohort': COHORT, 'locale': 'en'})
        self.assertEqual([row['query'] for row in original['jobs']], ['atlas', 'atlas'])

    def test_off_scope_probe_is_rejected(self):
        payload = sample('roster')
        payload['probes'][0]['locale'] = 'fr'
        with self.assertRaises(ValueError):
            self.call('register-roster', payload)

    def test_duplicate_probe_key_is_rejected(self):
        payload = sample('roster')
        payload['probes'].append(payload['probes'][0])
        with self.assertRaises(ValueError):
            self.call('register-roster', payload)

    def test_roster_diff_keeps_identity_after_move(self):
        payload = sample('roster')
        payload['cohort'] = 'next'
        payload['probes'][0]['locale'] = 'ja'
        payload['probes'].pop()
        self.call('register-roster', payload)
        delta = self.call('roster-diff', {'left': COHORT, 'right': 'next'})
        self.assertEqual(delta['moved_probes'], [{'probe': 'e1', 'from': 'en', 'to': 'ja'}])
        self.assertEqual(delta['removed_probes'], ['j2'])
        self.assertEqual(delta['added_probes'], [])

    def test_inventory_retains_empty_declared_locale(self):
        payload = sample('roster')
        payload['cohort'] = 'next'
        payload['locales'].append('fr')
        self.call('register-roster', payload)
        self.assertEqual(self.call('targets', {'cohort': 'next'})['target_inventory']['fr'], [])
