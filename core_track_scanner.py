#!/usr/bin/env python3
"""
Shared track scanning utilities for Live AI Tuner
Provides consistent track discovery across all modules
"""

import logging
import re
from pathlib import Path
from typing import List, Optional
import sqlite3

from core_track_utils import get_canonical_track_id, split_canonical_track_id

logger = logging.getLogger(__name__)


def scan_tracks_from_filesystem(base_path: Path) -> List[str]:
    """
    Scan the Locations directory for actual track folders.
    
    Args:
        base_path: GTR2 installation path
    
    Returns:
        Sorted list of track names (folder names) that contain AIW files
    """
    tracks = []
    
    if not base_path or not base_path.exists():
        logger.warning(f"Base path not found: {base_path}")
        return tracks
    
    locations_dir = base_path / "GameData" / "Locations"
    if not locations_dir.exists():
        locations_dir = base_path / "GAMEDATA" / "Locations"
    
    if not locations_dir.exists():
        logger.warning(f"Locations directory not found: {locations_dir}")
        return tracks
    
    for track_dir in locations_dir.iterdir():
        if track_dir.is_dir():
            # Check if it contains an AIW file
            for ext in ["*.AIW", "*.aiw"]:
                aiw_files = list(track_dir.glob(ext))
                if aiw_files:
                    tracks.append(track_dir.name)
                    break
    
    return sorted(tracks)


def scan_track_ids_from_filesystem(base_path: Path) -> List[str]:
    """Return canonical ``Folder/Stem`` ids for every AIW file on disk."""
    track_ids = set()

    if not base_path or not Path(base_path).exists():
        logger.warning(f"Base path not found: {base_path}")
        return []

    base_path = Path(base_path)
    locations_dir = None
    for name in ("GameData", "GAMEDATA"):
        candidate = base_path / name / "Locations"
        if candidate.exists():
            locations_dir = candidate
            break
    if not locations_dir:
        logger.warning("Locations directory not found under %s", base_path)
        return []

    for aiw_file in locations_dir.rglob("*"):
        if not aiw_file.is_file() or aiw_file.suffix.lower() != ".aiw":
            continue
        if "_ORIGINAL" in aiw_file.stem.upper():
            continue
        canonical = get_canonical_track_id(aiw_file, base_path)
        if canonical:
            track_ids.add(canonical)
    return sorted(track_ids)


def scan_tracks_from_database(db_path: str) -> List[str]:
    """
    Scan the database for tracks that have data points.
    
    Args:
        db_path: Path to the SQLite database
    
    Returns:
        Sorted list of track names from the database
    """
    tracks = []
    
    if not Path(db_path).exists():
        return tracks
    
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        
        # Get tracks from data_points
        cursor.execute("SELECT DISTINCT track FROM data_points ORDER BY track")
        db_tracks = [row[0] for row in cursor.fetchall()]
        
        # Also get tracks from race_sessions if data_points is empty
        if not db_tracks:
            cursor.execute("SELECT DISTINCT track_name FROM race_sessions WHERE track_name IS NOT NULL ORDER BY track_name")
            db_tracks = [row[0] for row in cursor.fetchall()]
        
        # Also check formulas table for tracks
        try:
            cursor.execute("SELECT DISTINCT track FROM formulas WHERE track IS NOT NULL ORDER BY track")
            formula_tracks = [row[0] for row in cursor.fetchall()]
            for track in formula_tracks:
                if track not in db_tracks:
                    db_tracks.append(track)
        except sqlite3.OperationalError:
            pass
        
        conn.close()
        tracks = sorted(db_tracks)
        
    except Exception as e:
        logger.error(f"Error scanning tracks from database: {e}")
    
    return tracks


def get_tracks_with_data(db_path: Optional[str] = None) -> set:
    """Return the set of canonical track ids that already have database data."""
    if not db_path:
        return set()
    return set(scan_tracks_from_database(db_path))


def get_available_tracks(base_path: Path, db_path: str = None) -> List[str]:
    """
    Get available tracks from the database and the filesystem.

    Tracks without data are included so they can be selected and shown as
    empty states. Database tracks and filesystem tracks are merged and sorted.

    Args:
        base_path: GTR2 installation path
        db_path: Optional path to database for tracks

    Returns:
        Sorted list of unique canonical track ids
    """
    tracks = set()
    if db_path:
        tracks.update(scan_tracks_from_database(db_path))
    if base_path:
        tracks.update(scan_track_ids_from_filesystem(base_path))
    return sorted(tracks)


def find_aiw_file_for_track(track_name: str, base_path: Path) -> Optional[Path]:
    """
    Find AIW file for a given track name.
    Prioritizes exact folder name match.
    
    Args:
        track_name: Name of the track (can be folder name or canonical ID like "Estoril/3Estoril")
        base_path: GTR2 installation path
    
    Returns:
        Path to AIW file or None if not found
    """
    if not track_name or not base_path:
        logger.error(f"find_aiw_file_for_track: missing params - track_name={track_name}, base_path={base_path}")
        return None
    
    if not base_path.exists():
        logger.error(f"find_aiw_file_for_track: base_path does not exist: {base_path}")
        return None
    
    # Try both possible Locations directory names
    locations_candidates = [
        base_path / "GameData" / "Locations",
        base_path / "GAMEDATA" / "Locations",
    ]
    
    locations_dir = None
    for candidate in locations_candidates:
        if candidate.exists():
            locations_dir = candidate
            break
    
    if not locations_dir:
        logger.error(f"find_aiw_file_for_track: Locations directory not found in {base_path}")
        return None
    
    track_lower = track_name.lower()
    folder_parts, aiw_stem = split_canonical_track_id(track_name)
    if not folder_parts:
        folder_parts = [track_name]
    folder_name = folder_parts[-1]
    
    logger.debug(
        "find_aiw_file_for_track: looking for folders=%s, stem='%s'",
        folder_parts, aiw_stem,
    )

    def descend(parts):
        current = locations_dir
        for part in parts:
            next_dir = None
            if current.exists() and current.is_dir():
                for candidate_dir in current.iterdir():
                    if candidate_dir.is_dir() and candidate_dir.name.lower() == part.lower():
                        next_dir = candidate_dir
                        break
            if next_dir is None:
                return None
            current = next_dir
        return current

    def check_folder(track_dir):
        if not track_dir or not track_dir.exists() or not track_dir.is_dir():
            return None
        expected_name = f"{aiw_stem}.aiw"
        for aiw_file in track_dir.iterdir():
            if aiw_file.is_file() and aiw_file.name.lower() == expected_name.lower():
                logger.info(f"find_aiw_file_for_track: found exact match: {aiw_file}")
                return aiw_file

        # Do not silently choose between multiple layouts.
        candidates = [
            file_path for file_path in track_dir.iterdir()
            if file_path.is_file() and file_path.suffix.lower() == ".aiw"
        ]
        if len(candidates) == 1:
            logger.info(f"find_aiw_file_for_track: found AIW in folder: {candidates[0]}")
            return candidates[0]
        if len(candidates) > 1:
            logger.error(
                "Multiple AIW layouts found for %s; specify the canonical layout",
                track_name,
            )
        return None

    # First, try the full canonical folder path (supports nested layouts).
    found = check_folder(descend(folder_parts))
    if found:
        return found

    # Then support legacy ids that only used the last folder name.
    if len(folder_parts) > 1:
        found = check_folder(descend([folder_name]))
        if found:
            return found
    
    # Second, look for folder where AIW stem exactly matches track name
    for track_dir in locations_dir.iterdir():
        if track_dir.is_dir():
            for ext in [".AIW", ".aiw"]:
                for aiw_file in track_dir.glob(f"*{ext}"):
                    if aiw_file.stem.lower() == track_lower or aiw_file.stem.lower() == folder_name.lower():
                        logger.info(f"find_aiw_file_for_track: found by stem match: {aiw_file}")
                        return aiw_file
    
    # Third, look for folder name containing track name (partial match)
    for track_dir in locations_dir.iterdir():
        if track_dir.is_dir() and (folder_name.lower() in track_dir.name.lower() or track_dir.name.lower() in folder_name.lower()):
            for ext in [".AIW", ".aiw"]:
                aiw_files = list(track_dir.glob(f"*{ext}"))
                if len(aiw_files) == 1:
                    logger.info(f"find_aiw_file_for_track: found by partial folder match: {aiw_files[0]}")
                    return aiw_files[0]
                if len(aiw_files) > 1:
                    logger.error("Partial track match is ambiguous for %s", track_name)
                    return None
    
    # Fourth, try recursive search in all Locations subdirectories
    for ext in [".AIW", ".aiw"]:
        for aiw_file in locations_dir.rglob(f"*{ext}"):
            if (aiw_file.stem.lower() == track_lower
                    or aiw_file.stem.lower() == aiw_stem.lower()
                    or aiw_file.stem.lower() == folder_name.lower()):
                logger.info(f"find_aiw_file_for_track: found by recursive search: {aiw_file}")
                return aiw_file
    
    logger.warning(f"find_aiw_file_for_track: AIW file NOT found for track: {track_name}")
    return None
