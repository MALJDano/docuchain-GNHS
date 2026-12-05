"""Reconstructed 1994-95 DECS Form 137-A template (sixth template) - integrity tests.

No photograph is opened here. The only image read is the reconstructed blank
rendered from the generated PDF (Form137 Template/*_reference.png).
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CV_DIR = Path(__file__).resolve().parent
TPL_DIR = CV_DIR / "Form137 Template"
LABEL = "RECONSTRUCTED — BASED ON AUTHORIZED SCHOOL MATERIAL — NOT AN AUTHENTICATED ORIGINAL BLANK"
ORIGINAL_REGIONS = TPL_DIR / "Form137-A_regions.json"
RECON_REGIONS = TPL_DIR / "Form137-A_1994-95_Reconstructed_regions.json"
RECON_PDF = TPL_DIR / "Form137-A_1994-95_Reconstructed_A3.pdf"
REF_PNG = TPL_DIR / "Form137-A_1994-95_Reconstructed_reference.png"
PIPELINE_REGIONS = CV_DIR / "regions_1994_reconstructed.json"
TEMPLATE = CV_DIR / "templates" / "decs_137a_rev_1960_reconstructed_1994.template.json"

# sha256 of the five existing historical templates' regions files (and the
# legacy default) as found on 2026-12-03, before the sixth template was added.
EXISTING_TEMPLATE_SHA256 = {
    "regions_1983.json": "556746e8bcd9fa0e424a955f29e9dbaa785dd3ec760bfd0049897c1d956981a1",
    "regions_2007.json": "d1bca6d6a02fdf3db2b2890584adf75831503d14c021bf387e9581b04674f187",
    "regions_2008.json": "3058a470797409ecdfa5c401fafe20cfc6c5387978639b5eac7e055e3cb1813a",
    "regions_2010.json": "009c659b6a4d008f893e4dd96ba5c777c530a543e6eb5a553f2dd5c35285b3fd",
    "regions_2015.json": "e7e18b8715cd8494bd7130ef8e2c528efbdb047bc75885f036071adf11ae9d1a",
    "regions_2015_tight.json": "69a594b3e79f21dcd797f2a8c22f655213ba5d7c3bae987d94263a7714d5ca2d",
    "regions.json": "287adcdb21ab22ab313819f35bedf3e44c7c27de63f96d6501ffd40f7131cd09",
}
SECTIONS = {"I": 13, "II": 47, "III": 120, "IV": 432, "V": 80, "VI": 180, "VII": 36, "VIII": 18, "IX": 18,
            "X": 24, "photo": 1}


def _load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def _sections(keys):
    out = {}
    for k in keys:
        out[k.split(".")[0]] = out.get(k.split(".")[0], 0) + 1
    return out


class TestReconstructedRegions(unittest.TestCase):
    def test_all_969_regions_preserved_unchanged(self):
        orig = _load(ORIGINAL_REGIONS)["regions"]
        recon = _load(RECON_REGIONS)["regions"]
        self.assertEqual(len(recon), 969)
        self.assertEqual(list(orig), list(recon))
        self.assertEqual(orig, recon)
        self.assertEqual(_sections(recon), SECTIONS)

    def test_labelled_and_provenance_honest(self):
        meta = _load(RECON_REGIONS)
        self.assertEqual(meta["label"], LABEL)
        self.assertEqual(meta["template_status"], "reconstructed_for_evaluation")
        self.assertIs(meta["provenance"]["is_original_blank_scan"], False)
        self.assertIn("photograph", meta["provenance"]["geometry_origin"])
        self.assertIn("Traced from two straightened photos", meta["source"])

    def test_pdf_carries_label(self):
        data = RECON_PDF.read_bytes()
        self.assertIn(b"NOT AN AUTHENTICATED ORIGINAL BLANK", data)       # PDF Subject
        self.assertIn(b"RECONSTRUCTED working layout", data)               # PDF Title


class TestPipelineRegionsFile(unittest.TestCase):
    def setUp(self):
        self.data = _load(PIPELINE_REGIONS)
        self.fields = {k: v for k, v in self.data.items() if not k.startswith("_")}

    def test_every_region_present_with_identical_box(self):
        src = _load(RECON_REGIONS)["regions"]
        non_text = self.data["_non_text_regions"]
        self.assertEqual(len(self.fields) + len(non_text), 969)
        self.assertEqual(set(self.fields) | set(non_text), set(src))
        for k, r in src.items():
            entry = self.fields.get(k) or non_text[k]
            x1, y1, x2, y2 = entry["coordinates"]
            self.assertAlmostEqual(x1, r["x"], places=5)
            self.assertAlmostEqual(y1, r["y"], places=5)
            self.assertAlmostEqual(x2 - x1, r["w"], places=4)
            self.assertAlmostEqual(y2 - y1, r["h"], places=4)
            self.assertEqual(entry["section"], k.split(".")[0])
            self.assertTrue(0 <= x1 < x2 <= 1 and 0 <= y1 < y2 <= 1, k)

    def test_short_rows_flagged(self):
        short = [k for k, v in self.fields.items() if v["short_row"]]
        self.assertEqual(len(short), sum(1 for v in self.fields.values() if v["h_mm"] <= 4.5))
        self.assertGreater(len(short), 800)

    def test_metadata_and_reference(self):
        self.assertEqual(self.data["_label"], LABEL)
        self.assertEqual(self.data["_template_status"], "reconstructed_for_evaluation")
        ref = CV_DIR / self.data["_reference_image"]
        self.assertTrue(ref.is_file(), ref)
        self.assertEqual(ref.resolve(), REF_PNG.resolve())
        self.assertNotIn("Images", Path(self.data["_reference_image"]).parts)
        self.assertFalse(self.data["_reference_image"].lower().endswith((".heic", ".heif")))

    def test_loader_reads_it(self):
        sys.path.insert(0, str(CV_DIR))
        try:
            import form137_ocr
        except Exception as e:  # pragma: no cover - research deps missing
            self.skipTest(f"form137_ocr not importable: {type(e).__name__}")
        regions = form137_ocr.load_regions(str(PIPELINE_REGIONS))
        self.assertEqual(len(regions), 968)
        meta = form137_ocr.load_region_metadata(str(PIPELINE_REGIONS))
        found = form137_ocr._find_reference_file(meta["_reference_image"], str(PIPELINE_REGIONS),
                                                  str(CV_DIR / "nonexistent" / "x.png"))
        self.assertEqual(Path(found).resolve(), REF_PNG.resolve())


class TestShortRowOcrOptIn(unittest.TestCase):
    """The ruled-row OCR step and crop padding are opt-in per region; only the
    1994-95 reconstructed regions file opts in, so the five existing templates
    keep their exact behaviour."""

    def test_only_reconstructed_template_opts_in(self):
        for name in EXISTING_TEMPLATE_SHA256:
            data = _load(CV_DIR / name)
            for k, v in data.items():
                if isinstance(v, dict):
                    self.assertNotIn("remove_ruling_lines", v, f"{name}:{k}")
                    self.assertNotIn("crop_pad", v, f"{name}:{k}")
        fields = {k: v for k, v in _load(PIPELINE_REGIONS).items() if not k.startswith("_")}
        for k, v in fields.items():
            self.assertEqual(bool(v.get("remove_ruling_lines")), v["short_row"], k)
            if v["short_row"]:
                self.assertEqual(v["crop_pad"], [0.02, 0.12])

    def test_no_field_uses_the_grade_range_validator_for_counts(self):
        fields = {k: v for k, v in _load(PIPELINE_REGIONS).items() if not k.startswith("_")}
        self.assertFalse([k for k, v in fields.items() if v["data_type"] == "decimal"])
        for k in ("IV.block1.row01.units", "IV.block1.row01.periods_per_wk", "III.panel1.row1.score"):
            self.assertEqual(fields[k]["data_type"], "count", k)
        self.assertEqual(fields["IV.block1.sy_from"]["data_type"], "year_suffix")

    def test_ruled_row_preprocessing_removes_rules_keeps_digits(self):
        try:
            import numpy as np
            import cv2
            sys.path.insert(0, str(CV_DIR))
            import form137_ocr
        except Exception as e:  # pragma: no cover
            self.skipTest(f"form137_ocr not importable: {type(e).__name__}")
        img = np.full((30, 160), 255, np.uint8)
        cv2.line(img, (0, 27), (159, 27), 0, 2)          # printed ruling line under the row
        cv2.line(img, (2, 0), (2, 29), 0, 2)             # column rule
        cv2.putText(img, "87", (60, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.7, 0, 2)
        out = form137_ocr.preprocess_ruled_row(img)
        self.assertGreaterEqual(out.shape[0], 64)
        ink = out < 128
        rows = ink.sum(axis=1)
        self.assertLess(rows.max(), out.shape[1] * 0.5, "a ruling line survived")
        self.assertGreater(ink.sum(), 50, "the digits were removed")


class TestStructuralTemplate(unittest.TestCase):
    def test_schema_and_status(self):
        doc = _load(TEMPLATE)
        try:
            import jsonschema
        except ImportError:
            self.skipTest("jsonschema not installed")
        jsonschema.validate(doc, _load(CV_DIR / "templates" / "template.schema.json"))
        self.assertEqual(doc["status"], "reconstructed_for_evaluation")
        self.assertEqual(doc["reference"]["kind"], "reconstructed_structure")
        self.assertIs(doc["reference"]["contains_student_data"], False)
        self.assertEqual(len(doc["fields"]), 968)
        self.assertEqual(doc["provenance"]["region_count"], 969)
        self.assertEqual(doc["reference"]["image_sha256"], hashlib.sha256(REF_PNG.read_bytes()).hexdigest())


class TestExistingTemplatesUntouched(unittest.TestCase):
    def test_existing_regions_files_unchanged(self):
        for name, sha in EXISTING_TEMPLATE_SHA256.items():
            self.assertEqual(hashlib.sha256((CV_DIR / name).read_bytes()).hexdigest(), sha, name)

    def test_registry_still_has_exactly_five_templates(self):
        sys.path.insert(0, str(CV_DIR))
        try:
            from template_selection import TEMPLATE_REGISTRY
        except Exception as e:  # pragma: no cover
            self.skipTest(f"template_selection not importable: {type(e).__name__}")
        self.assertEqual(sorted(TEMPLATE_REGISTRY), ["1983", "2007", "2008", "2010", "2015"])


class TestPortableGenerator(unittest.TestCase):
    SCRIPT = TPL_DIR / "make_form137.py"

    def test_no_absolute_font_path(self):
        src = self.SCRIPT.read_text(encoding="utf-8")
        self.assertNotIn("/home/claude", src)
        self.assertIn("DOCUCHAIN_FORM137_FONT_DIR", src)
        for f in ("texgyreschola-regular.ttf", "texgyreschola-bold.ttf", "texgyreschola-bolditalic.ttf",
                  "texgyreheros-bold.ttf", "texgyreheroscn-bold.ttf", "GUST-FONT-LICENSE.txt"):
            self.assertTrue((TPL_DIR / "fonts" / f).is_file(), f)

    def test_regenerates_identical_regions_from_any_cwd(self):
        try:
            import reportlab  # noqa: F401
        except ImportError:
            self.skipTest("reportlab not installed (generator is a dev-only tool)")
        with tempfile.TemporaryDirectory() as out, tempfile.TemporaryDirectory() as cwd:
            subprocess.run([sys.executable, str(self.SCRIPT), "--out-dir", out], cwd=cwd, check=True,
                           capture_output=True)
            got = _load(Path(out) / RECON_REGIONS.name)
            self.assertEqual(got, _load(RECON_REGIONS))
            self.assertTrue((Path(out) / RECON_PDF.name).is_file())

    def test_missing_font_dir_fails_clearly(self):
        try:
            import reportlab  # noqa: F401
        except ImportError:
            self.skipTest("reportlab not installed (generator is a dev-only tool)")
        with tempfile.TemporaryDirectory() as out, tempfile.TemporaryDirectory() as empty:
            env = dict(os.environ, DOCUCHAIN_FORM137_FONT_DIR=empty)
            r = subprocess.run([sys.executable, str(self.SCRIPT), "--out-dir", out], env=env,
                               capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("missing font file", r.stderr)


if __name__ == "__main__":
    unittest.main()
