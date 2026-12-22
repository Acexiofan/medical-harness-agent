from fastapi import APIRouter

from app.api import consultations, diagnoses, doctors, patients, system


api_router = APIRouter()
api_router.include_router(system.router)
api_router.include_router(patients.router)
api_router.include_router(diagnoses.router)
api_router.include_router(consultations.router)
api_router.include_router(doctors.router)
