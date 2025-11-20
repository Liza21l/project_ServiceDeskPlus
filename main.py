from fastapi import FastAPI, HTTPException, Depends, Request, Cookie,File,Form,status
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, Response, RedirectResponse
from sqlalchemy.future import select
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from db_project import User, Base, Session, engine, Problem, AdminResponse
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

def get_current_user(access_token: str = Cookie(None)):
    if not access_token:
        raise HTTPException(status_code=401, detail="Неавторизовано")
    try:
        payload = jwt.decode(access_token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id = payload.get("user_id")
        role = payload.get("role")
        if user_id is None or role is None:
            raise HTTPException(status_code=401)
        return user_id, role
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Недійсний токен")

def admin_required(user_data: tuple = Depends(get_current_user)) -> bool:
    user_id, role = user_data
    if role != "admin":
        raise HTTPException(status_code=403, detail="Доступ лише для адміністраторів")
    return True

from fastapi import Cookie

@app.get("/")
async def index(request: Request, access_token: str = Cookie(default=None)):
    user = None
    role = None
    if access_token:
        try:
            payload = jwt.decode(access_token, SECRET_KEY, algorithms=[ALGORITHM])
            user = payload.get("user_id")
            role = payload.get("role")
        except jwt.PyJWTError:
            pass
    return templates.TemplateResponse("index.html", {
        "request": request,
        "user": user,
        "role": role
    })
@app.post("/logout")
def logout(response: Response):
    response = RedirectResponse(url="/", status_code=302)
    response.delete_cookie("access_token")
    return response
@app.get("/register")
async def create_user1(request: Request):
    return templates.TemplateResponse('register.html',{'request':request})
@app.post("/register")
async def create_user2(request: Request,username:str=Form(), password:str=Form(),email:str=Form(),role: str = Form(), session: Session = Depends(get_db)):
    is_admin = True if role == "admin" else False

    new_user = User(username = username, email= email, is_admin=is_admin)
    new_user.set_password(raw_password=password)
    session.add(new_user)
    session.commit()
    session.refresh(new_user)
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
async def add_problem2(request: Request, title:str=Form(), description:str=Form(), img = File(None), current_user: User = Depends(get_current_user), session: Session = Depends(get_db)):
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
    session.commit()
    session.refresh(new_problem)
    return templates.TemplateResponse('add_problem.html', {'request': request,'message':f'Проблема: "{title}" записана!'})

@app.get('/all_admin_problems')
async def user_problems(request: Request,session: Session = Depends(get_db) , is_admin: int = Depends(admin_required)):
    new_problems = session.execute(select(Problem.id, Problem.title, Problem.description, Problem.date_created).filter_by(status="В обробці"))
    new_problems = new_problems.all()
    print(new_problems)
    return templates.TemplateResponse('all_admin_problems.html',{'request':request,'problems':new_problems})

@app.get('/problem')
async def user_problem(problem_id: int, request: Request, session: Session = Depends(get_db), is_admin: int = Depends(admin_required)):
    problem = session.execute(select(Problem).filter_by(id = problem_id))
    problem = problem.scalars().first()
    return templates.TemplateResponse('problem.html', {'request': request,'problem':problem})

@app.post('/problem')
async def take_problem(request: Request, current_user: User = Depends(get_current_user),id:int=Form(), session: Session = Depends(get_db), is_admin: int = Depends(admin_required)):
    problem = session.execute(select(Problem).filter_by(id=id))
    problem = problem.scalar_one_or_none()
    if problem:
        problem.status = 'У роботі'
        problem.admin_id = current_user[0]
        session.add(problem)
        session.commit()
        session.refresh(problem)
    return templates.TemplateResponse('problem.html', {'request': request, 'problem': problem, 'message':'Заявку взято в роботу!'}) 

@app.get('/my_all_problems')
async def my_all_prblms(request: Request, current_user: User = Depends(get_current_user), session: Session = Depends(get_db)):
    all_problems =  session.execute(select(Problem).filter_by(user_id=current_user[0]))
    problems = all_problems.scalars().all()
    return templates.TemplateResponse('all_my_problems.html',{'request':request,'problems':problems})

@app.get('/admin_problems')
async def admin_problams(request: Request, current_user: User = Depends(get_current_user), session: Session = Depends(get_db),is_admin: int = Depends(admin_required)):
    new_problems = session.execute(select(Problem).filter_by(admin_id = current_user[0], status="У роботі"))
    new_problems = new_problems.scalars().all()
    return templates.TemplateResponse('admin_problems.html',{'request': request, 'problems': new_problems})

@app.get('/add_answer')
async def add_answer( problem_id: int,request: Request, is_admin: int = Depends(admin_required)):
    return templates.TemplateResponse('add_answer.html', {'request': request, 'id':problem_id})

@app.post('/add_answer')
async def add_answer(request: Request,problem_id:int = Form() , current_user: User = Depends(get_current_user), message:str= Form(),session: Session = Depends(get_db), is_admin: int = Depends(admin_required) ):
    new_answer = AdminResponse(message=message, admin_id = current_user[0], problem_id= problem_id)
    session.add(new_answer)
    session.commit()

    problem = session.execute(select(Problem).filter_by(id=problem_id))
    problem = problem.scalars().one_or_none()
    problem.status = 'Є відповідь'
    session.add(problem)
    session.commit()
    return templates.TemplateResponse('add_answer.html', {'request': request, 'message':'Відповідь збережена!'})

@app.post("/close_problem")
async def close_problem(problem_id: int = Form(...), session: Session = Depends(get_db), current_user: User = Depends(get_current_user), is_admin: bool = Depends(admin_required)):
    result =  session.execute(select(Problem).filter_by(id=problem_id, admin_id=current_user[0]))
    problem = result.scalar_one_or_none()
    if problem:
        problem.status = "Закрито"
        session.commit()
    return RedirectResponse(url="/admin_problems", status_code=302)
@app.get('/check_message')
async def my_all_prblms(id :int, request: Request, current_user: User = Depends(get_current_user), session: Session = Depends(get_db)):
    problem = session.execute(select(Problem).filter_by(id=id))
    problem = problem.scalars().one_or_none()
    problem_answer = session.execute(select(AdminResponse).filter_by(problem_id=id))
    problem_answer = problem_answer.scalars().one_or_none()
    return templates.TemplateResponse('check_message.html',{'request':request, 'problem':problem, 'answer':problem_answer})

