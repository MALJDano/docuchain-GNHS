from mongodb import db


def get_content():
    return db.site_content.find_one({"_id": "landing"}, {"_id": 0})


def save_content(content):
    db.site_content.replace_one({"_id": "landing"}, content, upsert=True)