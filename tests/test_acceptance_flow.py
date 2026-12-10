"""回归：探针验收界限 -> 日目录实际发布范围 -> 重启后翻页钉住原始发布。

覆盖任务要求的三条主线：
1. ``report`` 按冻结清单给出每片区 scheduled/observed/unobserved/hits、
   缺回执全不命中/全命中的界限，以及 committed/unproven/impossible/empty
   四种明确状态，且结论与导入顺序、批次无关。
2. ``activate`` 默认 ``safe`` 策略只发布“证据保证且索引确实提供”的片区范围；
   部分范围发布时查询对超范围给出 ``scope_unavailable``；``full`` 策略保留
   全范围严格门禁；没有安全范围时保留当前可用目录。
3. 换版后新搜索读到新代，旧凭证 ``resume`` 仍按原始发布记录继续原查询，
   保留范围与排序进度；跨连接（模拟重启）后依然成立。
"""
import json
import threading
from http.server import ThreadingHTTPServer
from itertools import permutations
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from urllib.request import Request, urlopen

from quarry.transport import handler_for
from quarry.workspace import dispatch, open_store
from support import CHANNEL, COHORT, sample


def bootstrap(conn, *editions):
    dispatch(conn, 'register-roster', sample('roster'))
    for name in editions or ('spring-index', 'summer-index'):
        dispatch(conn, 'register-edition', sample(name))


def report_for(conn, edition='summer', **extra):
    body = {'cohort': COHORT, 'edition': edition, **extra}
    return dispatch(conn, 'report', body)


def locale_map(report):
    return {row['locale']: row for row in report['locales']}


class TestBoundedLocaleReport(TestCase):
    def test_full_stream_commits_both_locales(self):
        with open_store(':memory:') as conn:
            bootstrap(conn)
            dispatch(conn, 'receive', sample('summer-full'))
            report = report_for(conn)
        en, ja = (locale_map(report)['en'], locale_map(report)['ja'])
        for row in (en, ja):
            self.assertEqual(row['scheduled'], 2)
            self.assertEqual(row['observed'], 2)
            self.assertEqual(row['unobserved'], 0)
            self.assertEqual(row['hits'], 2)
            self.assertEqual(row['misses'], 0)
            self.assertEqual(row['hit_rate'], '1')
            self.assertEqual(row['status'], 'pass')  # legacy observed-only signal
            self.assertEqual(row['commit_status'], 'committed')
            self.assertTrue(row['committable'])
            self.assertEqual(row['lower_rate'], '1')
            self.assertEqual(row['upper_rate'], '1')
            self.assertEqual(row['bounds']['missing_all_miss'], {'hits': 2, 'rate': '1'})
            self.assertEqual(row['bounds']['missing_all_hit'], {'hits': 2, 'rate': '1'})
        self.assertEqual(report['acceptance']['committable_locales'], ['en', 'ja'])
        self.assertEqual(report['aggregate']['matches'], 4)

    def test_revised_stream_replaces_j2_with_newer_j1_revision(self):
        with open_store(':memory:') as conn:
            bootstrap(conn)
            dispatch(conn, 'receive', sample('summer-revised'))
            report = report_for(conn)
            outcomes = dispatch(conn, 'probe-outcomes',
                               {'cohort': COHORT, 'edition': 'summer', 'locale': 'ja'})
        en, ja = locale_map(report)['en'], locale_map(report)['ja']
        self.assertEqual(en['commit_status'], 'committed')
        self.assertEqual(en['hits'], 2)
        # j1 is adopted at its highest revision (r2) and hits; j2 has no receipt.
        self.assertEqual(ja['scheduled'], 2)
        self.assertEqual(ja['observed'], 1)
        self.assertEqual(ja['unobserved'], 1)
        self.assertEqual(ja['hits'], 1)
        self.assertEqual(ja['misses'], 0)
        # The legacy observed-only rate still looks perfect (1/1) ...
        self.assertEqual(ja['hit_rate'], '1')
        self.assertEqual(ja['status'], 'pass')
        # ... but the checklist-bounded verdict is only "not yet proven".
        self.assertEqual(ja['commit_status'], 'unproven')
        self.assertFalse(ja['committable'])
        self.assertEqual(ja['lower_rate'], '1/2')   # j2 assumed miss
        self.assertEqual(ja['upper_rate'], '1')     # j2 assumed hit
        self.assertEqual(ja['bounds']['missing_all_miss'], {'hits': 1, 'rate': '1/2'})
        self.assertEqual(ja['bounds']['missing_all_hit'], {'hits': 2, 'rate': '1'})
        self.assertEqual(report['acceptance']['committable_locales'], ['en'])
        self.assertEqual(report['acceptance']['commit_status'],
                         {'en': 'committed', 'ja': 'unproven'})
        # Head-level aggregate counts three distinct observed probes, while the
        # four receipt rows themselves were all successful revisions.
        self.assertEqual(report['aggregate']['receipts_used'], 3)
        self.assertEqual(report['aggregate']['matches'], 3)
        self.assertEqual(outcomes['trace'], [
            {'probe': 'j1', 'locale': 'ja', 'rank': 1, 'revision': 2},
            {'probe': 'j2', 'locale': 'ja', 'rank': None, 'revision': None},
        ])

    def test_report_and_activation_conclusion_are_order_batch_invariant(self):
        rows = sample('summer-revised')['receipts']
        itineraries = [
            [rows],                                   # one batch, file order
            [list(reversed(rows))],                   # one batch, reversed
            [[row] for row in rows],                  # singleton batches, file order
            [[row] for row in reversed(rows)],        # singleton batches, reversed
            [rows[:2], rows[2:]],                     # two batches
            [rows[3:], rows[:3]],                     # out-of-order batches
        ]
        itineraries += [[list(perm)] for perm in list(permutations(rows))[::3]]

        canonical = None
        for itinerary in itineraries:
            with open_store(':memory:') as conn:
                bootstrap(conn, 'summer-index')
                for batch in itinerary:
                    dispatch(conn, 'receive',
                             {'cohort': COHORT, 'edition': 'summer', 'receipts': batch})
                report = report_for(conn)
                activation = dispatch(conn, 'activate', {
                    'cohort': COHORT, 'edition': 'summer', 'channel': CHANNEL,
                    'release': 'summer-day'})
            conclusion = (
                report,
                activation['action'],
                activation['scope'],
                activation['blocked'],
                activation['report_digest'],
                [(d['locale'], d['publish'], d['reasons'])
                 for d in activation['locale_decisions']],
            )
            if canonical is None:
                canonical = conclusion
            else:
                self.assertEqual(conclusion, canonical)
        self.assertEqual(canonical[1], 'activated')
        self.assertEqual(canonical[2], ['en'])
        self.assertEqual(canonical[3], ['ja'])

    def test_empty_roster_locale_keeps_explicit_empty_state(self):
        roster = sample('roster')
        roster = {**roster, 'cohort': 'empty-locale', 'locales': ['en', 'ja', 'fr']}
        receipts = {**sample('summer-full'), 'cohort': 'empty-locale'}
        with open_store(':memory:') as conn:
            dispatch(conn, 'register-roster', roster)
            dispatch(conn, 'register-edition', sample('summer-index'))
            dispatch(conn, 'receive', receipts)
            report = dispatch(conn, 'report',
                             {'cohort': 'empty-locale', 'edition': 'summer'})
            fr = locale_map(report)['fr']
            activate_safe = dispatch(conn, 'activate', {
                'cohort': 'empty-locale', 'edition': 'summer', 'channel': 'reader',
                'release': 'safe-day'})
            activate_full = dispatch(conn, 'activate', {
                'cohort': 'empty-locale', 'edition': 'summer', 'channel': 'strict',
                'release': 'full-day', 'policy': 'full'})
        self.assertEqual(fr['scheduled'], 0)
        self.assertEqual(fr['observed'], 0)
        self.assertEqual(fr['unobserved'], 0)
        self.assertEqual(fr['hits'], 0)
        self.assertIsNone(fr['hit_rate'])
        self.assertEqual(fr['status'], 'empty')
        self.assertEqual(fr['commit_status'], 'empty')
        self.assertFalse(fr['committable'])
        self.assertIsNone(fr['lower_rate'])
        self.assertIsNone(fr['upper_rate'])
        self.assertEqual(fr['bounds']['missing_all_miss'], {'hits': 0, 'rate': None})
        # Safe default simply does not promise the checklist-empty locale.
        self.assertEqual(activate_safe['action'], 'activated')
        self.assertEqual(activate_safe['scope'], ['en', 'ja'])
        self.assertEqual(activate_safe['blocked'], ['fr'])
        # Strict full scope treats the empty declared locale as uncovered.
        self.assertEqual(activate_full['action'], 'held')
        self.assertEqual(activate_full['blocked'], ['fr'])
        self.assertEqual(activate_full['reason'], 'full_scope_not_covered')

    def _verdict(self, receipts, floor='3/4'):
        with open_store(':memory:') as conn:
            probes = [{'key': f'p{i}', 'locale': 'en', 'query': 'atlas',
                       'targets': [f'd{i}']} for i in range(1, 5)]
            documents = [{'key': f'd{i}', 'locale': 'en', 'title': f'Atlas {i}',
                          'body': 'atlas'} for i in range(1, 5)]
            dispatch(conn, 'register-roster',
                     {'cohort': 'bounds', 'locales': ['en'], 'probes': probes})
            dispatch(conn, 'register-edition',
                     {'edition': 'bounds-index', 'documents': documents})
            if receipts is not None:
                dispatch(conn, 'receive',
                         {'cohort': 'bounds', 'edition': 'bounds-index', 'receipts': receipts})
            report = dispatch(conn, 'report',
                             {'cohort': 'bounds', 'edition': 'bounds-index', 'floor': floor})
            return report['locales'][0]

    def test_impossible_when_even_all_missing_hits_cannot_reach_floor(self):
        verdict = self._verdict([
            {'probe': 'p1', 'revision': 1, 'retrieved': []},
            {'probe': 'p2', 'revision': 1, 'retrieved': ['unrelated']},
        ])
        self.assertEqual((verdict['scheduled'], verdict['observed'],
                          verdict['unobserved'], verdict['hits']), (4, 2, 2, 0))
        self.assertEqual(verdict['upper_rate'], '1/2')
        self.assertEqual(verdict['commit_status'], 'impossible')

    def test_unproven_sits_between_bounds(self):
        verdict = self._verdict([
            {'probe': 'p1', 'revision': 1, 'retrieved': ['d1']},
        ])
        self.assertEqual((verdict['observed'], verdict['unobserved'], verdict['hits']),
                         (1, 3, 1))
        self.assertEqual(verdict['lower_rate'], '1/4')
        self.assertEqual(verdict['upper_rate'], '1')
        self.assertEqual(verdict['commit_status'], 'unproven')

    def test_floor_equality_is_committed_from_evidence_alone(self):
        verdict = self._verdict([
            {'probe': 'p1', 'revision': 1, 'retrieved': ['d1']},
            {'probe': 'p2', 'revision': 1, 'retrieved': ['d2']},
            {'probe': 'p3', 'revision': 1, 'retrieved': ['d3']},
        ])
        # 3/4 guaranteed even if the one missing probe misses.
        self.assertEqual(verdict['lower_rate'], '3/4')
        self.assertEqual(verdict['commit_status'], 'committed')
        # Under a unanimous floor the same evidence is only unproven.
        strict = self._verdict([
            {'probe': 'p1', 'revision': 1, 'retrieved': ['d1']},
            {'probe': 'p2', 'revision': 1, 'retrieved': ['d2']},
            {'probe': 'p3', 'revision': 1, 'retrieved': ['d3']},
        ], floor='1')
        self.assertEqual(strict['lower_rate'], '3/4')
        self.assertEqual(strict['upper_rate'], '1')
        self.assertEqual(strict['commit_status'], 'unproven')

    def test_off_roster_and_old_revisions_cannot_fill_probes(self):
        with open_store(':memory:') as conn:
            bootstrap(conn)
            # j2 gets only an off-roster receipt; j1 gets r1 then a newer r2.
            dispatch(conn, 'receive', {'cohort': COHORT, 'edition': 'summer', 'receipts': [
                {'probe': 'ghost', 'revision': 1, 'retrieved': ['doc-j2']},
                {'probe': 'j1', 'revision': 1, 'retrieved': ['doc-j1']},
                {'probe': 'j1', 'revision': 2, 'retrieved': ['doc-j1']},
            ]})
            report = report_for(conn)
        ja = locale_map(report)['ja']
        self.assertEqual(ja['observed'], 1)      # only j1 counts
        self.assertEqual(ja['unobserved'], 1)    # j2 still missing
        self.assertEqual(ja['commit_status'], 'unproven')
        self.assertEqual(report['off_roster'], 1)  # the ghost head


class TestPublishedScope(TestCase):
    def setUp(self):
        self.conn = self.enterContext(open_store(':memory:'))
        bootstrap(self.conn)
        dispatch(self.conn, 'receive', sample('spring-results'))
        self.spring = dispatch(self.conn, 'activate', {
            'cohort': COHORT, 'edition': 'spring', 'channel': CHANNEL,
            'release': 'spring-day'})

    def call(self, action, body):
        return dispatch(self.conn, action, body)

    def search(self, scope, limit=5, query='atlas'):
        return self.call('search', {'channel': CHANNEL, 'query': query,
                                    'scope': scope, 'limit': limit})

    def test_full_candidate_publishes_full_scope(self):
        self.call('receive', sample('summer-full'))
        act = self.call('activate', {'cohort': COHORT, 'edition': 'summer',
                                     'channel': CHANNEL, 'release': 'summer-day',
                                     'expected': 'spring-day'})
        self.assertEqual(act['action'], 'activated')
        self.assertEqual(act['policy'], 'safe')
        self.assertEqual(act['scope'], ['en', 'ja'])
        self.assertEqual(act['blocked'], [])
        self.assertIsNone(act['cost'])
        en = self.search(['en'])
        self.assertEqual((en['status'], en['release'], en['edition']),
                         ('ok', 'summer-day', 'summer'))
        self.assertEqual([i['key'] for i in en['items']], ['doc-e1', 'doc-e2'])
        self.assertTrue(all(i['title'].startswith('Atlas summer') for i in en['items']))
        bilingual = self.search(['en', 'ja'])
        self.assertEqual(bilingual['status'], 'ok')
        self.assertEqual(bilingual['edition'], 'summer')
        self.assertEqual([i['key'] for i in bilingual['items']],
                         ['doc-e1', 'doc-e2', 'doc-j1', 'doc-j2'])

    def test_revised_candidate_defaults_to_committed_scope_with_visible_cost(self):
        self.call('receive', sample('summer-revised'))
        act = self.call('activate', {'cohort': COHORT, 'edition': 'summer',
                                     'channel': CHANNEL, 'release': 'summer-day',
                                     'expected': 'spring-day'})
        self.assertEqual(act['action'], 'activated')
        self.assertEqual(act['scope'], ['en'])
        self.assertEqual(act['blocked'], ['ja'])
        self.assertEqual(act['excluded'][0]['locale'], 'ja')
        self.assertEqual(act['excluded'][0]['reasons'], ['unproven'])
        self.assertEqual(act['cost']['kind'], 'scope_contraction')
        self.assertEqual(act['cost']['previous_release'], 'spring-day')
        self.assertEqual(act['cost']['previous_scope'], ['en', 'ja'])
        self.assertEqual(act['cost']['published_scope'], ['en'])
        self.assertEqual(act['cost']['dropped_locales'], ['ja'])

        en = self.search(['en'])
        self.assertEqual((en['status'], en['release'], en['edition'], en['scope']),
                         ('ok', 'summer-day', 'summer', ['en']))
        self.assertEqual([i['key'] for i in en['items']], ['doc-e1', 'doc-e2'])
        self.assertEqual(en['items'][0]['title'], 'Atlas summer e1')

        bilingual = self.search(['en', 'ja'])
        self.assertEqual(bilingual['status'], 'scope_unavailable')
        self.assertEqual(bilingual['release'], 'summer-day')
        self.assertEqual(bilingual['edition'], 'summer')
        self.assertEqual(bilingual['requested_scope'], ['en', 'ja'])
        self.assertEqual(bilingual['available_scope'], ['en'])
        self.assertEqual(bilingual['items'], [])
        self.assertFalse(bilingual['more'])

        ja_only = self.search(['ja'])
        self.assertEqual(ja_only['status'], 'scope_unavailable')
        self.assertEqual(ja_only['available_scope'], ['en'])

        timeline = self.call('timeline', {'channel': CHANNEL})
        self.assertEqual(timeline['active'], 'summer-day')
        self.assertEqual([(r['release'], r['edition'], r['scope'])
                          for r in timeline['releases']],
                         [('spring-day', 'spring', ['en', 'ja']),
                          ('summer-day', 'summer', ['en'])])

        # History recovery restores full multilingual coverage.
        restored = self.call('restore', {'channel': CHANNEL, 'release': 'spring-day',
                                         'expected': 'summer-day'})
        self.assertEqual(restored['action'], 'restored')
        self.assertEqual((restored['edition'], restored['scope']),
                         ('spring', ['en', 'ja']))
        bilingual = self.search(['en', 'ja'])
        self.assertEqual((bilingual['status'], bilingual['edition']), ('ok', 'spring'))
        self.assertEqual([i['title'] for i in bilingual['items']],
                         ['Atlas spring e1', 'Atlas spring e2',
                          'Atlas spring j1', 'Atlas spring j2'])

    def test_partial_activation_replay_is_idempotent(self):
        self.call('receive', sample('summer-revised'))
        body = {'cohort': COHORT, 'edition': 'summer', 'channel': CHANNEL,
                'release': 'summer-day', 'expected': 'spring-day'}
        first = self.call('activate', body)
        second = self.call('activate', body)
        self.assertEqual(first['action'], 'activated')
        self.assertEqual(second['action'], 'existing')
        self.assertEqual(second['scope'], ['en'])
        self.assertEqual(second['report_digest'], first['report_digest'])

    def test_late_evidence_expands_partial_release_back_to_full_scope(self):
        self.call('receive', sample('summer-revised'))
        partial = self.call('activate', {'cohort': COHORT, 'edition': 'summer',
                                         'channel': CHANNEL, 'release': 'summer-en',
                                         'expected': 'spring-day'})
        self.assertEqual(partial['scope'], ['en'])
        # The missing j2 check arrives later (a normal, in-roster receipt).
        self.call('receive', {'cohort': COHORT, 'edition': 'summer', 'receipts': [
            {'probe': 'j2', 'revision': 1, 'retrieved': ['doc-j2']}]})
        report = report_for(self.conn)
        self.assertEqual(locale_map(report)['ja']['commit_status'], 'committed')
        full = self.call('activate', {'cohort': COHORT, 'edition': 'summer',
                                      'channel': CHANNEL, 'release': 'summer-full-day',
                                      'expected': 'summer-en'})
        self.assertEqual(full['action'], 'activated')
        self.assertEqual(full['scope'], ['en', 'ja'])
        self.assertIsNone(full['cost'])  # expansion, no contraction
        bilingual = self.search(['en', 'ja'])
        self.assertEqual((bilingual['status'], bilingual['release'], bilingual['edition']),
                         ('ok', 'summer-full-day', 'summer'))
        self.assertEqual([i['key'] for i in bilingual['items']],
                         ['doc-e1', 'doc-e2', 'doc-j1', 'doc-j2'])

    def test_strict_policy_holds_partial_candidate_and_keeps_catalog(self):
        self.call('receive', sample('summer-revised'))
        held = self.call('activate', {'cohort': COHORT, 'edition': 'summer',
                                      'channel': CHANNEL, 'release': 'summer-day',
                                      'expected': 'spring-day', 'policy': 'full'})
        self.assertEqual(held['action'], 'held')
        self.assertEqual(held['active'], 'spring-day')
        self.assertEqual(held['reason'], 'full_scope_not_covered')
        self.assertEqual(held['blocked'], ['ja'])
        self.assertEqual(held['safe_scope'], ['en'])
        timeline = self.call('timeline', {'channel': CHANNEL})
        self.assertEqual(timeline['active'], 'spring-day')
        self.assertEqual([r['release'] for r in timeline['releases']], ['spring-day'])
        bilingual = self.search(['en', 'ja'])
        self.assertEqual((bilingual['status'], bilingual['edition']), ('ok', 'spring'))

    def test_no_safe_scope_keeps_the_usable_catalog(self):
        # No summer receipts at all: every locale is unproven.
        held = self.call('activate', {'cohort': COHORT, 'edition': 'summer',
                                      'channel': CHANNEL, 'release': 'summer-day',
                                      'expected': 'spring-day'})
        self.assertEqual(held['action'], 'held')
        self.assertEqual(held['active'], 'spring-day')
        self.assertEqual(held['reason'], 'no_safe_candidate_scope')
        self.assertEqual(held['blocked'], ['en', 'ja'])
        self.assertEqual({d['locale']: d['reasons'] for d in held['blocked_details']},
                         {'en': ['unproven'], 'ja': ['unproven']})
        bilingual = self.search(['en', 'ja'])
        self.assertEqual((bilingual['status'], bilingual['release'], bilingual['edition']),
                         ('ok', 'spring-day', 'spring'))

    def test_index_absence_excludes_locale_from_published_scope(self):
        self.call('register-edition', {'edition': 'en-only', 'documents': [
            {'key': 'doc-e1', 'locale': 'en', 'title': 'Atlas only e1', 'body': 'atlas'}]})
        self.call('receive', {'edition': 'en-only', 'cohort': COHORT, 'receipts': [
            {'probe': key, 'revision': 1, 'retrieved': [f'doc-{key}']}
            for key in ('e1', 'e2', 'j1', 'j2')]})
        act = self.call('activate', {'cohort': COHORT, 'edition': 'en-only',
                                     'channel': CHANNEL, 'release': 'en-only-day',
                                     'expected': 'spring-day'})
        # Receipt evidence claims every locale, but the sealed index only has en.
        self.assertEqual(act['action'], 'activated')
        self.assertEqual(act['scope'], ['en'])
        ja = next(d for d in act['locale_decisions'] if d['locale'] == 'ja')
        self.assertEqual(ja['reasons'], ['absent_from_index'])
        self.assertEqual(ja['indexed_documents'], 0)
        en = self.search(['en'])
        self.assertEqual((en['edition'], [i['key'] for i in en['items']]),
                         ('en-only', ['doc-e1']))
        self.assertEqual(self.search(['en', 'ja'])['status'], 'scope_unavailable')

    def test_strict_policy_blocks_when_index_lacks_locale(self):
        self.call('register-edition', {'edition': 'en-only', 'documents': [
            {'key': 'doc-e1', 'locale': 'en', 'title': 'Atlas only e1', 'body': 'atlas'}]})
        self.call('receive', {'edition': 'en-only', 'cohort': COHORT, 'receipts': [
            {'probe': key, 'revision': 1, 'retrieved': [f'doc-{key}']}
            for key in ('e1', 'e2', 'j1', 'j2')]})
        held = self.call('activate', {'cohort': COHORT, 'edition': 'en-only',
                                      'channel': CHANNEL, 'release': 'en-only-day',
                                      'expected': 'spring-day', 'policy': 'full'})
        self.assertEqual(held['action'], 'held')
        self.assertEqual(held['active'], 'spring-day')
        self.assertEqual(held['blocked'], ['ja'])


class TestRestartPinnedPagination(TestCase):
    def _bootstrap_file(self, filename):
        with open_store(filename) as conn:
            for action, data in [('register-roster', 'roster'),
                                 ('register-edition', 'spring-index'),
                                 ('register-edition', 'summer-index'),
                                 ('receive', 'spring-results')]:
                dispatch(conn, action, sample(data))
            dispatch(conn, 'activate', {'channel': CHANNEL, 'edition': 'spring',
                                        'release': 'spring-day', 'cohort': COHORT})
            first = dispatch(conn, 'search', {'channel': CHANNEL, 'query': 'atlas',
                                               'scope': ['en', 'ja'], 'limit': 1})
            token = first['next']
            self.assertEqual([i['key'] for i in first['items']], ['doc-e1'])
            self.assertEqual(first['items'][0]['title'], 'Atlas spring e1')
            dispatch(conn, 'receive', sample('summer-full'))
            switched = dispatch(conn, 'activate', {
                'channel': CHANNEL, 'edition': 'summer', 'release': 'summer-day',
                'cohort': COHORT, 'expected': 'spring-day'})
            self.assertEqual(switched['action'], 'activated')
        return token

    def test_old_credential_continues_original_release_after_restart(self):
        with TemporaryDirectory() as directory:
            filename = Path(directory) / 'catalog.sqlite'
            token = self._bootstrap_file(str(filename))

            # Reopen the same database file: process/restart boundary.
            with open_store(str(filename)) as conn:
                new_search = dispatch(conn, 'search', {
                    'channel': CHANNEL, 'query': 'atlas',
                    'scope': ['en', 'ja'], 'limit': 1})
                self.assertEqual(new_search['release'], 'summer-day')
                self.assertEqual(new_search['edition'], 'summer')
                self.assertEqual(new_search['items'][0]['title'], 'Atlas summer e1')

                info = dispatch(conn, 'cursor', {'token': token})
                self.assertEqual(info['issued_release'], 'spring-day')
                self.assertEqual(info['scope'], ['en', 'ja'])

                # The saved credential keeps serving the original spring query,
                # its original scope and its score-key ranking progress.
                page2 = dispatch(conn, 'resume', {'token': token})
                self.assertEqual(page2['status'], 'ok')
                self.assertEqual(page2['release'], 'spring-day')
                self.assertEqual(page2['edition'], 'spring')
                self.assertEqual(page2['scope'], ['en', 'ja'])
                self.assertEqual([i['key'] for i in page2['items']], ['doc-e2'])
                self.assertEqual(page2['items'][0]['title'], 'Atlas spring e2')

                page3 = dispatch(conn, 'resume', {'token': page2['next']})
                self.assertEqual((page3['release'], page3['edition']),
                                 ('spring-day', 'spring'))
                self.assertEqual([i['key'] for i in page3['items']], ['doc-j1'])
                self.assertEqual(page3['items'][0]['title'], 'Atlas spring j1')

                page4 = dispatch(conn, 'resume', {'token': page3['next']})
                self.assertEqual([i['key'] for i in page4['items']], ['doc-j2'])
                self.assertEqual(page4['items'][0]['title'], 'Atlas spring j2')
                self.assertIsNone(page4['next'])

                # A credential born under the new release chains on summer.
                summer_page = dispatch(conn, 'resume', {'token': new_search['next']})
                self.assertEqual((summer_page['release'], summer_page['edition']),
                                 ('summer-day', 'summer'))
                self.assertEqual([i['key'] for i in summer_page['items']], ['doc-e2'])
                self.assertEqual(summer_page['items'][0]['title'], 'Atlas summer e2')

                # Scope cannot be rewritten by resending the cursor.
                with self.assertRaises(ValueError):
                    dispatch(conn, 'resume', {'token': token, 'scope': ['en']})
                check = dispatch(conn, 'cursor-check',
                                 {'token': token, 'scope': ['en']})
                self.assertFalse(check['matches_saved_search'])


class TestHTTPPartialCatalog(TestCase):
    def test_http_report_activate_search_and_resume(self):
        with TemporaryDirectory() as directory:
            path = str(Path(directory) / 'api.sqlite')

            class Silent(handler_for(path)):
                def log_message(self, *_):
                    return

            server = self.enterContext(ThreadingHTTPServer(('127.0.0.1', 0), Silent))
            worker = threading.Thread(target=server.serve_forever,
                                     kwargs={'poll_interval': 0.01})
            worker.start()
            self.addCleanup(worker.join)
            self.addCleanup(server.shutdown)
            base = f'http://127.0.0.1:{server.server_port}'

            def call(resource, body):
                request = Request(base + resource, json.dumps(body).encode(),
                                  headers={'Content-Type': 'application/json'})
                with urlopen(request, timeout=5) as reply:
                    self.assertEqual(reply.status, 200)
                    return json.load(reply)

            call('/api/register-roster', sample('roster'))
            call('/api/register-edition', sample('spring-index'))
            call('/api/register-edition', sample('summer-index'))
            call('/api/receive', sample('spring-results'))
            call('/api/activate', {'cohort': COHORT, 'edition': 'spring',
                                   'channel': CHANNEL, 'release': 'spring-day'})
            call('/api/receive', sample('summer-revised'))
            act = call('/api/activate', {'cohort': COHORT, 'edition': 'summer',
                                         'channel': CHANNEL, 'release': 'summer-day',
                                         'expected': 'spring-day'})
            self.assertEqual(act['action'], 'activated')
            self.assertEqual(act['scope'], ['en'])
            bilingual = call('/api/search', {'channel': CHANNEL, 'query': 'atlas',
                                             'scope': ['en', 'ja'], 'limit': 5})
            self.assertEqual(bilingual['status'], 'scope_unavailable')
            self.assertEqual(bilingual['available_scope'], ['en'])
            en = call('/api/search', {'channel': CHANNEL, 'query': 'atlas',
                                       'scope': ['en'], 'limit': 1})
            self.assertEqual(en['items'][0]['key'], 'doc-e1')
            self.assertTrue(en['next'])
            page = call('/api/resume', {'token': en['next']})
            self.assertEqual(page['edition'], 'summer')
            self.assertEqual(page['items'][0]['key'], 'doc-e2')
