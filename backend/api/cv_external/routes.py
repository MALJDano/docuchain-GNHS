from apiflask import APIBlueprint, HTTPError
from apiflask.fields import File

from api.authz import ADMIN_ROLES, roles_required
from api.cv_external.schema import DigitizeResponseSchema
from api.cv_external.service import digitize_image_service, external_ocr_enabled

bp = APIBlueprint(
    "cv-external",
    __name__,
    url_prefix="/api/cv-external",
)


@bp.post("/")
@bp.doc(security="bearerAuth")
@roles_required(ADMIN_ROLES)
@bp.input({"image": File()}, location="files")
@bp.output(DigitizeResponseSchema)
def digitize_image(files_data):
    """
    Sends a document image to an EXTERNAL service (Google Gemini).

    Disabled unless the deployment sets ALLOW_EXTERNAL_OCR=true, which must
    only be done with explicit institutional authorization to transmit
    academic records off-premises (agents.md section 13). Caller-supplied API
    keys are no longer accepted: the only key is the server's own
    GEMINI_API_KEY, so a client cannot route records to an arbitrary account.
    """
    if not external_ocr_enabled():
        raise HTTPError(
            403,
            message=("External OCR is disabled: transmitting academic records to an external "
                     "service requires institutional authorization (ALLOW_EXTERNAL_OCR)."),
        )

    image_file = files_data.get("image")
    if image_file is None:
        return {"message": "No image file provided", "data": None}, 400

    return digitize_image_service(image_file)
