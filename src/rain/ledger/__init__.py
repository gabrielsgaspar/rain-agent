"""The ledger: an append-only record of every idea, specification, read, run and decision.

See ADR 0002. The kernel is the only writer.
"""

from rain.ledger.store import Ledger, LedgerError, find_root

__all__ = ["Ledger", "LedgerError", "find_root"]
