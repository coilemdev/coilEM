"""A solve mesh as the finished text its solver reads.

A mesh is hundreds of thousands of small Python objects. Passing one from a
mesh worker to a field solve as objects costs the solving process a full
unpickling, a deep copy for the mesh cache, checks that walk every element
and one more conversion to JSON, all holding the GIL, and the garbage
collector then scans the objects over and over. The solving process needs
none of them: the solver reads a file. So a mesh worker does that work and
sends the file's text, one ``bytes`` object that is never copied or changed.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from backend import fast_json
from backend.mesh_evidence import CanonicalTextCache, solve_mesh_text


@dataclass(frozen=True)
class PackedSolveMesh:
    """One solve mesh artifact as JSON text, checked for the solve it was packed for."""

    text: bytes
    # The contract version and provenance labels, which are kept beside a solve's files.
    contract: dict[str, Any] | None

    @classmethod
    def pack(
        cls, solve_mesh_artifact: dict[str, Any], canonical_cache: CanonicalTextCache | None = None
    ) -> PackedSolveMesh:
        """Write the artifact's text, reusing the arrays already written for its hashes."""

        contract = solve_mesh_artifact.get("physics_contract")
        head = None
        if isinstance(contract, dict):
            provenance = contract.get("provenance")
            labels = {
                key: value
                for key, value in (provenance if isinstance(provenance, dict) else {}).items()
                if isinstance(value, str)
            }
            head = {"version": contract.get("version"), "provenance": labels}
        text = (
            fast_json.dumps_bytes(solve_mesh_artifact)
            if canonical_cache is None
            else solve_mesh_text(solve_mesh_artifact, canonical_cache).encode("utf-8")
        )
        return cls(text=text, contract=head)

    def unpack(self) -> dict[str, Any]:
        """The artifact as Python objects of its own."""

        return fast_json.loads(self.text)


def unpacked(solve_mesh_artifact: dict[str, Any] | PackedSolveMesh) -> dict[str, Any]:
    """The artifact as a dict, whichever form it is in."""

    return solve_mesh_artifact.unpack() if isinstance(solve_mesh_artifact, PackedSolveMesh) else solve_mesh_artifact
