from support import COHORT, Scenario, sample


class TestScoring(Scenario):
    def report(self, **extra):
        return self.call('report', {'cohort': COHORT, 'edition': 'summer', **extra})

    def test_empty_report_keeps_explicit_unknowns(self):
        report = self.report()
        self.assertIsNone(report['aggregate']['mean_reciprocal_rank'])
        for row in report['locales']:
            self.assertIsNone(row['hit_rate'])
            self.assertEqual(row['scheduled'], 2)

    def test_results_at_cutoff_and_fraction_are_exact(self):
        body = sample('summer-full')
        body['receipts'][0]['retrieved'].insert(0, 'first-miss')
        self.call('receive', body)
        self.assertEqual(self.report(depth=1)['locales'][0]['hit_rate'], '1/2')
        deeper = self.report(depth=2, floor='1')
        self.assertEqual(deeper['locales'][0]['status'], 'pass')
        self.assertEqual(deeper['aggregate']['mean_reciprocal_rank'], '7/8')

    def test_retrieved_miss_and_missing_are_distinguishable(self):
        body = sample('summer-revised')
        body['receipts'][0]['retrieved'] = []
        self.call('receive', body)
        diagnostic = self.call('investigate', {'cohort': COHORT, 'edition': 'summer'})
        self.assertEqual(diagnostic['misses'], [{'locale': 'en', 'probe': 'e1', 'revision': 1}])
        self.assertEqual(diagnostic['awaiting'], ['j2'])

    def test_off_roster_receipt_cannot_set_numerator(self):
        body = sample('summer-full')
        body['receipts'].append({'probe': 'extra', 'revision': 1, 'retrieved': ['doc-e1']})
        self.call('receive', body)
        value = self.report()
        self.assertEqual(value['off_roster'], 1)
        self.assertEqual(value['aggregate']['matches'], 4)

    def test_paired_report_groups_only_joined_probes(self):
        self.receive('spring-results')
        self.receive('summer-revised')
        difference = self.call('paired-report', {'cohort': COHORT, 'edition': 'spring', 'against': 'summer'})
        self.assertEqual(difference['paired_changes']['ja'], {'both': 1, 'gain': 0, 'loss': 0, 'same': 1, 'unpaired': 1})

    def test_invalid_floor_rejected_before_result(self):
        for limit in ('9/8', '0', '1/0', 0.75):
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                self.report(floor=limit)

    def test_trace_shows_revision_separately_from_no_hit(self):
        update = sample('summer-revised')
        update['receipts'][-1]['retrieved'] = []
        self.call('receive', update)
        result = self.call('probe-outcomes', {'cohort': COHORT, 'edition': 'summer', 'locale': 'ja'})
        self.assertEqual(result['trace'], [
            {'probe': 'j1', 'locale': 'ja', 'rank': None, 'revision': 2},
            {'probe': 'j2', 'locale': 'ja', 'rank': None, 'revision': None},
        ])
