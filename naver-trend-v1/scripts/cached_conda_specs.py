"""Export exact dependency closure of already-installed base packages (offline setup aid).

Run with the existing Anaconda Python. Writes only within this project.
No credentials, local environment paths, or base environment mutations.
"""
import json
import re
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
metadata = {}
for path in (Path(sys.prefix) / "conda-meta").glob("*.json"):
    record = json.loads(path.read_text(encoding="utf-8"))
    metadata[record["name"]] = record
pending = ["python", "sqlalchemy", "requests", "python-dotenv", "pytest"]
selected = {}
while pending:
    name = pending.pop()
    if name.startswith("__") or name in selected:
        continue
    record = metadata.get(name)
    if record is None:
        # Some base packages may have been replaced by pip; use compatible cached metadata.
        candidates = list((Path(sys.prefix) / "pkgs").glob(f"{name}-*/info/index.json"))
        compatible = []
        for candidate in candidates:
            value = json.loads(candidate.read_text(encoding="utf-8"))
            if value["name"] == name and ("py313" in value["build"] or value.get("subdir") == "noarch"):
                compatible.append(value)
        if not compatible:
            raise RuntimeError(f"No compatible cached package: {name}")
        record = compatible[-1]
    selected[name] = record
    pending.extend(re.split(r"[ =<>!~]", dep)[0] for dep in record.get("depends", []))
lines = ["# Windows exact versions from the installed Anaconda dependency closure."]
lines += [f"{n}={r['version']}={r['build']}" for n, r in sorted(selected.items())]
(root / "conda-win64-specs.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
print(f"Prepared {len(selected)} cached package specifications.")
