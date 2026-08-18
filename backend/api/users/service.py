from api.users import repository

def get_users():
  users = repository.get_all()
  return users