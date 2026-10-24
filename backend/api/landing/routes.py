from apiflask import APIBlueprint
from flask_jwt_extended import get_jwt_identity, jwt_required
from marshmallow import ValidationError

from api.landing import service
from api.landing.schema import LandingIn


bp = APIBlueprint("landing", __name__, url_prefix="/api/landing")


@bp.get("")
def get_content():
    return service.get_content(), 200, {"Cache-Control": "no-store"}


@bp.put("")
@jwt_required()
@bp.input(LandingIn)
def save_content(json_data):
    try:
        LandingIn.validate_links(json_data)
    except ValidationError as error:
        return {"message": str(error)}, 422
    return service.save_content(get_jwt_identity(), json_data)