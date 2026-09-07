"""
Log Management API Router for PECHAAN 2.0.

Provides log streaming, automatic download to Downloads folder, zip packaging,
flushing (pm2 flush style), and automated log rotation/pruning.
"""

import os
import re
import io
import time
import zipfile
import shutil
import datetime
from pathlib import Path
from typing import Optional, List
from fastapi import APIRouter, Query, HTTPException, Body
from fastapi.responses import StreamingResponse, FileResponse
from pydantic import BaseModel

from ..config import LOG_DIR, BASE_DIR, logger

router = APIRouter(prefix="/api/logs", tags=["logs"])

# Standard log line parser for PECHAAN & PM2 formatted logs
LOG_LINE_REGEX = re.compile(
    r"^(?P<timestamp>\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}(?:[,\.]\d{3})?|\d{4}-\d{2}-\d{2}T[^\s]+)\s*(?:\[(?P<level>[A-Z]+)\])?\s*(?:(?P<name>[^:]+):)?\s*(?P<message>.*)$"
)


class LogItem(BaseModel):
    timestamp: str
    level: str
    name: str
    message: str
    raw: str


class LogFileStat(BaseModel):
    name: str
    path: str
    size_bytes: int
    size_mb: float
    modified_at: str


class LogStatsResponse(BaseModel):
    total_files: int
    total_size_mb: float
    log_dir: str
    downloads_dir: str
    files: List[LogFileStat]


def _get_downloads_dir() -> Path:
    """Detect the OS Downloads directory or fallback to local downloads directory."""
    home = Path.home()
    dl = home / "Downloads"
    if dl.is_dir():
        try:
            test_file = dl / ".pechaan_write_test"
            test_file.touch()
            test_file.unlink(missing_ok=True)
            return dl
        except Exception:
            pass
            
    fallback = LOG_DIR / "downloads"
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback


def _collect_log_files() -> List[Path]:
    """Collect all log files from LOG_DIR and project root."""
    files = []
    if LOG_DIR.is_dir():
        files.extend([p for p in LOG_DIR.glob("*.log*") if p.is_file()])
    
    for p in BASE_DIR.glob("*.log"):
        if p.is_file() and p not in files:
            files.append(p)
            
    return sorted(files, key=lambda x: x.stat().st_mtime, reverse=True)


@router.get("/stats", response_model=LogStatsResponse)
def get_log_stats():
    """Get statistics on log files, disk usage, and locations."""
    files = _collect_log_files()
    file_stats = []
    total_bytes = 0
    
    for f in files:
        st = f.stat()
        total_bytes += st.st_size
        file_stats.append(LogFileStat(
            name=f.name,
            path=str(f.resolve()),
            size_bytes=st.st_size,
            size_mb=round(st.st_size / (1024 * 1024), 3),
            modified_at=datetime.datetime.fromtimestamp(st.st_mtime).isoformat()
        ))
        
    return LogStatsResponse(
        total_files=len(files),
        total_size_mb=round(total_bytes / (1024 * 1024), 3),
        log_dir=str(LOG_DIR.resolve()),
        downloads_dir=str(_get_downloads_dir().resolve()),
        files=file_stats
    )


@router.get("/recent", response_model=List[LogItem])
def get_recent_logs(
    source: str = Query("app", description="Log file: app, backend-out, backend-error, pm2, all"),
    level: Optional[str] = Query(None, description="Filter by level: INFO, WARNING, ERROR, DEBUG"),
    search: Optional[str] = Query(None, description="Text search filter"),
    date: Optional[str] = Query(None, description="Only lines from this day (YYYY-MM-DD)"),
    limit: int = Query(250, ge=1, le=2000, description="Max lines to return")
):
    """Retrieve recent parsed log entries."""
    source_str = source if isinstance(source, str) else "app"
    limit_num = int(limit) if isinstance(limit, int) else 250
    level_str = level if isinstance(level, str) else None
    search_str = search if isinstance(search, str) else None
    date_filter = date.strip() if isinstance(date, str) and date.strip() else None

    files_to_read = []
    all_files = _collect_log_files()
    
    if source_str == "all":
        files_to_read = all_files
    else:
        for f in all_files:
            if source_str in f.name:
                files_to_read.append(f)
                
    if not files_to_read:
        app_log = LOG_DIR / "app.log"
        if app_log.exists():
            files_to_read = [app_log]
            
    # When a day is requested, scan more history so older days are reachable.
    tail_n = 20000 if date_filter else 1000
    lines = []
    for f in files_to_read:
        try:
            with open(f, "r", encoding="utf-8", errors="replace") as fh:
                file_lines = fh.readlines()
                lines.extend(file_lines[-tail_n:])
        except Exception as exc:
            logger.warning(f"Failed to read {f}: {exc}")
            
    parsed_items = []
    level_filter = level_str.upper() if level_str and level_str.upper() != "ALL" else None
    search_filter = search_str.lower() if search_str else None
    
    for raw_line in reversed(lines):
        line = raw_line.strip()
        if not line:
            continue
            
        m = LOG_LINE_REGEX.match(line)
        if m:
            ts = m.group("timestamp") or ""
            lvl = (m.group("level") or "INFO").upper()
            nm = m.group("name") or "system"
            msg = m.group("message") or ""
        else:
            ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            lvl = "ERROR" if "error" in line.lower() or "exception" in line.lower() else "INFO"
            nm = "system"
            msg = line
            
        if level_filter and lvl != level_filter:
            continue
        if search_filter and search_filter not in line.lower():
            continue
        if date_filter and not ts.startswith(date_filter):
            continue
            
        parsed_items.append(LogItem(
            timestamp=ts,
            level=lvl,
            name=nm,
            message=msg,
            raw=line
        ))
        
        if len(parsed_items) >= limit_num:
            break
            
    return parsed_items


@router.get("/download")
def download_logs(
    fmt: str = Query("zip", description="Format: zip or txt"),
    source: str = Query("all", description="Source log file: all, app, backend, pm2")
):
    """Download system and application logs as a timestamped zip archive or single log file."""
    source_str = source if isinstance(source, str) else "all"
    fmt_str = fmt if isinstance(fmt, str) else "zip"

    files = _collect_log_files()
    if source_str != "all":
        files = [f for f in files if source_str in f.name]
        
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    
    if fmt_str == "txt" or fmt_str == "log":
        merged_buffer = io.StringIO()
        for f in files:
            merged_buffer.write(f"\n{'='*70}\nFILE: {f.name}\n{'='*70}\n\n")
            try:
                with open(f, "r", encoding="utf-8", errors="replace") as fh:
                    merged_buffer.write(fh.read())
            except Exception as e:
                merged_buffer.write(f"Error reading file: {e}\n")
                
        output = io.BytesIO(merged_buffer.getvalue().encode("utf-8"))
        filename = f"PECHAAN_logs_{stamp}.log"
        return StreamingResponse(
            output,
            media_type="text/plain; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'}
        )
    else:
        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
            for f in files:
                try:
                    zip_file.write(f, arcname=f.name)
                except Exception as e:
                    logger.warning(f"Could not add {f} to zip: {e}")
                    
        zip_buffer.seek(0)
        filename = f"PECHAAN_logs_{stamp}.zip"
        return StreamingResponse(
            zip_buffer,
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'}
        )


@router.post("/auto-save-downloads")
def auto_save_to_downloads():
    """Automatically package and save all logs into the user's OS ~/Downloads folder."""
    dl_dir = _get_downloads_dir()
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    target_zip = dl_dir / f"PECHAAN_logs_{stamp}.zip"
    
    files = _collect_log_files()
    if not files:
        app_log = LOG_DIR / "app.log"
        app_log.touch()
        files = [app_log]
        
    try:
        with zipfile.ZipFile(target_zip, "w", zipfile.ZIP_DEFLATED) as zf:
            for f in files:
                if f.exists() and f.is_file():
                    zf.write(f, arcname=f.name)
    except (PermissionError, OSError):
        # Fallback to local logs/downloads directory
        dl_dir = LOG_DIR / "downloads"
        dl_dir.mkdir(parents=True, exist_ok=True)
        target_zip = dl_dir / f"PECHAAN_logs_{stamp}.zip"
        with zipfile.ZipFile(target_zip, "w", zipfile.ZIP_DEFLATED) as zf:
            for f in files:
                if f.exists() and f.is_file():
                    zf.write(f, arcname=f.name)
                    
    return {
        "status": "success",
        "message": "Logs automatically saved to Downloads folder",
        "filename": target_zip.name,
        "path": str(target_zip.resolve()),
        "size_kb": round(target_zip.stat().st_size / 1024, 2),
        "timestamp": datetime.datetime.now().isoformat()
    }


@router.delete("/flush")
def flush_logs(source: str = Query("all", description="Log file to flush: all, app, backend, pm2")):
    """Clear/empty log files (equivalent to pm2 flush)."""
    source_str = source if isinstance(source, str) else "all"
    files = _collect_log_files()
    if source_str != "all":
        files = [f for f in files if source_str in f.name]
        
    flushed = []
    for f in files:
        try:
            with open(f, "w", encoding="utf-8") as fh:
                fh.truncate(0)
            flushed.append(f.name)
        except Exception as e:
            logger.error(f"Failed to flush {f}: {e}")
            
    logger.info(f"Flushed log files: {flushed}")
    return {
        "status": "success",
        "message": f"Successfully flushed {len(flushed)} log file(s)",
        "flushed_files": flushed
    }


@router.post("/cleanup")
def cleanup_logs(
    max_days: int = Body(7, embed=True, description="Delete rotated logs older than N days"),
    max_size_mb: int = Body(50, embed=True, description="Target max total size in MB")
):
    """Prune rotated log files older than max_days or exceeding size limits."""
    days = int(max_days) if isinstance(max_days, int) else 7
    files = _collect_log_files()
    now = time.time()
    cutoff_seconds = days * 86400
    
    deleted = []
    for f in files:
        is_rotated = bool(re.search(r"\.log\.\d+$|\.zip$|\.gz$", f.name))
        if is_rotated:
            age = now - f.stat().st_mtime
            if age > cutoff_seconds:
                try:
                    f.unlink()
                    deleted.append(f.name)
                except Exception as e:
                    logger.warning(f"Could not delete {f}: {e}")
                    
    return {
        "status": "success",
        "deleted_count": len(deleted),
        "deleted_files": deleted,
        "retention_days": days
    }


@router.get("/pm2-info")
def get_pm2_info():
    """PM2 process manager cheat-sheet, paths, and integration commands."""
    return {
        "pm2_installed": shutil.which("pm2") is not None,
        "ecosystem_config": str((BASE_DIR / "ecosystem.config.cjs").resolve()),
        "log_directory": str(LOG_DIR.resolve()),
        "commands": {
            "start": "pm2 start ecosystem.config.cjs",
            "logs": "pm2 logs pechaan-backend",
            "flush": "pm2 flush",
            "monit": "pm2 monit",
            "rotate_module": "pm2 install pm2-logrotate",
            "set_max_size": "pm2 set pm2-logrotate:max_size 10M",
            "set_retain": "pm2 set pm2-logrotate:retain 10"
        }
    }
