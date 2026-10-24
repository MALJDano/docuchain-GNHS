from urllib.parse import urlsplit

from apiflask import Schema
from apiflask.fields import List, Nested, String
from marshmallow import ValidationError, validate


def safe_url(value):
    if not value:
        return
    if any(ord(character) <= 32 for character in value) or "\\" in value:
        raise ValidationError("Use a site-relative path or an HTTP(S) URL.")
    if value.startswith("/") and not value.startswith("//"):
        return
    try:
        parsed = urlsplit(value)
        if parsed.scheme in ("http", "https") and parsed.hostname and not parsed.username:
            return
    except ValueError:
        pass
    raise ValidationError("Use a site-relative path or an HTTP(S) URL.")


def text_field(limit=200, **kwargs):
    return String(required=True, validate=validate.Length(min=1, max=limit), **kwargs)


class SectionIn(Schema):
    title = text_field()
    text = text_field(2000)


class LandingIn(Schema):
    page_title = text_field()
    headline = text_field()
    introduction = text_field(3000)
    logo_url = String(required=True, validate=[validate.Length(max=2048), safe_url])
    hero_image_url = String(required=True, validate=[validate.Length(max=2048), safe_url])
    hero_image_alt = text_field()
    primary_label = text_field(80)
    primary_href = text_field(2048, metadata={"description": "Site-relative or HTTP(S) URL"})
    secondary_label = text_field(80)
    secondary_href = text_field(2048)
    sections_title = text_field()
    sections = List(Nested(SectionIn), required=True, validate=validate.Length(min=1, max=6))
    footer = text_field(1000)

    @staticmethod
    def validate_links(data):
        safe_url(data["primary_href"])
        safe_url(data["secondary_href"])