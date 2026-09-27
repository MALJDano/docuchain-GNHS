from apiflask import Schema
from apiflask.fields import String, List, Nested


class SubjectSchema(Schema):
    subject = String(allow_none=True)
    first_quarter = String(allow_none=True)
    second_quarter = String(allow_none=True)
    third_quarter = String(allow_none=True)
    fourth_quarter = String(allow_none=True)
    final_rating = String(allow_none=True)


class GradeSchema(Schema):
    grade_level = String(allow_none=True)
    school_year = String(allow_none=True)
    general_average = String(allow_none=True)
    subjects = List(Nested(SubjectSchema))


class StudentNameSchema(Schema):
    surname = String(allow_none=True)
    given_name = String(allow_none=True)
    middle_name = String(allow_none=True)


class StudentSchema(Schema):
    name = Nested(StudentNameSchema)
    lrn = String(allow_none=True)
    date_of_birth = String(allow_none=True)
    sex = String(allow_none=True)


class SchoolSchema(Schema):
    name = String(allow_none=True)
    school_id = String(allow_none=True)
    school_year = String(allow_none=True)


class DigitizedForm137Schema(Schema):
    student = Nested(StudentSchema)
    school = Nested(SchoolSchema)
    grades = List(Nested(GradeSchema))
    general_average = String(allow_none=True)


class DigitizeResponseSchema(Schema):
    message = String()
    data = Nested(DigitizedForm137Schema)