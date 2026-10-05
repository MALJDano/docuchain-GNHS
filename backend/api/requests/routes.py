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
@bp.doc(security="bearerAuth")
@jwt_required()
def get_all_requests():
    user_id = get_jwt_identity()
    # print(user_id)

    return service.get_requests(user_id)
    

@bp.post("")
@bp.input(CreateRequestIn)
@bp.output(CreateRequestOut, status_code=201)
@bp.doc(security="bearerAuth")
@jwt_required()
def create_request(json_data):
    user_id = get_jwt_identity()

    json_data["_id"] = user_id

    return service.create_request(json_data)