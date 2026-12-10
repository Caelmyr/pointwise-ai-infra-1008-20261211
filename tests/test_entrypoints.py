import contextlib
import io
import json
import os
import subprocess
import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from quarry.__main__ import main
from quarry.transport import handler_for
from support import CHANNEL, COHORT, ROOT, sample


class TestCLI(TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.db = str(Path(directory) / 'test.sqlite')

    def invoke(self, *args):
        out, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(errors):
            status = main(['--db', self.db, *args])
        return status, out.getvalue(), errors.getvalue()

    def test_demo_delivers_search_results(self):
        status, raw, errors = self.invoke('demo')
        self.assertEqual(status, 0, errors)
        data = json.loads(raw)
        self.assertEqual(data['catalog']['action'], 'activated')
        self.assertEqual(data['report']['aggregate']['matches'], 8)
        self.assertTrue(data['first']['next'])
        self.assertEqual(data['first']['edition'], data['second']['edition'])
        first_keys = {item['key'] for item in data['first']['items']}
        second_keys = {item['key'] for item in data['second']['items']}
        self.assertFalse(first_keys & second_keys)

    def test_error_has_machine_readable_stderr(self):
        status, raw, errors = self.invoke('call', 'register-roster', 'absent.json')
        self.assertEqual(status, 2)
        self.assertEqual(raw, '')
        self.assertIn('absent.json', json.loads(errors)['error'])

    def test_benchmark_measures_work_and_percentile(self):
        status, raw, errors = self.invoke('bench', '--rows', '12', '--rounds', '3')
        self.assertEqual(status, 0, errors)
        data = json.loads(raw)
        self.assertEqual(data['rows'], 12)
        self.assertEqual(data['rounds'], 3)
        self.assertGreater(data['rows_per_s'], 0)
        self.assertGreater(data['p95_ms'], 0)
        self.assertGreater(data['peak_bytes'], 0)

    def test_fault_replay_accepts_seed_and_size(self):
        status, raw, errors = self.invoke('fuzz', '--rounds', '3', '--seed', '119')
        self.assertEqual(status, 0, errors)
        data = json.loads(raw)
        self.assertEqual(data['seed'], 119)
        self.assertEqual(data['rounds'], 3)
        self.assertIn('same current report', data['invariant'])

    def test_payload_file_entry_is_usable_from_separate_processes(self):
        project = ROOT.parent
        source = str(project / 'src')
        env = dict(os.environ, PYTHONPATH=source, PYTHONDONTWRITEBYTECODE='1')
        prefix = [sys.executable, '-m', 'quarry', '--db', self.db, 'call']
        result = subprocess.run([*prefix, 'register-roster', str(ROOT / 'roster.json')],
                                capture_output=True, check=True, env=env, text=True)
        first = json.loads(result.stdout)
        self.assertTrue(first['created'])
        read = subprocess.run([*prefix, 'roster'], input=json.dumps({'cohort': COHORT}),
                              capture_output=True, check=True, env=env, text=True)
        summary = json.loads(read.stdout)
        self.assertEqual(first['fingerprint'], summary['fingerprint'])
        self.assertEqual(summary['coverage_plan'], {'en': 2, 'ja': 2})


class TestHTTP(TestCase):
    def test_routes_health_and_catalog_lifecycle(self):
        directory = self.enterContext(TemporaryDirectory())
        path = Path(directory) / 'api.sqlite'
        class Silent(handler_for(path)):
            def log_message(self, *_):
                return
        server = self.enterContext(ThreadingHTTPServer(('127.0.0.1', 0), Silent))
        worker = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.01})
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(server.shutdown)
        home = f'http://127.0.0.1:{server.server_port}'
        def call(resource, body=None):
            packed = json.dumps(body).encode() if body is not None else None
            request = Request(home + resource, packed, headers={'Content-Type': 'application/json'})
            with urlopen(request, timeout=2) as reply:
                self.assertEqual(reply.status, 200)
                self.assertEqual(reply.headers.get_content_type(), 'application/json')
                return json.load(reply)
        self.assertEqual(call('/healthz'), {'status': 'ready'})
        inventory = call('/routes')['POST']
        self.assertIn('/api/register-roster', inventory)
        self.assertIn('/api/resume', inventory)
        call('/api/register-roster', sample('roster'))
        call('/api/register-edition', sample('spring-index'))
        accepted = call('/api/receive', sample('spring-results'))
        self.assertEqual(accepted['inserted'], 4)
        scoring = {'cohort': COHORT, 'edition': 'spring'}
        self.assertEqual(call('/api/report', scoring)['aggregate']['matches'], 4)
        release = call('/api/activate', {**scoring, 'channel': CHANNEL, 'release': 'baseline'})
        self.assertEqual(release['action'], 'activated')
        first = call('/api/search', {'channel': CHANNEL, 'scope': ['en'], 'query': 'atlas', 'limit': 1})
        second = call('/api/resume', {'token': first['next']})
        self.assertEqual(first['items'][0]['key'], 'doc-e1')
        self.assertEqual(second['items'][0]['key'], 'doc-e2')
        for route, payload, expected in [('/nothing', None, 404), ('/api/report', [], 400),
                                         ('/api/resume', {'token': 'broken'}, 400)]:
            with self.subTest(route=route), self.assertRaises(HTTPError) as captured:
                call(route, payload)
            self.assertEqual(captured.exception.code, expected)
            with captured.exception as response:
                self.assertIn('error', json.load(response))
