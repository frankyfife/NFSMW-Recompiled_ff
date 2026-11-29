"""End-to-end check of tools/parche_ff.py.

1. A clean SDK (git HEAD plus the other patch scripts, see
   generar_parche_ff.linea_base) with parche_ff.py applied must equal the
   working SDK in every file parche_ff.py covers.
2. Every file modified in the working SDK must be covered by one of the
   tools/parche_*.py scripts; an edit in a file nobody lists was invisible to
   check 1 (2026-11-29 review).
"""

import glob
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", ".."))
spec = importlib.util.spec_from_file_location(
    "g", os.path.join(REPO, "tools", "generar_parche_ff.py"))
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)

tmp = tempfile.mkdtemp(prefix="e2e_")
ok = True
try:
    base = g.linea_base(tmp)
    herr = os.path.join(tmp, "proyecto", "tools")
    shutil.copy(os.path.join(g.RAIZ, "tools", "parche_ff.py"), herr)
    shutil.copytree(os.path.join(g.RAIZ, "tools", "sdk_nuevos"), os.path.join(herr, "sdk_nuevos"))
    r = subprocess.run([sys.executable, os.path.join(herr, "parche_ff.py")], capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        print(r.stdout[-1500:])
        sys.exit(1)
    bad = 0
    for rel in g.FICHEROS + g.NUEVOS:
        with open(os.path.join(base, rel), encoding="utf-8") as f:
            a = g.lf(f.read())
        with open(os.path.join(g.SDK, rel), encoding="utf-8") as f:
            b = g.lf(f.read())
        if a != b:
            bad += 1
            print("DIFFERS:", rel)
    print("clean rebuild matches working SDK:", bad == 0)
    ok = bad == 0
finally:
    shutil.rmtree(tmp, ignore_errors=True)

status = subprocess.run(["git", "-C", g.SDK, "status", "--porcelain"], capture_output=True,
                        text=True, encoding="utf-8", errors="replace").stdout
modified = [line[3:].strip() for line in status.splitlines() if line.strip()]
scripts = ""
for path in glob.glob(os.path.join(REPO, "tools", "parche_*.py")) + [
        os.path.join(REPO, "tools", "generar_parche_ff.py")]:
    with open(path, encoding="utf-8", errors="ignore") as f:
        scripts += f.read()
uncovered = [m for m in modified if not m.endswith(".original") and m not in scripts]
for m in uncovered:
    print("NOT IN ANY PATCH SCRIPT:", m)
print("every modified SDK file is covered by a patch script:", not uncovered)
sys.exit(0 if ok and not uncovered else 1)
