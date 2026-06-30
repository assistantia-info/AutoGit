"""Entry point pour `python -m autogit`."""

import sys

from autogit.cli import main

if __name__ == "__main__":
    sys.exit(main())