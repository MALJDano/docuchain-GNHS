"""Phase 1 (design): template registry files validate against the proposed schema."""

import json
import unittest
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parent / "templates"


class TestTemplateRegistrySchema(unittest.TestCase):
    def setUp(self):
        try:
            import jsonschema  # noqa: F401
        except ImportError:
            self.skipTest("jsonschema not installed (research profile)")
        self.schema = json.loads((TEMPLATES / "template.schema.json").read_text(encoding="utf-8"))

    def test_examples_validate(self):
        import jsonschema
        files = sorted((TEMPLATES / "examples").glob("*.template.json"))
        self.assertTrue(files)
        for f in files:
            jsonschema.validate(json.loads(f.read_text(encoding="utf-8")), self.schema)

    def test_templates_cannot_declare_student_data(self):
        import jsonschema
        doc = json.loads((TEMPLATES / "examples" / "synthetic_t9.template.json").read_text(encoding="utf-8"))
        doc["reference"]["contains_student_data"] = True
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(doc, self.schema)

    def test_templates_reject_value_fields(self):
        import jsonschema
        doc = json.loads((TEMPLATES / "examples" / "synthetic_t9.template.json").read_text(encoding="utf-8"))
        doc["fields"][0]["value"] = "SOME VALUE"          # templates never carry field values
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(doc, self.schema)


if __name__ == "__main__":
    unittest.main()
