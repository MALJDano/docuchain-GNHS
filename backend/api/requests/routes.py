from apiflask import APIBlueprint
from flask_jwt_extended import jwt_required, get_jwt_identity

from api.requests import service
from api.requests.schema import CreateRequestIn, CreateRequestOut, GetAllRequestsOut


bp = APIBlueprint(
    "requests",
    __name__,
    url_prefix="/api/requests",
)

@bp.get("")
@bp.output(GetAllRequestsOut(many=True))
# @jwt_required()
def get_all_requests():

    # user_id = get_jwt_identity()

    return service.get_requests()


@bp.post("")
@bp.input(CreateRequestIn)
@bp.output(CreateRequestOut, status_code=201)
@jwt_required()
def create_request(data):
    user_id = get_jwt_identity()
    # user_id = get_jwt_identity()

    data["_id"] = user_id

    return service.create_request(data)