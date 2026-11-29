"""Present intervals with G-Sync / FreeSync, from a frametimes CSV (presenter
frame_times_recording).

usage: frametimes_vrr.py <csv> <last seconds>

With variable refresh the display follows every present, so the spread of the
present interval is the judder. The frame statistics' scanout times are not
reliable there (consecutive presents share one), so they are printed only for
reference.
"""
import csv
import sys

import numpy as np

rows = list(csv.DictReader(open(sys.argv[1])))
last_s = float(sys.argv[2])
pm = np.array([float(r["present_ms"]) for r in rows])
end = pm[-1]
pm = pm[(pm >= end - last_s * 1000.0 - 2000.0) & (pm <= end - 2000.0)]
pi = np.diff(pm)
print(f"present interval p1 {np.percentile(pi, 1):.2f} p50 {np.median(pi):.2f} "
      f"p99 {np.percentile(pi, 99):.2f} sd {pi.std():.2f} ms ({len(pi)} presents)")
