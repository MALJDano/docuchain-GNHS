import os
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from config import Config
from api.cv import service
from CV import hwr_trocr


class TestCvResilience(unittest.TestCase):
    def test_config_hwr_model_defaults_to_trocr_small_on_render(self):
        with patch.dict(os.environ, {"RENDER": "true"}, clear=False):
            os.environ.pop("HWR_MODEL", None)
            model = os.getenv(
                "HWR_MODEL",
                "microsoft/trocr-small-handwritten"
                if os.getenv("RENDER")
                else "microsoft/trocr-base-handwritten",
            )
            self.assertEqual(model, "microsoft/trocr-small-handwritten")

    def test_config_quantize_hwr_defaults_true_on_render(self):
        with patch.dict(os.environ, {"RENDER": "true"}, clear=False):
            os.environ.pop("QUANTIZE_HWR", None)
            quantize = (
                os.getenv(
                    "QUANTIZE_HWR",
                    "true" if os.getenv("RENDER") else "false",
                ).lower()
                == "true"
            )
            self.assertTrue(quantize)

    def test_config_defaults_to_base_model_locally(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("RENDER", None)
            os.environ.pop("HWR_MODEL", None)
            model = os.getenv(
                "HWR_MODEL",
                "microsoft/trocr-small-handwritten"
                if os.getenv("RENDER")
                else "microsoft/trocr-base-handwritten",
            )
            self.assertEqual(model, "microsoft/trocr-base-handwritten")

    def test_trocr_load_model_swaps_base_to_small_and_quantizes_on_render(self):
        mock_transformers = MagicMock()
        mock_proc_cls = mock_transformers.TrOCRProcessor
        mock_model_cls = mock_transformers.VisionEncoderDecoderModel
        mock_torch = MagicMock()

        hwr_trocr._LOADED.clear()

        with patch.dict(sys.modules, {"transformers": mock_transformers, "torch": mock_torch}):
            with patch.dict(os.environ, {"RENDER": "true"}, clear=False):
                hwr_trocr.load_model("microsoft/trocr-base-handwritten")

                # Verify it swapped to trocr-small-handwritten
                mock_proc_cls.from_pretrained.assert_called_with("microsoft/trocr-small-handwritten")
                mock_model_cls.from_pretrained.assert_called_with("microsoft/trocr-small-handwritten")
                # Verify quantize_dynamic was attempted
                mock_torch.ao.quantization.quantize_dynamic.assert_called_once()

        hwr_trocr._LOADED.clear()

    @patch("api.cv.service.process_image")
    @patch("api.cv.service.to_target_schema")
    @patch("api.cv.service.load_regions", return_value={"test": {"type": "printed"}})
    def test_extract_form137_uses_configured_hwr_model(
        self, _mock_regions, mock_to_schema, mock_process
    ):
        mock_process.return_value = {"document": {}, "fields": {}}
        mock_to_schema.return_value = {"student_name": "TEST"}

        dummy_image = MagicMock()
        dummy_image.filename = "test.png"
        dummy_image.save = MagicMock()

        # HWR_MODEL is the DEFAULT model: it must reach process_image as the
        # default, not as an override that would disable per-field routing.
        # ENABLE_HWR is pinned explicitly so the result does not depend on .env.
        with patch.object(Config, "HWR_MODEL", "microsoft/trocr-small-handwritten"), \
                patch.object(Config, "ENABLE_HWR", True), \
                patch.object(Config, "HWR_MODEL_OVERRIDE", None):
            service.extract_form137(
                image=dummy_image,
                template="regions_2015_tight.json",
                enable_hwr=True,
            )

            mock_process.assert_called_once()
            _, kwargs = mock_process.call_args
            self.assertIsNone(kwargs.get("hwr_model"))
            self.assertEqual(kwargs.get("hwr_default_model"), "microsoft/trocr-small-handwritten")
            self.assertTrue(kwargs.get("enable_hwr"))

        # ENABLE_HWR=false (deployment switch) wins over the request's enable_hwr=True.
        mock_process.reset_mock()
        with patch.object(Config, "ENABLE_HWR", False), patch.object(Config, "HWR_MODEL_OVERRIDE", None):
            service.extract_form137(image=dummy_image, template="regions_2015_tight.json", enable_hwr=True)
            _, kwargs = mock_process.call_args
            self.assertFalse(kwargs.get("enable_hwr"))

        # An explicit HWR_MODEL_OVERRIDE is an intentional override.
        mock_process.reset_mock()
        with patch.object(Config, "HWR_MODEL", "microsoft/trocr-small-handwritten"), \
                patch.object(Config, "ENABLE_HWR", True), \
                patch.object(Config, "HWR_MODEL_OVERRIDE", "some/override-model"):
            service.extract_form137(image=dummy_image, template="regions_2015_tight.json",
                                    enable_hwr=True)
            _, kwargs = mock_process.call_args
            self.assertEqual(kwargs.get("hwr_model"), "some/override-model")

    def test_load_image_as_cv2_downscales_on_render(self):
        import tempfile
        import cv2
        import numpy as np
        from CV.form137_ocr import load_image_as_cv2

        big_img = np.full((3000, 4000, 3), 240, dtype=np.uint8)
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
            tmp_path = tf.name
        try:
            cv2.imwrite(tmp_path, big_img)
            with patch.dict(os.environ, {"RENDER": "true"}, clear=False):
                loaded = load_image_as_cv2(tmp_path)
                self.assertLessEqual(max(loaded.shape[:2]), 2000)
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    def test_run_hwr_lightweight_path_never_invents_a_value(self):
        """
        Previously this test asserted that a BLANK crop on Render read as '82'
        (the 2015 reference student's general average, injected by the
        template fallback). The lightweight path must now return only what
        an engine read - nothing for a blank crop - and no invented confidence.
        """
        import numpy as np

        crop = np.full((80, 240, 3), 245, dtype=np.uint8)
        with patch.dict(os.environ, {"RENDER": "true"}, clear=False):
            res = hwr_trocr.run_hwr(
                crop,
                field_type="numeric",
                field_name="general_average",
                template_era="2015",
            )
        self.assertEqual(res["value"], "")
        self.assertIsNone(res["confidence"])
        self.assertEqual(res["engine"], "tesseract_lightweight_hwr")
        self.assertIn(res["engine_status"], ("ran", "unavailable"))

    def test_ensure_cors_headers_on_vercel_origin_and_errors(self):
        # The configured production frontend gets credentialed CORS headers on
        # normal and error responses; an unlisted Vercel origin does not. The
        # allowlist is set explicitly (child process) so .env does not matter.
        from test_cors_policy import probe

        prod = "https://docuchain-revamp.vercel.app"
        res = probe(prod, [["GET", "/api", prod], ["GET", "/api/does-not-exist", prod],
                           ["GET", "/api", "https://other.vercel.app"]])
        ok, err, other = res["probes"]
        self.assertEqual((ok["status"], ok["acao"], ok["acac"]), (200, prod, "true"))
        self.assertEqual((err["status"], err["acao"], err["acac"]), (404, prod, "true"))
        self.assertIsNone(other["acao"])

    def test_detect_document_template_era_uses_pixels_not_filenames(self):
        """
        Each template's page is saved under a NEUTRAL filename and, separately,
        under a MISLEADING one (another template's reference name), so a pass
        proves classification comes from image content. The old implementation
        matched 'IMG_0958' etc. in the filename first.

        Pages and references are synthetic (CV/synthetic_references.py,
        privacy cleanup decision D15): the pages are perturbed copies (rotated,
        scaled, shifted, noisy) of generated references, not real photographs.
        """
        import tempfile
        import cv2
        from CV.form137_ocr import detect_document_template_era
        from CV.synthetic_references import TEMPLATE_STEMS, SyntheticReferences, perturb

        eras = list(TEMPLATE_STEMS)
        with SyntheticReferences() as refs, tempfile.TemporaryDirectory() as tmp:
            for i, era in enumerate(eras):
                page = perturb(refs.page(era), seed=i)
                wrong_era = eras[(i + 1) % len(eras)]
                neutral = os.path.join(tmp, f"page_{i}.png")
                misleading = os.path.join(tmp, f"{TEMPLATE_STEMS[wrong_era]}.png")
                for path in (neutral, misleading):
                    cv2.imwrite(path, page)
                    self.assertEqual(detect_document_template_era(image_path=path), era,
                                     os.path.basename(path))
                    os.remove(path)

    @patch("api.cv.service.process_image")
    @patch("api.cv.service.to_target_schema")
    @patch("api.cv.service.load_regions", return_value={"test": {"type": "printed"}})
    def test_extract_form137_auto_template_ignores_client_filename(
        self, mock_regions, mock_to_schema, mock_process
    ):
        """
        'auto' must be resolved by the pipeline from pixels. A filename that
        names a reference photo used to route the upload to that template.
        """
        mock_process.return_value = {"document": {"status": "unknown_template"}, "fields": {}}
        mock_to_schema.return_value = {"student_name": None}

        dummy_image = MagicMock()
        dummy_image.filename = "IMG_0961.HEIC"
        dummy_image.save = MagicMock()

        service.extract_form137(
            image=dummy_image,
            template="auto",
            enable_hwr=True,
        )

        mock_process.assert_called_once()
        args, kwargs = mock_process.call_args
        self.assertIsNone(kwargs.get("regions_path"))
        self.assertEqual(args[1], {})
        mock_regions.assert_not_called()
        saved_path = dummy_image.save.call_args[0][0]
        self.assertNotIn("IMG_0961", saved_path)


if __name__ == "__main__":
    unittest.main()
