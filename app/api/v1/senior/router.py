from fastapi import APIRouter, Depends, HTTPException, status
from typing import List, Dict, Any, Optional
from app.services.senior.senior_service import SeniorService
from app.core.exceptions import AppException, ErrorCode
from pydantic import BaseModel, Field

router = APIRouter()

class SeniorCreate(BaseModel):
    name: str = Field(..., example="山田太郎")
    company_id: str = Field(..., example="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx")
    profile: Dict[str, Any] = Field(..., example={"persona": "ベテランの営業担当者", "tone": "丁寧で親しみやすい"})

class SeniorUpdate(BaseModel):
    name: Optional[str] = Field(None, example="山田太郎")
    profile: Optional[Dict[str, Any]] = Field(None, example={"persona": "ベテランの営業担当者", "tone": "丁寧で親しみやすい"})

@router.post("/senior", response_model=Dict[str, Any], status_code=status.HTTP_201_CREATED)
async def create_senior_endpoint(senior_data: SeniorCreate):
    try:
        senior = await SeniorService.create_senior(senior_data.company_id, senior_data.name, senior_data.profile)
        return senior
    except AppException as e:
        raise HTTPException(status_code=e.status_code, detail=e.message)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Internal server error: {e}")

@router.get("/senior/{senior_id}", response_model=Dict[str, Any])
async def get_senior_endpoint(senior_id: str, company_id: str):
    try:
        senior = await SeniorService.get_senior_profile(senior_id, company_id)
        if not senior:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Senior not found")
        return senior
    except AppException as e:
        raise HTTPException(status_code=e.status_code, detail=e.message)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Internal server error: {e}")

@router.get("/seniors", response_model=List[Dict[str, Any]])
async def list_seniors_endpoint(company_id: str):
    try:
        seniors = await SeniorService.list_seniors(company_id)
        return seniors
    except AppException as e:
        raise HTTPException(status_code=e.status_code, detail=e.message)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Internal server error: {e}")

@router.put("/senior/{senior_id}", response_model=Dict[str, Any])
async def update_senior_endpoint(senior_id: str, company_id: str, senior_data: SeniorUpdate):
    try:
        senior = await SeniorService.update_senior(senior_id, company_id, senior_data.name, senior_data.profile)
        if not senior:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Senior not found")
        return senior
    except AppException as e:
        raise HTTPException(status_code=e.status_code, detail=e.message)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Internal server error: {e}")

@router.delete("/senior/{senior_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_senior_endpoint(senior_id: str, company_id: str):
    try:
        success = await SeniorService.delete_senior(senior_id, company_id)
        if not success:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Senior not found")
        return
    except AppException as e:
        raise HTTPException(status_code=e.status_code, detail=e.message)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Internal server error: {e}")
