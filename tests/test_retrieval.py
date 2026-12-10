from support import CHANNEL, COHORT, Scenario


class TestRetrieval(Scenario):
    def setUp(self):
        super().setUp()
        self.serve_spring()

    def test_lexical_results_tie_break_stably(self):
        found = self.call('preview', self.search_request(limit=3))
        self.assertEqual(found['status'], 'ok')
        self.assertTrue(found['more'])
        self.assertEqual([item['key'] for item in found['items']], ['doc-e1', 'doc-e2', 'doc-j1'])

    def test_queries_outside_catalog_scope_do_not_leak_partial_hits(self):
        found = self.call('preview', self.search_request(scope=['en', 'fr']))
        self.assertEqual(found['status'], 'scope_unavailable')
        self.assertEqual(found['available_scope'], ['en', 'ja'])
        self.assertEqual(found['items'], [])

    def test_unicode_query_is_normalized_before_matching(self):
        found = self.call('preview', self.search_request(query='ＡＴＬＡＳ', scope=['ja']))
        self.assertEqual(found['items'][0]['key'], 'doc-j1')

    def test_snippet_offsets_refer_to_display_text(self):
        value = self.call('excerpt', {**self.search_request(), 'key': 'doc-e2', 'width': 10})
        snippet = value['body_excerpt']
        span = snippet['matches'][0]
        self.assertEqual(snippet['value'][span['start']:span['end']], 'Atlas')

    def test_diagnostic_respects_probe_locale(self):
        value = self.call('audit-probe', {'cohort': COHORT, 'probe': 'j2', 'channel': CHANNEL})
        self.assertEqual(value['scope'], ['ja'])
        self.assertEqual(value['matched_rank'], 2)

    def test_link_check_distinguishes_scope_from_absence(self):
        links = self.call('check-links', {**self.search_request(scope=['en']),
                                           'keys': ['doc-e1', 'doc-j1', 'nobody']})['links']
        self.assertEqual([entry['status'] for entry in links], ['available', 'outside_scope', 'missing'])
