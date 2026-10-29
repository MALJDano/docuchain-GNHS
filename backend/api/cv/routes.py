# from apiflask import APIBlueprint

# from api.cv import service
# from api.cv.schema import Form137ExtractOut


# bp = APIBlueprint(
#     "form137",
#     __name__,
#     url_prefix="/api/form137",
# )


# @bp.post("/extract")
# @bp.output(Form137ExtractOut)
# def extract_form137():
#     from flask import request

#     image = request.files.get("image")
#     template = request.form.get("template")

#     enable_hwr = request.form.get("enable_hwr", "true").lower() == "true"
#     combined = request.form.get("combined", "true").lower() == "true"
#     detail = request.form.get("detail", "false").lower() == "true"

#     return service.extract_form137(
#         image=image,
#         template=template,
#         enable_hwr=enable_hwr,
#         combined=combined,
#         detail=detail,
#     )

from apiflask import APIBlueprint, Schema
from apiflask.fields import File, String, Boolean
from marshmallow import validate

from api.cv import service
from api.cv.schema import Form137ExtractOut


bp = APIBlueprint(
    "form137",
    __name__,
    url_prefix="/api/form137",
)


# API template name -> actual regions configuration file
TEMPLATE_REGIONS = {
    "auto": "auto",
    "2015": "regions_2015_tight.json",
    "2007": "regions_2007.json",
    "2010": "regions_2010.json",
    "1983": "regions_1983.json",
    "2008": "regions_2008.json",
}


class Form137ExtractIn(Schema):
    image = File(required=True)

    template = String(
        load_default="auto",
        validate=validate.OneOf(list(TEMPLATE_REGIONS.keys())),
    )

    enable_hwr = Boolean(load_default=True)
    detail = Boolean(load_default=False)
    auto_restore = Boolean(load_default=True)
    mode = String(load_default="auto", validate=validate.OneOf(["auto", "deep", "standard"]))


@bp.post("/extract")
@bp.input(Form137ExtractIn, location="files")
@bp.output(Form137ExtractOut)
def extract_form137(files_data):
    template = files_data["template"]

    # Convert the API template name to the actual regions JSON file.
    regions_file = TEMPLATE_REGIONS[template]
    mode = files_data.get("mode", "auto")
    auto_restore = files_data.get("auto_restore", True) if mode != "standard" else False

    force_deep = (mode == "deep")

    return service.extract_form137(
        image=files_data["image"],
        template=regions_file,
        enable_hwr=files_data.get("enable_hwr", True),
        detail=files_data.get("detail", False),
        auto_restore=auto_restore,
        force_deep=force_deep,
    )
