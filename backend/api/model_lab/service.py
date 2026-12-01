import os
from pathlib import Path
from tempfile import TemporaryDirectory

from apiflask import HTTPError

# Phase 1B: the training stack (scikit-learn, CV.training.*) is imported only
# when a Model Lab endpoint is actually called, never at application start-up.
# The blueprint itself is registered only when DOCUCHAIN_ENABLE_MODEL_LAB=true.


def _engine():
    from CV.training import model_lab_engine
    return model_lab_engine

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


def training_enabled() -> bool:
    """
    Dataset generation and training write model files and (for the detector)
    can use real reference photographs. Phase 0 keeps both off unless the
    deployment explicitly sets MODEL_LAB_TRAINING_ENABLED=true.
    """
    return os.getenv("MODEL_LAB_TRAINING_ENABLED", "false").strip().lower() == "true"


def _require_training_enabled():
    if not training_enabled():
        raise HTTPError(
            409,
            message=("Model Lab training and dataset generation are disabled "
                     "(MODEL_LAB_TRAINING_ENABLED is not set). See docs/PHASE_0_IMPLEMENTATION_REPORT.md."),
        )


def get_status_service() -> dict:
    status = _engine().get_lab_status()
    status["training_enabled"] = training_enabled()
    return status


def toggle_production_service(use_trained_models: bool) -> dict:
    try:
        cfg = _engine().set_production_mode(use_trained=use_trained_models)
    except _engine().ProductionUseBlocked as blocked:
        raise HTTPError(409, message=str(blocked))
    return {
        "message": "Production pipeline mode updated.",
        "active_config": cfg,
    }


def generate_dataset_service(
    samples_per_template: int = 35,
    include_perspective: bool = True,
    include_aging: bool = True,
) -> dict:
    _require_training_enabled()
    samples = max(10, min(int(samples_per_template), 200))
    from CV.training.generate_yolo_dataset import generate_yolo_dataset
    stats = generate_yolo_dataset(
        samples_per_template=samples,
        include_perspective=bool(include_perspective),
        include_aging=bool(include_aging),
    )
    return {
        "message": "Synthetic Form 137 YOLO & Arbitrator dataset generated.",
        "dataset": stats,
        "status": _engine().get_lab_status(),
    }


def train_models_service(
    target: str = "all",
    samples_per_template: int = 35,
    epochs: int = 25,
    async_mode: bool = False,
) -> dict:
    _require_training_enabled()
    samples = max(10, min(int(samples_per_template), 150))
    ep = max(5, min(int(epochs), 100))
    if async_mode:
        state = _engine().start_training_job_async(
            target=target, samples_per_template=samples, epochs=ep
        )
        return {
            "message": f"Background training job started for target '{target}'.",
            "status": state,
        }
    state = _engine().train_all_models_sync(
        target=target, samples_per_template=samples, epochs=ep
    )
    return {
        "message": f"Completed training and hot-reloaded weights for '{target}'.",
        "status": state,
    }


def predict_playground_service(
    image,
    template_hint: str | None = None,
    enable_hwr: bool = False,
) -> dict:
    if image is None or not getattr(image, "filename", ""):
        raise HTTPError(400, message="An image file is required.")

    ext = Path(image.filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPError(
            400,
            message=f"Unsupported image format '{ext}'.",
        )

    with TemporaryDirectory() as tmp_dir:
        # Fixed name: the client filename is neither trusted nor used.
        tmp_path = Path(tmp_dir) / f"upload{ext}"
        image.save(str(tmp_path))
        prediction = _engine().predict_with_trained_models(
            image_path=str(tmp_path),
            template_hint=template_hint if template_hint not in ("", "auto", None) else None,
            enable_hwr=enable_hwr,
        )
    return prediction
