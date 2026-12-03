#!/usr/bin/env python3
"""
Stage 1 of the repository privacy cleanup (docs/REPOSITORY_PRIVACY_CLEANUP_PLAN.md).

  A. Missing reference images -> manual-entry fallback, never HTTP 500.
  B. Synthetic ground truth and synthetic name pools.
  C. tools/privacy checks (policy_check.py, scan_record_values.py).

No test here reads, opens or processes a student image: every reference lookup
is patched to "not found", whatever the checkout contains. All fixtures are
synthetic. Assertion messages never include real values.
"""
import contextlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import cv2
import numpy as np

BACKEND_DIR = Path(__file__).resolve().parent
REPO_DIR = BACKEND_DIR.parent
CV_DIR = BACKEND_DIR / "CV"
for p in (BACKEND_DIR, CV_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from api.cv import service  # noqa: E402


def _load_tool(name):
    spec = importlib.util.spec_from_file_location(name, REPO_DIR / "tools" / "privacy" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _tripwire(*_a, **_k):
    raise AssertionError("a registration reference image was about to be loaded")


@contextlib.contextmanager
def no_reference_images():
    """
    Make every registration-reference lookup report 'not installed', under
    BOTH import names of each module (the pipeline imports them lazily as
    'template_selection' and 'CV.template_selection'), and fail loudly if a
    reference image would be loaded anyway.
    """
    import importlib
    stack = contextlib.ExitStack()
    with stack:
        for name in ("template_selection", "CV.template_selection"):
            mod = importlib.import_module(name)
            stack.enter_context(patch.object(mod, "_find_reference", return_value=None))
            stack.enter_context(patch.object(mod, "_load_reference", return_value=None))
            stack.enter_context(patch.dict(mod._REF_CACHE, clear=True))
        for name in ("form137_ocr", "CV.form137_ocr"):
            mod = importlib.import_module(name)
            stack.enter_context(patch.object(mod, "_find_reference_file", return_value=None))
            stack.enter_context(patch.object(mod, "_reference_detection_image", side_effect=_tripwire))
        yield


def _synthetic_page(path):
    """A non-blank synthetic page: ruled boxes and printed placeholder text."""
    img = np.full((1400, 1000, 3), 255, np.uint8)
    for y in range(120, 1300, 90):
        cv2.line(img, (60, y), (940, y), (0, 0, 0), 2)
    for x in (60, 500, 940):
        cv2.line(img, (x, 120), (x, 1290), (0, 0, 0), 2)
    for i, text in enumerate(["SYNTHETIC FORM", "NAME: SYNTHETIC, STUDENT", "LRN: 000000000001", "SY 2000-2001"]):
        cv2.putText(img, text, (80, 180 + 90 * i), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (0, 0, 0), 2)
    cv2.imwrite(str(path), img)


def _upload(tmpdir):
    page = Path(tmpdir) / "synthetic_page.png"
    _synthetic_page(page)
    image = MagicMock()
    image.filename = "synthetic_page.png"
    image.save = MagicMock(side_effect=lambda dest: Path(dest).write_bytes(page.read_bytes()))
    return image


class TestMissingReferenceFallback(unittest.TestCase):
    """A: the reference photos are being removed; extraction must degrade to manual entry."""

    @patch("api.cv.service.process_image")
    @patch("api.cv.service.to_target_schema", return_value={"student_name": None})
    def test_missing_reference_directory_is_not_a_server_error(self, _schema, mock_process):
        mock_process.return_value = {"document": {"status": "unknown_template"}, "fields": {}}
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "no-such-reference-dir"
            image = MagicMock(filename="page.png", save=MagicMock())
            record = service.extract_form137(image=image, template="auto", enable_hwr=False,
                                             reference_dir=missing)
        self.assertIn("extraction_receipt", record)
        mock_process.assert_called_once()
        self.assertEqual(mock_process.call_args.kwargs["reference_dir"], str(missing))

    def test_auto_template_without_references_yields_empty_editable_record(self):
        """End to end through the API service on a SYNTHETIC page."""
        with tempfile.TemporaryDirectory() as tmp, no_reference_images():
            record = service.extract_form137(image=_upload(tmp), template="auto", enable_hwr=False,
                                             reference_dir=Path(tmp) / "absent", detail=True)
        self.assertEqual(record["document_status"], "unknown_template")
        classification = record["details"]["document"]["template_selection"]["classification"]
        self.assertFalse(classification["references_available"])
        self.assertEqual(sorted(classification["missing_references"]),
                         ["1983", "2007", "2008", "2010", "2015"])
        self.assertIn("no verified structural reference is installed",
                      record["details"]["document"]["template_selection"]["reason"])
        self.assertIn("enter the record manually", record["details"]["document"]["template_selection"]["reason"])
        # Nothing was read: every machine field is empty (manual entry fills it).
        for name, field in record["details"]["fields"].items():
            self.assertIn(field.get("value"), (None, "", []), name)
        self.assertTrue(record["details"]["document"]["preview_image"])

    def test_explicit_template_without_reference_is_unregistered_not_failed(self):
        import form137_ocr
        from document_image import load_document

        with tempfile.TemporaryDirectory() as tmp, no_reference_images():
            page = Path(tmp) / "synthetic_page.png"
            _synthetic_page(page)
            geom = form137_ocr.register_document(
                load_document(str(page)), regions_path=str(CV_DIR / "regions_2015_tight.json"),
                image_path=str(page), reference_dir=str(Path(tmp) / "absent"))
        self.assertFalse(geom["registered"])
        self.assertFalse(geom["report"]["attempted"])
        self.assertIs(geom["report"]["ok"], False)
        self.assertIn("not found", geom["report"]["detail"])

    def test_classifier_reason_names_missing_references(self):
        import template_selection
        with patch.object(template_selection, "_load_reference", return_value=None):
            res = template_selection.classify_template(np.full((200, 150, 3), 255, np.uint8))
        self.assertEqual(res["status"], "unknown")
        self.assertIsNone(res["template"])
        self.assertFalse(res["references_available"])
        self.assertEqual(len(res["missing_references"]), len(template_selection.TEMPLATE_REGISTRY))


class TestSyntheticData(unittest.TestCase):
    """B: ground truth and generator pools are synthetic."""

    def test_ground_truth_is_marked_and_visibly_synthetic(self):
        gt = json.loads((CV_DIR / "ground_truth.json").read_text(encoding="utf-8"))
        self.assertIs(gt.get("_synthetic"), True)
        records = {k: v for k, v in gt.items() if k.startswith("IMG_")}
        self.assertEqual(len(records), 5)
        for rid, rec in records.items():
            self.assertFalse([k for k in rec if k.startswith("_comment")], rid)
            self.assertTrue(rec["student_name"].startswith("SYNTHETIC"), rid)
            self.assertIn("SYNTHETIC", rec["school"], rid)
            if rec.get("lrn"):
                self.assertRegex(rec["lrn"], r"^0{6}\d{6}$")

    def test_generator_name_pools_share_no_token_with_real_records(self):
        """
        Uses real values ONLY from local git history (in memory, never shown).
        Skipped where that history no longer exists - i.e. after the approved
        history rewrite, which is the intended end state.
        """
        srv = _load_tool("scan_record_values")
        records, _ = srv.load_history(REPO_DIR)
        if not records:
            self.skipTest("no real record values in local history (cleaned or shallow clone)")
        _fail, review, _lrns, _secrets = srv.build_matchers(records, set())
        token_rx = [rx for mid, rx in review if mid.startswith("NAME_TOKEN_")]
        self.assertTrue(token_rx)
        import generate_synthetic as gs
        hits = 0
        for pool in (gs.SURNAMES, gs.GIVEN_NAMES, gs.MIDDLE_NAMES):
            for entry in pool:
                hits += any(rx.search(entry) for rx in token_rx)
        self.assertEqual(hits, 0, "a synthetic name pool entry matches a real record token")

    def test_generated_names_come_only_from_the_pools(self):
        import random
        import generate_synthetic as gs
        random.seed(1234)
        allowed = set(gs.SURNAMES) | set(gs.GIVEN_NAMES) | set(gs.MIDDLE_NAMES)
        allowed_tokens = {t for e in allowed for t in re.split(r"[\s,.]+", e) if t}
        for _ in range(300):
            name = gs.make_name()
            tokens = {t for t in re.split(r"[\s,.]+", name) if t}
            self.assertTrue(tokens <= allowed_tokens)


class TestPrivacyTools(unittest.TestCase):
    """C: the checks themselves."""

    def _git_repo(self, tmp, files):
        # The repository is a subfolder: the denylist the tests write to
        # tmp/ must stay OUTSIDE it, or the scanner (which also covers
        # untracked files) would scan the denylist itself.
        root = Path(tmp) / "repo"
        root.mkdir()
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        for rel, data in files.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
        subprocess.run(["git", "-C", str(root), "add", "-f", "."], check=True)
        return root

    def test_policy_check_passes_on_this_repository(self):
        pc = _load_tool("policy_check")
        with patch("sys.stdout"):
            self.assertEqual(pc.main([]), 0)

    def test_policy_check_flags_synthetic_violations(self):
        pc = _load_tool("policy_check")
        fake_number = "9" + "13579" + "246801"  # synthetic, LRN-shaped, not allow-listed
        with tempfile.TemporaryDirectory() as tmp:
            root = self._git_repo(tmp, {
                "photos/page.heif": b"not really an image",
                "backend/env.txt": "SETTING=value\n",
                "data/ground_truth.json": json.dumps({"IMG_X": {"student_name": "SYNTHETIC"}}),
                "notes.md": f"number {fake_number}\n",
                "ok.md": "synthetic 000000000001\n",
            })
            out = []
            with patch("builtins.print", side_effect=lambda *a, **k: out.append(" ".join(map(str, a)))):
                status = pc.main(["--repo", str(root)])
        text = "\n".join(out)
        self.assertEqual(status, 1)
        for rule, path in (("P1", "photos/page.heif"), ("P1", "backend/env.txt"),
                           ("P5", "data/ground_truth.json"), ("P4", "notes.md:1")):
            self.assertRegex(text, rf"FAIL  {rule}  {re.escape(path)}")
        self.assertNotIn(fake_number, text)
        self.assertNotIn("ok.md", text)

    def test_policy_check_never_reads_exact_pending_paths(self):
        """Exact entries in pending_removal.txt are not opened, but are still
        reported; wildcard entries keep being read (no directory-wide skip)."""
        pc = _load_tool("policy_check")
        fake_number = "9" + "13579" + "246801"  # synthetic, LRN-shaped, not allow-listed
        real_load = pc.load_patterns
        pending = ["json_out/held", "held/wild*"]

        def load(name):
            return list(pending) if name == "pending_removal.txt" else real_load(name)

        real_read = Path.read_bytes
        read = []

        def spy(self_path):
            read.append(self_path.as_posix())
            return real_read(self_path)

        with tempfile.TemporaryDirectory() as tmp:
            root = self._git_repo(tmp, {
                "json_out/held": f"number {fake_number}\n",   # exact pending: never read
                "json_out/other": "plain\n",                   # same folder, not listed: read
                "held/wild1.txt": f"number {fake_number}\n",  # wildcard pending: still read
                "notes.md": f"number {fake_number}\n",        # not pending: read, FAIL
            })
            out = []
            with patch.object(pc, "load_patterns", side_effect=load), \
                    patch.object(Path, "read_bytes", autospec=True, side_effect=spy), \
                    patch("builtins.print", side_effect=lambda *a, **k: out.append(" ".join(map(str, a)))):
                status = pc.main(["--repo", str(root), "--verbose"])
        text = "\n".join(out)
        self.assertEqual(status, 1)
        self.assertFalse([p for p in read if p.endswith("json_out/held")], "exact pending path was read")
        self.assertTrue([p for p in read if p.endswith("json_out/other")])
        self.assertTrue([p for p in read if p.endswith("held/wild1.txt")])
        # Still reported (path-based rule), as WARN because it is pending.
        self.assertRegex(text, r"WARN  P1  json_out/held ")
        self.assertNotRegex(text, r"P4  json_out/held")
        self.assertRegex(text, r"WARN  P4  held/wild1\.txt:1")
        self.assertRegex(text, r"FAIL  P4  notes\.md:1")
        self.assertRegex(text, r"FAIL  P1  json_out/other")
        self.assertNotIn(fake_number, text)

    def test_pending_exact_paths_are_only_files_without_wildcards(self):
        pc = _load_tool("policy_check")
        self.assertEqual(pc.exact_paths(["a/b.txt", "*.HEIC", "dir/*", "x?y", "[ab]", "dir/"]),
                         {"a/b.txt"})
        # The real list: the three extensionless placeholders and check.png are
        # exact; the photo folder itself is only a wildcard entry.
        exact = pc.exact_paths(pc.load_patterns("pending_removal.txt"))
        self.assertIn("backend/CV/Images/sf10/1994-95", exact)
        self.assertNotIn("backend/CV/Images/*", exact)
        self.assertTrue(all(not p.endswith("/") for p in exact))

    def test_record_scanner_catches_confusable_variants_and_secret_fragments_masked(self):
        srv = _load_tool("scan_record_values")
        person = "SYNTHETIC, PLACEHOLDER PERSON"
        lrn = "100000" + "200003"  # synthetic; assembled so the policy check does not flag this file
        secret = "synthetic-secret-" + "x7" * 16
        with tempfile.TemporaryDirectory() as tmp:
            root = self._git_repo(tmp, {
                "a.md": "OCR read SYNTHET1C , PLACEH0LDER PER5ON here\n",
                "b.py": "lrn = 'I0OOOO2OOOO3'\n",
                "c.txt": "fragment " + secret[5:30] + "\n",
                "d.md": "nothing sensitive\n",
            })
            deny = Path(tmp) / "outside_denylist.txt"
            deny.write_text(f"student_name\t{person}\nlrn\t{lrn}\nsecret\t{secret}\n", encoding="utf-8")
            out = []
            with patch("builtins.print", side_effect=lambda *a, **k: out.append(" ".join(map(str, a)))):
                status = srv.main(["--denylist", str(deny), "--repo", str(root)])
        text = "\n".join(out)
        self.assertEqual(status, 1)
        self.assertRegex(text, r"a\.md:1  FAIL  STUDENT_NAME_1")
        self.assertRegex(text, r"b\.py:1  FAIL  (LRN_1|LRN_VARIANT)")
        self.assertRegex(text, r"c\.txt:1  FAIL  SECRET_1")
        self.assertNotIn("d.md", text)
        for value in (person, lrn, secret, "PLACEH0LDER"):
            self.assertNotIn(value, text)

    def test_record_scanner_never_opens_protected_paths(self):
        """HEIC/HEIF files and anything under backend/CV/Images/ are excluded by
        path, reported with a reason, and never read - even when they hold a
        denylisted value. Similar-looking paths outside the folder are still
        scanned. Every file here is synthetic, in a temporary repository."""
        srv = _load_tool("scan_record_values")
        person = "SYNTHETIC, PROTECTED PROBE"
        line = f"name {person}\n"
        files = {
            "backend/CV/Images/notes.txt": line,          # protected folder: never read
            "backend/CV/Images/sf10/1994-95": line,       # extensionless placeholder shape
            "scans/page.HEIC": line,                      # protected format, any folder
            "scans/other.heif": line,
            "backend/CV/Images_notes.md": line,           # NOT under the folder: scanned
            "docs/backend/CV/Images/copy.md": line,       # folder name elsewhere: scanned
            "scans/page.heic.md": line,                   # not a HEIC file: scanned
        }
        real_read = Path.read_bytes
        read = []

        def spy(self_path):
            read.append(self_path.as_posix())
            return real_read(self_path)

        with tempfile.TemporaryDirectory() as tmp:
            root = self._git_repo(tmp, files)
            deny = Path(tmp) / "outside_denylist.txt"
            deny.write_text(f"student_name\t{person}\n", encoding="utf-8")
            out = []
            with patch.object(Path, "read_bytes", autospec=True, side_effect=spy), \
                    patch("builtins.print", side_effect=lambda *a, **k: out.append(" ".join(map(str, a)))):
                status = srv.main(["--denylist", str(deny), "--repo", str(root), "--verbose"])
        text = "\n".join(out)
        read_rel = {p.split(root.as_posix() + "/", 1)[-1] for p in read}

        protected = ("backend/CV/Images/notes.txt", "backend/CV/Images/sf10/1994-95",
                     "scans/page.HEIC", "scans/other.heif")
        scanned = ("backend/CV/Images_notes.md", "docs/backend/CV/Images/copy.md", "scans/page.heic.md")
        for path in protected:
            self.assertNotIn(path, read_rel, f"{path} was read")
            self.assertRegex(text, rf"{re.escape(path)}  EXCLUDED  ")
            self.assertNotRegex(text, rf"{re.escape(path)}:\d+  FAIL")
        self.assertRegex(text, r"backend/CV/Images/notes\.txt  EXCLUDED  under backend/CV/Images/")
        self.assertRegex(text, r"scans/page\.HEIC  EXCLUDED  student photograph format \(HEIC/HEIF\)")
        for path in scanned:
            self.assertIn(path, read_rel, f"{path} was not scanned")
            self.assertRegex(text, rf"{re.escape(path)}:1  FAIL  STUDENT_NAME_1")
        self.assertEqual(status, 1)
        self.assertRegex(text, r"EXCLUDED: 4\b")
        self.assertNotIn(person, text)

    def test_record_scanner_protected_reason_is_path_only(self):
        srv = _load_tool("scan_record_values")
        self.assertIsNotNone(srv.protected_reason("backend/CV/Images/IMG_X.HEIC"))
        self.assertIsNotNone(srv.protected_reason("backend/CV/Images/5 types"))
        self.assertIsNotNone(srv.protected_reason("any/where/page.HeIf"))
        self.assertEqual(srv.protected_reason("backend/CV/check.png"), "quarantined check.png (U1)")
        for path in ("backend/CV/Images_notes.md", "docs/backend/CV/Images/x.md",
                     "backend/CV/images.py", "page.heic.md", "backend/CV/other.png"):
            self.assertIsNone(srv.protected_reason(path), path)
        # Without --verbose only a summary is printed, still with reasons.
        with tempfile.TemporaryDirectory() as tmp:
            root = self._git_repo(tmp, {"backend/CV/Images/a.txt": "x\n", "b.md": "x\n"})
            deny = Path(tmp) / "outside_denylist.txt"
            deny.write_text("student_name\tSYNTHETIC, NOBODY\n", encoding="utf-8")
            out = []
            with patch("builtins.print", side_effect=lambda *a, **k: out.append(" ".join(map(str, a)))):
                self.assertEqual(srv.main(["--denylist", str(deny), "--repo", str(root)]), 0)
        text = "\n".join(out)
        self.assertIn("EXCLUDED (protected, never opened): 1 x under backend/CV/Images/", text)
        self.assertNotIn("a.txt", text)

    def test_env_example_check_is_shared_with_auth_tests(self):
        # The .env.example shape check lives in test_auth_login.py; make sure it
        # still runs against the real example files (no real values embedded).
        import test_auth_login
        for path in (BACKEND_DIR / ".env.example", REPO_DIR / ".env.example"):
            self.assertEqual(test_auth_login.env_example_problems(path.read_text(encoding="utf-8")), [])


def _capture():
    out = []
    return out, patch("builtins.print", side_effect=lambda *a, **k: out.append(" ".join(map(str, a))))


@contextlib.contextmanager
def _open_spy():
    """Record every path opened through open()/io.open() (pathlib uses io.open)."""
    import builtins
    import io
    opened = []
    real = io.open

    def spy(file, *a, **k):
        if isinstance(file, (str, os.PathLike)):
            opened.append(Path(file).as_posix())
        return real(file, *a, **k)

    with patch.object(io, "open", spy), patch.object(builtins, "open", spy):
        yield opened


class TestUntrackedCoverage(unittest.TestCase):
    """Both privacy tools cover tracked, staged, unstaged and untracked files,
    each once, and never open protected files. Temporary synthetic repositories
    only; no real value and no image is used."""

    PERSON = "SYNTHETIC, UNTRACKED PROBE"
    SECRET = "synthetic-untracked-" + "q4" * 14
    NUMBER = "9" + "24680" + "135791"  # synthetic, LRN-shaped, not allow-listed

    def _repo(self, tmp, tracked=None, staged_then_changed=None, untracked=None, ignore=None):
        root = Path(tmp) / "repo"
        root.mkdir()
        subprocess.run(["git", "init", "-q", str(root)], check=True)

        def write(files):
            for rel, data in (files or {}).items():
                path = root / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))

        def add():
            subprocess.run(["git", "-C", str(root), "add", "-f", "."], check=True, capture_output=True)

        if ignore:
            write({".gitignore": ignore})
        write(tracked)
        write({k: v[0] for k, v in (staged_then_changed or {}).items()})
        add()
        write({k: v[1] for k, v in (staged_then_changed or {}).items()})  # unstaged change
        write(untracked)                                                  # never added
        return root

    def _denylist(self, tmp):
        deny = Path(tmp) / "outside_denylist.txt"
        deny.write_text(f"student_name\t{self.PERSON}\nsecret\t{self.SECRET}\n", encoding="utf-8")
        return deny

    def test_record_scanner_detects_untracked_sensitive_values(self):
        srv = _load_tool("scan_record_values")
        line = f"name {self.PERSON}\n"
        new_files = {
            "docs/new_report.md": line,                                   # report / documentation
            "scripts/new_tool.py": f"KEY = '{self.SECRET}'\n",           # script
            "backend/tests/fixtures/new_case.json": json.dumps({"n": self.PERSON}),  # fixture
            "config/new_settings.yaml": f"token: {self.SECRET[3:27]}\n",  # config (fragment)
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = self._repo(tmp, tracked={"README.md": "clean\n"}, untracked={
                **new_files, "build/ignored.md": line}, ignore="build/\n")
            deny = self._denylist(tmp)
            out, cap = _capture()
            with cap:
                status = srv.main(["--denylist", str(deny), "--repo", str(root)])
            out_t, cap_t = _capture()
            with cap_t:
                status_t = srv.main(["--denylist", str(deny), "--repo", str(root), "--tracked-only"])
        text = "\n".join(out)
        self.assertEqual(status, 1)
        self.assertRegex(text, r"docs/new_report\.md:1  FAIL  STUDENT_NAME_1")
        self.assertRegex(text, r"scripts/new_tool\.py:1  FAIL  SECRET_1")
        self.assertRegex(text, r"backend/tests/fixtures/new_case\.json:1  FAIL  STUDENT_NAME_1")
        self.assertRegex(text, r"config/new_settings\.yaml:1  FAIL  SECRET_1")
        self.assertNotIn("build/ignored.md", text)  # git-ignored files stay out
        for value in (self.PERSON, self.SECRET, self.SECRET[3:27]):
            self.assertNotIn(value, text)
        # --tracked-only keeps the earlier behaviour: the new files are not seen.
        self.assertEqual(status_t, 0)
        self.assertFalse([p for p in new_files if p in "\n".join(out_t)])

    def test_record_scanner_scans_each_file_once_and_staged_versions(self):
        srv = _load_tool("scan_record_values")
        with tempfile.TemporaryDirectory() as tmp:
            root = self._repo(
                tmp,
                tracked={"same.md": "clean\n"},
                staged_then_changed={
                    # staged with a secret, then cleaned only in the working tree
                    "staged_only.md": (f"s {self.SECRET}\n", "cleaned\n"),
                    # staged clean, then a value added without staging
                    "unstaged_only.md": ("clean\n", f"name {self.PERSON}\n"),
                },
                untracked={"new.md": "clean\n"})
            deny = self._denylist(tmp)
            staged_reads = []
            real_staged = srv.repo_files.read_staged

            def staged_spy(repo, path):
                staged_reads.append(path)
                return real_staged(repo, path)

            out, cap = _capture()
            with _open_spy() as opened, cap, \
                    patch.object(srv.repo_files, "read_staged", side_effect=staged_spy):
                status = srv.main(["--denylist", str(deny), "--repo", str(root)])
            rel = [p.split((root.as_posix()) + "/", 1)[-1] for p in opened if root.as_posix() in p]
        text = "\n".join(out)
        self.assertEqual(status, 1)
        self.assertRegex(text, r"staged_only\.md \(staged\):1  FAIL  SECRET_1")
        self.assertNotRegex(text, r"(?m)^staged_only\.md:1  FAIL")
        self.assertRegex(text, r"unstaged_only\.md:1  FAIL  STUDENT_NAME_1")
        self.assertNotRegex(text, r"(?m)^unstaged_only\.md \(staged\):1  FAIL")
        # Each working-tree file is opened once; only differing files get a staged read.
        for path in ("same.md", "staged_only.md", "unstaged_only.md", "new.md"):
            self.assertEqual(rel.count(path), 1, f"{path} opened {rel.count(path)} times")
        self.assertEqual(sorted(staged_reads), ["staged_only.md", "unstaged_only.md"])
        self.assertNotIn(self.SECRET, text)

    def test_committed_content_is_history_not_a_staged_item(self):
        """With a commit, an index entry equal to HEAD is history (covered by
        --history), so cleaning a file in the working tree is not undone by
        re-reporting the committed version. A genuine staged change that the
        working tree no longer shows is still reported."""
        srv = _load_tool("scan_record_values")
        with tempfile.TemporaryDirectory() as tmp:
            root = self._repo(tmp, tracked={
                "committed.md": f"s {self.SECRET}\n",
                "later.md": "clean\n",
            })
            subprocess.run(["git", "-C", str(root), "-c", "user.name=synthetic",
                            "-c", "user.email=synthetic@example.invalid",
                            "commit", "-q", "-m", "synthetic"], check=True, capture_output=True)
            (root / "committed.md").write_text("cleaned in the working tree only\n", encoding="utf-8")
            (root / "later.md").write_text(f"s {self.SECRET}\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(root), "add", "later.md"], check=True, capture_output=True)
            (root / "later.md").write_text("cleaned again\n", encoding="utf-8")
            self.assertEqual(srv.repo_files.staged_differs(root), {"later.md"})
            deny = self._denylist(tmp)
            out, cap = _capture()
            with cap:
                status = srv.main(["--denylist", str(deny), "--repo", str(root)])
        text = "\n".join(out)
        self.assertEqual(status, 1)
        self.assertRegex(text, r"(?m)^later\.md \(staged\):1  FAIL  SECRET_1")
        self.assertNotIn("committed.md", text)
        self.assertNotIn(self.SECRET, text)

    def test_policy_check_detects_untracked_and_staged_violations(self):
        pc = _load_tool("policy_check")
        with tempfile.TemporaryDirectory() as tmp:
            root = self._repo(
                tmp,
                tracked={"README.md": "clean\n"},
                staged_then_changed={"notes/staged.md": (f"n {self.NUMBER}\n", "cleaned\n")},
                untracked={
                    "docs/new_report.md": f"number {self.NUMBER}\n",
                    "config/env.txt": "SETTING=value\n",
                    "fixtures/ground_truth.json": json.dumps({"IMG_X": {"student_name": "SYNTHETIC"}}),
                    "build/ignored.md": f"number {self.NUMBER}\n",
                },
                ignore="build/\n")
            out, cap = _capture()
            with cap:
                status = pc.main(["--repo", str(root)])
            out_t, cap_t = _capture()
            with cap_t:
                status_t = pc.main(["--repo", str(root), "--tracked-only"])
        text = "\n".join(out)
        self.assertEqual(status, 1)
        self.assertRegex(text, r"FAIL  P4  docs/new_report\.md:1 ")
        self.assertRegex(text, r"FAIL  P1  config/env\.txt ")
        self.assertRegex(text, r"FAIL  P5  fixtures/ground_truth\.json ")
        self.assertRegex(text, r"FAIL  P4  notes/staged\.md \(staged\):1 ")
        self.assertNotRegex(text, r"P4  notes/staged\.md:1")
        self.assertNotIn("build/ignored.md", text)
        self.assertNotIn(self.NUMBER, text)
        self.assertEqual(len(re.findall(r"P1  config/env\.txt", text)), 1)  # reported once
        # --tracked-only: untracked files and staged versions are not examined.
        self.assertEqual(status_t, 0, "\n".join(out_t))

    def test_untracked_protected_files_are_never_opened(self):
        """Untracked HEIC/HEIF files and anything under backend/CV/Images/ hold
        a denylisted value; neither tool opens them, git is never asked to
        compare them, and both tools still report them by path."""
        srv = _load_tool("scan_record_values")
        pc = _load_tool("policy_check")
        line = f"name {self.PERSON} {self.NUMBER}\n"
        protected = {
            "backend/CV/Images/new_notes.txt": line,
            "backend/CV/Images/sub/new_page": line,
            "uploads/new_page.HEIC": line,
            "uploads/new_page.heif": line,
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = self._repo(
                tmp,
                # a TRACKED protected file changed after staging: no staged read either
                staged_then_changed={"backend/CV/Images/tracked.txt": (line, line + "more\n"),
                                     "old/tracked.HEIC": (line, line + "more\n")},
                untracked={**protected, "docs/visible.md": line})
            deny = self._denylist(tmp)
            staged_reads, git_calls = [], []
            real_staged, real_git = srv.repo_files.read_staged, srv.repo_files.git

            def staged_spy(repo, path):
                staged_reads.append(path)
                return real_staged(repo, path)

            def git_spy(args, cwd):
                git_calls.append(list(args))
                return real_git(args, cwd)

            out, cap = _capture()
            out_p, cap_p = _capture()
            with _open_spy() as opened, \
                    patch.object(srv.repo_files, "read_staged", side_effect=staged_spy), \
                    patch.object(srv.repo_files, "git", side_effect=git_spy):
                with cap:
                    status = srv.main(["--denylist", str(deny), "--repo", str(root), "--verbose"])
                with cap_p:  # both tools share the one repo_files module, so the spies apply
                    self.assertIs(pc.repo_files, srv.repo_files)
                    status_p = pc.main(["--repo", str(root), "--verbose"])
            differs = srv.repo_files.staged_differs(root)
        text, text_p = "\n".join(out), "\n".join(out_p)
        all_protected = [*protected, "backend/CV/Images/tracked.txt", "old/tracked.HEIC"]
        opened_text = "\n".join(opened)
        for path in all_protected:
            self.assertNotIn(path, opened_text, f"{path} was opened")
            self.assertNotIn(path, staged_reads, f"{path} staged version was read")
            self.assertRegex(text, rf"{re.escape(path)}  EXCLUDED  ")
            self.assertRegex(text_p, rf"P1  {re.escape(path)} ")   # still reported by path
            self.assertNotRegex(text_p, rf"P4  {re.escape(path)}")
        self.assertNotIn("backend/CV/Images/tracked.txt", differs)
        self.assertNotIn("old/tracked.HEIC", differs)
        diff_calls = [c for c in git_calls if c and c[0] == "diff"]
        self.assertTrue(diff_calls)
        for c in diff_calls:
            self.assertIn(":(exclude,icase)*.heic", c)
            self.assertIn(":(exclude)backend/CV/Images/", c)
        self.assertRegex(text, r"docs/visible\.md:1  FAIL  STUDENT_NAME_1")  # positive control
        self.assertRegex(text, r"EXCLUDED: 6\b")
        self.assertEqual((status, status_p), (1, 1))
        self.assertNotIn(self.PERSON, text + text_p)
        self.assertNotIn(self.NUMBER, text + text_p)

    def test_file_list_is_deduplicated_and_ordered(self):
        """Defensive: a path git reports twice (e.g. an unmerged entry) is still
        examined once."""
        srv = _load_tool("scan_record_values")
        with patch.object(srv.repo_files, "git", return_value=b"a.md\0b.md\0a.md\0\0c.md\0b.md\0"):
            self.assertEqual(srv.repo_files.list_files(Path(".")), ["a.md", "b.md", "c.md"])

    def test_protected_reason_is_shared_and_check_png_is_path_only(self):
        srv = _load_tool("scan_record_values")
        pc = _load_tool("policy_check")
        self.assertIs(srv.protected_reason, srv.repo_files.protected_reason)
        self.assertEqual(pc.repo_files.protected_reason("backend/CV/check.png"), "quarantined check.png (U1)")
        self.assertIn(":(exclude)backend/CV/check.png", srv.repo_files.PROTECTED_PATHSPECS)

    def test_symlinks_outside_the_repository_are_not_followed(self):
        srv = _load_tool("scan_record_values")
        pc = _load_tool("policy_check")
        with tempfile.TemporaryDirectory() as tmp:
            root = self._repo(tmp, tracked={"README.md": "clean\n"},
                              untracked={"backend/CV/Images/inside.txt": "x\n"})
            outside = Path(tmp) / "outside_secret.md"
            outside.write_text(f"s {self.SECRET} {self.NUMBER}\n", encoding="utf-8")
            try:
                os.symlink(outside, root / "link_out.md")
                os.symlink(root / "backend/CV/Images/inside.txt", root / "link_protected.md")
            except (OSError, NotImplementedError) as exc:
                self.skipTest(f"symlinks not permitted here: {exc}")
            self.assertEqual(srv.repo_files.resolve_check(root, "link_out.md"),
                             "symlink outside the repository")
            self.assertRegex(srv.repo_files.resolve_check(root, "link_protected.md") or "",
                             r"^symlink to a protected path")
            self.assertIsNone(srv.repo_files.resolve_check(root, "README.md"))
            deny = self._denylist(tmp)
            out, cap = _capture()
            out_p, cap_p = _capture()
            with _open_spy() as opened:
                with cap:
                    status = srv.main(["--denylist", str(deny), "--repo", str(root), "--verbose"])
                with cap_p:
                    status_p = pc.main(["--repo", str(root)])
        text = "\n".join(out)
        self.assertFalse([p for p in opened if p.endswith(("outside_secret.md", "link_out.md",
                                                           "link_protected.md", "inside.txt"))], opened)
        self.assertRegex(text, r"link_out\.md  EXCLUDED  symlink outside the repository")
        self.assertRegex(text, r"link_protected\.md  EXCLUDED  symlink to a protected path")
        self.assertEqual((status, status_p), (0, 0), "\n".join(out + out_p))
        self.assertNotIn(self.SECRET, text)


    def test_symlink_rule_runs_even_where_os_symlinks_are_unavailable(self):
        """Same rule as above, exercised on any platform: Path.resolve and
        Path.is_symlink are patched so two ordinary files behave as symlinks
        (one pointing outside the repository, one at a protected path). The
        files themselves hold a denylisted value that must never be read."""
        srv = _load_tool("scan_record_values")
        pc = _load_tool("policy_check")
        with tempfile.TemporaryDirectory() as tmp:
            root = self._repo(tmp, tracked={"README.md": "clean\n"}, untracked={
                "link_out.md": f"s {self.SECRET} {self.NUMBER}\n",
                "link_protected.md": f"s {self.SECRET} {self.NUMBER}\n",
            })
            deny = self._denylist(tmp)
            real_resolve, real_is_symlink = Path.resolve, Path.is_symlink
            fake = {
                "link_out.md": Path(tmp).resolve() / "outside_target.md",
                "link_protected.md": root.resolve() / "backend/CV/Images/target.txt",
            }

            def resolve(self_path, *a, **k):
                return fake.get(self_path.name) or real_resolve(self_path, *a, **k)

            def is_symlink(self_path):
                return self_path.name in fake or real_is_symlink(self_path)

            out, cap = _capture()
            out_p, cap_p = _capture()
            with patch.object(Path, "resolve", autospec=True, side_effect=resolve), \
                    patch.object(Path, "is_symlink", autospec=True, side_effect=is_symlink):
                self.assertEqual(srv.repo_files.resolve_check(root, "link_out.md"),
                                 "symlink outside the repository")
                self.assertRegex(srv.repo_files.resolve_check(root, "link_protected.md") or "",
                                 r"^symlink to a protected path \(under backend/CV/Images/")
                self.assertIsNone(srv.repo_files.resolve_check(root, "README.md"))
                with _open_spy() as opened:
                    with cap:
                        status = srv.main(["--denylist", str(deny), "--repo", str(root), "--verbose"])
                    with cap_p:
                        status_p = pc.main(["--repo", str(root)])
        text = "\n".join(out)
        self.assertFalse([p for p in opened if p.endswith(("link_out.md", "link_protected.md",
                                                           "outside_target.md", "target.txt"))], opened)
        self.assertRegex(text, r"(?m)^link_out\.md  EXCLUDED  symlink outside the repository")
        self.assertRegex(text, r"(?m)^link_protected\.md  EXCLUDED  symlink to a protected path")
        self.assertEqual((status, status_p), (0, 0), "\n".join(out + out_p))
        self.assertNotIn(self.SECRET, text)


if __name__ == "__main__":
    unittest.main()
