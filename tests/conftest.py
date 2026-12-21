# SPDX-License-Identifier: Apache-2.0
"""Removes the throwaway task folders when a test process ends."""

import sim


def pytest_sessionfinish():
  for box in sim.Box.made:
    box.close()
