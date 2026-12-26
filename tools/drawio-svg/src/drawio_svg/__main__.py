"""`python -m drawio_svg`: the component's commands."""

import sys

from drawio_svg.cli import main

sys.exit(main(sys.argv[1:]))
