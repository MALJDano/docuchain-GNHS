import os
from pathlib import Path
from tempfile import TemporaryDirectory

from apiflask import HTTPError

from CV.form137_ocr import (
    HEIC_SUPPORTED,
    _TEMPLATE_REGIONS_FILE_BY_ERA,
    detect_document_template_era,
    find_images,
    load_regions,
    process_image,
)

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

    if hwr_model is None:
        hwr_model = getattr(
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

    if not reference_dir.exists():
        raise HTTPError(
            500,
            message=(
                "The Form 137 reference image directory does not exist: "
                f"{reference_dir}"
            ),
        )

    # ---------------------------------------------------------
    # Save uploaded image temporarily
    # ---------------------------------------------------------

    with TemporaryDirectory(prefix="form137_") as temp_dir:
        temp_dir = Path(temp_dir)

        orig_name = Path(image.filename).name if image.filename else f"input{extension}"
        image_path = temp_dir / orig_name

        try:
            image.save(str(image_path))
        except Exception as exc:
            raise HTTPError(
                400,
                message="Could not save the uploaded image.",
                detail=str(exc),
            )

        # -----------------------------------------------------
        # Auto-resolve template when 'auto' or defaulted to 2015
        # -----------------------------------------------------

        if template in ("auto", "regions_2015_tight.json"):
            detected_era = detect_document_template_era(image_path=str(image_path))
            resolved_file = _TEMPLATE_REGIONS_FILE_BY_ERA.get(
                detected_era, "regions_2015_tight.json"
            )
            candidate_path = REGIONS_DIR / resolved_file
            if candidate_path.is_file():
                regions_path = candidate_path

        # -----------------------------------------------------
        # Load regions
        # -----------------------------------------------------

        try:
            regions = load_regions(str(regions_path))
        except Exception as exc:
            raise HTTPError(
                500,
                message="Could not load the Form 137 regions file.",
                detail=str(exc),
            )

        # -----------------------------------------------------
        # Run OCR pipeline
        # -----------------------------------------------------

        try:
            result = process_image(
                str(image_path),
                regions,
                regions_path=str(regions_path),
                default_psm=psm,
                enable_hwr=enable_hwr,
                hwr_model=hwr_model,
                reference_dir=str(reference_dir),
                auto_restore=auto_restore,
                force_deep=force_deep,
            )
        except Exception as exc:
            raise HTTPError(
                500,
                message="Form 137 extraction failed.",
                detail=str(exc),
            )

    # ---------------------------------------------------------
    # Convert internal OCR result to API schema
    # ---------------------------------------------------------

    record = to_target_schema(result)

    # ---------------------------------------------------------
    # Optionally expose diagnostic information
    # ---------------------------------------------------------

    if detail:
        record["details"] = result

    return record
