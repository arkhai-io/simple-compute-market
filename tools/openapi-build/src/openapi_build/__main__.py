"""`python3 -m openapi_build`, the commands run from source."""

import sys

from openapi_build.cli import main

# Python puts the working directory first here, and a rules module is never looked for there.
if not sys.flags.safe_path:
    del sys.path[0]
sys.exit(main())
