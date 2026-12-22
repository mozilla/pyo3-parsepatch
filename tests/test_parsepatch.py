# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this file,
# You can obtain one at http://mozilla.org/MPL/2.0/.

import os
import pytest
import rs_parsepatch as pp
import whatthepatch as wp


def get_filename(name):
    if name.startswith("a/") or name.startswith("b/"):
        return name[2:]
    return name


def get_patch():
    directory = "tests/patches"
    for f in os.listdir(directory):
        path = os.path.join(directory, f)
        print("Test patch: {}".format(path))
        with open(path, "rb") as In:
            patch = In.read()
            yield patch


def check_diffs(patch):
    diffs = pp.get_diffs(patch)
    lines = pp.get_lines(patch)
    counts = pp.get_counts(patch)

    assert len(diffs) == len(lines) == len(counts)
    for diff, line, count in zip(diffs, lines, counts):
        metadata = diff.copy()
        changes = metadata.pop("lines")
        added = [new for old, new, _ in changes if old is None]
        deleted = [old for old, new, _ in changes if new is None]
        assert line == {**metadata, "added_lines": added, "deleted_lines": deleted}
        assert count == {
            **metadata,
            "added_lines": len(added),
            "deleted_lines": len(deleted),
        }
    return diffs


def read(patch):
    diffs = check_diffs(patch)
    if not isinstance(patch, str):
        patch = patch.decode("utf-8")

    wp_diffs = wp.parse_patch(patch)
    wp_diffs = list(wp_diffs)

    assert len(wp_diffs) == len(diffs)

    # compare wtp and pp outputs
    for ppd, wpd in zip(diffs, wp_diffs):
        wnew_path = get_filename(wpd.header.new_path)
        wold_path = get_filename(wpd.header.old_path)

        assert ppd["filename"] == wnew_path
        if wnew_path != wold_path:
            assert ppd["renamed_from"] == wold_path or ppd["copied_from"] == wold_path
        else:
            assert ppd["renamed_from"] is None

        if ppd["binary"]:
            # whatthepatch decodes the binary hunks but we only report their sizes
            assert not ppd["lines"]
            continue

        if not wpd.changes:
            assert not ppd["lines"]
            continue

        changes = list(wpd.changes)
        assert len(ppd["lines"]) == len(changes)
        for pline, wline in zip(ppd["lines"], changes):
            wn, wo, wc, whc = wline
            pn, po, pc = pline

            assert wn == pn
            assert wo == po

            pc = pc.decode("utf-8")
            assert wc == pc


def test_pp():
    for patch in get_patch():
        read(patch)

    for patch in get_patch():
        patch = patch.decode("utf-8")
        read(patch)

    for patch in get_patch():
        patch = bytearray(patch)
        read(patch)


def test_non_utf8_str():
    # Bug 2056454: a patch with non UTF-8 data decoded with `surrogateescape`
    # contains lone surrogates.
    patch = (
        b"diff --git a/f.der b/f.der\n"
        b"new file mode 100644\n"
        b"--- /dev/null\n"
        b"+++ b/f.der\n"
        b"@@ -0,0 +1 @@\n"
        b"+\x06\x07*\x86H\xce=\x02\x01\n"
    )
    escaped = patch.decode("utf-8", errors="surrogateescape")

    assert pp.get_diffs(escaped) == pp.get_diffs(patch)
    assert pp.get_diffs(escaped, hunks=True) == pp.get_diffs(patch, hunks=True)
    assert pp.get_counts(escaped) == pp.get_counts(patch)
    assert pp.get_lines(escaped) == pp.get_lines(patch)

    diffs = pp.get_diffs(escaped)
    assert diffs[0]["lines"] == [(None, 1, b"\x06\x07*\x86H\xce=\x02\x01")]


def test_invalid_str():
    # A lone surrogate which can't come from "surrogateescape" must raise an
    # exception, not a panic.
    patch = "diff --git a/f b/f\n--- a/f\n+++ b/f\n@@ -1 +1 @@\n-a\n+\ud800\n"
    with pytest.raises(UnicodeEncodeError):
        pp.get_diffs(patch)


def test_git_renames():
    # Issue #139: Git renames with and without content changes.
    patch = """\
diff --git a/old b/new
similarity index 100%
rename from old
rename to new
diff --git a/noop b/noop
new file mode 100644
index 0000000..e69de29
diff --git a/bob b/bobles
similarity index 50%
rename from bob
rename to bobles
index 696fb6b..69e5bf7 100644
--- a/bob
+++ b/bobles
@@ -1 +1,2 @@
 bob
+les
"""
    defaults = {
        "new": False,
        "deleted": False,
        "copied_from": None,
        "renamed_from": None,
        "modes": {},
        "binary": False,
    }
    noop = {**defaults, "filename": "noop", "new": True, "modes": {"new": 0o100644}}
    edited = {**defaults, "filename": "bobles", "renamed_from": "bob"}
    lines = [(1, 1, b"bob"), (None, 2, b"les")]
    assert check_diffs(patch) == [
        {**defaults, "filename": "new", "renamed_from": "old", "lines": []},
        {**noop, "lines": []},
        {**edited, "lines": lines},
    ]
    assert pp.get_diffs(patch, hunks=True)[2] == {**edited, "hunks": [lines]}
