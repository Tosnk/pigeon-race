"""Every requirement ID in docs/spec.md must have at least one test named after it."""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent


def spec_ids():
    return re.findall(r"^\| ([A-Z]{3}-\d+) \|", (ROOT / "docs" / "spec.md").read_text(), re.M)


def test_ids():
    names = set()
    for f in (ROOT / "tests").glob("test_*.py"):
        names |= set(re.findall(r"^def (test_[a-z]+\d+_\w+)", f.read_text(), re.M))
    covered = {re.match(r"test_([a-z]+)(\d+)_", n).group(0)[5:-1] for n in names}
    missing = [i for i in spec_ids() if i.replace("-", "").lower() not in covered]
    assert spec_ids(), "no IDs parsed from spec"
    assert not missing, f"requirements without tests: {missing}"
