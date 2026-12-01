"""Phase 1C: optional bound on concurrent extractions (default unbounded)."""

import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

BACKEND_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND_DIR))

from apiflask import HTTPError  # noqa: E402

from api.cv import service  # noqa: E402
from config import Config  # noqa: E402


def _upload():
    img = MagicMock()
    img.filename = "page.png"
    img.save = MagicMock()
    return img


class TestExtractionConcurrency(unittest.TestCase):
    def test_default_is_unbounded(self):
        with patch.object(Config, "MAX_CONCURRENT_EXTRACTIONS", 0):
            self.assertIsNone(service._extraction_slot(Config))

    def test_bound_rejects_excess_requests_and_releases(self):
        started, release = threading.Event(), threading.Event()

        def slow_process(*args, **kwargs):
            started.set()
            release.wait(5)
            return {"document": {}, "fields": {}}

        errors = []
        with patch.object(Config, "MAX_CONCURRENT_EXTRACTIONS", 1), \
                patch.object(Config, "EXTRACTION_QUEUE_TIMEOUT_S", 0.2), \
                patch("api.cv.service.process_image", side_effect=slow_process), \
                patch("api.cv.service.to_target_schema", return_value={}):
            t = threading.Thread(target=lambda: service.extract_form137(_upload(), template="auto"))
            t.start()
            self.assertTrue(started.wait(5))
            with self.assertRaises(HTTPError) as ctx:
                service.extract_form137(_upload(), template="auto")
            self.assertEqual(ctx.exception.status_code, 503)
            release.set()
            t.join(5)
            # slot released: the next request proceeds
            try:
                service.extract_form137(_upload(), template="auto")
            except HTTPError as e:      # pragma: no cover
                errors.append(e)
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
