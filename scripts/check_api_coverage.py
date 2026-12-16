"""Exercise the API in a throwaway copy of the checkout. See docs/TESTING.md.

Run after building the frontend. Includes current contents of tracked files,
including staged additions. Never modifies the server in the working tree.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
METHODS = {"get", "put", "post", "delete", "options", "head", "patch", "trace"}

# Only in the temporary tree, including child servers started by browser tests.
# Store the route template, never query strings, concrete IDs, headers or bodies.
OBSERVER = r'''
import json as _audit_json

@app.middleware("http")
async def _observe_test_requests(request, call_next):
    response = await call_next(request)
    route = request.scope.get("route")
    path = getattr(route, "path_format", "")
    if path.startswith("/api/"):
        event = [request.method, path, response.status_code]
        with (Path(__file__).resolve().parents[1] / "calls.jsonl").open("a") as out:
            out.write(_audit_json.dumps(event) + "\n")
    return response
'''


def prepare(folder: Path) -> None:
    if not (ROOT / "frontend/dist/index.html").is_file():
        raise SystemExit("Build both interfaces first with npm run build:all in ui/")
    entries = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT)
    for name in os.fsdecode(entries).split("\0"):
        source = ROOT / name
        if not name or not source.is_file() or source.is_symlink():
            continue
        target = folder / name
        target.parent.mkdir(exist_ok=True, parents=True)
        shutil.copy2(source, target)
    shutil.copytree(ROOT / "frontend/dist", folder / "frontend/dist")
    with (folder / "backend/main.py").open("a", encoding="utf-8") as out:
        out.write(OBSERVER)


def report(folder: Path) -> bool:
    paths = json.loads((folder / "paths.json").read_text(encoding="utf-8"))
    expected = {(verb.upper(), path) for path, spec in paths.items()
                if path.startswith("/api/") for verb in spec if verb in METHODS}
    hits: dict[tuple[str, str], list[int]] = defaultdict(list)
    for line in (folder / "calls.jsonl").read_text(encoding="utf-8").splitlines():
        method, path, status = json.loads(line)
        hits[method, path].append(status)
    passed = {key for key, codes in hits.items() if any(200 <= c < 300 for c in codes)}
    errors = {key for key, codes in hits.items() if any(c >= 500 for c in codes)}
    print(f"HTTP /api/ · {len(expected & passed)}/{len(expected)} with 2xx, "
          f"{sum(map(len, hits.values()))} calls, {len(errors)} operations with 5xx")
    for key in sorted((expected - passed) | errors):
        print(*key, sorted(set(hits[key])) or "not observed")
    return bool(expected) and not (expected - passed) and not errors


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="spoolpilot_api_") as tmp:
        folder = Path(tmp)
        prepare(folder)
        (folder / "calls.jsonl").touch()
        # Installer safety tests distinguish a checkout from the OS temp tree.
        sandbox = str(folder / "test-temp")
        Path(sandbox).mkdir()
        env = dict(os.environ, PYTHONPATH=tmp, TMPDIR=sandbox, TEMP=sandbox, TMP=sandbox,
                   SPOOLPILOT_NO_AUTO_CONNECT="1",
                   SPOOLPILOT_DATA_DIR=str(folder / "audit-data"),
                   BAMBUSPOOL_DATA_DIR=str(folder / "audit-data"))
        schema = ('from backend.main import app; import json, pathlib; '
                  'pathlib.Path("paths.json").write_text(json.dumps(app.openapi()["paths"]))')
        subprocess.run([sys.executable, "-c", schema], cwd=folder, env=env, check=True)
        result = subprocess.run([sys.executable, "-m", "pytest", "tests/", "-q", "--tb=short"],
                                cwd=folder, env=env)
        complete = report(folder)
        return result.returncode or int(not complete)


if __name__ == "__main__":
    sys.exit(main())
