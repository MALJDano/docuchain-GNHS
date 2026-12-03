"""
Suite-wide guard against reading real student photographs in tests
(test support only; installed by backend/conftest.py, never imported by
production code).

Privacy cleanup decision D15 (docs/REPOSITORY_PRIVACY_CLEANUP_PLAN.md):
class B documents must not be used for training or testing. Every class B
photograph in this repository is a HEIC file under backend/CV/Images; the
unclassified backend/CV/check.png is quarantined (D19). While pytest runs,
any attempt to open, read, decode or copy one of these is refused:

  * a path that resolves to backend/CV/Images or anything below it;
  * any *.heic / *.heif path, except a synthetic file a test created in the
    system temp folder outside the repository (see _synthetic_temp_file);
  * any file named check.png, wherever it is.

Covered entry points (each checked BEFORE the file is touched):
  builtins.open / io.open (and so pathlib read_bytes/read_text/open,
  shutil copies, PIL, pillow-heif and anything else that opens files from
  Python), cv2.imread / imreadmulti / imcount / imreadanimation,
  PIL.Image.open, pillow_heif.open_heif / read_heif / is_supported,
  numpy.fromfile / numpy.load, shutil.copyfile / copy / copy2.

Names bound directly from those libraries (`from cv2 import imread`) are
re-bound in every loaded backend module, under both its bare name
('form137_ocr') and its package-qualified name ('CV.form137_ocr'). Modules
imported after install() bind the guarded functions anyway, because the
library attributes themselves are replaced.

A refused access raises ClassBImageAccessError. It derives from
BaseException, not Exception, so the `except Exception` blocks in the
pipeline cannot swallow it. Every refusal is also recorded, and the conftest
fails the test at teardown if one was recorded, even if code caught it with a
bare `except`.

Not covered (documented limits): child processes (subprocess, multiprocessing),
direct os.open / low-level file-descriptor reads, native code reading a path
given to it by a library not listed above, and paths that reach the folder
through a link whose own name does not contain "images".
"""

import builtins
import contextlib
import functools
import io
import os
import sys
import tempfile
import threading
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
REPO_ROOT = BACKEND_DIR.parent
BLOCKED_DIR = (BACKEND_DIR / "CV" / "Images").resolve()
TEMP_ROOT = Path(tempfile.gettempdir()).resolve()
BLOCKED_SUFFIXES = (".heic", ".heif")
BLOCKED_NAMES = ("check.png",)


class ClassBImageAccessError(BaseException):
    """A test tried to read a class B / quarantined image. Not an Exception on purpose."""


_lock = threading.Lock()
violations = []          # [(entry point, reason)] - paths are not recorded verbatim
_originals = {}          # (owner object, attribute) -> original
_guarded_by_original = {}  # id(original function) -> guarded function
_installed = False


def blocked_reason(path):
    """Why `path` may not be read, or None. Never touches the file."""
    if isinstance(path, int) or path is None:
        return None
    try:
        raw = os.fspath(path)
    except TypeError:
        return None          # file-like object: the open that produced it was checked
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", "replace")
    low = raw.replace("\\", "/").lower()
    name = low.rsplit("/", 1)[-1]
    if name in BLOCKED_NAMES:
        return "quarantined check.png"
    if name.endswith(BLOCKED_SUFFIXES) and not _synthetic_temp_file(raw):
        return "HEIC/HEIF file (real-photo format)"
    if "images" in low:
        try:
            resolved = Path(raw).resolve()
        except (OSError, RuntimeError, ValueError):
            return None
        if resolved == BLOCKED_DIR or BLOCKED_DIR in resolved.parents:
            return "file under backend/CV/Images (class B photographs)"
    return None


def _synthetic_temp_file(raw):
    """A HEIC/HEIF path a test created in the system temp folder (for example
    the service's saved upload `upload.heic`, or a fake file written for the
    policy-check tests). It cannot hold a real photograph unless one was copied
    there, and copying needs a read of the source, which is refused. A temp
    path inside the repository (for example an export under %TEMP%) is not
    exempt."""
    try:
        resolved = Path(raw).resolve()
    except (OSError, RuntimeError, ValueError):
        return False
    return TEMP_ROOT in resolved.parents and REPO_ROOT not in resolved.parents


def _refuse(entry, reason):
    with _lock:
        violations.append((entry, reason))
    raise ClassBImageAccessError(f"{entry}: refused to read {reason} (decision D15)")


def _guard(entry, original, path_arg=0, path_kw=None):
    @functools.wraps(original)
    def guarded(*args, **kwargs):
        if len(args) > path_arg:
            target = args[path_arg]
        else:
            target = kwargs.get(path_kw) if path_kw else None
        reason = blocked_reason(target)
        if reason:
            _refuse(entry, reason)
        return original(*args, **kwargs)
    guarded.__classb_guarded__ = True
    return guarded


def _replace(owner, attr, entry, path_arg=0, path_kw=None):
    original = getattr(owner, attr, None)
    if original is None or getattr(original, "__classb_guarded__", False):
        return
    guarded = _guard(entry, original, path_arg, path_kw)
    _originals[(owner, attr)] = original
    _guarded_by_original[id(original)] = guarded
    setattr(owner, attr, guarded)


def _targets():
    """(owner, attribute, entry name, positional index, keyword) for every reader."""
    out = [(builtins, "open", "open", 0, "file"), (io, "open", "io.open", 0, "file")]
    try:
        import cv2
        for fn in ("imread", "imreadmulti", "imcount", "imreadanimation"):
            if hasattr(cv2, fn):
                out.append((cv2, fn, f"cv2.{fn}", 0, "filename"))
    except ImportError:
        pass
    try:
        from PIL import Image
        out.append((Image, "open", "PIL.Image.open", 0, "fp"))
    except ImportError:
        pass
    try:
        import pillow_heif
        for fn in ("open_heif", "read_heif", "is_supported"):
            if hasattr(pillow_heif, fn):
                out.append((pillow_heif, fn, f"pillow_heif.{fn}", 0, "fp"))
    except ImportError:
        pass
    try:
        import numpy
        out.append((numpy, "fromfile", "numpy.fromfile", 0, "file"))
        out.append((numpy, "load", "numpy.load", 0, "file"))
    except ImportError:
        pass
    import shutil
    for fn in ("copyfile", "copy", "copy2"):
        out.append((shutil, fn, f"shutil.{fn}", 0, "src"))
    return out


def _is_backend_module(module):
    path = getattr(module, "__file__", None)
    if not path:
        return False
    try:
        resolved = Path(path).resolve()
    except (OSError, ValueError):
        return False
    return (BACKEND_DIR in resolved.parents
            and not any(p.startswith(".venv") or p == "site-packages" for p in resolved.parts))


def rebind_loaded_modules():
    """Replace names bound directly from a guarded reader in every loaded backend
    module (bare and package-qualified names alike). Returns how many were re-bound."""
    count = 0
    for name, module in list(sys.modules.items()):
        if module is None or not _is_backend_module(module):
            continue
        namespace = getattr(module, "__dict__", {})
        for attr, value in list(namespace.items()):
            guarded = _guarded_by_original.get(id(value))
            if guarded is not None and value is not guarded:
                namespace[attr] = guarded
                count += 1
    return count


def install():
    global _installed
    if _installed:
        return
    for owner, attr, entry, idx, kw in _targets():
        _replace(owner, attr, entry, idx, kw)
    rebind_loaded_modules()
    _installed = True


def uninstall():
    global _installed
    for (owner, attr), original in list(_originals.items()):
        setattr(owner, attr, original)
    _originals.clear()
    _guarded_by_original.clear()
    _installed = False


def is_installed():
    return _installed


def take_violations():
    """Return and clear the recorded refusals."""
    with _lock:
        out = list(violations)
        violations.clear()
    return out


@contextlib.contextmanager
def expect_violation(test_case=None):
    """For the guard's own tests: the block must trigger at least one refusal
    (raised or swallowed). The refusals it causes are consumed."""
    before = len(violations)
    try:
        yield
    except ClassBImageAccessError:
        pass
    with _lock:
        caused = violations[before:]
        del violations[before:]
    if not caused:
        msg = "expected the class B guard to refuse an access, but nothing was refused"
        if test_case is not None:
            test_case.fail(msg)
        raise AssertionError(msg)
