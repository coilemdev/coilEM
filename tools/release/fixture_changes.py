"""What changed in coilEM's fixture results: since the release before, and since the baseline.

Each release's results are compared, platform by platform, with two earlier
releases of coilEM itself:

- the release before, which shows what this release changed;
- the baseline, a release that stays fixed until someone moves it and says
  why, which shows the total change however many releases it took.

A cell counts as changed when anything in it is not identical: its request, a
value, a curve sample or its mesh size. There is no tolerance, so results
cannot move a little with every release and add up unseen. Solve times are
not compared.

Every motor that changed since the release before needs a recorded reason in
``<version>/changes.json``; one that names a motor which did not change is
refused too. The comparison is written to ``<version>/changes.md``. A change
is not a verdict: it says coilEM's results moved, not which of them is right.
"""

from __future__ import annotations

import json
import math
import re
import statistics
from datetime import date
from pathlib import Path

CELL_SCHEMA = "coilem.fixture_results/v2"
BASELINE_FILE = "baseline.json"
BASELINE_SCHEMA = "coilem.fixture_results_baseline/v1"
REASONS_FILE = "changes.json"
REASONS_SCHEMA = "coilem.fixture_results_changes/v1"
PAGE_FILE = "changes.md"
VERSION = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")
MOTOR = re.compile(r"^[a-z0-9_]+$")
TABLE_HEAD = ["What", "Cells changed", "Median change", "Largest change", "Largest change in"]
INTRO = ("Each platform's results are compared with the same platform's results of the release before and of the "
         "baseline release. A cell counts as changed when anything in it is not identical: its request, a value, a curve "
         "sample or its mesh size. Solve times are not compared. A change is not a verdict: it says coilEM's results "
         "moved, not which of them is right.")


class FixtureChangesError(ValueError):
    pass


def version_key(version: str) -> tuple:
    return tuple(int(part) for part in version.split("."))


def releases(folder: Path) -> dict:
    """``{version: {platform: results}}`` of the Benchmark 2.0 results under ``folder``, oldest release first."""

    found: dict = {}
    for path in sorted(folder.glob("*/*.json")):
        if not VERSION.match(path.parent.name) or path.name == REASONS_FILE:
            continue
        results = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(results, dict) and results.get("schema") == CELL_SCHEMA:
            found.setdefault(path.parent.name, {})[path.stem] = results
    return dict(sorted(found.items(), key=lambda item: version_key(item[0])))


# Baseline


def read_baseline(folder: Path) -> dict | None:
    path = folder / BASELINE_FILE
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def baseline_problems(folder: Path, found: dict) -> list[str]:
    """Problems with ``baseline.json``: it names a release with results, and its history says when and why it moved."""

    record = read_baseline(folder)
    if record is None:
        return [f"{BASELINE_FILE}: no baseline is set; set one with `fixture_results baseline VERSION --reason ...`"] if found else []
    try:
        history = record["history"]
        valid = (set(record) == {"schema", "baseline", "history"} and record["schema"] == BASELINE_SCHEMA
                 and isinstance(history, list) and history
                 and all(isinstance(entry, dict) and set(entry) == {"version", "set_on", "reason"} for entry in history))
        if not valid:
            return [f"{BASELINE_FILE}: fields must be schema, baseline and a history of version, set_on and reason"]
        problems = []
        versions = [entry["version"] for entry in history]
        for entry in history:
            if not VERSION.match(str(entry["version"])) or not isinstance(entry["reason"], str) or not entry["reason"].strip():
                problems.append(f"{BASELINE_FILE}: every history entry needs a release version and a reason")
            else:
                date.fromisoformat(entry["set_on"])
        if not problems and [version_key(version) for version in versions] != sorted({version_key(version) for version in versions}):
            problems.append(f"{BASELINE_FILE}: the history must name each release once, oldest first")
        if record["baseline"] != versions[-1]:
            problems.append(f"{BASELINE_FILE}: the baseline must be the last release of its history")
        problems += [f"{BASELINE_FILE}: {version} has no fixture results" for version in versions if version not in found]
        return problems
    except (KeyError, TypeError, ValueError) as error:
        return [f"{BASELINE_FILE}: {error}"]


def set_baseline(folder: Path, version: str, reason: str, today: str) -> dict:
    """Make ``version`` the baseline, keeping when and why every earlier one was set."""

    if not VERSION.match(version) or version not in releases(folder):
        raise FixtureChangesError(f"{version} has no fixture results to be a baseline")
    if not reason.strip():
        raise FixtureChangesError("Moving the baseline needs a reason")
    record = read_baseline(folder) or {"schema": BASELINE_SCHEMA, "baseline": version, "history": []}
    if record["history"] and version_key(version) <= version_key(record["history"][-1]["version"]):
        raise FixtureChangesError(f"The baseline is {record['baseline']}; it only moves to a later release")
    record["history"].append({"version": version, "set_on": today, "reason": reason.strip()})
    record["baseline"] = version
    (folder / BASELINE_FILE).write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return record


def baseline_for(record: dict | None, version: str) -> dict | None:
    """The baseline entry a release is compared with: the last one set on an earlier release."""

    earlier = [entry for entry in (record or {}).get("history", []) if version_key(entry["version"]) < version_key(version)]
    return earlier[-1] if earlier else None


# Differences


def _curve_change(old: dict | None, new: dict | None) -> float | None:
    """The largest change of a curve as a share of the old curve's range; None when it is sampled at other angles."""

    if not old or not new or set(old) != set(new):
        return None
    angle = next(name for name in old if name.endswith("angle_deg"))
    if old[angle] != new[angle]:
        return None
    worst = 0.0
    for name in old:
        if name == angle:
            continue
        span = max(old[name]) - min(old[name]) or max(abs(value) for value in old[name]) or 1.0
        worst = max(worst, max(abs(b - a) for a, b in zip(old[name], new[name])) / span)
    return worst


def differences(new: dict, old: dict) -> dict:
    """Every cell that is not identical in the two results: ``{cell: what differs}``.

    ``kind`` is ``added`` or ``removed`` for a cell only one of them has,
    ``request`` when the benchmark asked something else of it, else ``changed``.
    """

    found = {}
    for cell_id in sorted(set(new["cells"]) | set(old["cells"])):
        before, after = old["cells"].get(cell_id), new["cells"].get(cell_id)
        if before is None or after is None:
            found[cell_id] = {"kind": "added" if before is None else "removed", "motor": (after or before)["motor"]}
            continue
        values = {name: (before["values"].get(name), after["values"].get(name))
                  for name in sorted({*before["values"], *after["values"]})
                  if before["values"].get(name) != after["values"].get(name)}
        old_curves, new_curves = before.get("curves") or {}, after.get("curves") or {}
        curves = {name: _curve_change(old_curves.get(name), new_curves.get(name))
                  for name in sorted({*old_curves, *new_curves}) if old_curves.get(name) != new_curves.get(name)}
        mesh = (before["mesh_elements"], after["mesh_elements"]) if before["mesh_elements"] != after["mesh_elements"] else None
        request = before["request_sha256"] != after["request_sha256"]
        if values or curves or mesh or request:
            found[cell_id] = {"kind": "request" if request else "changed", "motor": after["motor"],
                              "values": values, "curves": curves, "mesh": mesh}
    return found


def _relative(old, new) -> float | None:
    """The change as a share of the old value: infinite from zero, None when one side has no such value."""

    if old is None or new is None:
        return None
    return abs(new - old) / abs(old) if old else math.inf


def _share(value: float | None) -> str:
    if value is None:
        return "—"
    if math.isinf(value):
        return "from 0"
    percent = 100 * value
    return f"{percent:.2e} %" if 0 < percent < 0.001 else f"{percent:.3g} %"


def table(found: dict) -> list[list[str]]:
    """Rows of the comparison table: one for each value, curve and the mesh size that changed in some cell."""

    from backend.benchmark_suite import grid

    rows = []

    def row(title, entries, suffix="", unmeasured="reported on one side only"):
        if not entries:
            return
        known = [(share, cell) for share, cell in entries if share is not None]
        finite = [share for share, _ in known if not math.isinf(share)]
        largest = max(known, default=(None, ""))
        # A curve sampled at other angles than before has no change to measure sample by sample.
        other = len(entries) - len(known)
        where = "; ".join(part for part in (largest[1], f"{other} {unmeasured}" if other else "") if part)
        rows.append([title, str(len(entries)), _share(statistics.median(finite) if finite else None) + (suffix if finite else ""),
                     _share(largest[0]) + (suffix if largest[0] is not None and not math.isinf(largest[0]) else ""), where])

    both = {cell: item for cell, item in found.items() if item["kind"] in ("changed", "request")}
    for key, title, unit in grid.OUTPUTS:
        row(f"{title} ({unit})", [(_relative(*item["values"][key]), cell) for cell, item in both.items() if key in item["values"]])
    for shapes in grid.CURVES.values():
        for key, title, unit, _, _ in shapes:
            row(f"{title} curve ({unit})", [(item["curves"][key], cell) for cell, item in both.items() if key in item["curves"]],
                " of its range", "sampled at other angles than before")
    row("Mesh elements", [(_relative(*item["mesh"]), cell) for cell, item in both.items() if item["mesh"]])
    return [TABLE_HEAD, *rows] if rows else []


# Reasons


def read_reasons(folder: Path, version: str) -> dict | None:
    path = folder / version / REASONS_FILE
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def _reason_entries(record: dict | None) -> list[dict]:
    """The entries of a reasons file; raises when it is not one."""

    if record is None:
        return []
    if not isinstance(record, dict) or set(record) != {"schema", "changes"} or record["schema"] != REASONS_SCHEMA \
            or not isinstance(record["changes"], list) or not record["changes"]:
        raise FixtureChangesError(f"fields must be schema {REASONS_SCHEMA} and a list of changes")
    for entry in record["changes"]:
        motors = entry.get("motors") if isinstance(entry, dict) else None
        named = motors == "all" or (isinstance(motors, list) and motors and all(isinstance(m, str) and MOTOR.match(m) for m in motors))
        if not named or set(entry) != {"motors", "reason", "source"} \
                or not all(isinstance(entry[key], str) and entry[key].strip() for key in ("reason", "source")):
            raise FixtureChangesError('every change needs motors (names, or "all"), a reason and a source')
    return record["changes"]


def _motors(found: dict) -> list[str]:
    return sorted({item["motor"] for item in found.values()})


def previous(found: dict, version: str, platform: str) -> str | None:
    """The latest earlier release with results for this platform."""

    earlier = [name for name in found if version_key(name) < version_key(version) and platform in found[name]]
    return earlier[-1] if earlier else None


def gate(folder: Path, version: str, found: dict | None = None) -> list[str]:
    """Problems with a release's recorded reasons: a change with none, or a reason for what did not change."""

    found = releases(folder) if found is None else found
    where = f"{version}/{REASONS_FILE}"
    try:
        entries = _reason_entries(read_reasons(folder, version))
    except (FixtureChangesError, ValueError, TypeError) as error:
        return [f"{where}: {error}"]
    changed: set = set()
    for platform, results in found.get(version, {}).items():
        before = previous(found, version, platform)
        if before:
            changed |= set(_motors(differences(results, found[before][platform])))
    everything = any(entry["motors"] == "all" for entry in entries)
    named = {motor for entry in entries if entry["motors"] != "all" for motor in entry["motors"]}
    problems = []
    unexplained = sorted(changed - named) if not everything else []
    if unexplained:
        problems.append(f"{version}: these motors changed since the release before and {REASONS_FILE} records no reason: "
                        + ", ".join(unexplained))
    stale = sorted(named - changed)
    if stale:
        problems.append(f"{where}: gives a reason for motors that did not change: {', '.join(stale)}")
    if everything and not changed:
        problems.append(f"{where}: gives a reason for every motor, but none changed")
    return problems


# The comparison, as blocks of text that the Markdown page and the PDF both draw


def _reason_lines(entries: list[dict], label: str = "") -> list[str]:
    return [f"{label}{'Every motor' if entry['motors'] == 'all' else ', '.join(entry['motors'])}: {entry['reason']} ({entry['source']})"
            for entry in entries]


def _against(results: dict, other: dict, reasons: list[str], unexplained: set | None) -> dict:
    found = differences(results, other)
    total = len(results["cells"])
    if not found:
        return {"paragraphs": ["No cell changed: every request, value, curve sample and mesh size is identical."]}
    kinds: dict = {}
    for cell, item in found.items():
        kinds.setdefault(item["kind"], []).append(cell)
    both = len(kinds.get("changed", [])) + len(kinds.get("request", []))
    paragraphs = [f"{both} of {total} cells changed, in {len(_motors(found))} of "
                  f"{len({cell['motor'] for cell in results['cells'].values()})} motors: {', '.join(_motors(found))}."]
    for kind, text in (("request", "Solved from a changed request, so the benchmark asks something else of them"),
                       ("added", "New cells"), ("removed", "Cells no longer solved")):
        if kinds.get(kind):
            paragraphs.append(f"{text} ({len(kinds[kind])}): {', '.join(kinds[kind])}.")
    block = {"paragraphs": paragraphs, "table": table(found), "bullets": reasons}
    if unexplained is not None:
        missing = sorted(set(_motors(found)) & unexplained)
        if missing:
            block["paragraphs"].append("No reason is recorded for: " + ", ".join(missing) + ".")
    return block


def comparison(folder: Path, version: str, platform: str, found: dict | None = None) -> list[dict]:
    """One platform's comparison: ``[{"heading", "paragraphs", "table", "bullets"}]``."""

    found = releases(folder) if found is None else found
    results = found[version][platform]
    record = read_baseline(folder)
    base = baseline_for(record, version)
    before = previous(found, version, platform)
    if before is None:
        is_baseline = record is not None and any(entry["version"] == version for entry in record["history"])
        return [{"heading": "Changes", "paragraphs": [
            f"{version} is the baseline: later releases are compared with it. There is nothing earlier to compare it with."
            if is_baseline else "There is no earlier release with results for this platform to compare it with."]}]
    try:
        entries = _reason_entries(read_reasons(folder, version))
    except (FixtureChangesError, ValueError, TypeError):
        entries = []
    everything = any(entry["motors"] == "all" for entry in entries)
    named = {motor for entry in entries if entry["motors"] != "all" for motor in entry["motors"]}
    changed = set(_motors(differences(results, found[before][platform])))
    blocks = [{"heading": f"Since {before}, the release before",
               **_against(results, found[before][platform], _reason_lines(entries), set() if everything else changed - named)}]
    if base is None or platform not in found.get(base["version"], {}):
        blocks.append({"heading": "Since the baseline", "paragraphs": ["No baseline with results for this platform is set."]})
    elif base["version"] == before:
        blocks.append({"heading": f"Since {before}, the baseline",
                       "paragraphs": ["The release before is the baseline, so this is the comparison above."]})
    else:
        since = []
        for name in found:
            if version_key(base["version"]) < version_key(name) <= version_key(version):
                try:
                    since += _reason_lines(_reason_entries(read_reasons(folder, name)), f"{name}: ")
                except (FixtureChangesError, ValueError, TypeError):
                    pass
        blocks.append({"heading": f"Since {base['version']}, the baseline set on {base['set_on']}",
                       **_against(results, found[base["version"]][platform], since, None)})
    return blocks


def page(folder: Path, version: str, found: dict | None = None) -> str:
    """The Markdown of ``<version>/changes.md``."""

    found = releases(folder) if found is None else found
    record = read_baseline(folder)
    base = baseline_for(record, version)
    lines = [f"# coilEM {version} fixture results: what changed", "", INTRO, ""]
    if base is not None:
        lines += [f"The baseline is {base['version']}, set on {base['set_on']}: {base['reason']}", ""]
    for platform in sorted(found[version]):
        lines += [f"## {platform}", ""]
        for block in comparison(folder, version, platform, found):
            lines += [f"### {block['heading']}", ""]
            for paragraph in block.get("paragraphs", ()):
                lines += [paragraph, ""]
            if block.get("table"):
                head, *rows = block["table"]
                lines += ["| " + " | ".join(head) + " |", "| --- | ---: | ---: | ---: | --- |"]
                lines += ["| " + " | ".join(row) + " |" for row in rows]
                lines.append("")
            if block.get("bullets"):
                lines += ["Recorded reasons:", "", *(f"- {bullet}" for bullet in block["bullets"]), ""]
    return "\n".join(lines).rstrip("\n") + "\n"


def sections(folder: Path, version: str, platform: str, found: dict | None = None) -> list[dict]:
    """The comparison of one platform as sections of the PDF's first page."""

    blocks = []
    for block in comparison(folder, version, platform, found):
        paragraphs = list(block.get("paragraphs", ()))
        blocks.append({"heading": block["heading"] if block["heading"] != "Changes" else "Changes since earlier releases",
                       "paragraphs": paragraphs, "table": block.get("table") or None,
                       "after": [f"Recorded reason: {bullet}" for bullet in block.get("bullets", ())]})
    return blocks
