from fastapi import APIRouter, HTTPException
from backend.models.student import StudentProfile

router = APIRouter(prefix="/api/profile", tags=["profile"])

# Temporary storage. Replaced by Supabase later.
_profiles: dict[int, StudentProfile] = {}


@router.get("/{student_id}")
def get_profile(student_id: int):
    profile = _profiles.get(student_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="Profile not found")
    return profile


@router.put("/{student_id}")
def save_profile(student_id: int, profile: StudentProfile):
    if profile.student_id != student_id:
        raise HTTPException(status_code=400, detail="student_id mismatch")
    _profiles[student_id] = profile
    return profile