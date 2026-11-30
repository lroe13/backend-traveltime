from fastapi import APIRouter, Depends, Form, HTTPException, Header, File, Query, UploadFile, status
from fastapi.responses import FileResponse
from pathlib import Path
from tempfile import NamedTemporaryFile
from datetime import datetime, timedelta
from sqlmodel import Session, select
from auth.accountManagment import get_current_user, is_token_valid
from misc import db, schemas, models
import travel
from misc import logging, config
import auth
import account
from typing import Optional
import json
from PIL import Image
import io

app = APIRouter(tags=["account"])
config_data = config.config
debug_mode = config_data['app']['debug']
db_name = config_data['app']['nameDB']
PROFILE_PICTURES = Path('misc/templates/pfp')

def check_user_access(user_id: str, current_user: dict, session: Session) -> bool:
    """Check if current user can access the specified user's data"""
    roles = current_user.get("roles", [])
    user_id_from_token = current_user.get("sub")
    
    # Admin can access everything
    if "admin" in roles:
        return True
    
    if not user_id_from_token:
        return False
    
    # Get user to check against
    user = session.exec(select(models.User).where(models.User.id == int(user_id))).first()
    if not user:
        return False
    
    # Check if token contains user ID (with or without 'a' suffix)
    if user_id_from_token == str(user.id) or user_id_from_token == str(user.id) + "a":
        return True
    
    # Check if token contains email (legacy compatibility)
    if user_id_from_token == user.email:
        return True
    
    return False

@app.get("/user/{user_id}/points")
def user_points(user_id: str, current_user: dict = Depends(get_current_user), session: Session = Depends(db.session_dependency)):
    """Get user's points."""
    try:
        # Check authorization
        if not check_user_access(user_id, current_user, session):
            raise HTTPException(status_code=403, detail="Access denied")
            
        points = travel.get_user_points(user_id)
        return {"points": points, "user_id": user_id}
    except HTTPException:
        raise
    except Exception as e:
        logging.log(f"Points error: {e}", "error")
        if debug_mode:
            raise HTTPException(status_code=500, detail=str(e))
        raise HTTPException(status_code=500, detail="Error getting points")

@app.get("/user/{user_id}/profile")
def get_user_profile(user_id: str, current_user: dict = Depends(get_current_user), session: Session = Depends(db.session_dependency)):
    """Get user profile with travel stats and achievements."""
    try:
        # Check authorization
        if not check_user_access(user_id, current_user, session):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, 
                detail="You can only access your own profile unless you have admin privileges."
            )
        
        # Get user data
        user = session.exec(select(models.User).where(models.User.id == int(user_id))).first()
        if not user:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
        
        # Get user hours data
        user_hours = session.exec(select(models.UserHours).where(models.UserHours.user_id == int(user_id))).first()
        
        # Create UserHours record if it doesn't exist
        if not user_hours:
            user_hours = models.UserHours(user_id=int(user_id))
            session.add(user_hours)
            session.commit()
            session.refresh(user_hours)
        
        # Get travel statistics
        travel_stats = travel.get_user_travel_stats(user_id, "all")
        
        # Calculate achievements
        achievements = calculate_user_achievements(user, user_hours, travel_stats)
        
        # Build profile response
        profile_data = {
            "user_id": user_id,
            "personal_info": {
                "username": user.username,
                "email": user.email,
                "created_at": user.created_at.isoformat() if user.created_at else None,
                "is_active": user.is_active,
                "profile_picture_url": f"/user/{user_id}/picture"
            },
            "points_and_level": {
                "total_points": user.points,
                "level": calculate_user_level(user.points),
                "points_to_next_level": calculate_points_to_next_level(user.points)
            },
            "travel_statistics": travel_stats,
            "achievements": achievements,
            "preferences": get_user_preferences(user_id, session)
        }
        
        return {"success": True, "data": profile_data}
        
    except HTTPException:
        raise
    except Exception as e:
        logging.log(f"Error getting user profile: {str(e)}", "error")
        if debug_mode:
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
        else:
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Error retrieving profile")

@app.put("/user/{user_id}/profile")
async def update_user_profile(
    user_id: str, 
    username: Optional[str] = Form(None),
    email: Optional[str] = Form(None),
    bio: Optional[str] = Form(None),
    privacy_settings: Optional[str] = Form(None),
    current_user: dict = Depends(get_current_user),
    session: Session = Depends(db.session_dependency)
):
    """Update user profile with validation."""
    try:
        # Check authorization
        if not check_user_access(user_id, current_user, session):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, 
                detail="Access denied - admin or owner only"
            )
        
        # Get user
        user = session.exec(select(models.User).where(models.User.id == int(user_id))).first()
        if not user:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
        
        # Update fields
        updated_fields = []
        
        if username is not None:
            # Check if username is already taken
            existing_user = session.exec(select(models.User).where(models.User.username == username, models.User.id != int(user_id))).first()
            if existing_user:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Username already taken")
            user.username = username
            updated_fields.append("username")
        
        if email is not None:
            # Basic email validation
            if "@" not in email or "." not in email:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid email format")
            
            # Check if email is already taken
            existing_user = session.exec(select(models.User).where(models.User.email == email, models.User.id != int(user_id))).first()
            if existing_user:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email already taken")
            user.email = email
            updated_fields.append("email")
        
        if bio is not None:
            # Bio length validation
            if len(bio) > 500:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Bio too long (max 500 characters)")
            # Store bio in user preferences
            set_user_preference(user_id, "bio", bio, session)
            updated_fields.append("bio")
        
        if privacy_settings is not None:
            try:
                privacy_data = json.loads(privacy_settings)
                set_user_preference(user_id, "privacy_settings", privacy_data, session)
                updated_fields.append("privacy_settings")
            except json.JSONDecodeError:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid privacy settings format")
        
        # Save changes
        session.add(user)
        session.commit()
        
        return {
            "success": True,
            "message": "Profile updated successfully",
            "updated_fields": updated_fields
        }
        
    except HTTPException:
        raise
    except Exception as e:
        session.rollback()
        logging.log(f"Error updating user profile: {str(e)}", "error")
        if debug_mode:
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
        else:
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Error updating profile")

@app.post("/user/{user_id}/picture")
async def upload_profile_picture(
    user_id: str, 
    file: UploadFile = File(...),
    current_user: dict = Depends(get_current_user),
    session: Session = Depends(db.session_dependency)
):
    """
    Upload and process user profile picture with image validation and optimization.
    """
    try:
        # Check authorization
        if not check_user_access(user_id, current_user, session):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, 
                detail="Access denied - admin or owner only"
            )
        
        # Validate file type
        if not file.content_type or not file.content_type.startswith("image/"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, 
                detail="File must be an image"
            )
        
        # Check file size (max 5MB)
        max_image_bytes = 5 * 1024 * 1024
        contents = await file.read(max_image_bytes + 1)
        if len(contents) > max_image_bytes:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, 
                detail="File too large (max 5MB)"
            )
        
        # Create directory if it doesn't exist
        PROFILE_PICTURES.mkdir(parents=True, exist_ok=True)
        
        # Process and optimize image
        try:
            image = Image.open(io.BytesIO(contents))
            
            # Convert to RGB if necessary
            if image.mode != "RGB":
                image = image.convert("RGB")
            
            # Resize to standard profile picture size
            image.thumbnail((300, 300), Image.Resampling.LANCZOS)
            
            # Save optimized image
            file_location = PROFILE_PICTURES / f"{int(user_id)}.jpg"
            with NamedTemporaryFile(dir=PROFILE_PICTURES, delete=False) as temporary:
                temporary_path = Path(temporary.name)
                try:
                    image.save(temporary, "JPEG", quality=85, optimize=True)
                    temporary.close()
                    temporary_path.replace(file_location)
                finally:
                    temporary_path.unlink(missing_ok=True)
            
        except Exception as img_error:
            logging.log(f"Error processing image: {str(img_error)}", "error")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, 
                detail="Invalid image file"
            )
        
        # Update user profile picture timestamp
        user = session.exec(select(models.User).where(models.User.id == int(user_id))).first()
        if user:
            set_user_preference(user_id, "profile_picture_updated", datetime.utcnow().isoformat(), session)
        
        return {
            "success": True,
            "message": "Profile picture uploaded successfully",
            "filename": f"{user_id}.jpg",
            "url": f"/user/{user_id}/picture"
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logging.log(f"Error uploading profile picture: {str(e)}", "error")
        if debug_mode:
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
        else:
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Error uploading profile picture")

@app.get("/user/{user_id}/picture")
def get_user_picture(user_id: int):
    """Return the uploaded profile picture or the configured default."""
    for filename in (f"{user_id}.jpg", "default.jpg"):
        path = PROFILE_PICTURES / filename
        if path.is_file():
            return FileResponse(path, media_type="image/jpeg")
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Profile picture not found")


@app.get("/user/{user_id}/achievements")
def get_user_achievements(user_id: str, current_user: dict = Depends(get_current_user), session: Session = Depends(db.session_dependency)):
    """
    Get user achievements and badges based on travel activity.
    """
    try:
        # Check if user can access this data
        if not check_user_access(user_id, current_user, session):
            # Check if user has public achievements
            privacy_settings = get_user_preference(user_id, "privacy_settings", session)
            if privacy_settings and not privacy_settings.get("achievements_public", True):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN, 
                    detail="User achievements are private"
                )
        
        # Get user data
        user = session.exec(select(models.User).where(models.User.id == int(user_id))).first()
        if not user:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
        
        user_hours = session.exec(select(models.UserHours).where(models.UserHours.user_id == int(user_id))).first()
        travel_stats = travel.get_user_travel_stats(user_id, "all")
        
        achievements = calculate_user_achievements(user, user_hours, travel_stats)
        
        return {"success": True, "data": achievements}
        
    except HTTPException:
        raise
    except Exception as e:
        logging.log(f"Error getting user achievements: {str(e)}", "error")
        if debug_mode:
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
        else:
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Error retrieving achievements")

@app.get("/user/{user_id}/preferences")
def get_user_preferences_endpoint(user_id: str, current_user: dict = Depends(get_current_user), session: Session = Depends(db.session_dependency)):
    """
    Get user preferences and settings.
    """
    try:
        # Check authorization
        if not check_user_access(user_id, current_user, session):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, 
                detail="Access denied - admin or owner only"
            )
        
        preferences = get_user_preferences(user_id, session)
        
        return {"success": True, "data": preferences}
        
    except HTTPException:
        raise
    except Exception as e:
        logging.log(f"Error getting user preferences: {str(e)}", "error")
        if debug_mode:
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
        else:
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Error retrieving preferences")

@app.put("/user/{user_id}/preferences")
async def update_user_preferences(
    user_id: str,
    preferences: dict,
    current_user: dict = Depends(get_current_user),
    session: Session = Depends(db.session_dependency)
):
    """
    Update user preferences and settings.
    """
    try:
        # Check authorization
        if not check_user_access(user_id, current_user, session):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, 
                detail="Access denied - admin or owner only"
            )
        
        # Update preferences
        for key, value in preferences.items():
            set_user_preference(user_id, key, value, session)
        
        return {
            "success": True,
            "message": "Preferences updated successfully",
            "updated_preferences": list(preferences.keys())
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logging.log(f"Error updating user preferences: {str(e)}", "error")
        if debug_mode:
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
        else:
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Error updating preferences")

# Helper functions

def calculate_user_level(points: int) -> int:
    """Calculate user level based on points (100 points per level)."""
    return max(1, points // 100)

def calculate_points_to_next_level(points: int) -> int:
    """Calculate points needed to reach next level."""
    current_level = calculate_user_level(points)
    return (current_level * 100) - points

def calculate_user_achievements(user, user_hours, travel_stats) -> list:
    """Calculate user achievements based on their activity."""
    achievements = []
    
    # Points-based achievements
    if user.points >= 1000:
        achievements.append({"name": "Point Master", "description": "Earned 1000+ points", "icon": "🏆"})
    if user.points >= 5000:
        achievements.append({"name": "Travel Champion", "description": "Earned 5000+ points", "icon": "🥇"})
    
    # Travel time achievements
    if user_hours:
        if user_hours.hoursTotal >= 100:
            achievements.append({"name": "Century Traveler", "description": "100+ hours of travel", "icon": "⏰"})
        if user_hours.hoursTotal >= 500:
            achievements.append({"name": "Travel Veteran", "description": "500+ hours of travel", "icon": "🌟"})
    
    # Travel stats achievements
    if travel_stats:
        trip_count = travel_stats.get("trip_count", 0)
        if trip_count >= 50:
            achievements.append({"name": "Frequent Traveler", "description": "50+ trips completed", "icon": "🚌"})
        if trip_count >= 200:
            achievements.append({"name": "Travel Addict", "description": "200+ trips completed", "icon": "🚀"})
    
    return achievements

def get_user_preferences(user_id: str, session: Session) -> dict:
    """Get user preferences from database."""
    try:
        # TODO: query a user_preferences table
        # For now, return default preferences
        return {
            "notifications": {
                "email_notifications": True,
                "push_notifications": True,
                "weekly_summary": True
            },
            "privacy": {
                "profile_public": True,
                "achievements_public": True,
                "stats_public": False
            },
            "app_settings": {
                "dark_mode": False,
                "language": "en",
                "distance_unit": "km"
            }
        }
    except Exception as e:
        logging.log(f"Error getting user preferences: {str(e)}", "error")
        return {}

def get_user_preference(user_id: str, key: str, session: Session):
    """Get a specific user preference."""
    preferences = get_user_preferences(user_id, session)
    return preferences.get(key)

def set_user_preference(user_id: str, key: str, value, session: Session):
    """Set a user preference (TODO: implement database storage)."""
    # TODO: save to a user_preferences table
    pass

# Legacy endpoints for backward compatibility
@app.get("/user/{user_id}/getData")
def user_get_data(user_id: str, current_user: dict = Depends(get_current_user), session: Session = Depends(db.session_dependency)):
    """Legacy endpoint - use /user/{user_id}/profile instead."""
    if not check_user_access(user_id, current_user, session):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    user = account.user_get_data(user_id, session)
    return user

@app.get("/user/{user_id}/getDataHours")
async def user_get_data_hours(user_id: str, current_user: dict = Depends(get_current_user), session: Session = Depends(db.session_dependency)):
    """Legacy endpoint for user hours data."""
    if not check_user_access(user_id, current_user, session):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    user = await account.user_get_data_hours(user_id, session)
    return user