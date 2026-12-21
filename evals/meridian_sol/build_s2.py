"""Create an isolated Sol preflight from the exact frozen 3.2-S implementation."""

from pathlib import Path
from shutil import copyfile
import difflib, json, hashlib

root = Path(__file__).resolve().parents[2]
old = root / "output/native/meridian-sol-001"
dest = root / "output/native/meridian-sol-002"
src = Path(__file__).parent
m = json.loads((old / "live/freeze.json").read_text())["manifest"]


def replace(t, a, b):
    if t.count(a) != 1:
        raise ValueError(a)
    return t.replace(a, b)


out = dest / "sol_native"
out.mkdir(mode=0o700)
diff = []
for p in sorted((old / "sol_native").iterdir()):
    if p.suffix not in (".py", ".txt"):
        continue
    assert (
        hashlib.sha256(p.read_bytes()).hexdigest()
        == m["code"]["files"][str(p.relative_to(root))]
    )
    s = t = p.read_text()
    if p.name == "contract.py":
        t = replace(
            t, "PROMPT = (", "from .answer_contract import INSTRUCTIONS\n\nPROMPT = ("
        )
        t = (
            t[: t.index("Return JSON with status")]
            + '""" + INSTRUCTIONS + """'
            + t[t.index("For requested monetary values") :]
        )
    if p.name == "grading.py":
        t = replace(
            t,
            "from .billing import micro_usd",
            "from .billing import micro_usd\nfrom .answer_contract import citation_issues",
        )
        t = replace(
            t,
            "    checks = {",
            '    issues = citation_issues(a, seen, proofs)\n    checks = {\n        "format": not issues,',
        )
        t = replace(
            t,
            '        "checks": checks,',
            '        "checks": checks,\n        "citation_issues": issues,',
        )
        t = replace(
            t,
            '        "reasoning": cited <= proofs.keys()',
            '        "reasoning": "invalid inferences array" not in issues and cited <= proofs.keys()',
        )
    if p.name == "review.py":
        t = replace(
            t,
            "from .grading import provenance",
            "from .grading import provenance\nfrom .answer_contract import citation_issues",
        )
        t = replace(
            t,
            '    if set(refs) - known:\n        missing.add("unsupported citations")',
            "    issues = citation_issues(answer, seen, proofs)\n    missing.update(issues)",
        )
        t = replace(
            t,
            '        "missing": sorted(missing),',
            '        "missing": sorted(missing),\n        "citation_issues": issues,',
        )
    if p.name == "test_offline.py":
        t = replace(
            t,
            '        "answer": "offline test",',
            '        "answer": "offline test",\n        "inferences": [],',
        )
    (out / p.name).write_text(t)
    diff.extend(
        difflib.unified_diff(
            s.splitlines(True), t.splitlines(True), "S/" + p.name, "S2/" + p.name
        )
    )
copyfile(src / "answer_contract.py", out / "answer_contract.py")
diff.extend(
    difflib.unified_diff(
        [],
        (out / "answer_contract.py").read_text().splitlines(True),
        "/dev/null",
        "S2/answer_contract.py",
    )
)
(dest / "runtime.diff").write_text("".join(diff))
wire = replace(
    (old / "wire_sol.py").read_text(),
    "['prompt','tools','rounds','deadline']",
    "['tools','rounds','deadline']",
)
(dest / "wire_sol.py").write_text(wire)
for name in ("run_s2.py", "test_contract.py", "budget.py"):
    copyfile(
        src / ("contract_checks.py" if name == "test_contract.py" else name),
        dest / name,
    )
