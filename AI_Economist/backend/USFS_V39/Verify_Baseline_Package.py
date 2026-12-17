"""Verify the repackaged V3.0 baseline pilot without modifying any inputs."""
import argparse
import hashlib
import json
import platform
from Dataset_Validation import validate
from importlib.metadata import version, PackageNotFoundError
from pathlib import Path

ROOT = Path(__file__).resolve().parent

def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workbook", default="DATA FILE.xlsx")
    p.add_argument("--expected-input-sha256")
    p.add_argument("--target", help="Optional exact sales header for history validation")
    p.add_argument("--horizon", type=int, default=3)
    p.add_argument("--report", help="Optional new JSON audit file outside the package files")
    a = p.parse_args()
    errors, hashes = [], {}
    for manifest in ("Package_File_Hashes.json", "Engine_Manifest.json", "Expanded_Engine_Hashes.json"):
        try:
            entries = json.loads((ROOT / manifest).read_text(encoding="utf-8"))
            for name, expected in entries.items():
                f = ROOT / name
                actual = {"sha256": sha(f), "bytes": f.stat().st_size}
                hashes[name] = actual
                if actual != expected:
                    errors.append(f"{manifest}: mismatch for {name}")
        except Exception as exc:
            errors.append(f"{manifest}: {type(exc).__name__}: {exc}")
    cfg = json.loads((ROOT / "Expanded_Config.json").read_text(encoding="utf-8"))
    legacy = json.loads((ROOT / "Universal_Config.json").read_text(encoding="utf-8"))
    actual_python = platform.python_version()
    for label, c in (("expanded", cfg), ("legacy", legacy)):
        if actual_python != c["python"]:
            errors.append(f"{label}: Python version mismatch")
        if c["threads"] != 1:
            errors.append(f"{label}: configuration is not locked to one thread")
    expected_packages = {**legacy["packages"], **cfg["packages"], **cfg["optional_packages"]}
    packages = {}
    for name, expected in expected_packages.items():
        try:
            actual = version(name)
        except PackageNotFoundError:
            actual = "NOT_INSTALLED"
        packages[name] = {"expected": expected, "actual": actual}
        if actual != expected:
            errors.append(f"{name}: expected {expected}; found {actual}")
    workbook = Path(a.workbook).resolve()
    dataset = None
    try:
        workbook_hash = sha(workbook)
        dataset = validate(workbook, a.target, a.horizon)
        if sha(workbook) != workbook_hash: raise ValueError("Workbook changed during validation")
        identity = "CURRENT_VERSION_RECORDED"
        if a.expected_input_sha256:
            identity = "MATCH" if workbook_hash.lower() == a.expected_input_sha256.lower() else "MISMATCH"
            if identity == "MISMATCH":
                errors.append("Workbook SHA-256 mismatch")
    except Exception as exc:
        workbook_hash = None
        identity = "UNVERIFIED"
        errors.append(f"Workbook: {type(exc).__name__}: {exc}")
    report = {"status": "PASS_PREFLIGHT" if not errors else "BLOCKED_OR_FAILED",
              "production_approved": False, "python": actual_python,
              "platform": platform.platform(), "configured_threads": cfg["threads"],
              "packages": packages, "workbook": str(workbook),
              "workbook_sha256": workbook_hash,
              "workbook_identity": identity, "dataset_validation": dataset, "verified_file_records": hashes,
              "errors": errors}
    text = json.dumps(report, indent=2) + "\n"
    if a.report:
        # Never overwrite an input, existing audit, or engine file.
        with Path(a.report).open("x", encoding="utf-8") as f:
            f.write(text)
    print(text, end="")
    return 1 if errors else 0

if __name__ == "__main__":
    raise SystemExit(main())
