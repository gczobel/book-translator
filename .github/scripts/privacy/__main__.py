import os
import sys

from privacy.run import run

sys.exit(run(sys.argv[1:], os.environ, print))
