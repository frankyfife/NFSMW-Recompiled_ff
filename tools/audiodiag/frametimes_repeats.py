"""Refreshes that repeated a frame, and how long a Present takes to reach the screen,
from a frametimes CSV (presenter frame_times_recording, one row per present).

usage: frametimes_repeats.py <csv> <last seconds>

With V-Sync at a fixed refresh: every refresh should show a new frame at fps ==
refresh. The scanout times are the swap chain's frame statistics (SyncQPCTime
of the last present displayed), sampled at every present. Not meaningful with
G-Sync / FreeSync: use frametimes_vrr.py.
Record with autonav.ps1 -Extra (... '--frame_times_recording=true',
'--frame_times_dir=<dir>'); the last 2 s are left out (the game is closing).
"""
import csv
import sys

import numpy as np

rows = list(csv.DictReader(open(sys.argv[1])))
last_s = float(sys.argv[2])
seen = {}
for r in rows:
    p, t = int(r["displayed_present"]), float(r["display_ms"])
    if p and t > 0:
        seen[p] = t
pts = sorted(seen.items())
end = pts[-1][1]
pts = [x for x in pts if x[1] >= end - last_s * 1000.0 - 2000.0 and x[1] <= end - 2000.0]
p = np.array([x[0] for x in pts], np.int64)
t = np.array([x[1] for x in pts])
dp, dt = np.diff(p), np.diff(t)
one = dt[dp == 1]
refresh = float(np.median(one[(one > 4) & (one < 12)])) if len(one) else 8.333
n_ref = np.rint(dt / refresh).astype(np.int64)
extra = n_ref - dp
repeats = int(extra[extra > 0].sum())
total_ref = int(n_ref.sum())
present_ms = np.array([float(r["present_ms"]) for r in rows])
present_ms = present_ms[(present_ms >= t[0]) & (present_ms <= t[-1])]
pi = np.diff(present_ms)
call = {int(r["present"]): float(r["present_ms"]) for r in rows}
p2d = np.array([seen[n] - call[n] for n in p if n in call and seen[n] > call[n]])
print(f"Present -> scanout avg {p2d.mean():.2f} ms, p5 {np.percentile(p2d, 5):.2f}, "
      f"p95 {np.percentile(p2d, 95):.2f} ({len(p2d)} frames)")
print(f"refresh {refresh:.3f} ms, {total_ref} refreshes, {int(dp.sum())} frames shown, "
      f"repeated refreshes {repeats} ({100.0 * repeats / max(1, total_ref):.2f} %), "
      f"present interval p1 {np.percentile(pi, 1):.2f} p50 {np.median(pi):.2f} "
      f"p99 {np.percentile(pi, 99):.2f} ms")
