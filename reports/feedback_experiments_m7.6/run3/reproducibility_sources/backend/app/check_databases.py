import argparse
import json
import sys

from app.db.check import check_databases


def main():
    parser = argparse.ArgumentParser(description='Check PostgreSQL schema and Qdrant connectivity.')
    parser.add_argument('--smoke', action='store_true', help='Roundtrip a temporary 3D test vector, then delete its collection.')
    options = parser.parse_args()
    try:
        print(json.dumps(check_databases(options.smoke)))
        return 0
    except Exception:
        print(json.dumps({'status': 'error', 'code': 'database_unavailable',
                          'message': 'Check PostgreSQL/Qdrant services, credentials and alembic upgrade head. Credentials were not printed.'}))
        return 1


if __name__ == '__main__':
    sys.exit(main())
