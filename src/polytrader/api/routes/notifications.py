"""
Notifications API endpoints (stub for compatibility).
"""

from fastapi import APIRouter

router = APIRouter()


@router.get("/summary")
async def notifications_summary():
    """Get notifications summary (stub)."""
    return {
        "unread_count": 0,
        "total_count": 0,
    }


@router.get("")
async def list_notifications():
    """List notifications (stub)."""
    return []
