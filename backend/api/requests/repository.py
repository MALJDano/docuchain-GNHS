from mongodb import db

def _get_with_requestor_email(query):
    return list(db.requests.aggregate([
        {"$match": query},
        {"$set": {
            "_requestor_object_id": {"$convert": {
                "input": "$requestor_id",
                "to": "objectId",
                "onError": None,
                "onNull": None,
            }},
        }},
        {"$lookup": {
            "from": "requestors",
            "localField": "_requestor_object_id",
            "foreignField": "_id",
            "as": "_requestor",
        }},
        {"$set": {
            "requestor": {"$ifNull": [
                {"$arrayElemAt": ["$_requestor.email", 0]},
                None,
            ]},
        }},
        {"$project": {"_requestor_object_id": 0, "_requestor": 0}},
    ]))

def get_all():
  return _get_with_requestor_email({})

def create(request):
    result = db.requests.insert_one(request)

    return db.requests.find_one({
        "_id": result.inserted_id
    })

def get_all_by_id(user_id):
    return _get_with_requestor_email({"requestor_id": user_id})