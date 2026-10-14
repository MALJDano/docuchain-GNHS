from apiflask import APIBlueprint
from apiflask.fields import File, String
from flask import request
from api.cv_external.schema import DigitizeResponseSchema
from api.cv_external.service import digitize_image_service

bp = APIBlueprint(
"cv-external",
__name__,
url_prefix="/api/cv-external",
)

@bp.post("/")
@bp.input(
{"image": File(), "api_key": String(required=False)},
location="files"
)
@bp.output(DigitizeResponseSchema)
def digitize_image(files_data):
  try:
      image_file = files_data["image"]
  except Exception:
      return {
          "message": "No image file provided",
          "data": None
      }, 400

  api_key = files_data.get("api_key") or request.headers.get("X-Gemini-API-Key")

  return digitize_image_service(image_file, api_key=api_key)
