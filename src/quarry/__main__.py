from argparse import ArgumentParser
from json import dumps, loads
from os import environ
from pathlib import Path
import sys

from .probes import bench, demo, fuzz
from .transport import serve
from .workspace import ROUTES, dispatch, open_store


def main(argv=None):
    parser = ArgumentParser(prog='quarry')
    parser.add_argument('--db', default=environ.get('QUARRY_DB', 'quarry.sqlite'))
    subs = parser.add_subparsers(required=True, dest='mode')
    command = subs.add_parser('call')
    command.add_argument('action', choices=sorted(ROUTES))
    command.add_argument('payload', nargs='?', default='-', help='JSON path, or - for stdin')
    subs.add_parser('demo')
    performance = subs.add_parser('bench')
    performance.add_argument('--rows', type=int, default=2000)
    performance.add_argument('--rounds', type=int, default=8)
    randomized = subs.add_parser('fuzz')
    randomized.add_argument('--seed', type=int, default=7)
    randomized.add_argument('--rounds', type=int, default=80)
    server = subs.add_parser('serve')
    server.add_argument('--host', default='127.0.0.1')
    server.add_argument('--port', type=int, default=8080)
    args = parser.parse_args(argv)
    try:
        if args.mode == 'serve':
            return serve(args.db, args.host, args.port)
        if args.mode == 'bench':
            if not 2 <= args.rows <= 100_000 or not 1 <= args.rounds <= 200:
                parser.error('bench size outside [2, 100000] rows or [1, 200] rounds')
            result = bench(args.rows, args.rounds)
        elif args.mode == 'fuzz':
            if not 1 <= args.rounds <= 1000:
                parser.error('fuzz round count outside [1, 1000]')
            result = fuzz(args.seed, args.rounds)
        else:
            with open_store(args.db) as conn:
                if args.mode == 'demo':
                    result = demo(conn)
                else:
                    raw = sys.stdin.read() if args.payload == '-' else Path(args.payload).read_text(encoding='utf-8')
                    result = dispatch(conn, args.action, loads(raw))
    except (KeyError, OSError, TypeError, ValueError) as error:
        print(dumps({'error': str(error)}, ensure_ascii=False), file=sys.stderr)
        return 2
    print(dumps(result, ensure_ascii=False, sort_keys=True, allow_nan=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
