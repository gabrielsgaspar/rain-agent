"""Write the quickstart's synthetic panel (true effect of d on y: 2.0).

Usage: python3 make_data.py data/raw/panel.csv [seed]
"""

import sys

from rain.synthetic import fe_panel

if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "data/raw/panel.csv"
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    print(f"Wrote {fe_panel(out, seed=seed)} (true effect 2.0, seed {seed})")
