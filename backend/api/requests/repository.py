from mongodb import db

def get_all():
  return list(db.requests.find())

def create(request):
    result = db.requests.insert_one(request)

    return db.requests.find_one({
        "_id": result.inserted_id
    })