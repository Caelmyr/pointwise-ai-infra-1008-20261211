import sqlite3
from contextlib import contextmanager

from .catalogs import service as catalogs
from .indexes import service as indexes
from .pages import service as pages
from .receipts import service as receipts
from .retrieval import service as retrieval
from .rosters import service as rosters
from .scoring import service as scoring

SCHEMAS = (rosters.DDL, indexes.DDL, receipts.DDL, catalogs.DDL, pages.DDL)


@contextmanager
def open_store(path):
    conn = sqlite3.connect(path, timeout=10)
    try:
        conn.execute('PRAGMA foreign_keys=ON')
        conn.execute('PRAGMA journal_mode=WAL')
        conn.executescript(''.join(SCHEMAS))
        yield conn
    finally:
        conn.close()


ROUTES = {
    'register-roster': rosters.register,
    'roster': lambda db, b: rosters.describe(db, b['cohort']),
    'assignments': lambda db, b: rosters.assignments(db, b['cohort'], b.get('locale')),
    'roster-diff': lambda db, b: rosters.compare(db, b['left'], b['right']),
    'targets': lambda db, b: rosters.target_inventory(db, b['cohort']),
    'register-edition': indexes.register,
    'editions': lambda db, _: indexes.listing(db),
    'inventory': lambda db, b: indexes.describe(db, b['edition']),
    'inventory-page': lambda db, b: indexes.page_documents(db, **b),
    'inventory-delta': lambda db, b: indexes.inventory_delta(db, b['left'], b['right']),
    'target-presence': lambda db, b: indexes.coverage_map(db, b['edition'], b['targets']),
    'receive': receipts.accept,
    'receipt-trace': lambda db, b: receipts.trace(db, **b),
    'receipt-progress': lambda db, b: receipts.progress(db, **b),
    'receipt-collisions': lambda db, b: receipts.collisions(db, **b),
    'revision-impact': lambda db, b: receipts.revision_impact(db, **b),
    'report': scoring.report,
    'paired-report': scoring.compare,
    'depth-profile': scoring.depth_profile,
    'investigate': scoring.investigate,
    'probe-outcomes': scoring.cohort_trace,
    'activate': catalogs.activate,
    'restore': catalogs.restore,
    'timeline': lambda db, b: catalogs.timeline(db, b['channel']),
    'release': lambda db, b: catalogs.show(db, **b),
    'release-diff': lambda db, b: catalogs.compare_releases(db, **b),
    'catalog-inventory': lambda db, b: catalogs.drift(db, b['channel']),
    'search': pages.begin,
    'preview': retrieval.preview,
    'resume': pages.resume,
    'cursor': lambda db, b: pages.inspect(db, b['token']),
    'cursor-check': pages.check,
    'cursor-lineage': pages.lineage,
    'cursor-revoke': lambda db, b: pages.discard(db, b['token']),
    'cursor-measure': lambda db, b: pages.measure(db, b['channel']),
    'cursor-audit': pages.audit_release,
    'cursor-root': pages.root,
    'excerpt': retrieval.excerpt,
    'why': retrieval.explain,
    'audit-probe': retrieval.audit_probe,
    'check-links': retrieval.check_links,
}

WRITES = {'register-roster', 'register-edition', 'receive', 'activate', 'restore', 'search', 'resume', 'cursor-revoke'}


def dispatch(conn, action, body):
    if not isinstance(body, dict):
        raise ValueError('expected an object')
    route = ROUTES[action]
    with conn:
        conn.execute('BEGIN IMMEDIATE' if action in WRITES else 'BEGIN')
        return route(conn, body)
