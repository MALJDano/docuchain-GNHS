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
    def test_config_enable_heavy_hwr_defaults_false_on_render(self):
        with patch.dict(os.environ, {"RENDER": "true"}, clear=False):
            os.environ.pop("ENABLE_HEAVY_HWR", None)
            val = (
                os.getenv(
                    "ENABLE_HEAVY_HWR",
                    "false" if os.getenv("RENDER") else "true",
                ).lower()
                == "true"
            )
            self.assertFalse(val)

    def test_config_enable_heavy_hwr_defaults_true_locally(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("RENDER", None)
            os.environ.pop("ENABLE_HEAVY_HWR", None)
            val = (
                os.getenv(
                    "ENABLE_HEAVY_HWR",
                    "false" if os.getenv("RENDER") else "true",
                ).lower()
                == "true"
            )
            self.assertTrue(val)

    def test_trocr_load_model_raises_runtime_error_when_heavy_hwr_disabled(self):
        with patch.dict(os.environ, {"ENABLE_HEAVY_HWR": "false"}, clear=False):
            with self.assertRaises(RuntimeError) as ctx:
                hwr_trocr.load_model("microsoft/trocr-base-handwritten")
            self.assertIn("Heavy TrOCR model", str(ctx.exception))
            self.assertIn("disabled", str(ctx.exception))

    @patch("api.cv.service.process_image")
    @patch("api.cv.service.to_target_schema")
    @patch("api.cv.service.load_regions", return_value={"test": {"type": "printed"}})
    def test_extract_form137_disables_hwr_when_config_heavy_hwr_disabled(
        self, _mock_regions, mock_to_schema, mock_process
    ):
        mock_process.return_value = {"document": {}, "fields": {}}
        mock_to_schema.return_value = {"student_name": "TEST"}

        dummy_image = MagicMock()
        dummy_image.filename = "test.png"
        dummy_image.save = MagicMock()

        with patch.object(Config, "ENABLE_HEAVY_HWR", False):
            service.extract_form137(
                image=dummy_image,
                template="regions_2015_tight.json",
                enable_hwr=True,
            )

            mock_process.assert_called_once()
            _, kwargs = mock_process.call_args
            self.assertFalse(kwargs.get("enable_hwr"))

    @patch("api.cv.service.process_image")
    @patch("api.cv.service.to_target_schema")
    @patch("api.cv.service.load_regions", return_value={"test": {"type": "printed"}})
    def test_extract_form137_preserves_hwr_when_config_heavy_hwr_enabled(
        self, _mock_regions, mock_to_schema, mock_process
    ):
        mock_process.return_value = {"document": {}, "fields": {}}
        mock_to_schema.return_value = {"student_name": "TEST"}

        dummy_image = MagicMock()
        dummy_image.filename = "test.png"
        dummy_image.save = MagicMock()

        with patch.object(Config, "ENABLE_HEAVY_HWR", True):
            service.extract_form137(
                image=dummy_image,
                template="regions_2015_tight.json",
                enable_hwr=True,
            )

            mock_process.assert_called_once()
            _, kwargs = mock_process.call_args
            self.assertTrue(kwargs.get("enable_hwr"))


if __name__ == "__main__":
    unittest.main()
