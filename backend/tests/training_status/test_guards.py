"""Guard rails: the engine version follows the code it stands for, and every constant says where it comes from."""

import ast
import hashlib
import re
from pathlib import Path

import pytest

from modules.training_status import analysis

ENGINE = Path(analysis.__file__).parent

# What an analysis stored in the database depends on. Whole modules, and from the two others only the names
# the analysis uses.
WHOLE = ("analysis.py", "efforts.py", "quality.py", "signal.py", "terrain.py", "track.py")
PARTS = {
    "hrspeed.py": (
        "BLOCK_S",
        "WARMUP_S",
        "HR_LAG_S",
        "MIN_SPEED",
        "MAX_BLOCK_CV",
        "STOP_S",
        "RECOVERY_S",
        "SteadyBlock",
        "gap_speed",
        "steady_blocks",
    ),
    "load.py": ("SHORT_GAP_S", "fill_short_gaps"),
}
# The calculation: neither tables nor calls to other modules. They share the module's folder with files the
# origin rule does not judge, so a new calculation file is added here.
CALCULATION = (
    "ahead.py",
    "analysis.py",
    "block.py",
    "efforts.py",
    "held.py",
    "hrspeed.py",
    "laps.py",
    "load.py",
    "past_week.py",
    "predict.py",
    "quality.py",
    "signal.py",
    "status.py",
    "strength.py",
    "suggest.py",
    "terrain.py",
    "track.py",
)
# Recorded with the version. When the test fails: either the change does not alter what is stored (then
# record the new fingerprint), or it does (then raise ENGINE_VERSION as well, which re-analyses every activity).
RECORDED = (12, "dc12aea800f1083b")


def without_docstrings(tree: ast.AST) -> ast.AST:
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(body, list) and body and isinstance(body[0], ast.Expr):
            value = body[0].value
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                node.body = body[1:] or [ast.Pass()]
    return tree


def name_of(node: ast.stmt) -> str | None:
    if isinstance(node, ast.FunctionDef | ast.ClassDef):
        return node.name
    if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
        return node.targets[0].id
    return None


def fingerprint(folder: Path = ENGINE) -> str:
    """Digest of the code, blind to comments, docstrings and layout."""
    digest = hashlib.sha256()
    for file in sorted([*WHOLE, *PARTS]):
        tree = without_docstrings(ast.parse((folder / file).read_text()))
        if file in PARTS:
            kept = [node for node in tree.body if name_of(node) in PARTS[file]]
            assert {name_of(node) for node in kept} == set(PARTS[file]), f"{file}: a name the analysis uses is gone"
            tree = ast.Module(body=kept, type_ignores=[])
        digest.update(file.encode() + ast.unparse(tree).encode())
    return digest.hexdigest()[:16]


def test_engine_version_changes_with_the_code_it_stands_for():
    now = (analysis.ENGINE_VERSION, fingerprint())
    assert now == RECORDED, (
        f"analysis code and ENGINE_VERSION no longer match what was recorded: now {now}, recorded {RECORDED}"
    )


def test_fingerprint_ignores_comments_but_not_code(tmp_path):
    for file in [*WHOLE, *PARTS]:
        (tmp_path / file).write_text((ENGINE / file).read_text())
    quality = tmp_path / "quality.py"
    source = quality.read_text()
    quality.write_text(source.replace("HR_MIN = 35", "HR_MIN = 35  # some note"))
    assert fingerprint(tmp_path) == fingerprint()
    quality.write_text(source.replace("HR_MIN = 35", "HR_MIN = 36"))
    assert fingerprint(tmp_path) != fingerprint()
    load = tmp_path / "load.py"
    source = load.read_text()
    load.write_text(source.replace('"typical": 0.40', '"typical": 0.50'))
    quality.write_text((ENGINE / "quality.py").read_text())
    assert fingerprint(tmp_path) == fingerprint(), "the uncertainty of a method is not part of a stored analysis"
    load.write_text(source.replace("SHORT_GAP_S = 30", "SHORT_GAP_S = 20"))
    assert fingerprint(tmp_path) != fingerprint()


ORIGIN = re.compile(r"judgement|replay|convention|definition|\b(?:19|20)\d\d\b", re.IGNORECASE)
CONSTANT = re.compile(r"^([A-Z][A-Z0-9_]*)(?:: [^=]+)? = (.*)$")
# Not figures that were chosen: names, lists of sports, a value taken from another module.
NO_ORIGIN = {"ENGINE_VERSION", "FOOT_SPORTS", "ENDURANCE_SPORTS", "ALERTS", "RACE_DISTANCES", "BAND_Z"}


def constants_without_origin(source: str) -> list[str]:
    """
    Module constants that say nowhere where their value comes from. The origin is on the line, or in the
    nearest comment above it in the same block of constants.
    """
    lines = source.splitlines()
    missing = []
    for i, line in enumerate(lines):
        found = CONSTANT.match(line)
        if not found or found.group(1) in NO_ORIGIN:
            continue
        j = i
        while j >= 0 and (lines[j].startswith("#") or CONSTANT.match(lines[j]) or lines[j].startswith((" ", "}", ")"))):
            comment = lines[j].partition("#")[2]
            if ORIGIN.search(comment):
                break
            j -= 1
        else:
            j = -1
        if j < 0 or not ORIGIN.search(lines[j].partition("#")[2]):
            missing.append(found.group(1))
    return missing


@pytest.mark.parametrize("file", sorted(CALCULATION))
def test_every_constant_says_where_it_comes_from(file):
    assert constants_without_origin((ENGINE / file).read_text()) == []


def test_a_constant_without_origin_is_noticed():
    source = "# Judgement.\nA = 1\nB = 2  # seconds\n\nC = 3\nD = 4  # Banister 1991\n\n# a note\nE = 5\n"
    assert constants_without_origin(source) == ["C", "E"]
