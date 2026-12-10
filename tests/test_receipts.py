from support import COHORT, Scenario, sample


class TestReceipt(Scenario):
    def trace(self, probe):
        return self.call('receipt-trace', {'cohort': COHORT, 'edition': 'summer', 'probe': probe})

    def test_replay_counts_repeats_without_duplicate_evidence(self):
        original = self.receive('summer-full')
        duplicate = self.receive('summer-full')
        self.assertEqual(original['inserted'], 4)
        self.assertEqual(duplicate['inserted'], 0)
        self.assertEqual(duplicate['repeated'], 4)
        self.assertEqual(len(self.trace('e1')['history']), 1)

    def test_late_prior_revision_cannot_replace_head(self):
        source = sample('summer-revised')
        source['receipts'].reverse()
        self.call('receive', source)
        latest = self.trace('j1')
        self.assertEqual(latest['head'], 2)
        self.assertEqual([row['revision'] for row in latest['history']], [2, 1])

    def test_conflicting_revision_rolls_back_batch_prefix(self):
        self.receive('summer-revised')
        body = sample('summer-revised')
        body['receipts'] = [{'probe': 'j2', 'revision': 1, 'retrieved': []},
                            {'probe': 'j1', 'revision': 2, 'retrieved': []}]
        with self.assertRaises(ValueError):
            self.call('receive', body)
        with self.assertRaises(KeyError):
            self.trace('j2')

    def test_progress_distinguishes_expected_from_off_roster(self):
        body = sample('summer-revised')
        body['receipts'].append({'probe': 'outlier', 'revision': 1, 'retrieved': []})
        self.assertEqual(self.call('receive', body)['off_roster'], ['outlier'])
        data = self.call('receipt-progress', {'cohort': COHORT, 'edition': 'summer'})
        self.assertEqual(data['outstanding'], ['j2'])
        self.assertEqual(data['off_roster'], [{'probe': 'outlier', 'revisions': 1}])
        self.assertEqual(data['by_locale'][1], {'locale': 'ja', 'expected': 2, 'observed': 1, 'older_revisions': 1})

    def test_invalid_rank_list_does_not_write(self):
        body = sample('summer-full')
        body['receipts'][-1]['retrieved'] = ['same', 'same']
        with self.assertRaises(ValueError):
            self.call('receive', body)
        with self.assertRaises(KeyError):
            self.trace('e1')

    def test_impact_reports_order_and_removed_documents(self):
        body = sample('summer-full')
        body['receipts'] = [{'probe': 'j2', 'revision': 1, 'retrieved': ['a', 'b', 'c']},
                            {'probe': 'j2', 'revision': 2, 'retrieved': ['c', 'x']}]
        self.call('receive', body)
        delta = self.call('revision-impact', {'cohort': COHORT, 'edition': 'summer', 'probe': 'j2'})
        self.assertEqual(delta['removed'], ['a', 'b'])
        self.assertEqual(delta['introduced'], ['x'])
        self.assertEqual(delta['moved'], [{'key': 'c', 'from': 3, 'to': 1}])
