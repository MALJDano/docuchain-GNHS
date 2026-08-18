from apiflask import APIBlueprint

from api.users import service
from api.users.schema import GetUserOut


bp = APIBlueprint(
    "users",
    __name__,
    url_prefix="/api/users",
)

@bp.get("")
@bp.output(GetUserOut(many=True))
def get_all_users():
    return service.get_users()

