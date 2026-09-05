"""
PECHAAN 2.0 — Offline Multi-Person Video Analysis Package
"""

from .config import VideoAnalysisConfig, load_config
from .service import VideoAnalysisService, get_analysis_service

__all__ = [
    "VideoAnalysisConfig",
    "load_config",
    "VideoAnalysisService",
    "get_analysis_service",
]
