from copy import deepcopy

from apiflask import HTTPError

from api.auth import repository as auth_repository
from api.landing import repository


DEFAULT_CONTENT = {
    "page_title": "Gulod National Highschool",
    "headline": "School records. Connected.",
    "introduction": "Welcome to Docuchain, the school records portal for Gulod National Highschool. Request academic documents and stay connected with the registrar's office.",
    "logo_url": "",
    "hero_image_url": "",
    "hero_image_alt": "Gulod National Highschool campus",
    "primary_label": "Request school records",
    "primary_href": "/requestor/login",
    "secondary_label": "Staff sign in",
    "secondary_href": "/admin/login",
    "sections_title": "Your records, every step of the way",
    "sections": [
        {"title": "Submit a request", "text": "Connect with the registrar's office to request your academic documents."},
        {"title": "Follow your progress", "text": "Sign in to view your requests and check their latest status."},
        {"title": "Stay connected", "text": "Keep your school records requests together in one place."},
    ],
    "footer": "Docuchain | Gulod National Highschool",
}


def get_content():
    return repository.get_content() or deepcopy(DEFAULT_CONTENT)


def save_content(user_id, content):
    user = auth_repository.find_by_id(user_id)
    if not user or user.get("role") != "Admin" or not user.get("is_active", True):
        raise HTTPError(403, message="Only active administrators can edit the landing page.")
    repository.save_content(deepcopy(content))
    return content