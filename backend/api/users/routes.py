from apiflask import APIBlueprint
from flask_jwt_extended import get_jwt_identity, jwt_required

from api.authz import ADMIN_ROLES, roles_required
from api.users import service
from api.users.schema import CreateUserIn, EditUserIn, GetUserOut


bp = APIBlueprint(
    "users",
    __name__,
    url_prefix="/api/users",
)

@bp.get("")
@bp.output(GetUserOut(many=True))
@jwt_required()
def get_all_users():
    user_id = get_jwt_identity()

    return service.get_users(user_id)


@bp.post("/create")
@bp.doc(security="bearerAuth")
@roles_required(ADMIN_ROLES)
@bp.input(CreateUserIn)
@bp.output(GetUserOut, status_code=201)
def create_user(json_data):
    return service.create_user(
        email=json_data["email"],
        password=json_data["password"],
        confirm_password=json_data["confirm_password"],
        role=json_data["role"],
    )


@bp.patch("/edit")
@bp.doc(security="bearerAuth")
@roles_required(ADMIN_ROLES)
@bp.input(EditUserIn)
@bp.output(GetUserOut)
def edit_user(json_data):
    return service.edit_user(
        email=json_data["email"],
        password=json_data.get("password"),
        confirm_password=json_data.get("confirm_password"),
        role=json_data.get("role"),
        is_active=json_data.get("is_active"),
    )

