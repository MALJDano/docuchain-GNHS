from mongodb import db

def get_all():
  return list(db.users.find())