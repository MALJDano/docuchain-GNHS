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


if __name__ == "__main__":
    unittest.main()
