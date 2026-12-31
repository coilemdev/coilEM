"""The file list and its check: their shortcuts give what the plain way gives."""

import hashlib
import json
import random
import re
import shutil
import subprocess

import pytest

from tools import verify_snapshot
from tools.refresh_snapshot_manifest import refreshed

# Found before a test uses Gmsh: afterwards Windows does not find a bare "git" any more (tests/test_windows_tool_lookup.py).
GIT = shutil.which("git") or "git"

# Put together from halves, so that this file passes the check it tests.
PIECES = [
    "S1", "S" + "12", "S" + "3-a1", "S9-S2", "S" + "3-" + "S" + "12", "D" + "W-7", "s12", "aS12", "S12+", "/S12", "36S42P", "S\u0661\u0662",
    "prior", "internal", "development", "Sprint" + " 4", "\u017fprint 3", "spr\u0131nt 8", "SPR\u0130NT9", "xsprint 3",
    "stories" + "/", "Stories" + "/a", "q" + "a/x", "QA" + "/",
    "/User" + "s/ab/", "/U\u017fers/ab/", "/hom" + "e/x.y/", "/home/", "C:\\User" + "s\\bo\\", "c:\\u\u017fers\\bo\\", "C:\\Users\\",
    "ghp" + "_" + "a" * 20, "ghp" + "_" + "a" * 19, "AKI" + "A" + "0A" * 8, "github" + "_pat_" + "b" * 50, "xox" + "b-" + "1-" * 10,
    "sk-pro" + "j-" + "q" * 24, "AIz" + "a" + "-_" * 13, "-----BEGIN " + "PRIVATE KEY-----", "-----BEGIN PUBLIC KEY-----",
    "me", "0" * 30, "@", "@" + "gmail.com", "b+c@" + "outlook.comx", "\u212a@" + "hotmail.com", "OPEN" + "EM_", "OPEN_",
    "\n", "\t", " ", " ", "(", '"', "-", "_", ".", "/", "\u00e9",
]


def plain_failures(relative, text):
    """Every pattern on the whole text, without looking for its words first."""

    failures = [f"{label} pattern: {relative}" for label, pattern in verify_snapshot.SECRET_PATTERNS.items() if pattern.search(text)]
    if any(pattern.search(text) for pattern in verify_snapshot.ABSOLUTE_USER_PATH_PATTERNS):
        failures.append(f"absolute user path: {relative}")
    if re.search(r"OPEN(?:_?EM)_", text):
        failures.append(f"legacy environment prefix: {relative}")
    if verify_snapshot.STORY_ID.search(text) or verify_snapshot.PLANNING_WORDS.search(text):
        failures.append(f"internal planning reference: {relative}")
    if verify_snapshot.PERSONAL_EMAIL.search(text):
        failures.append(f"personal contact address: {relative}")
    return failures


def test_looking_for_words_first_finds_what_the_patterns_find():
    choose = random.Random(210)
    found = set()
    for _ in range(20_000):
        text = "".join(choose.choice(PIECES) for _ in range(choose.randint(1, 7)))
        plain = plain_failures("docs/example.md", text)
        assert verify_snapshot.text_hygiene_failures("docs/example.md", text) == plain, repr(text)
        found.update(plain)
    assert len(found) == len(verify_snapshot.SECRET_PATTERNS) + 4, "every kind of failure came up"


def test_every_letter_that_lower_case_misses_is_named():
    every = "".join(map(chr, [*range(0xD800), *range(0xE000, 0x110000)]))
    matched = set(re.findall("[a-z]", every, re.IGNORECASE))
    assert {letter for letter in matched if not letter.isascii()} == set(verify_snapshot.UNUSUAL_LETTERS)


def test_folders_of_tools_and_builds_are_not_in_the_snapshot(tmp_path):
    kept = ["a.md", "docs/build/b.md", "docs/dist/c.md", "src/d.py"]
    left_out = ["snapshot-manifest.json", "docs/.DS_Store", "build/x.md", "dist/x.md", "node_modules/p/x.js", "docs/target/x.md",
                ".venv-3/x.py", "a.egg-info/x"]
    for name in kept + left_out:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("x", encoding="utf-8")
    assert sorted(verify_snapshot.snapshot_files(tmp_path)) == kept


def test_several_processes_find_what_one_finds(tmp_path):
    texts = {f"docs/{number}.md": f"file {number} " + ("S" + "123" if number % 7 == 0 else "fine") for number in range(40)}
    (tmp_path / "docs").mkdir()
    for name, text in texts.items():
        (tmp_path / name).write_bytes(text.encode())
    files = verify_snapshot.snapshot_files(tmp_path)
    rules = verify_snapshot.FileRules(set(), set(), {})
    one = verify_snapshot.check_files(rules, files, 1)
    assert one == verify_snapshot.check_files(rules, files, 2)
    assert one == {name: (hashlib.sha256(text.encode()).hexdigest(), [f"internal planning reference: {name}"] if "S" + "123" in text else [])
                   for name, text in texts.items()}


@pytest.mark.parametrize("object_format", ["sha1", "sha256"])
def test_the_refreshed_manifest_names_what_changed_since_the_base(tmp_path, object_format):
    def git(*args):
        return subprocess.run([GIT, "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.autocrlf=false", *args],
                              check=True, capture_output=True, text=True).stdout.strip()

    if subprocess.run([GIT, "init", "-q", f"--object-format={object_format}", str(tmp_path)], capture_output=True).returncode:
        pytest.skip(f"this git has no {object_format} repositories")
    before = {"same.txt": b"same\n", "changed.txt": b"old\n", "lines.txt": b"a\nb\n", "twin.txt": b"old\n", "empty.txt": b"", "gone.txt": b"gone\n"}
    after = {"same.txt": b"same\n", "changed.txt": b"new\n", "lines.txt": b"a\r\nb\r\n", "twin.txt": b"newer\n", "empty.txt": b"not empty\n",
             "new.txt": b"new\n"}
    sha256 = lambda data: hashlib.sha256(data).hexdigest()  # noqa: E731
    for name, content in before.items():
        (tmp_path / name).write_bytes(content)
    git("add", "-A")
    git("commit", "-qm", "base")
    (tmp_path / "gone.txt").unlink()
    for name, content in after.items():
        (tmp_path / name).write_bytes(content)
    git("add", "-A")
    manifest = {"schema_version": 1, "files": [{"path": name} for name in before], "public_patches": []}
    changed = ["changed.txt", "lines.txt", "twin.txt", "empty.txt"]
    assert refreshed(tmp_path, manifest, "HEAD", None)[1] == changed, "each needs a reason"

    result, missing = refreshed(tmp_path, manifest, "HEAD", "Why")
    base = git("rev-parse", "HEAD")
    assert missing == []
    listed = [name for name in before if name in after] + ["new.txt"]
    assert result["files"] == [{"path": name, "bytes": len(after[name]), "sha256": sha256(after[name])} for name in listed]
    assert result["public_patches"] == [
        {"base_commit": base, "path": name, "source_sha256": sha256(before[name]), "reason": "Why"} for name in changed]
    # Again, with another reason: its own entries change and none is added. Without one, they stay.
    assert [entry["reason"] for entry in refreshed(tmp_path, result, "HEAD", "Better")[0]["public_patches"]] == ["Better"] * 4
    assert refreshed(tmp_path, json.loads(json.dumps(result)), "HEAD", None) == (result, [])
