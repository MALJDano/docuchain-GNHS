from datetime import datetime, timezone

from apiflask import HTTPError
from werkzeug.security import generate_password_hash
from api.users.repository import get_by_id

from api.users import repository


def get_users(user_id):
  isAdmin = get_by_id(user_id)

  if not isAdmin:
      raise HTTPError(403, message="You do not have permission to view this resource")
  
  users = repository.get_all()
  return users


def create_user(email: str, password: str, confirm_password: str, role: str):
  if repository.get_by_email(email):
    raise HTTPError(409, message="A user with this email already exists")

  now = datetime.now(timezone.utc)
  if password != confirm_password:
    raise HTTPError(400, detail="Error 400", message="Passwords do not match")
  if email is None or password is None or confirm_password is None or role is None:
    raise HTTPError(400, detail="Error 400", message="Missing fields")
  user = repository.create({
    "email": email,
    "password": generate_password_hash(password),
    "role": role,
    "is_active": True,
    "created_at": now,
    "updated_at": now,
  })

  return {
    "id": str(user["_id"]),
    "email": user["email"],
    "role": user["role"],
    "is_active": user["is_active"],
    "created_at": user["created_at"],
    "updated_at": user["updated_at"],
  }

def edit_user(email: str, password=None, confirm_password=None, role=None, is_active=None):
  user = repository.get_by_email(email)
  if not user:
    raise HTTPError(404, message="User not found")
  if all(value is None for value in (password, confirm_password, role, is_active)):
    raise HTTPError(400, detail="Error 400", message="At least one field must be provided for update")

  updates = {
    "updated_at": datetime.now(timezone.utc),
  }
  if password is not None or confirm_password is not None:
    if password is None or confirm_password is None:
      raise HTTPError(400, detail="Error 400", message="Both password fields are required")
    if password != confirm_password:
      raise HTTPError(400, detail="Error 400", message="Passwords do not match")
    updates["password"] = generate_password_hash(password)
  if role is not None:
    updates["role"] = role
  if is_active is not None:
    updates["is_active"] = is_active

  user = repository.update_by_email(email, updates)
  return {
    "id": str(user["_id"]),
    "email": user["email"],
    "role": user["role"],
    "is_active": user["is_active"],
    "created_at": user["created_at"],
    "updated_at": user["updated_at"],
  }