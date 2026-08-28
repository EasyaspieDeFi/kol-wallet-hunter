"""khunt — research-only Solana KOL-pump early-buyer analysis.

Read-only by construction. This package has no signing capability, no wallet
connection, and no execution path; see tests/safety/test_no_trading.py, which
asserts those properties against the resolved environment rather than trusting
this docstring.
"""

__version__ = "0.1.0"
