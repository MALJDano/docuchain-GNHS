from datetime import datetime, timezone

from api.requests import repository
from api.users.repository import get_requestor_by_id, get_by_id
from api.requests.repository import get_all_by_id, get_all


def get_requests(user_id):
    isAdmin = get_by_id(user_id)

    if isAdmin:
        requests = get_all()
    else:
        requests = get_all_by_id(user_id)

    for request in requests:
        request["academic_year"] = (
            f'{request["academic_year_start"]} - '
            f'{request["academic_year_end"]}'
        )

    return requests



def create_request(data):
    requestor = get_requestor_by_id(data["_id"])

    if not requestor:
        raise ValueError("Requestor does not exist")
    request = {
        "requestor_id": data["_id"],
        "lrn": data["lrn"],
        "name": data["name"],
        "academic_year_start": data["academic_year_start"],
        "academic_year_end": data["academic_year_end"],
        "status": "Pending",
        "created_at": datetime.now(timezone.utc),
    }

    request = repository.create(request)

    request["academic_year"] = (
        f'{request["academic_year_start"]} - '
        f'{request["academic_year_end"]}'
    )

    return request