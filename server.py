import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, HTTPException, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from typing import List
from database import get_db, engine, Base
from schema import UserCreate, UserUpdate, UserResponse
from model import User

from fastmcp import FastMCP
from fastmcp.server.providers.openapi import RouteMap, MCPType

AUTH_TOKEN = os.getenv("AUTH_TOKEN", "secret-token")

security = HTTPBearer()

def verify_token(credentials: HTTPAuthorizationCredentials = Depends(security)):
    if credentials.credentials != AUTH_TOKEN:
        raise HTTPException(status_code=401, detail="Invalid authentication")
    return credentials.credentials

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Create the database tables
    Base.metadata.create_all(bind=engine)
    yield
    # Drop the database tables on shutdown (optional)
    Base.metadata.drop_all(bind=engine)
    # pass

@asynccontextmanager
async def combined_lifespan(fastapi_app: FastAPI):
    async with lifespan(fastapi_app):
        async with mcp_app.lifespan(fastapi_app):
            yield

app = FastAPI(title="User CRUD API", lifespan=combined_lifespan)

@app.post("/users/", response_model=UserResponse, dependencies=[Depends(verify_token)])
async def create_user(user: UserCreate, db: Session = Depends(get_db)):
    db_user = db.query(User).filter(User.email == user.email).first()
    if db_user:
        raise HTTPException(status_code=400, detail="Email already registered")

    db_user = User(name=user.name, email=user.email)
    db.add(db_user)
    db.commit()
    db.refresh(db_user)
    return db_user

@app.get("/users/", response_model=List[UserResponse], dependencies=[Depends(verify_token)])
async def read_users(db: Session = Depends(get_db)):
    users = db.query(User).all()
    return users

@app.get("/users/{user_id}", response_model=UserResponse, dependencies=[Depends(verify_token)])
async def read_user(user_id: int, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return user

@app.put("/users/{user_id}", response_model=UserResponse, dependencies=[Depends(verify_token)])
async def update_user(user_id: int, user: UserUpdate, db: Session = Depends(get_db)):
    db_user = db.query(User).filter(User.id == user_id).first()
    if db_user is None:
        raise HTTPException(status_code=404, detail="User not found")

    if user.name is not None:
        db_user.name = user.name
    if user.email is not None:
        existing_user = db.query(User).filter(User.email == user.email, User.id != user_id).first()
        if existing_user:
            raise HTTPException(status_code=400, detail="Email already registered")
        db_user.email = user.email

    db.commit()
    db.refresh(db_user)
    return db_user

@app.delete("/users/{user_id}", dependencies=[Depends(verify_token)])
async def delete_user(user_id: int, db: Session = Depends(get_db)):
    db_user = db.query(User).filter(User.id == user_id).first()
    if db_user is None:
        raise HTTPException(status_code=404, detail="User not found")

    db.delete(db_user)
    db.commit()
    return {"detail": "User deleted successfully"}

mcp= FastMCP.from_fastapi(
    app=app,
    # The MCP provider calls the FastAPI routes via ASGI, so it must send
    # the auth token or every tool/resource call would return 401
    httpx_client_kwargs={"headers": {"Authorization": f"Bearer {AUTH_TOKEN}"}},
    route_maps=[
        # GET with path params → ResourceTemplates
        RouteMap(
            methods=["GET"],
            pattern=r".*\{.*\}.*",
            mcp_type=MCPType.RESOURCE_TEMPLATE,
        ),
        # Other GETs → Resources
        RouteMap(
            methods=["GET"],
            pattern=r".*",
            mcp_type=MCPType.RESOURCE
        ),
        # POST/PUT/DELETE → Tools (default)
        RouteMap(
            methods=["POST", "PUT", "DELETE"],
            pattern=r".*",
            mcp_type=MCPType.TOOL,
        ),
    ],
)

mcp_app = mcp.http_app(path='/mcp')

app.mount('/llm', mcp_app)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8090)
