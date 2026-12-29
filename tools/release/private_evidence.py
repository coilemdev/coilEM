"""Benchmark evidence that stays in the private experiments repository.

Release qualification and review stay private (docs/RELEASING.md). Two
benchmark reports are public, file by file, in the names below: the Windows
Benchmark 2.0 report of 0.6.1, and the Windows and Apple Silicon Benchmark 2.1
report of 0.7.0.
This module lists the private evidence, including the generated records
of the other benchmarks added after the public A-F
record, the measured statements taken out of public documents
(``MEASURED_CLAIMS.md`` in each benchmark folder), and the tests that check
those records (``tests/private_records``). Their definitions (README,
specification, fixtures, FEMM requests, gates, protocol documents and
transcribed published data) stay public. A measured claim quoted in a public
file is refused separately, by ``tools/release/disclosures.py``.

The ODrive N5065 hardware comparison (``docs/hardware-validation/odrive-n5065``)
is private as a whole: its inputs, the measured targets, the comparisons and
the scripts that write them.

The proof records behind the geometry renewals of the public A-F cogging
references (``benchmarks/geometry-renewal-proofs``) are private as well. A
renewal in ``geometry-renewals.json`` names each of them by its SHA-256, and
``tools/rotor_default_geometry_proof.py``, which writes them, is public. Public
CI refuses any other new file beside the frozen A-F records, so a proof record
never goes into a reference bundle's own folder.

Every file under ``EVIDENCE_ROOTS`` must match exactly one of ``PRIVATE`` or
``PUBLIC``, so a new file there needs a decision before it can be exported.
Nothing outside those roots is private: the A-F evidence on public ``main``
is never filtered or changed.

The public source export (``tools/release/public_tree.py``) drops these paths,
the wheel verifier refuses them, ``tools/verify_snapshot.py --public-tree``
refuses them, and tests that read them skip when they are absent.

Standard library only: ``setup.py`` and ``tools/verify_snapshot.py`` load this
file by path.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from functools import lru_cache

# Benchmarks registered after the public A-F record, the private tests of their records,
# the N5065 hardware comparison, the geometry renewal proof records and the surface-magnet
# development suite. Classify the report directories of 0.6.1 and 0.7.0 file by file as well.
EVIDENCE_ROOTS = ("benchmarks/fixture-results", "benchmarks/private-runs",
                  "benchmarks/g-v2.0", "benchmarks/h-v1.0", "benchmarks/thermal-v0.6", "tests/private_records",
                  "docs/hardware-validation/odrive-n5065", "benchmarks/geometry-renewal-proofs", "benchmarks/shapes-v1.0",
                  "docs/benchmarks/0.6.1", "docs/benchmarks/0.7.0", "docs/benchmarks/README.md")

# Generated measurements. ``*`` matches within one path segment, ``**`` any depth.
PRIVATE = (
    # Phase G (protocol G-2.0.0): coilEM's stored record and the FEMM 4.2
    # stator and FEMM 5 rotor outputs it is graded against.
    "benchmarks/g-v2.0/RESULTS.md",
    "benchmarks/g-v2.0/results/**",
    "benchmarks/g-v2.0/references/**",
    "benchmarks/g-v2.0/MEASURED_CLAIMS.md",
    # Phase H (protocol H-1.0.0): coilEM's stored record and the FEMM 5 outputs.
    "benchmarks/h-v1.0/RESULTS.md",
    "benchmarks/h-v1.0/results/**",
    "benchmarks/h-v1.0/references/**",
    "benchmarks/h-v1.0/MEASURED_CLAIMS.md",
    # Thermal 0.6: result records, metrics tables, the native comparison and
    # rating bundles, their recomputations, FEMM outputs, screenshots and the
    # write-ups that mainly report those numbers.
    "benchmarks/thermal-v0.6/*-results.json",
    "benchmarks/thermal-v0.6/*-metrics.csv",
    "benchmarks/thermal-v0.6/*-native.json",
    "benchmarks/thermal-v0.6/*-recomputed.json",
    "benchmarks/thermal-v0.6/path-audit-initial.json",
    "benchmarks/thermal-v0.6/rotor-heat-path-checks.json",
    "benchmarks/thermal-v0.6/ipm-interpolation-isolation.json",
    "benchmarks/thermal-v0.6/femm/**",
    "benchmarks/thermal-v0.6/screenshots/**",
    "benchmarks/thermal-v0.6/*RESULTS*.md",
    "benchmarks/thermal-v0.6/THERMAL_PATH_AUDIT.md",
    "benchmarks/thermal-v0.6/ROTOR_HEAT_SCOPE.md",
    "benchmarks/thermal-v0.6/MEASURED_CLAIMS.md",
    # Tests that check the records above and state measured bounds, and the
    # plaintext list of measured claims behind tools/release/disclosure_fingerprints.json.
    "tests/private_records/**",
    # ODrive N5065 (delta) hardware comparison: frozen inputs, measured targets,
    # the comparisons and the scripts that write them.
    "docs/hardware-validation/odrive-n5065/**",
    # Before and after hash records of the config, geometry and mesh of the reviewed
    # cogging cases, one folder per reference bundle, named by geometry-renewals.json.
    "benchmarks/geometry-renewal-proofs/**",
    "benchmarks/private-runs/**",
    "benchmarks/fixture-results/**",
)

# The approved benchmark reports, the page of comparisons with published measurements,
# and the public benchmark definitions and inputs.
PUBLIC = (
    "docs/benchmarks/README.md",
    "docs/benchmarks/0.6.1/README.md",
    "docs/benchmarks/0.6.1/windows-x86_64.json",
    "docs/benchmarks/0.6.1/windows-x86_64.md",
    "docs/benchmarks/0.6.1/windows-x86_64.pdf",
    "docs/benchmarks/0.7.0/README.md",
    "docs/benchmarks/0.7.0/macos-arm64.json",
    "docs/benchmarks/0.7.0/macos-arm64.md",
    "docs/benchmarks/0.7.0/macos-arm64.pdf",
    "docs/benchmarks/0.7.0/windows-x86_64.json",
    "docs/benchmarks/0.7.0/windows-x86_64.md",
    "docs/benchmarks/0.7.0/windows-x86_64.pdf",
    "benchmarks/g-v2.0/README.md",
    "benchmarks/g-v2.0/benchmark_spec.json",
    "benchmarks/g-v2.0/fixtures/**",
    "benchmarks/g-v2.0/femm-requests/**",
    "benchmarks/h-v1.0/README.md",
    "benchmarks/h-v1.0/benchmark_spec.json",
    "benchmarks/h-v1.0/fixtures/**",
    "benchmarks/h-v1.0/femm-requests/**",
    "benchmarks/thermal-v0.6/README.md",
    "benchmarks/thermal-v0.6/*-gates.json",
    "benchmarks/thermal-v0.6/*-gate.json",
    "benchmarks/thermal-v0.6/*-fixtures.json",
    "benchmarks/thermal-v0.6/ANALYTICAL_PROTOCOL.md",
    "benchmarks/thermal-v0.6/ANALYTICAL_REDUCTION_FIX.md",
    "benchmarks/thermal-v0.6/BENCH_PROTOCOL.md",
    "benchmarks/thermal-v0.6/FEMM_REQUEST.md",
    "benchmarks/thermal-v0.6/published/**",
    # Surface-magnet development suite: its README, specification and the ten named
    # replay designs. Its results are not stored here, and any other file added to the
    # folder, a new design included, has to be classified before it passes.
    "benchmarks/shapes-v1.0/README.md",
    "benchmarks/shapes-v1.0/spec.json",
    *(f"benchmarks/shapes-v1.0/bread-loaf/{name}.coilem" for name in ("I1", "I2", "I3", "I4", "I5", "I6", "O1", "O2", "O3", "O4")),
)

PRIVATE_NOTE = "kept in the private repository"


def _regex(pattern: str) -> re.Pattern[str]:
    parts = []
    for token in re.split(r"(\*\*|\*)", pattern):
        parts.append(".+" if token == "**" else "[^/]*" if token == "*" else re.escape(token))
    return re.compile("".join(parts))


@lru_cache(maxsize=None)
def _compiled(patterns: tuple[str, ...]) -> tuple[re.Pattern[str], ...]:
    return tuple(_regex(pattern) for pattern in patterns)


def _matches(path: str, patterns: tuple[str, ...]) -> bool:
    return any(regex.fullmatch(path) for regex in _compiled(patterns))


def _normal(path: str) -> str:
    return path.replace("\\", "/").removeprefix("./")


def in_evidence_root(path: str) -> bool:
    path = _normal(path)
    return any(path == root or path.startswith(root + "/") for root in EVIDENCE_ROOTS)


def is_private(path: str) -> bool:
    """True for a repository-relative POSIX path that is private evidence."""

    path = _normal(path)
    return in_evidence_root(path) and _matches(path, PRIVATE)


def is_public_definition(path: str) -> bool:
    path = _normal(path)
    return in_evidence_root(path) and _matches(path, PUBLIC)


def private_paths(paths: Iterable[str]) -> list[str]:
    return sorted(path for path in paths if is_private(path))


def unclassified(paths: Iterable[str]) -> list[str]:
    """Files under an evidence root that match neither list, or both."""

    return sorted(path for path in paths
                  if in_evidence_root(path) and is_private(path) == is_public_definition(path))
