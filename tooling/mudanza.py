"""Moves what an older bundle kept inside itself to the person's own data folder.

Before the data paths moved out of Hunter.app, the CV, the interview bank, the survey and
the manual contacts lived in `Contents/Resources/app/data`, which replacing the app deletes.
Run at every open of the bundle: it never overwrites. A file that already exists at the
destination keeps its place, and the bundle's copy is saved beside it with a `.del-paquete`
suffix so the person can compare the two. A failure on one file leaves it where it was and
does not stop the rest.
"""
import os
import shutil
import sys
import tempfile

SUFFIX = ".del-paquete"


def _same(origin, captured):
    """True while `origin` is still the file that was captured (an editor replacing it changes inode or time)."""
    try:
        now = os.lstat(origin)
    except OSError:
        return False
    return (now.st_ino, now.st_dev, now.st_size, now.st_mtime_ns) == captured


def _place(origin, where):
    """Installs `origin` at `where` in one step that cannot replace anything; False when `where` exists.

    A hard link fails if the name is taken, even when another process created it a moment ago;
    a check followed by a move would not. Where links are unavailable (another volume) the copy goes
    to a temporary file this call alone created, and is linked in the same way. The origin is removed
    only while it is still the file that was installed: a replacement saved meanwhile stays put and
    moves on the next open.
    """
    first = os.lstat(origin)
    captured = (first.st_ino, first.st_dev, first.st_size, first.st_mtime_ns)
    try:
        os.link(origin, where, follow_symlinks=False)
    except FileExistsError:
        return False
    except OSError:
        descriptor, staged = tempfile.mkstemp(prefix=".mudanza-", dir=os.path.dirname(where))
        os.close(descriptor)
        try:
            shutil.copy2(origin, staged, follow_symlinks=False)
            try:
                os.link(staged, where)
            except FileExistsError:
                return False
        finally:
            os.unlink(staged)
        if _same(origin, captured):
            os.unlink(origin)
        return True
    if os.path.samestat(os.lstat(origin), os.lstat(where)):
        os.unlink(origin)
    return True


def _install(origin, where):
    """Returns the path that kept both copies, or None when `where` itself was free."""
    n = 0
    while True:
        n += 1
        candidate = where if n == 1 else where + SUFFIX + ("" if n == 2 else f".{n - 1}")
        if _place(origin, candidate):
            return None if n == 1 else candidate


def move(source, dest):
    """Moves every file under `source` into `dest`.

    Returns (paths that kept both copies, error messages); an unreadable folder or file is an error, never a stop.
    """
    kept_both, errors = [], []
    if not os.path.isdir(source) or os.path.islink(source):
        return kept_both, errors
    for folder, _, names in os.walk(source, topdown=False, onerror=lambda e: errors.append(str(e))):
        relative = os.path.relpath(folder, source)
        target = dest if relative == "." else os.path.join(dest, relative)
        for name in names:
            try:
                os.makedirs(target, exist_ok=True)
                spare = _install(os.path.join(folder, name), os.path.join(target, name))
            except OSError as e:
                errors.append(str(e))
                continue
            if spare:
                kept_both.append(spare)
        if relative != ".":
            try:
                os.rmdir(folder)
            except OSError:
                pass
    return kept_both, errors


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 2:
        print("uso: mudanza.py <data del paquete> <data de la persona>", file=sys.stderr)
        return 2
    kept_both, errors = move(*argv)
    for spare in kept_both:
        print(f"mudanza: ya había un archivo; guardé también el del paquete en {spare}", file=sys.stderr)
    for error in errors:
        print(f"mudanza: no pude mover un archivo del paquete, sigue en su lugar: {error}", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
