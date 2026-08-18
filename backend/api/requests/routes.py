from apiflask import APIBlueprint

from api.requests import service
from api.requests.schema import GetAllRequestsOut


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