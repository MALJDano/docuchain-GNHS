import logging
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from apiflask import HTTPError

from CV.form137_ocr import (
    HEIC_SUPPORTED,
    load_regions,
    process_image,
)

logger = logging.getLogger(__name__)

import threading  # noqa: E402

# Phase 1C: optional bound on concurrent extractions in this process
# (DOCUCHAIN_MAX_CONCURRENT_EXTRACTIONS; 0 = unbounded, the previous behaviour).
_LIMITER = {"size": None, "sem": None}
_LIMITER_LOCK = threading.Lock()


def _extraction_slot(config):
    """Return a semaphore to hold during extraction, or None when unbounded."""
    size = int(getattr(config, "MAX_CONCURRENT_EXTRACTIONS", 0) or 0)
    if size <= 0:
        return None
    with _LIMITER_LOCK:
        if _LIMITER["size"] != size:
            _LIMITER["size"], _LIMITER["sem"] = size, threading.BoundedSemaphore(size)
        return _LIMITER["sem"]


def _apply_thread_limits():
    cv_threads = os.getenv("DOCUCHAIN_CV_THREADS")
    if cv_threads:
        import cv2
        cv2.setNumThreads(int(cv_threads))

from CV.export_form137 import to_target_schema


# Project root:
# Form137CV/
# ├── api/
# │   └── form137/
# │       └── service.py
# ├── regions/
# ├── images/
# ├── form137_ocr.py
# └── export_form137.py
BASE_DIR = Path(__file__).resolve().parents[2]

CV_DIR = BASE_DIR / "CV"

REGIONS_DIR = CV_DIR
REFERENCE_DIR = CV_DIR / "Images"



# Only allow templates that the API explicitly supports.
# This prevents a client from supplying an arbitrary filesystem path.
ALLOWED_TEMPLATES = {
    "auto",
    "regions_2015_tight.json",
    "regions_2007.json",
    "regions_2010.json",
    "regions_1983.json",
    "regions_2008.json",
}


ALLOWED_EXTENSIONS = {
    ".jpg",
    ".jpeg",
    ".png",
    ".heic",
    ".heif",
    ".webp",
    ".tif",
    ".tiff",
}


def extract_form137(
    image,
    template: str,
    enable_hwr: bool = True,
    hwr_model: str | None = None,
    psm: int = 6,
    reference_dir: Path | None = None,
    detail: bool = False,
    auto_restore: bool = True,
    force_deep: bool = False,
    issued_to: str | None = None,
):
    """
    Extract a single Form 137 image.

    The API version deliberately processes one image at a time.
    There is no need for output JSON files because the result is
    returned directly to the HTTP client.
    """
    from config import Config

    if enable_hwr and not getattr(Config, "ENABLE_HWR", True):
        enable_hwr = False

    # Model precedence (hwr_trocr.resolve_model_selection):
    #   explicit hwr_model argument or HWR_MODEL_OVERRIDE -> every field;
    #   otherwise per-field routing, then HWR_MODEL as the default.
    # HWR_MODEL is an ordinary default and must not disable per-field routing.
    if hwr_model is None:
        hwr_model = getattr(Config, "HWR_MODEL_OVERRIDE", None)
    hwr_default_model = getattr(
        Config,
        "HWR_MODEL",
        "microsoft/trocr-small-handwritten" if os.getenv("RENDER") else "microsoft/trocr-base-handwritten",
    )

    # ---------------------------------------------------------
    # Validate image
    # ---------------------------------------------------------

    if image is None:
        raise HTTPError(
            400,
            message="An image file is required.",
        )

    if not image.filename:
        raise HTTPError(
            400,
            message="Uploaded image has no filename.",
        )

    extension = Path(image.filename).suffix.lower()

    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPError(
            400,
            message=(
                f"Unsupported image format '{extension}'. "
                f"Supported formats: {', '.join(sorted(ALLOWED_EXTENSIONS))}"
            ),
        )

    if extension in {".heic", ".heif"} and not HEIC_SUPPORTED:
        raise HTTPError(
            400,
            message=(
                "HEIC/HEIF support is not available. "
                "Install pillow-heif first."
            ),
        )

    # ---------------------------------------------------------
    # Validate template
    # ---------------------------------------------------------

    if not template:
        raise HTTPError(
            400,
            message="A Form 137 template is required.",
        )

    if template not in ALLOWED_TEMPLATES:
        raise HTTPError(
            400,
            message=f"Unknown Form 137 template: {template}",
        )

    regions_path = None
    if template != "auto":
        regions_path = REGIONS_DIR / template

        if not regions_path.is_file():
            raise HTTPError(
                500,
                message=f"Configured template does not exist: {template}",
            )

    # ---------------------------------------------------------
    # Reference directory
    # ---------------------------------------------------------

    if reference_dir is None:
        reference_dir = REFERENCE_DIR
    reference_dir = Path(reference_dir)

    # A missing reference directory is a HANDLED state, not a server error.
    # The registration references were photographs of real student records
    # and are being removed (docs/REPOSITORY_PRIVACY_CLEANUP_PLAN.md, D1/D2);
    # verified blank structural references do not exist yet. Without them
    # the pipeline reports 'unknown_template' (auto) or 'unregistered'
    # (explicit template) and the client offers manual entry. The path is
    # not logged or returned: it is server layout, not useful to the client.
    if not reference_dir.is_dir():
        logger.warning(
            "Form 137 reference images are not installed; template registration "
            "is unavailable and pages fall back to manual entry"
        )

    # ---------------------------------------------------------
    # Save uploaded image temporarily
    # ---------------------------------------------------------
    #
    # The client's filename is NOT used: it previously decided the template
    # ('IMG_0961' -> 2007) and could carry personal data into logs/paths.
    # A fixed name with the validated extension is used instead.

    with TemporaryDirectory(prefix="form137_") as temp_dir:
        temp_dir = Path(temp_dir)
        image_path = temp_dir / f"upload{extension}"

        try:
            image.save(str(image_path))
        except Exception:
            logger.exception("could not save uploaded image")
            raise HTTPError(400, message="Could not save the uploaded image.")

        # H1: source document identifier for the extraction receipt (the
        # image itself is not stored).
        source_sha256 = None
        try:
            import hashlib
            with open(image_path, "rb") as fh:
                source_sha256 = hashlib.sha256(fh.read()).hexdigest()
        except OSError:
            pass

        # -----------------------------------------------------
        # Regions: explicit template is respected as chosen;
        # 'auto' is resolved inside the pipeline from pixels only.
        # -----------------------------------------------------

        regions = {}
        if regions_path is not None:
            try:
                regions = load_regions(str(regions_path))
            except Exception:
                logger.exception("could not load regions file %s", template)
                raise HTTPError(500, message="Could not load the Form 137 regions file.")

        # -----------------------------------------------------
        # Run OCR pipeline
        # -----------------------------------------------------

        _apply_thread_limits()
        slot = _extraction_slot(Config)
        if slot is not None and not slot.acquire(timeout=float(getattr(Config, "EXTRACTION_QUEUE_TIMEOUT_S", 60))):
            raise HTTPError(503, message="The extraction service is busy. Please retry shortly.")
        try:
            result = process_image(
                str(image_path),
                regions,
                regions_path=str(regions_path) if regions_path is not None else None,
                default_psm=psm,
                enable_hwr=enable_hwr,
                hwr_model=hwr_model,
                hwr_default_model=hwr_default_model,
                reference_dir=str(reference_dir),
                auto_restore=auto_restore,
                force_deep=force_deep,
            )
        except Exception as exc:
            # Logged server-side by type only; never returned to the client,
            # since exception text can contain document content or paths.
            logger.error("Form 137 extraction failed: %s", type(exc).__name__)
            raise HTTPError(500, message="Form 137 extraction failed.")
        finally:
            if slot is not None:
                slot.release()

    # ---------------------------------------------------------
    # Convert internal OCR result to API schema
    # ---------------------------------------------------------

    record = to_target_schema(result)

    # H1: server-signed receipt so a draft record can trust these machine
    # values later (api/records/receipt.py). Signed BEFORE "details" is added;
    # details are diagnostic and not part of the machine extraction.
    from api.records import receipt as _receipt
    record["extraction_receipt"] = _receipt.issue(record, source_sha256=source_sha256,
                                                  issued_to=issued_to)

    # ---------------------------------------------------------
    # Optionally expose diagnostic information
    # ---------------------------------------------------------

    if detail:
        record["details"] = result

    return record
