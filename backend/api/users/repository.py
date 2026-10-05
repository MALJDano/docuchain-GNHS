from bson import ObjectId

from mongodb import db

def get_all():
  return list(db.users.find())


def get_by_email(email: str):
  return db.users.find_one({"email": email})

def get_by_id(id: str):
  return db.users.find_one({"_id": ObjectId(id)})

def get_requestor_by_id(requestor_id: str):
  return db.requestors.find_one({"_id": ObjectId(requestor_id)})

def create(user: dict):
  result = db.users.insert_one(user)
  return db.users.find_one({"_id": result.inserted_id})


def update_by_email(email: str, updates: dict):
  db.users.update_one(
    {"email": email},
    {"$set": updates},
  )
  return db.users.find_one({"email": email})