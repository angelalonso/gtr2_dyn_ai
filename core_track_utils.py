#!/usr/bin/env python3
"""
Track name normalization and management utilities
Provides consistent track identification across all modules
"""

import re
import logging
from pathlib import Path
from typing import Optional, Tuple, Dict, List

logger = logging.getLogger(__name__)


def normalize_track_from_path(aiw_relative_path: str) -> Tuple[str, str, str]:
    """
    Extract canonical track identifier from AIW path.
    
    Input: "GAMEDATA/LOCATIONS/Estoril/3Estoril.AIW"
    Returns: ("Estoril/3Estoril", "Estoril", "3Estoril")

    Input: "GAMEDATA/LOCATIONS/WatkinsGlen/Long/GlenLong.AIW"
    Returns: ("WatkinsGlen/Long/GlenLong", "Long", "GlenLong")
    
    Args:
        aiw_relative_path: Path like from AIDB in raceresults.txt
    
    Returns:
        Tuple of (canonical_id, folder_name, aiw_stem)
    """
    if not aiw_relative_path:
        return "", "", ""
    
    # Normalize path separators
    normalized = str(aiw_relative_path).replace('\\', '/')

    # If the path contains GameData/Locations, keep the full layout path
    # below Locations. Nested layouts such as
    # WatkinsGlen/Long/GlenLong.AIW must stay "WatkinsGlen/Long/GlenLong".
    parts = [part for part in normalized.split('/') if part]
    lower_parts = [part.lower() for part in parts]
    if 'locations' in lower_parts:
        locations_index = lower_parts.index('locations')
        rel_parts = parts[locations_index + 1:]
        if rel_parts:
            aiw_stem = Path(rel_parts[-1]).stem
            folder_parts = rel_parts[:-1]
            canonical_id = "/".join(folder_parts + [aiw_stem])
            folder_name = folder_parts[-1] if folder_parts else ""
            return canonical_id, folder_name, aiw_stem

    # Extract filename (fallback for paths without GameData/Locations)
    path = Path(normalized)
    aiw_stem = path.stem
    folder_name = path.parent.name if path.parent.name else ""
    
    # Create canonical ID: folder/aiw_stem
    canonical_id = f"{folder_name}/{aiw_stem}" if folder_name else aiw_stem
    
    return canonical_id, folder_name, aiw_stem


def get_canonical_track_id(aiw_path: Path, base_path: Path) -> Optional[str]:
    """
    Get canonical track ID from an AIW file path.
    
    Args:
        aiw_path: Full path to AIW file
        base_path: GTR2 installation base path
    
    Returns:
        Canonical track ID like "Estoril/3Estoril", or None
    """
    try:
        rel_path = aiw_path.relative_to(base_path)
        rel_str = str(rel_path).replace('\\', '/')
        canonical_id, _, _ = normalize_track_from_path(rel_str)
        return canonical_id
    except ValueError:
        logger.warning(f"Cannot get relative path for {aiw_path}")
        return None


def extract_track_info_from_race_data(aiw_relative_path: str, track_folder: str = "") -> Dict[str, str]:
    """
    Extract track information from race data.

    Returns a dictionary with:
        - canonical_id: "Estoril/3Estoril"
    """
    canonical_id, folder, aiw_stem = normalize_track_from_path(aiw_relative_path)
    
    # If canonical_id is empty, try to build from track_folder
    if not canonical_id and track_folder:
        canonical_id = f"{track_folder}/{track_folder}"
    
    return {
        'canonical_id': canonical_id,
    }


def split_canonical_track_id(track_id: str) -> Tuple[List[str], str]:
    """Split a canonical id into folder parts and AIW stem.

    Examples:
        ``Estoril/3Estoril`` -> ``(["Estoril"], "3Estoril")``
        ``WatkinsGlen/Long/GlenLong`` -> ``(["WatkinsGlen", "Long"], "GlenLong")``
    """
    normalized = str(track_id or "").replace("\\", "/").strip("/")
    parts = [part for part in normalized.split("/") if part]
    if not parts:
        return [], ""
    if len(parts) == 1:
        return [parts[0]], parts[0]
    return parts[:-1], parts[-1]


def _find_locations_dir(base_path: Path) -> Optional[Path]:
    if not base_path:
        return None
    for name in ("GameData", "GAMEDATA"):
        candidate = Path(base_path) / name / "Locations"
        if candidate.exists():
            return candidate
    return None


def _descend_folders(locations_dir: Path, folder_parts: List[str]) -> Optional[Path]:
    current = locations_dir
    for part in folder_parts:
        next_dir = None
        if current.exists() and current.is_dir():
            for candidate in current.iterdir():
                if candidate.is_dir() and candidate.name.lower() == part.lower():
                    next_dir = candidate
                    break
        if next_dir is None:
            return None
        current = next_dir
    return current


def find_track_gdb_file(track_id: str, base_path: Path) -> Optional[Path]:
    """Locate the GDB file that belongs to a canonical track id.

    ``track_id`` may be canonical (``Folder/Stem`` or a nested
    ``Folder/Subfolder/Stem``) or a plain folder name.
    The GDB's ``TrackName`` is the name GTR2 shows in the game.
    """
    if not track_id or not base_path:
        return None

    locations_dir = _find_locations_dir(Path(base_path))
    if not locations_dir or not locations_dir.exists():
        return None

    folder_parts, stem = split_canonical_track_id(track_id)
    if not folder_parts or not stem:
        return None

    folder_match = _descend_folders(locations_dir, folder_parts)
    if folder_match is None and len(folder_parts) > 1:
        # Legacy ids used only the last folder name for nested layouts.
        folder_match = _descend_folders(locations_dir, [folder_parts[-1]])
    if folder_match is None:
        # Last resort: locate the unique GDB by stem anywhere under Locations.
        matches = [
            candidate for candidate in locations_dir.rglob("*")
            if candidate.is_file() and candidate.suffix.lower() == ".gdb"
            and candidate.stem.lower() == stem.lower()
        ]
        if len(matches) == 1:
            folder_match = matches[0].parent
        elif matches:
            for candidate in matches:
                if candidate.parent.name.lower() == folder_parts[-1].lower():
                    folder_match = candidate.parent
                    break
    if folder_match is None:
        return None

    # Prefer <Stem>.gdb, then any GDB in the folder.
    for candidate in folder_match.iterdir():
        if candidate.is_file() and candidate.name.lower() == f"{stem}.gdb".lower():
            return candidate
    gdb_files = [
        candidate for candidate in folder_match.iterdir()
        if candidate.is_file() and candidate.suffix.lower() == ".gdb"
    ]
    if len(gdb_files) == 1:
        return gdb_files[0]
    # Multiple layouts: prefer the one whose stem matches the AIW stem.
    for candidate in gdb_files:
        if candidate.stem.lower() == stem.lower():
            return candidate
    return None


def get_track_display_name(track_id: str, base_path: Path) -> str:
    """Return the in-game track name from the track's GDB file.

    Falls back to the canonical id when no GDB or no ``TrackName`` is found.
    """
    if not track_id:
        return ""

    gdb_path = find_track_gdb_file(track_id, base_path)
    if gdb_path and gdb_path.exists():
        try:
            raw = gdb_path.read_bytes().replace(b"\x00", b"")
            content = raw.decode("utf-8", errors="ignore")
            match = re.search(
                r'^\s*TrackName\s*=\s*(.*?)\s*$',
                content,
                re.IGNORECASE | re.MULTILINE,
            )
            if match:
                value = match.group(1).strip().strip('"').strip()
                if value:
                    return value
        except OSError:
            logger.warning("Could not read GDB file for track %s: %s", track_id, gdb_path)
        except Exception as exc:
            logger.warning("Could not parse GDB file for track %s: %s", track_id, exc)

    return track_id
