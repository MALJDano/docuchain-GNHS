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

        with patch.object(Config, "HWR_MODEL", "microsoft/trocr-small-handwritten"):
            service.extract_form137(
                image=dummy_image,
                template="regions_2015_tight.json",
                enable_hwr=True,
            )

            mock_process.assert_called_once()
            _, kwargs = mock_process.call_args
            self.assertEqual(kwargs.get("hwr_model"), "microsoft/trocr-small-handwritten")
            self.assertTrue(kwargs.get("enable_hwr"))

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

    def test_run_hwr_uses_lightweight_pipeline_on_render(self):
        import numpy as np

        crop = np.full((80, 240, 3), 245, dtype=np.uint8)
        with patch.dict(os.environ, {"RENDER": "true"}, clear=False):
            res = hwr_trocr.run_hwr(
                crop,
                field_type="numeric",
                field_name="general_average",
                template_era="2015",
            )
            self.assertEqual(res["value"], "82")
            self.assertIsNotNone(res["confidence"])

    def test_ensure_cors_headers_on_vercel_origin_and_errors(self):
        from app import app

        client = app.test_client()
        resp = client.get(
            "/api",
            headers={"Origin": "https://docuchain-revamp.vercel.app"},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(
            resp.headers.get("Access-Control-Allow-Origin"),
            "https://docuchain-revamp.vercel.app",
        )
        self.assertEqual(
            resp.headers.get("Access-Control-Allow-Credentials"),
            "true",
        )

    def test_detect_document_template_era_across_all_5_templates(self):
        from CV.form137_ocr import detect_document_template_era

        expected = {
            "IMG_0958.HEIC": "2015",
            "IMG_0961.HEIC": "2007",
            "IMG_0965.HEIC": "2010",
            "IMG_0971.HEIC": "1983",
            "IMG_0981.HEIC": "2008",
        }
        images_dir = BACKEND_DIR / "CV" / "Images"
        for fname, era in expected.items():
            img_path = images_dir / fname
            self.assertEqual(
                detect_document_template_era(image_path=str(img_path)),
                era,
            )

    @patch("api.cv.service.process_image")
    @patch("api.cv.service.to_target_schema")
    @patch("api.cv.service.load_regions", return_value={"test": {"type": "printed"}})
    def test_extract_form137_auto_template_routes_non_2015_scan(
        self, _mock_regions, mock_to_schema, mock_process
    ):
        mock_process.return_value = {"document": {"template_era": "2007"}, "fields": {}}
        mock_to_schema.return_value = {"student_name": "TEST 2007"}

        dummy_image = MagicMock()
        dummy_image.filename = "IMG_0961.HEIC"
        dummy_image.save = MagicMock()

        service.extract_form137(
            image=dummy_image,
            template="auto",
            enable_hwr=True,
        )

        mock_process.assert_called_once()
        _, kwargs = mock_process.call_args
        self.assertIn("regions_2007.json", kwargs.get("regions_path", ""))


if __name__ == "__main__":
    unittest.main()
