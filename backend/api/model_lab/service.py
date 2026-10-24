from pathlib import Path
from tempfile import TemporaryDirectory

from apiflask import HTTPError
from werkzeug.utils import secure_filename

from CV.training.generate_yolo_dataset import generate_yolo_dataset
from CV.training.model_lab_engine import (
    get_lab_status,
    predict_with_trained_models,
    set_production_mode,
    start_training_job_async,
    train_all_models_sync,
)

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


def get_status_service() -> dict:
    return get_lab_status()


def toggle_production_service(use_trained_models: bool) -> dict:
    cfg = set_production_mode(use_trained=use_trained_models)
    return {
        "message": "Production pipeline mode updated.",
        "active_config": cfg,
    }


def generate_dataset_service(
    samples_per_template: int = 35,
    include_perspective: bool = True,
    include_aging: bool = True,
) -> dict:
    samples = max(10, min(int(samples_per_template), 200))
    stats = generate_yolo_dataset(
        samples_per_template=samples,
        include_perspective=bool(include_perspective),
        include_aging=bool(include_aging),
    )
    return {
        "message": "Synthetic Form 137 YOLO & Arbitrator dataset generated.",
        "dataset": stats,
        "status": get_lab_status(),
    }


def train_models_service(
    target: str = "all",
    samples_per_template: int = 35,
    epochs: int = 25,
    async_mode: bool = False,
) -> dict:
    samples = max(10, min(int(samples_per_template), 150))
    ep = max(5, min(int(epochs), 100))
    if async_mode:
        state = start_training_job_async(
            target=target, samples_per_template=samples, epochs=ep
        )
        return {
            "message": f"Background training job started for target '{target}'.",
            "status": state,
        }
    state = train_all_models_sync(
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

    safe_name = secure_filename(image.filename) or f"upload{ext}"
    with TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir) / safe_name
        image.save(str(tmp_path))
        prediction = predict_with_trained_models(
            image_path=str(tmp_path),
            template_hint=template_hint if template_hint not in ("", "auto", None) else None,
            enable_hwr=enable_hwr,
        )
    return prediction
