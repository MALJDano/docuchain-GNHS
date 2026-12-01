import io
import json
import logging
import os

logger = logging.getLogger(__name__)


def external_ocr_enabled() -> bool:
    """
    External transmission of academic records is OFF by default. It is
    enabled only when the deployment sets ALLOW_EXTERNAL_OCR=true, which
    requires explicit institutional authorization (agents.md section 13).
    """
    return os.getenv("ALLOW_EXTERNAL_OCR", "false").strip().lower() == "true"


def get_gemini_client():
    # Imported lazily so the application starts (and the endpoint can report
    # that it is disabled) without the google-genai package installed.
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return None
    try:
        from google import genai
        return genai.Client(api_key=api_key)
    except Exception:
        return None


prompt = """
You are digitizing a Philippine school Form 137.

Carefully inspect the entire document.

The document may contain:
- printed text
- handwritten text
- handwritten numbers
- tables
- stamps
- signatures

Extract only information that is clearly visible.

IMPORTANT:
- Do not guess.
- Preserve numbers exactly as written.
- Pay special attention to handwritten grades.
- If a value cannot be read confidently, return null.
- Inspect the entire grades table.
"""


response_schema = {
    "type": "OBJECT",
    "properties": {
        "student": {
            "type": "OBJECT",
            "properties": {
                "name": {
                    "type": "OBJECT",
                    "properties": {
                        "surname": {"type": "STRING", "nullable": True},
                        "given_name": {"type": "STRING", "nullable": True},
                        "middle_name": {"type": "STRING", "nullable": True},
                    },
                },
                "lrn": {"type": "STRING", "nullable": True},
                "date_of_birth": {"type": "STRING", "nullable": True},
                "sex": {"type": "STRING", "nullable": True},
            },
        },
        "school": {
            "type": "OBJECT",
            "properties": {
                "name": {"type": "STRING", "nullable": True},
                "school_id": {"type": "STRING", "nullable": True},
                "school_year": {"type": "STRING", "nullable": True},
            },
        },
        "grades": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "grade_level": {"type": "STRING", "nullable": True},
                    "school_year": {"type": "STRING", "nullable": True},
                    "general_average": {
                        "type": "STRING",
                        "nullable": True,
                    },
                    "subjects": {
                        "type": "ARRAY",
                        "items": {
                            "type": "OBJECT",
                            "properties": {
                                "subject": {
                                    "type": "STRING",
                                    "nullable": True,
                                },
                                "first_quarter": {
                                    "type": "STRING",
                                    "nullable": True,
                                },
                                "second_quarter": {
                                    "type": "STRING",
                                    "nullable": True,
                                },
                                "third_quarter": {
                                    "type": "STRING",
                                    "nullable": True,
                                },
                                "fourth_quarter": {
                                    "type": "STRING",
                                    "nullable": True,
                                },
                                "final_rating": {
                                    "type": "STRING",
                                    "nullable": True,
                                },
                            },
                        },
                    },
                },
            },
        },
        "general_average": {
            "type": "STRING",
            "nullable": True,
        },
    },
}


def digitize_image_service(image_file):
    if not external_ocr_enabled():
        return {
            "message": "External OCR is disabled (requires institutional authorization).",
            "data": None,
        }, 403

    from PIL import Image
    from google.genai import types

    client = get_gemini_client()
    if client is None:
        return {
            "message": "External OCR is not configured on the server.",
            "data": None,
        }, 503

    image_bytes = image_file.read()

    # -------------------------
    # Validate image
    # -------------------------

    try:
        pil_image = Image.open(
            io.BytesIO(image_bytes)
        )

        pil_image = pil_image.convert("RGB")

    except Exception:
        return {
            "message": "Invalid image file",
            "data": None,
        }, 400

    # -------------------------
    # Resize large images
    # -------------------------

    max_dimension = 5000

    width, height = pil_image.size
    longest_side = max(width, height)

    if longest_side > max_dimension:

        scale = max_dimension / longest_side

        new_size = (
            int(width * scale),
            int(height * scale),
        )

        pil_image = pil_image.resize(
            new_size,
            Image.Resampling.LANCZOS,
        )

    # -------------------------
    # Convert to JPEG
    # -------------------------

    buffer = io.BytesIO()

    pil_image.save(
        buffer,
        format="JPEG",
        quality=95,
    )

    optimized_bytes = buffer.getvalue()

    # -------------------------
    # Gemini
    # -------------------------

    try:

        response = client.models.generate_content(
            model="gemini-3.1-flash-lite",
            contents=[
                types.Part.from_bytes(
                    data=optimized_bytes,
                    mime_type="image/jpeg",
                ),
                prompt,
            ],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=response_schema,
            ),
        )

    except Exception as e:
        logger.error("external OCR request failed: %s", type(e).__name__)
        return {
            "message": "Failed to process image.",
            "data": None,
        }, 500

    # -------------------------
    # Parse JSON
    # -------------------------

    try:

        result = json.loads(response.text)

    except (json.JSONDecodeError, TypeError):

        return {
            "message": "Error digitizing",
            "data": None,
        }, 500

    return {
        "message": "Image digitized successfully",
        "data": result,
    }, 200