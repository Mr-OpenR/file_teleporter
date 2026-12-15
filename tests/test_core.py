"""Tests for the file-operation core. These run without Qt."""

from __future__ import annotations

import os
from pathlib import Path

from file_teleporter import core
from file_teleporter.core import Action, Mode, Status
from tests.conftest import posix_only


def run(sources, dest, mode, backups):
    items = core.plan([str(s) for s in sources], str(dest), mode)
    return items, core.execute(items, mode, str(backups))


# ---------------------------------------------------------------- planning


def test_new_item_is_planned_as_copy(dirs, tree):
    src = tree(dirs["src"] / "a.txt")
    items = core.plan([str(src)], str(dirs["dest"]), Mode.COPY_REPLACE)
    assert [i.action for i in items] == [Action.COPY]
    assert items[0].target == str(dirs["dest"] / "a.txt")


def test_existing_target_is_replace_in_replace_mode(dirs, tree):
    src = tree(dirs["src"] / "a.txt", "new")
    tree(dirs["dest"] / "a.txt", "old")
    items = core.plan([str(src)], str(dirs["dest"]), Mode.COPY_REPLACE)
    assert items[0].action == Action.REPLACE


def test_existing_target_is_skipped_in_new_only_mode(dirs, tree):
    src = tree(dirs["src"] / "a.txt", "new")
    tree(dirs["dest"] / "a.txt", "old")
    items = core.plan([str(src)], str(dirs["dest"]), Mode.COPY_NEW)
    assert items[0].action == Action.SKIP


def test_item_already_in_destination_is_skipped_not_deleted(dirs, tree):
    """Regression: dropping an item already in the destination must not delete it."""
    folder = dirs["dest"] / "project"
    keep = tree(folder / "important.txt", "keep me")
    items = core.plan([str(folder)], str(dirs["dest"]), Mode.MOVE_REPLACE)
    assert items[0].action == Action.SKIP
    core.execute(items, Mode.MOVE_REPLACE, str(dirs["backups"]))
    assert keep.read_text(encoding="utf-8") == "keep me"


def test_folder_cannot_be_dropped_into_itself(dirs, tree):
    folder = dirs["src"] / "outer"
    tree(folder / "inner" / "f.txt")
    items = core.plan([str(folder)], str(folder / "inner"), Mode.COPY_REPLACE)
    assert items[0].action == Action.REJECT
    assert "inside" in items[0].reason


def test_duplicate_names_in_one_drop_are_rejected(dirs, tree):
    a = tree(dirs["src"] / "one" / "name.txt", "1")
    b = tree(dirs["src"] / "two" / "name.txt", "2")
    items = core.plan([str(a), str(b)], str(dirs["dest"]), Mode.COPY_REPLACE)
    assert [i.action for i in items] == [Action.COPY, Action.REJECT]


def test_missing_source_is_rejected(dirs):
    items = core.plan([str(dirs["src"] / "nope")], str(dirs["dest"]), Mode.COPY_REPLACE)
    assert items[0].action == Action.REJECT
    assert "does not exist" in items[0].reason


def test_summary_flags_confirmation_for_replace_and_move(dirs, tree):
    src = tree(dirs["src"] / "a.txt")
    tree(dirs["dest"] / "a.txt")
    items = core.plan([str(src)], str(dirs["dest"]), Mode.MOVE_REPLACE)
    summary = core.summarize(items, Mode.MOVE_REPLACE)
    assert summary.replacements == 1
    assert summary.deletes_source
    assert summary.needs_confirmation


def test_plain_new_copy_needs_no_confirmation(dirs, tree):
    src = tree(dirs["src"] / "a.txt")
    items = core.plan([str(src)], str(dirs["dest"]), Mode.COPY_REPLACE)
    assert not core.summarize(items, Mode.COPY_REPLACE).needs_confirmation


# --------------------------------------------------------------- execution


def test_copy_leaves_source_and_creates_target(dirs, tree):
    src = tree(dirs["src"] / "a.txt", "hello")
    _, results = run([src], dirs["dest"], Mode.COPY_REPLACE, dirs["backups"])
    assert results[0].status == Status.SUCCESS
    assert src.exists()
    assert (dirs["dest"] / "a.txt").read_text(encoding="utf-8") == "hello"


def test_move_removes_source(dirs, tree):
    src = tree(dirs["src"] / "a.txt", "hello")
    _, results = run([src], dirs["dest"], Mode.MOVE_NEW, dirs["backups"])
    assert results[0].status == Status.SUCCESS
    assert not src.exists()
    assert (dirs["dest"] / "a.txt").exists()


def test_copy_folder_recursively(dirs, tree):
    folder = dirs["src"] / "proj"
    tree(folder / "sub" / "deep.txt", "deep")
    _, results = run([folder], dirs["dest"], Mode.COPY_REPLACE, dirs["backups"])
    assert results[0].status == Status.SUCCESS
    assert (dirs["dest"] / "proj" / "sub" / "deep.txt").read_text(
        encoding="utf-8"
    ) == "deep"


def test_replace_keeps_old_version_as_backup(dirs, tree):
    src = tree(dirs["src"] / "a.txt", "new")
    old = tree(dirs["dest"] / "a.txt", "old")
    _, results = run([src], dirs["dest"], Mode.COPY_REPLACE, dirs["backups"])
    result = results[0]
    assert result.status == Status.SUCCESS
    assert old.read_text(encoding="utf-8") == "new"
    assert result.backup is not None
    assert Path(result.backup).read_text(encoding="utf-8") == "old"


def test_replace_folder_keeps_old_folder_as_backup(dirs, tree):
    src = tree(dirs["src"] / "proj" / "a.txt", "new")
    tree(dirs["dest"] / "proj" / "a.txt", "old")
    _, results = run([src.parent], dirs["dest"], Mode.COPY_REPLACE, dirs["backups"])
    assert results[0].status == Status.SUCCESS
    assert (dirs["dest"] / "proj" / "a.txt").read_text(encoding="utf-8") == "new"
    assert (Path(results[0].backup) / "a.txt").read_text(encoding="utf-8") == "old"


def test_failed_swap_restores_previous_target(dirs, tree, monkeypatch):
    src = tree(dirs["src"] / "a.txt", "new")
    old = tree(dirs["dest"] / "a.txt", "old")

    def boom(*_args, **_kwargs):
        raise OSError("disk exploded")

    monkeypatch.setattr(core.os, "rename", boom)
    _, results = run([src], dirs["dest"], Mode.COPY_REPLACE, dirs["backups"])
    assert results[0].status == Status.FAILED
    assert old.read_text(encoding="utf-8") == "old"


def test_no_staging_folder_left_behind(dirs, tree, monkeypatch):
    src = tree(dirs["src"] / "a.txt", "new")

    def boom(*_args, **_kwargs):
        raise OSError("nope")

    monkeypatch.setattr(core.os, "rename", boom)
    run([src], dirs["dest"], Mode.COPY_REPLACE, dirs["backups"])
    leftovers = [
        p for p in dirs["dest"].iterdir() if p.name.startswith(core.STAGE_PREFIX)
    ]
    assert leftovers == []


def test_failed_item_does_not_stop_the_rest(dirs, tree):
    good = tree(dirs["src"] / "good.txt")
    bad_dest_items = core.plan(
        [str(good)], str(dirs["dest"] / "missing"), Mode.COPY_REPLACE
    )
    results = core.execute(bad_dest_items, Mode.COPY_REPLACE, str(dirs["backups"]))
    assert results[0].status == Status.FAILED
    _, more = run([good], dirs["dest"], Mode.COPY_REPLACE, dirs["backups"])
    assert more[0].status == Status.SUCCESS


def test_move_failure_after_copy_reports_failure_and_keeps_copy(
    dirs, tree, monkeypatch
):
    src = tree(dirs["src"] / "a.txt", "hello")
    real_unlink = core.os.unlink

    def boom(path, *a, **k):
        if os.fspath(path) == str(src):
            raise PermissionError("locked")
        return real_unlink(path, *a, **k)

    monkeypatch.setattr(core.os, "unlink", boom)
    # Force the cross-volume path (copy, then remove the source).
    monkeypatch.setattr(core, "_same_device", lambda a, b: False)
    _, results = run([src], dirs["dest"], Mode.MOVE_NEW, dirs["backups"])
    assert results[0].status == Status.FAILED
    assert "could not be removed" in results[0].message
    assert (dirs["dest"] / "a.txt").exists()


def test_cancel_marks_remaining_items_cancelled(dirs, tree):
    a = tree(dirs["src"] / "a.txt")
    b = tree(dirs["src"] / "b.txt")
    items = core.plan([str(a), str(b)], str(dirs["dest"]), Mode.COPY_REPLACE)
    results = core.execute(
        items, Mode.COPY_REPLACE, str(dirs["backups"]), should_cancel=lambda: True
    )
    assert [r.status for r in results] == [Status.CANCELLED, Status.CANCELLED]
    assert not (dirs["dest"] / "a.txt").exists()


def test_progress_reports_every_item(dirs, tree):
    a = tree(dirs["src"] / "a.txt")
    b = tree(dirs["src"] / "b.txt")
    seen = []
    items = core.plan([str(a), str(b)], str(dirs["dest"]), Mode.COPY_REPLACE)
    core.execute(
        items,
        Mode.COPY_REPLACE,
        str(dirs["backups"]),
        progress=lambda d, t, r: seen.append((d, t)),
    )
    assert seen == [(1, 2), (2, 2)]


@posix_only()
def test_symlink_is_copied_as_link_and_not_followed(dirs, tree):
    target = tree(dirs["src"] / "real.txt", "payload")
    link = dirs["src"] / "link.txt"
    os.symlink(target, link)
    _, results = run([link], dirs["dest"], Mode.COPY_REPLACE, dirs["backups"])
    assert results[0].status == Status.SUCCESS
    copied = dirs["dest"] / "link.txt"
    assert copied.is_symlink()


@posix_only()
def test_moving_symlink_removes_only_the_link(dirs, tree):
    target = tree(dirs["src"] / "real.txt", "payload")
    link = dirs["src"] / "link.txt"
    os.symlink(target, link)
    run([link], dirs["dest"], Mode.MOVE_NEW, dirs["backups"])
    assert not os.path.lexists(link)
    assert target.read_text(encoding="utf-8") == "payload"


# ----------------------------------------------------------------- restore


def test_restore_puts_backup_back_and_backs_up_current(dirs, tree):
    src = tree(dirs["src"] / "a.txt", "new")
    tree(dirs["dest"] / "a.txt", "old")
    _, results = run([src], dirs["dest"], Mode.COPY_REPLACE, dirs["backups"])
    backup = results[0].backup

    restored = core.restore(backup, str(dirs["dest"] / "a.txt"), str(dirs["backups"]))
    assert restored.status == Status.SUCCESS
    assert (dirs["dest"] / "a.txt").read_text(encoding="utf-8") == "old"
    assert not os.path.lexists(backup)
    assert Path(restored.backup).read_text(encoding="utf-8") == "new"


def test_restore_missing_backup_fails_cleanly(dirs):
    result = core.restore(
        str(dirs["backups"] / "gone"), str(dirs["dest"] / "a.txt"), str(dirs["backups"])
    )
    assert result.status == Status.FAILED


def test_prune_backups_keeps_newest(dirs):
    root = dirs["backups"]
    names = [f"batch-{i:02d}" for i in range(5)]
    for i, name in enumerate(names):
        path = root / name
        path.mkdir(parents=True)
        os.utime(path, (1_000_000 + i, 1_000_000 + i))
    removed = core.prune_backups(str(root), keep=2)
    assert removed == 3
    assert sorted(p.name for p in root.iterdir()) == ["batch-03", "batch-04"]


# ------------------------------------------------------------ keep both


def test_keep_both_saves_under_new_name_and_preserves_original(dirs, tree):
    src = tree(dirs["src"] / "report.pdf", "incoming")
    old = tree(dirs["dest"] / "report.pdf", "existing")
    items = core.plan(
        [str(src)], str(dirs["dest"]), Mode.COPY_REPLACE, core.Conflict.KEEP_BOTH
    )
    assert items[0].action == Action.COPY
    assert items[0].target.endswith("report (2).pdf")
    core.execute(items, Mode.COPY_REPLACE, str(dirs["backups"]))
    assert old.read_text(encoding="utf-8") == "existing"
    assert (dirs["dest"] / "report (2).pdf").read_text(encoding="utf-8") == "incoming"


def test_keep_both_skips_taken_numbers(dirs, tree):
    src = tree(dirs["src"] / "a.txt")
    tree(dirs["dest"] / "a.txt")
    tree(dirs["dest"] / "a (2).txt")
    items = core.plan(
        [str(src)], str(dirs["dest"]), Mode.COPY_REPLACE, core.Conflict.KEEP_BOTH
    )
    assert items[0].target.endswith("a (3).txt")


def test_keep_both_folder_name_has_no_extension_split(dirs, tree):
    folder = dirs["src"] / "v1.2"
    tree(folder / "f.txt")
    tree(dirs["dest"] / "v1.2" / "f.txt")
    items = core.plan(
        [str(folder)], str(dirs["dest"]), Mode.COPY_REPLACE, core.Conflict.KEEP_BOTH
    )
    assert items[0].target.endswith("v1.2 (2)")


def test_replace_plan_includes_comparison_detail(dirs, tree):
    src = tree(dirs["src"] / "a.txt", "newer content")
    tree(dirs["dest"] / "a.txt", "old")
    items = core.plan([str(src)], str(dirs["dest"]), Mode.COPY_REPLACE)
    assert "existing:" in items[0].detail and "incoming:" in items[0].detail


def test_item_nested_in_another_dropped_item_is_rejected(dirs, tree):
    """Moving a folder and a subfolder together must not lose the subfolder."""
    outer = dirs["src"] / "outer"
    inner = outer / "inner"
    tree(inner / "f.txt", "x")
    items = core.plan([str(outer), str(inner)], str(dirs["dest"]), Mode.MOVE_NEW)
    assert [i.action for i in items] == [Action.COPY, Action.REJECT]
    core.execute(items, Mode.MOVE_NEW, str(dirs["backups"]))
    assert (dirs["dest"] / "outer" / "inner" / "f.txt").read_text(
        encoding="utf-8"
    ) == "x"
    assert not outer.exists()


def test_keep_both_never_gives_two_items_the_same_name(dirs, tree):
    """Regression: a keep-both drop must not plan two items to one target name."""
    a = tree(dirs["src"] / "report.pdf", "NEW a")
    b = tree(dirs["src"] / "report (2).pdf", "NEW b")
    tree(dirs["dest"] / "report.pdf", "OLD")
    items = core.plan(
        [str(a), str(b)], str(dirs["dest"]), Mode.COPY_REPLACE, core.Conflict.KEEP_BOTH
    )
    assert items[0].action == Action.COPY
    assert items[0].target == str(dirs["dest"] / "report (2).pdf")
    assert items[1].action == Action.REJECT
    assert "already used" in items[1].reason
    results = core.execute(items, Mode.COPY_REPLACE, str(dirs["backups"]))
    assert [r.status for r in results] == [Status.SUCCESS, Status.REJECTED]
    assert (dirs["dest"] / "report (2).pdf").read_text(encoding="utf-8") == "NEW a"
    assert (dirs["dest"] / "report.pdf").read_text(encoding="utf-8") == "OLD"


def test_keep_both_skips_names_planned_later_in_the_same_drop(dirs, tree):
    a = tree(dirs["src"] / "x.txt", "NEW")
    tree(dirs["dest"] / "x.txt", "OLD")
    items = core.plan(
        [str(a)], str(dirs["dest"]), Mode.COPY_REPLACE, core.Conflict.KEEP_BOTH
    )
    assert items[0].target == str(dirs["dest"] / "x (2).txt")


def test_same_volume_move_renames_and_keeps_content(dirs, tree):
    tree(dirs["src"] / "project" / "deep" / "f.txt", "payload")
    items, results = run(
        [dirs["src"] / "project"], dirs["dest"], Mode.MOVE_REPLACE, dirs["backups"]
    )
    assert results[0].status == Status.SUCCESS
    assert not (dirs["src"] / "project").exists()
    assert (dirs["dest"] / "project" / "deep" / "f.txt").read_text(
        encoding="utf-8"
    ) == "payload"
    assert not any(p.name.startswith(".ft-stage-") for p in dirs["dest"].iterdir())


def test_failed_same_volume_move_keeps_the_source(dirs, tree):
    """Regression: a failed rename-move must put the source back, not delete it."""
    src = tree(dirs["src"] / "keep.txt", "only copy")
    items = core.plan([str(src)], str(dirs["dest"]), Mode.MOVE_NEW)
    assert items[0].action == Action.COPY
    tree(dirs["dest"] / "keep.txt", "appeared later")  # target appears before execution
    results = core.execute(items, Mode.MOVE_NEW, str(dirs["backups"]))
    assert results[0].status == Status.FAILED
    assert src.read_text(encoding="utf-8") == "only copy"
    assert (dirs["dest"] / "keep.txt").read_text(encoding="utf-8") == "appeared later"
    assert not any(p.name.startswith(".ft-stage-") for p in dirs["dest"].iterdir())


def test_rollback_never_overwrites_a_recreated_source(dirs, tree):
    """A source recreated during a failed move is kept; the staged item is too."""
    src = tree(dirs["src"] / "keep.txt", "first")
    items = core.plan([str(src)], str(dirs["dest"]), Mode.MOVE_NEW)
    tree(dirs["dest"] / "keep.txt", "appeared later")
    real_rename = core.os.rename

    def recreate_then_rename(a, b):
        real_rename(a, b)
        if os.fspath(a) == str(src):  # the source was just moved into staging
            tree(src, "recreated")

    import pytest

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(core.os, "rename", recreate_then_rename)
        results = core.execute(items, Mode.MOVE_NEW, str(dirs["backups"]))
    assert results[0].status == Status.FAILED
    assert src.read_text(encoding="utf-8") == "recreated"
    staged = list(dirs["dest"].glob(".ft-stage-*/keep.txt"))
    assert staged and staged[0].read_text(encoding="utf-8") == "first"
