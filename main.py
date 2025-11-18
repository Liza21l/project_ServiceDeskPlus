from fastapi import FastAPI, HTTPException, Depends, Request, Cookie,File,Form,status
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, Response, RedirectResponse
from sqlalchemy.future import select
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from db_project import User, Base, Session, engine, Problem
from pydantic import BaseModel
from os import getenv
import jwt
from datetime import datetime, timedelta
import bcrypt
import dotenv

dotenv.load_dotenv()

app = FastAPI()

app.mount("/static", StaticFiles(directory="static"), name="static")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")
templates = Jinja2Templates(directory='templates')

SECRET_KEY = getenv('SECRET_KEY')
ALGORITHM = "HS256"

def get_db():
    db = Session()
    try:
        yield db
    finally:
        db.close()
def init_db():
    with engine.begin() as conn:
        Base.metadata.create_all(bind=conn)

@app.on_event("startup")
def on_startup():
    init_db()

def admin_required(user_data: tuple = Depends(get_db)) -> bool:
    user_id, role = user_data
    if role != "admin":
        raise HTTPException(status_code=403, detail="Доступ лише для адміністраторів")
    return True

@app.get("/register")
async def create_user1(request: Request):
    return templates.TemplateResponse('register.html',{'request':request})
@app.post("/register")
async def create_user2(request: Request,username:str=Form(), password:str=Form(),email:str=Form(),role: str = Form(), session: Session = Depends(get_db)):
    is_admin = True if role == "admin" else False

    new_user = User(username = username, email= email, is_admin=is_admin)
    new_user.set_password(raw_password=password)
    session.add(new_user)
    await session.commit()
    await session.refresh(new_user)
    return templates.TemplateResponse('register.html',{'request':request,'message':'ви успішно створили акаунт!'})

@app.get("/login")
async def aut_user1(request: Request, error:str = None):
    return templates.TemplateResponse('login.html', {'request': request,'error':error})

@app.post("/login")
async def aut_user2(
    response: Response,
    form_data: OAuth2PasswordRequestForm = Depends(),
    session: Session = Depends(get_db)
):
    user_select = session.execute( select(User).filter(User.username == form_data.username))
    user = user_select.scalars().first()

    if not user or not bcrypt.checkpw(form_data.password.encode(), user.password.encode()):
        return RedirectResponse(url="/login/?error=Пароль або логін невірний, спробуйте ще раз", status_code=302)

    token_data = {
        "user_id": user.id,
        "role": "admin" if user.is_admin else "user",
        "exp": datetime.utcnow() + timedelta(hours=1)
    }
    token = jwt.encode(token_data, SECRET_KEY, algorithm=ALGORITHM)

    response = RedirectResponse(url="/", status_code=302)
    response.set_cookie(
        key="access_token",
        value=token,
        httponly=True,
        max_age=60*60*24*3,
        samesite="lax"
    )
    return response
    
@app.post("/logout")
def logout(response: Response):
    response.delete_cookie("access_token")
    return {"message": "Ви вийшли з системи"}


@app.get('/add_my_problem')
async def add_problem1(request: Request):
    return templates.TemplateResponse('add_problem.html', {'request': request})

@app.post('/add_my_problem')
async def add_problem2(request: Request, title:str=Form(), description:str=Form(), img = File(None), current_user: User = Depends(get_db), session: Session = Depends(get_db)):
    img_path = None
    if img.filename:
        file_location = f"user_problem_image/{img.filename}"
        with open('static/'+ file_location, "wb+") as f:
            f.write(await img.read())
        img_path = file_location

    new_problem = Problem(
        title=title,
        description=description,
        user_id=current_user[0],
        image_url=img_path
    )
    session.add(new_problem)
    await session.commit()
    await session.refresh(new_problem)
    return templates.TemplateResponse('add_problem.html', {'request': request,'message':f'Проблема: "{title}" записана!'})

