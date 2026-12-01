from apiflask import APIBlueprint, Schema
from apiflask.fields import File, String, Boolean
from flask_jwt_extended import get_jwt_identity
from marshmallow import validate

from api.authz import EXTRACTION_ROLES, roles_required
from api.cv import service
from api.cv.schema import Form137ExtractOut


bp = APIBlueprint(
    "form137",
    __name__,
    url_prefix="/api/form137",
)


# API template name -> regions configuration file. "auto" means the pipeline
# classifies the page from its pixels (template_selection.py) and returns
# document_status "unknown_template" when no supported template matches;
# any other value is an explicit choice that is respected, never swapped.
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
@bp.doc(security="bearerAuth")
@roles_required(EXTRACTION_ROLES)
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
        issued_to=get_jwt_identity(),
    )
