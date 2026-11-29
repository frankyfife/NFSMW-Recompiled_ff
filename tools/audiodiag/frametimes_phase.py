"""Where in the refresh the presents land, against the scanout vblanks of the frame
statistics, from a frametimes CSV (presenter frame_times_recording).

usage: frametimes_phase.py <csv> <last seconds>

With V-Sync at fps == refresh the swap chain has two steady states: nothing
queued, or one frame queued for good. Queued, Present returns right before the
vblank (about 95 % of the refresh, MEASURED 2026-11-29); not queued, it returns
when the image is ready (with frame_pacing_after_swap and the display lock,
about 53 %). Frame start -> scanout = [latency] frame start -> output + image ->
Present + Present -> scanout (frametimes_repeats.py).
"""
import csv
import sys

import numpy as np

rows = list(csv.DictReader(open(sys.argv[1])))
last_s = float(sys.argv[2])
vb = np.array(sorted({float(r["display_ms"]) for r in rows if float(r["display_ms"]) > 0}))
end = vb[-1]
vb = vb[(vb >= end - last_s * 1000.0 - 2000.0) & (vb <= end - 2000.0)]
d = np.diff(vb)
refresh = float(np.median(d[(d > 4) & (d < 12)]))
# a least-squares grid through the vblanks
k = np.rint((vb - vb[0]) / refresh)
period, origin = np.polyfit(k, vb, 1)
pm = np.array([float(r["present_ms"]) for r in rows])
pm = pm[(pm >= vb[0]) & (pm <= vb[-1])]
ph = ((pm - origin) % period) / period * 100.0
hist, _ = np.histogram(ph, bins=10, range=(0, 100))
print(f"refresh {period:.4f} ms, Present at {np.median(ph):.0f} % of the refresh "
      f"(p5 {np.percentile(ph, 5):.0f}, p95 {np.percentile(ph, 95):.0f}), deciles {hist.tolist()}")
