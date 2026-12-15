"""File operations for File Teleporter.

This module has no Qt dependency so the behaviour can be unit tested directly.

The workflow is two steps:

1. :func:`plan` inspects the dropped paths and decides what would happen to each
   one. Nothing on disk changes. The UI uses the plan to ask for confirmation
   before anything is overwritten or deleted.
2. :func:`execute` carries out the plan. Items are copied into a staging folder
   first, so a failed copy never touches an existing destination. Replaced
   originals are moved into a backup folder, which makes every overwrite
   reversible via :func:`restore`.

Symlinks are never followed: a symlink is copied as a symlink, and moving a
symlink removes only the link.
"""

from __future__ import annotations

import logging
import os
import shutil
import stat
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Collection, List, Optional, Sequence

log = logging.getLogger(__name__)

STAGE_PREFIX = ".ft-stage-"

ProgressCallback = Callable[[int, int, "Result"], None]
CancelCheck = Callable[[], bool]


class Mode(str, Enum):
    """How a drop is applied to the destination."""

    COPY_REPLACE = "copy_replace"
    COPY_NEW = "copy_new"
    MOVE_REPLACE = "move_replace"
    MOVE_NEW = "move_new"

    @property
    def is_move(self) -> bool:
        return self in (Mode.MOVE_REPLACE, Mode.MOVE_NEW)

    @property
    def is_new_only(self) -> bool:
        return self in (Mode.COPY_NEW, Mode.MOVE_NEW)

    @property
    def label(self) -> str:
        return {
            Mode.COPY_REPLACE: "Copy & Replace",
            Mode.COPY_NEW: "Copy New Only",
            Mode.MOVE_REPLACE: "Move & Replace",
            Mode.MOVE_NEW: "Move New Only",
        }[self]


class Conflict(str, Enum):
    """What to do when the destination already has an item with the same name."""

    REPLACE = "replace"  # overwrite; the old item is kept as a backup
    KEEP_BOTH = "keep_both"  # copy under a new name such as "report (2).pdf"


class Action(str, Enum):
    """What the plan intends to do with one source item."""

    COPY = "copy"  # target does not exist yet
    REPLACE = "replace"  # target exists and will be replaced (old copy kept)
    SKIP = "skip"  # nothing to do, e.g. new-only mode and target exists
    REJECT = "reject"  # refused, e.g. would delete data or recurse into itself


class Status(str, Enum):
    SUCCESS = "success"
    SKIPPED = "skipped"
    REJECTED = "rejected"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class PlanItem:
    source: str
    target: str
    action: Action
    reason: str = ""
    detail: str = ""  # human-readable comparison of the existing and incoming item


@dataclass(frozen=True)
class Result:
    source: str
    target: str
    status: Status
    message: str = ""
    backup: Optional[str] = None


@dataclass
class Summary:
    """Counts and warnings derived from a plan, used for the confirmation dialog."""

    copies: int = 0
    replacements: int = 0
    skipped: int = 0
    rejected: int = 0
    deletes_source: bool = False
    notes: List[str] = field(default_factory=list)

    @property
    def needs_confirmation(self) -> bool:
        return self.replacements > 0 or self.deletes_source


# ---------------------------------------------------------------------------
# Path helpers
# ---------------------------------------------------------------------------


def _is_within(child: str, parent: str) -> bool:
    """Return True if ``child`` is ``parent`` or lies beneath it."""
    child = os.path.normcase(os.path.abspath(child))
    parent = os.path.normcase(os.path.abspath(parent))
    try:
        return os.path.commonpath([child, parent]) == parent
    except ValueError:  # different drives on Windows
        return False


def _leaf_real_path(path: str) -> str:
    """Resolve the parent directory's symlinks but not the leaf itself."""
    path = os.path.abspath(path)
    parent, name = os.path.split(path.rstrip(os.sep))
    return os.path.join(os.path.realpath(parent or os.sep), name)


def _copy(src: str, dst: str) -> None:
    if os.path.isdir(src) and not os.path.islink(src):
        shutil.copytree(src, dst, symlinks=True)
    else:
        shutil.copy2(src, dst, follow_symlinks=False)


def _clear_readonly_and_retry(func, path, _exc_info) -> None:  # type: ignore
    """Windows refuses to delete read-only files. Clear the flag and retry."""
    os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    func(path)


def _remove(path: str) -> None:
    """Delete a file, symlink or folder. Read-only files are made writable first."""
    if os.path.isdir(path) and not os.path.islink(path):
        shutil.rmtree(path, onerror=_clear_readonly_and_retry)
    else:
        try:
            os.unlink(path)
        except PermissionError:
            os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
            os.unlink(path)


# ---------------------------------------------------------------------------
# Planning
# ---------------------------------------------------------------------------


def unique_name(
    dest_root: str, name: str, is_dir: bool, reserved: Collection[str] = ()
) -> str:
    """Return ``name`` or ``name (n)`` (before the extension) that is not taken.

    A name is taken if it exists in ``dest_root`` or is in ``reserved`` (names
    already planned for this drop, compared case-insensitively on all systems).
    """
    stem, ext = (name, "") if is_dir else os.path.splitext(name)
    reserved_keys = {r.lower() for r in reserved}

    def taken(candidate: str) -> bool:
        return (
            os.path.lexists(os.path.join(dest_root, candidate))
            or candidate.lower() in reserved_keys
        )

    candidate, counter = name, 2
    while taken(candidate):
        candidate = f"{stem} ({counter}){ext}"
        counter += 1
    return candidate


def _describe_pair(existing: str, incoming: str) -> str:
    def info(path: str) -> str:
        try:
            st = os.stat(path)
        except OSError:
            return "unknown"
        if os.path.isdir(path):
            return "folder, modified " + time.strftime(
                "%Y-%m-%d %H:%M", time.localtime(st.st_mtime)
            )
        return f"{st.st_size:,} bytes, modified " + time.strftime(
            "%Y-%m-%d %H:%M", time.localtime(st.st_mtime)
        )

    return f"existing: {info(existing)}; incoming: {info(incoming)}"


def plan(
    sources: Sequence[str],
    dest_root: str,
    mode: Mode,
    conflict: Conflict = Conflict.REPLACE,
) -> List[PlanItem]:
    """Decide what would happen to each source without changing anything."""
    items: List[PlanItem] = []
    seen_names = set()
    reserved_targets: List[str] = []  # names planned for this drop so far
    seen_sources: List[str] = []
    dest_real = os.path.realpath(dest_root)

    for src in sources:
        src_abs = os.path.abspath(src)
        if not os.path.lexists(src_abs):
            items.append(PlanItem(src, "", Action.REJECT, "source does not exist"))
            continue

        name = os.path.basename(src_abs.rstrip(os.sep))
        if not name:
            items.append(PlanItem(src, "", Action.REJECT, "cannot determine name"))
            continue

        is_dir = os.path.isdir(src_abs) and not os.path.islink(src_abs)
        target = os.path.join(dest_root, name)
        name_key = os.path.normcase(name)
        if name_key in seen_names:
            items.append(
                PlanItem(src, target, Action.REJECT, "same name as another item")
            )
            continue
        seen_names.add(name_key)

        src_check = _leaf_real_path(src_abs)
        if any(_is_within(src_check, parent) for parent in seen_sources):
            items.append(
                PlanItem(src, "", Action.REJECT, "inside another dropped item")
            )
            continue
        seen_sources.append(src_check)
        target_check = os.path.join(dest_real, name)
        if os.path.normcase(src_check) == os.path.normcase(target_check):
            items.append(
                PlanItem(src, target, Action.SKIP, "already in the destination")
            )
            continue

        if (
            os.path.isdir(src_check)
            and not os.path.islink(src_abs)
            and _is_within(dest_real, src_check)
        ):
            items.append(
                PlanItem(src, target, Action.REJECT, "destination is inside this item")
            )
            continue

        if os.path.lexists(target):
            if mode.is_new_only:
                items.append(
                    PlanItem(src, target, Action.SKIP, "exists (new only mode)")
                )
            elif conflict == Conflict.KEEP_BOTH:
                free = unique_name(dest_root, name, is_dir, reserved_targets)
                reserved_targets.append(free)
                items.append(
                    PlanItem(
                        src,
                        os.path.join(dest_root, free),
                        Action.COPY,
                        f"kept both: saved as '{free}'",
                    )
                )
            else:
                reserved_targets.append(name)
                items.append(
                    PlanItem(
                        src,
                        target,
                        Action.REPLACE,
                        detail=_describe_pair(target, src),
                    )
                )
        elif name.lower() in {r.lower() for r in reserved_targets}:
            items.append(
                PlanItem(
                    src,
                    target,
                    Action.REJECT,
                    "name is already used by another item in this drop",
                )
            )
        else:
            reserved_targets.append(name)
            items.append(PlanItem(src, target, Action.COPY))

    return items


def summarize(items: Sequence[PlanItem], mode: Mode) -> Summary:
    summary = Summary()
    for item in items:
        if item.action == Action.COPY:
            summary.copies += 1
        elif item.action == Action.REPLACE:
            summary.replacements += 1
        elif item.action == Action.SKIP:
            summary.skipped += 1
        else:
            summary.rejected += 1
        if item.reason:
            summary.notes.append(f"{os.path.basename(item.source)}: {item.reason}")
    summary.deletes_source = mode.is_move and any(
        i.action in (Action.COPY, Action.REPLACE) for i in items
    )
    return summary


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------


def _same_device(a: str, b: str) -> bool:
    """True if both paths are on the same volume, so a rename can move them."""
    try:
        return os.lstat(a).st_dev == os.stat(b).st_dev
    except OSError:
        return False


def _place(
    src: str, target: str, backup_dir: str, replace: bool, move: bool = False
) -> Optional[str]:
    """Copy (or, with ``move``, rename) ``src`` to ``target`` atomically.

    The item is staged inside the destination folder and renamed into place, so
    the destination never contains a half-written item. If the swap fails after
    the old target was moved aside, the old target is put back. With ``move`` the
    source is renamed into the staging folder instead of copied; the caller must
    only pass ``move`` when source and destination share a volume.

    Returns the backup path if an existing target was replaced, otherwise None.
    """
    dest_root, name = os.path.split(target)
    stage_dir = tempfile.mkdtemp(prefix=STAGE_PREFIX, dir=dest_root)
    staged = os.path.join(stage_dir, name)
    placed = False
    keep_stage = False
    try:
        if move:
            os.rename(src, staged)
        else:
            _copy(src, staged)

        backup: Optional[str] = None
        if os.path.lexists(target):
            if not replace:
                raise FileExistsError(f"target appeared during copy: {target}")
            os.makedirs(backup_dir, exist_ok=True)
            backup = os.path.join(backup_dir, name)
            shutil.move(target, backup)

        try:
            os.rename(staged, target)
        except Exception:
            if backup is not None:
                shutil.move(backup, target)
            raise
        placed = True
        return backup
    except BaseException:
        # A same-volume move renamed the source into staging. If the item was not
        # placed, put it back so the only copy is never deleted with the staging folder.
        if move and not placed and os.path.lexists(staged):
            try:
                if os.path.lexists(src):
                    # Something recreated the source meanwhile. Never overwrite it.
                    raise FileExistsError(f"source was recreated: {src}")
                os.rename(staged, src)
            except OSError:
                keep_stage = True
                log.critical(
                    "Could not restore %s; the item is kept in %s",
                    src,
                    stage_dir,
                )
        raise
    finally:
        if not keep_stage:
            shutil.rmtree(stage_dir, ignore_errors=True)


def execute(
    items: Sequence[PlanItem],
    mode: Mode,
    backup_dir: str,
    progress: Optional[ProgressCallback] = None,
    should_cancel: Optional[CancelCheck] = None,
) -> List[Result]:
    """Carry out a plan. Each item is independent; a failure does not stop the rest."""
    results: List[Result] = []
    total = len(items)
    cancelled = False

    for index, item in enumerate(items, start=1):
        if not cancelled and should_cancel is not None and should_cancel():
            cancelled = True

        if cancelled:
            result = Result(item.source, item.target, Status.CANCELLED, "not started")
        elif item.action == Action.SKIP:
            result = Result(item.source, item.target, Status.SKIPPED, item.reason)
        elif item.action == Action.REJECT:
            result = Result(item.source, item.target, Status.REJECTED, item.reason)
        else:
            result = _run_item(item, mode, backup_dir)

        results.append(result)
        if progress is not None:
            progress(index, total, result)

    return results


def _run_item(item: PlanItem, mode: Mode, backup_dir: str) -> Result:
    replace = item.action == Action.REPLACE
    # Same-volume moves are a rename: no data is copied and nothing is left to delete.
    renamed = mode.is_move and _same_device(
        item.source, os.path.dirname(item.target) or "."
    )
    try:
        backup = _place(
            item.source, item.target, backup_dir, replace=replace, move=renamed
        )
    except Exception as exc:  # noqa: BLE001 - reported to the user
        log.exception("Failed to copy %s to %s", item.source, item.target)
        return Result(item.source, item.target, Status.FAILED, str(exc))

    message = "success"
    if mode.is_move and not renamed:
        try:
            _remove(item.source)
        except Exception as exc:  # noqa: BLE001
            log.exception("Copied but could not remove %s", item.source)
            message = f"copied, but original could not be removed: {exc}"
            return Result(item.source, item.target, Status.FAILED, message, backup)

    return Result(item.source, item.target, Status.SUCCESS, message, backup)


# ---------------------------------------------------------------------------
# Undo and backup housekeeping
# ---------------------------------------------------------------------------


def new_backup_dir(backups_root: str) -> str:
    """Return a unique path for one batch of overwritten items.

    The folder is created lazily, only when something is actually backed up.
    """
    stamp = time.strftime("%Y%m%d-%H%M%S")
    return os.path.join(backups_root, f"{stamp}-{uuid.uuid4().hex[:8]}")


def restore(backup_path: str, target: str, backups_root: str) -> Result:
    """Put a backed-up item back at ``target``, keeping whatever is there now.

    The item currently at ``target`` (if any) is itself moved into a new backup
    batch, so a restore can be undone the same way.
    """
    if not os.path.lexists(backup_path):
        return Result(backup_path, target, Status.FAILED, "backup no longer exists")
    try:
        new_backup = _place(
            backup_path,
            target,
            new_backup_dir(backups_root),
            replace=os.path.lexists(target),
        )
    except Exception as exc:  # noqa: BLE001
        log.exception("Restore failed for %s", backup_path)
        return Result(backup_path, target, Status.FAILED, str(exc))

    # The item is back in place. A leftover backup copy is only a cleanup problem.
    message = "restored"
    try:
        _remove(backup_path)
    except OSError as exc:
        log.warning(
            "Restored %s, but backup %s was not removed: %s", target, backup_path, exc
        )
        message = f"restored; the backup copy could not be removed: {exc}"
    return Result(backup_path, target, Status.SUCCESS, message, new_backup)


def prune_backups(backups_root: str, keep: int = 20) -> int:
    """Delete all but the newest ``keep`` backup batches. Returns the number removed."""
    if not os.path.isdir(backups_root):
        return 0
    batches = sorted(
        (
            os.path.join(backups_root, name)
            for name in os.listdir(backups_root)
            if os.path.isdir(os.path.join(backups_root, name))
        ),
        key=os.path.getmtime,
        reverse=True,
    )
    removed = 0
    for old in batches[keep:]:
        shutil.rmtree(old, ignore_errors=True)
        removed += 1
    return removed
