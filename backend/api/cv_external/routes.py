from apiflask import APIBlueprint
from apiflask.fields import File
from api.cv_external.schema import DigitizeResponseSchema
from api.cv_external.service import digitize_image_service

bp = APIBlueprint(
"cv-external",
__name__,
url_prefix="/api/cv-external",
)

@bp.post("/")
@bp.input(
{"image": File()},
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

  return digitize_image_service(image_file)
