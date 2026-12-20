"""``python -m inveon.gui``: start the GUI (same options as ``inveon gui``)."""

import sys

from inveon.gui import main

sys.exit(main(sys.argv[1:]))
