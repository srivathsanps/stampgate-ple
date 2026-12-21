# SPDX-License-Identifier: Apache-2.0
"""Serves `harness.solve` over the PLE protocol on $PORT."""

import harness
import taskbridge

if __name__ == "__main__":
  taskbridge.run(harness.solve)
