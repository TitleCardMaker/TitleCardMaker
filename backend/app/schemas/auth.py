from pydantic import Field

from app.schemas.base import Base

"""
Update classes
"""
class UpdateUser(Base):
    username: str = Field(min_length=1)
    password: str = Field(min_length=1)

"""
Return classes
"""
class ReturnTokenSchema(Base):
    access_token: str
    token_type: str

class CreateUserSchema(Base):
    username: str = Field(min_length=1)
    password: str = Field(min_length=1)

class ReturnUserSchema(Base):
    username: str
    hashed_password: str
    temporary: bool = False
