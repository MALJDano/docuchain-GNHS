from apiflask import APIBlueprint
from flask import request

from api.authz import ADMIN_ROLES, roles_required
from api.model_lab import service

bp = APIBlueprint(
    "model_lab",
    __name__,
    url_prefix="/api/model-lab",
)


@bp.get("/status")
@bp.doc(security="bearerAuth")
@roles_required(ADMIN_ROLES)
def get_model_lab_status():
    return service.get_status_service()


@bp.post("/toggle-production")
@bp.doc(security="bearerAuth")
@roles_required(ADMIN_ROLES)
def toggle_production_pipeline():
    payload = request.get_json(silent=True) or {}
    use_trained = bool(payload.get("use_trained_models_in_production", False))
    return service.toggle_production_service(use_trained_models=use_trained)


@bp.post("/generate-dataset")
@bp.doc(security="bearerAuth")
@roles_required(ADMIN_ROLES)
def generate_dataset():
    payload = request.get_json(silent=True) or {}
    return service.generate_dataset_service(
        samples_per_template=payload.get("samples_per_template", 35),
        include_perspective=payload.get("include_perspective", True),
        include_aging=payload.get("include_aging", True),
    )


@bp.post("/train")
@bp.doc(security="bearerAuth")
@roles_required(ADMIN_ROLES)
def train_models():
    payload = request.get_json(silent=True) or {}
    return service.train_models_service(
        target=payload.get("target", "all"),
        samples_per_template=payload.get("samples_per_template", 35),
        epochs=payload.get("epochs", 25),
        async_mode=payload.get("async_mode", False),
    )


@bp.post("/predict")
@bp.doc(security="bearerAuth")
@roles_required(ADMIN_ROLES)
def predict_playground():
    image = request.files.get("image")
    template_hint = request.form.get("template")
    enable_hwr = request.form.get("enable_hwr", "false").lower() == "true"
    return service.predict_playground_service(
        image=image,
        template_hint=template_hint,
        enable_hwr=enable_hwr,
    )
