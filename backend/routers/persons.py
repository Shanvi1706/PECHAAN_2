from fastapi import APIRouter, HTTPException, Depends
from typing import List
from pydantic import BaseModel
from ..database.session import SessionLocal
from ..models import User
from sqlalchemy.orm import Session

router = APIRouter()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

class PersonCreate(BaseModel):
    name: str
    age: int | None = None
    phone: str | None = None
    relation: str | None = None
    address: str | None = None
    notes: str | None = None

class PersonRead(BaseModel):
    id: int
    name: str
    age: int | None
    phone: str | None
    relation: str | None
    address: str | None
    notes: str | None
    created_at: str

    class Config:
        orm_mode = True

@router.post("/", response_model=PersonRead)
def create_person(person: PersonCreate, db: Session = Depends(get_db)):
    db_user = User(**person.dict())
    db.add(db_user)
    db.commit()
    db.refresh(db_user)
    return db_user

@router.get("/", response_model=List[PersonRead])
def list_people(skip: int = 0, limit: int = 100, db: Session = Depends(get_db)):
    return db.query(User).offset(skip).limit(limit).all()

@router.get("/{person_id}", response_model=PersonRead)
def get_person(person_id: int, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == person_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Person not found")
    return user

@router.delete("/{person_id}", status_code=204)
def delete_person(person_id: int, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == person_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Person not found")
    db.delete(user)
    db.commit()
    return
