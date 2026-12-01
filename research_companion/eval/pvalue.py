"""Permutation p-value for the novelty-agreement rank correlation.

The function lives in the harness module, which computes it as part of every
run; this module keeps the old import path working.
"""
from __future__ import annotations

from research_companion.eval.novelty_openreview import permutation_pvalue  # noqa: F401
