"""Shared track-lifecycle vocabulary (LEVEL 3).

One small enum used by both the live ByteTrack-based face tracker
(byte_face_tracker.py) and the offline video-analysis PersonTrack
(backend/video_analysis/track.py) so the two pipelines describe a track's
aliveness the same way instead of each inventing their own.
"""
from enum import Enum


class TrackLifecycle(str, Enum):
    NEW = "new"
    ACTIVE = "active"
    OCCLUDED = "occluded"
    LOST = "lost"
    CLOSED = "closed"
