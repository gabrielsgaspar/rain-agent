"""Rain: a research agent for empirical social science.

Agents do the work; the ledger proves it was done honestly.

The kernel is the only code that writes ledger entries (ADR 0001, ADR 0002). Analysis
scripts that run outside ``rain estimate`` can still record what they did with the
public API below::

    import rain

    rain.log_read(dataset="cell_outcomes", columns={"outcome": ["clearing"]},
                  row_scope="exploration", row_count=12345, purpose="estimate")
    rain.log_run(script=__file__, estimates={"treated": {"estimate": 0.1, "se": 0.05}},
                 rows={"in": 12345, "out": 12000, "dropped": {"missing_outcome": 345}})
"""

__version__ = "0.1.0a1"

from rain.api import log, log_read, log_run  # noqa: E402

__all__ = ["__version__", "log", "log_read", "log_run"]
