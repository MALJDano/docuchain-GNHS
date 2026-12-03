"""
Tests for the suite-wide class B image guard (classb_test_guard.py,
installed by conftest.py; privacy cleanup decision D15).

Every path used here is either synthetic (a temp folder) or does not exist:
the guard refuses BEFORE a file is touched, so no real photograph is opened.
If the guard were missing, these blocked paths would raise FileNotFoundError
(or similar) instead, and expect_violation() would fail the test.
"""

import importlib
import io
import os
import shutil
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

BACKEND_DIR = Path(__file__).resolve().parent
CV_DIR = BACKEND_DIR / "CV"
for p in (str(BACKEND_DIR), str(CV_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import classb_test_guard as guard  # noqa: E402

# Names that do not exist: refusing them proves the check runs before any I/O.
NEVER = "__classb_guard_never_opened__"
IN_IMAGES = CV_DIR / "Images" / f"{NEVER}.png"
IN_SF10 = CV_DIR / "Images" / "sf10" / f"{NEVER}.jpg"
IN_IMAGES_OTHER_CASE = CV_DIR / "images" / f"{NEVER}.png"


class _Case(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="classb_guard_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        # A HEIC path outside the temp folder (the repository root; it does not
        # exist) and a check.png inside it: both refused wherever they are.
        self.heic = BACKEND_DIR.parent / f"{NEVER}.HEIC"
        self.check_png = self.tmp / "check.png"

    def refused(self):
        return guard.expect_violation(self)


class TestGuardIsInstalled(_Case):
    def test_installed_for_the_whole_suite(self):
        self.assertTrue(guard.is_installed())
        for fn in (open, io.open, cv2.imread, Image.open, np.fromfile, shutil.copyfile):
            self.assertTrue(getattr(fn, "__classb_guarded__", False), fn)

    def test_refusal_is_not_an_ordinary_exception(self):
        # `except Exception` in the pipeline must not swallow it.
        self.assertFalse(issubclass(guard.ClassBImageAccessError, Exception))


class TestBlockedReads(_Case):
    def test_open_and_pathlib(self):
        for path in (IN_IMAGES, IN_SF10, self.heic, self.check_png):
            with self.refused():
                open(path, "rb")
            with self.refused():
                io.open(str(path), "rb")
            with self.refused():
                Path(path).read_bytes()

    def test_relative_and_differently_cased_paths(self):
        old = os.getcwd()
        os.chdir(CV_DIR)
        self.addCleanup(os.chdir, old)
        with self.refused():
            open(os.path.join("Images", f"{NEVER}.png"), "rb")
        if os.path.normcase("A") == os.path.normcase("a"):  # case-insensitive filesystem
            with self.refused():
                open(IN_IMAGES_OTHER_CASE, "rb")

    def test_cv2_imread(self):
        for path in (IN_IMAGES, self.heic, self.check_png):
            with self.refused():
                cv2.imread(str(path))
            with self.refused():
                cv2.imread(filename=str(path))

    def test_pil_image_open(self):
        for path in (IN_IMAGES, self.heic, self.check_png):
            with self.refused():
                Image.open(path)

    def test_pillow_heif(self):
        try:
            import pillow_heif
        except ImportError:
            self.skipTest("pillow_heif not installed")
        with self.refused():
            pillow_heif.open_heif(str(self.heic))

    def test_numpy_and_copies(self):
        with self.refused():
            np.fromfile(str(IN_IMAGES), dtype=np.uint8)
        with self.refused():
            shutil.copyfile(IN_IMAGES, self.tmp / "copy.png")
        with self.refused():
            shutil.copy2(self.heic, self.tmp / "copy.heic")

    def test_swallowed_refusal_is_still_recorded(self):
        with self.refused():
            try:
                open(IN_IMAGES, "rb")
            except BaseException:  # noqa: BLE001 - simulates over-broad production handling
                pass

    def test_except_exception_does_not_swallow_it(self):
        def pipeline_step():
            try:
                return cv2.imread(str(IN_IMAGES))
            except Exception:  # what production code does around image loading
                return None
        with self.refused():
            with self.assertRaises(guard.ClassBImageAccessError):
                pipeline_step()


class TestModuleBindings(_Case):
    def test_bare_and_package_qualified_pipeline_modules(self):
        bare = importlib.import_module("form137_ocr")
        qualified = importlib.import_module("CV.form137_ocr")
        self.assertIsNot(bare, qualified)
        for module in (bare, qualified):
            for path in (IN_IMAGES, self.heic):
                with self.refused():
                    module.load_image_as_cv2(str(path))
        for name in ("document_image", "CV.document_image"):
            module = importlib.import_module(name)
            with self.refused():
                module.load_document(str(self.heic))

    def test_names_bound_directly_from_the_libraries(self):
        # A module written the way the guard must also cover:
        # `from cv2 import imread`, `from PIL.Image import open`.
        pkg = self.tmp / "guardprobe_pkg"
        pkg.mkdir()
        (pkg / "__init__.py").write_text("", encoding="utf-8")
        (pkg / "reader.py").write_text(textwrap.dedent("""
            from cv2 import imread
            from PIL.Image import open as pil_open
            from numpy import fromfile
        """), encoding="utf-8")
        sys.path.insert(0, str(self.tmp))
        self.addCleanup(sys.path.remove, str(self.tmp))
        self.addCleanup(lambda: [sys.modules.pop(m, None) for m in ("guardprobe_pkg", "guardprobe_pkg.reader", "reader")])
        qualified = importlib.import_module("guardprobe_pkg.reader")
        sys.path.insert(0, str(pkg))
        self.addCleanup(sys.path.remove, str(pkg))
        bare = importlib.import_module("reader")
        for module in (qualified, bare):
            with self.refused():
                module.imread(str(IN_IMAGES))
            with self.refused():
                module.pil_open(str(self.heic))
            with self.refused():
                module.fromfile(str(self.check_png))

    def test_rebinding_of_names_bound_before_install(self):
        # Simulate a backend module that captured the ORIGINAL reader before
        # the guard was installed; rebind_loaded_modules() must replace it.
        original_imread = next(o for (owner, attr), o in guard._originals.items()
                               if owner is cv2 and attr == "imread")
        module = sys.modules["form137_ocr"]
        module.__dict__["_probe_imread"] = original_imread
        self.addCleanup(module.__dict__.pop, "_probe_imread", None)
        self.assertGreaterEqual(guard.rebind_loaded_modules(), 1)
        self.assertTrue(getattr(module._probe_imread, "__classb_guarded__", False))
        with self.refused():
            module._probe_imread(str(IN_IMAGES))


class TestPytestIntegration(_Case):
    def test_test_that_swallows_a_refusal_still_fails(self):
        """Run a throwaway synthetic test in a child pytest with the same conftest
        as a plugin: it catches the refusal and carries on, and must still fail."""
        import subprocess
        probe = self.tmp / "test_probe_swallow.py"
        probe.write_text(textwrap.dedent(f"""
            def test_swallows():
                try:
                    open({str(IN_IMAGES)!r}, "rb")
                except BaseException:
                    pass

            def test_clean():
                assert True
        """), encoding="utf-8")
        env = dict(os.environ, PYTHONPATH=os.pathsep.join(
            [str(BACKEND_DIR), os.environ.get("PYTHONPATH", "")]))
        out = subprocess.run(
            [sys.executable, "-m", "pytest", "-p", "conftest", "-p", "no:cacheprovider",
             "-q", "--rootdir", str(self.tmp), str(probe)],
            capture_output=True, text=True, cwd=str(self.tmp), env=env, timeout=120)
        text = out.stdout + out.stderr
        self.assertNotEqual(out.returncode, 0, text)
        # pytest counts the swallowing test's call as passed and its failed
        # teardown as an error: "2 passed, 1 error".
        self.assertIn("2 passed, 1 error", text)
        self.assertIn("ERROR at teardown of test_swallows", text)
        self.assertIn("class B / quarantined image access attempted", text)
        self.assertNotIn(NEVER, text.replace(str(IN_IMAGES), ""))


class TestAllowedReads(_Case):
    """The guard must not block ordinary synthetic test files."""

    def test_synthetic_png_and_text_still_load(self):
        img = np.full((40, 60, 3), 200, np.uint8)
        cv2.putText(img, "SYN", (5, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 0), 2)
        png = self.tmp / "synthetic_page.png"
        self.assertTrue(cv2.imwrite(str(png), img))
        self.assertEqual(cv2.imread(str(png)).shape, (40, 60, 3))
        with Image.open(png) as im:
            self.assertEqual(im.size, (60, 40))
        self.assertGreater(len(png.read_bytes()), 0)
        note = self.tmp / "images_note.txt"   # "images" in the name, outside the folder
        note.write_text("synthetic", encoding="utf-8")
        self.assertEqual(note.read_text(encoding="utf-8"), "synthetic")
        shutil.copyfile(png, self.tmp / "copy.png")
        # A synthetic HEIC-named file a test creates in the temp folder (as the
        # upload service does with `upload.heic`) is allowed.
        fake_upload = self.tmp / "upload.heic"
        fake_upload.write_bytes(b"synthetic upload bytes")
        self.assertEqual(fake_upload.read_bytes(), b"synthetic upload bytes")
        self.assertEqual(guard.take_violations(), [])

    def test_temp_exemption_does_not_cover_the_photo_folder_or_check_png(self):
        self.assertIsNotNone(guard.blocked_reason(IN_IMAGES))
        self.assertIsNotNone(guard.blocked_reason(self.tmp / "check.png"))
        self.assertIsNotNone(guard.blocked_reason(CV_DIR / "Images" / "x.HEIC"))
        self.assertIsNotNone(guard.blocked_reason(BACKEND_DIR / "x.heif"))
        self.assertIsNone(guard.blocked_reason(self.tmp / "x.heif"))

    def test_blocked_reason_is_pure(self):
        self.assertIsNone(guard.blocked_reason(self.tmp / "page.png"))
        self.assertIsNone(guard.blocked_reason(3))          # file descriptor
        self.assertIsNone(guard.blocked_reason(io.BytesIO(b"x")))
        self.assertIsNotNone(guard.blocked_reason(IN_IMAGES))
        self.assertIsNotNone(guard.blocked_reason(b"page.HEIF"))
        self.assertIsNotNone(guard.blocked_reason("somewhere/CHECK.PNG"))


if __name__ == "__main__":
    unittest.main()
