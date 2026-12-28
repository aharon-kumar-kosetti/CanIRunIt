"""Read-only public repository preflight."""
import argparse
import http.client
import os
import sys
import threading

from .github import Problem, fetch, repository
from .host import machine
from .report import report


def main() -> int:
    parser = argparse.ArgumentParser(
        description='Read declared requirements from a public GitHub repository.',
        epilog='Primary: canirunit https://github.com/OWNER/REPO.\nLegacy alias: canirunit inspect URL.',
    )
    parser.add_argument('repository', nargs='?', help='public GitHub URL, or inspect for the legacy form')
    parser.add_argument('url', nargs='?', help='URL when using the legacy inspect form')
    args = parser.parse_args()
    if args.repository is None:
        parser.error('a public GitHub repository URL is required')
    if args.url is not None:
        if args.repository != 'inspect':
            parser.error('use canirunit URL or the legacy form canirunit inspect URL')
        target = args.url
    else:
        target = args.repository
    timer = threading.Timer(60, expire)
    timer.daemon = True
    timer.start()
    try:
        repo = repository(target)
        print('CanIRunIt 0.1.1 |', repo, flush=True)
        return report(*fetch(repo), *machine())
    except Problem as error:
        print(error, file=sys.stderr)
    except (OSError, http.client.HTTPException):
        print('Network or system unavailable. Check connectivity and retry.', file=sys.stderr)
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError, IndexError):
        print('Unsupported metadata or malformed manifest. Review manually.', file=sys.stderr)
    finally:
        timer.cancel()
    return 2


def expire() -> None:
    os.write(2, b'Inspection timed out. Retry later.\n')
    os._exit(2)


if __name__ == '__main__':
    sys.exit(main())
