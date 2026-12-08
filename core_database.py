#!/usr/bin/env python3
"""
Database module for curve data management
Provides reusable database operations for track/vehicle curve data
"""

import sqlite3
import traceback
import logging
import threading
from pathlib import Path
from typing import List, Tuple, Dict, Optional
from datetime import datetime

logger = logging.getLogger(__name__)

_DB_LOCKS = {}
_DB_LOCKS_GUARD = threading.Lock()
_WAL_DATABASES = set()


def get_database_lock(db_path: str):
    key = str(Path(db_path).resolve())
    with _DB_LOCKS_GUARD:
        return _DB_LOCKS.setdefault(key, threading.RLock())


def connect_database(db_path: str) -> sqlite3.Connection:
    """Open SQLite with a busy timeout, WAL, and foreign-key enforcement."""
    conn = sqlite3.connect(db_path, timeout=30.0)
    conn.execute("PRAGMA busy_timeout = 30000")
    key = str(Path(db_path).resolve())
    with _DB_LOCKS_GUARD:
        wal_enabled = key in _WAL_DATABASES
    if not wal_enabled:
        conn.execute("PRAGMA journal_mode = WAL")
        with _DB_LOCKS_GUARD:
            _WAL_DATABASES.add(key)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


class CurveDatabase:
    """Reusable database handler for curve data points"""
    
    def __init__(self, db_path: str = "ai_data.db"):
        self.db_path = db_path
        self._init_database()
    
    def _init_database(self):
        """Initialize database schema if it doesn't exist"""
        conn = connect_database(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS data_points (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                track TEXT NOT NULL,
                vehicle_class TEXT NOT NULL,
                vehicle_name TEXT,
                ratio REAL NOT NULL,
                lap_time REAL NOT NULL,
                session_type TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS race_sessions (
                race_id TEXT PRIMARY KEY,
                timestamp TEXT NOT NULL,
                track_name TEXT,
                track_folder TEXT,
                aiw_file TEXT,
                qual_ratio REAL,
                race_ratio REAL,
                user_name TEXT,
                user_vehicle TEXT,
                user_best_lap TEXT,
                user_best_lap_sec REAL,
                user_qualifying TEXT,
                user_qualifying_sec REAL,
                source_fingerprint TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS ai_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                race_id TEXT NOT NULL,
                slot INTEGER NOT NULL,
                driver_name TEXT,
                vehicle TEXT,
                team TEXT,
                qual_time TEXT,
                qual_time_sec REAL,
                best_lap TEXT,
                best_lap_sec REAL,
                race_time TEXT,
                race_time_sec REAL,
                laps INTEGER,
                FOREIGN KEY (race_id) REFERENCES race_sessions(race_id) ON DELETE CASCADE
            )
        """)
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS formulas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                track TEXT NOT NULL,
                vehicle_class TEXT NOT NULL,
                a REAL NOT NULL,
                b REAL NOT NULL,
                session_type TEXT NOT NULL,
                confidence REAL DEFAULT 1.0,
                data_points_used INTEGER DEFAULT 0,
                avg_error REAL DEFAULT 0.0,
                max_error REAL DEFAULT 0.0,
                vehicles_in_class TEXT DEFAULT '',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                last_used TEXT DEFAULT CURRENT_TIMESTAMP,
                a_value REAL DEFAULT 32.0,
                UNIQUE(track, vehicle_class, session_type)
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS applied_ratios (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                track TEXT NOT NULL,
                vehicle_class TEXT NOT NULL,
                session_type TEXT NOT NULL,
                ratio REAL NOT NULL,
                applied_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS favourite_ratios (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                track TEXT NOT NULL,
                vehicle_class TEXT NOT NULL,
                session_type TEXT NOT NULL,
                ratio REAL NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(track, vehicle_class, session_type)
            )
        """)
        
        cursor.execute("PRAGMA table_info(formulas)")
        columns = [col[1] for col in cursor.fetchall()]
        if 'a_value' not in columns:
            cursor.execute("ALTER TABLE formulas ADD COLUMN a_value REAL DEFAULT 32.0")
        race_columns = [col[1] for col in cursor.execute("PRAGMA table_info(race_sessions)")]
        if 'source_fingerprint' not in race_columns:
            cursor.execute("ALTER TABLE race_sessions ADD COLUMN source_fingerprint TEXT")
        data_point_columns = [col[1] for col in cursor.execute("PRAGMA table_info(data_points)")]
        if 'vehicle_name' not in data_point_columns:
            cursor.execute("ALTER TABLE data_points ADD COLUMN vehicle_name TEXT")
        if 'ai_level' not in data_point_columns:
            cursor.execute("ALTER TABLE data_points ADD COLUMN ai_level REAL")
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_race_fingerprint "
            "ON race_sessions(source_fingerprint)"
        )
        
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_track ON data_points(track)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_vehicle_class ON data_points(vehicle_class)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_session ON data_points(session_type)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_track_session ON data_points(track, session_type)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_race_track ON race_sessions(track_name)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_race_timestamp ON race_sessions(timestamp)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_ai_race ON ai_results(race_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_ai_times ON ai_results(qual_time_sec, best_lap_sec)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_formulas_track ON formulas(track)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_formulas_class ON formulas(vehicle_class)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_formulas_track_class ON formulas(track, vehicle_class)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_data_points_track_class ON data_points(track, vehicle_class)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_applied_ratios_combo ON applied_ratios(track, vehicle_class, session_type, applied_at)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_favourite_ratios_combo ON favourite_ratios(track, vehicle_class, session_type)")
        
        conn.commit()
        conn.close()

    def save_applied_ratio(self, track: str, vehicle_class: str,
                           session_type: str, ratio: float) -> bool:
        """Store a ratio applied to an AIW for a track/class/session."""
        try:
            conn = connect_database(self.db_path)
            conn.execute("""
                INSERT INTO applied_ratios (track, vehicle_class, session_type, ratio)
                VALUES (?, ?, ?, ?)
            """, (track, vehicle_class, session_type, float(ratio)))
            conn.commit()
            conn.close()
            return True
        except (sqlite3.Error, TypeError, ValueError) as exc:
            logger.error("Error saving applied ratio: %s", exc)
            return False

    def get_last_applied_ratios(self, track: str, vehicle_class: str) -> Dict[str, float]:
        """Return the latest applied ratio for each session for a track/class."""
        conn = connect_database(self.db_path)
        cursor = conn.cursor()
        cursor.execute("""
            SELECT session_type, ratio
            FROM applied_ratios
            WHERE track = ? AND vehicle_class = ?
            AND id IN (
                SELECT MAX(id)
                FROM applied_ratios
                WHERE track = ? AND vehicle_class = ?
                GROUP BY session_type
            )
        """, (track, vehicle_class, track, vehicle_class))
        ratios = {session_type: ratio for session_type, ratio in cursor.fetchall()}
        conn.close()
        return ratios

    def set_favourite_ratio(self, track: str, vehicle_class: str,
                            session_type: str, ratio: float) -> bool:
        """Persist a user-confirmed favourite ratio for a combo/session."""
        try:
            conn = connect_database(self.db_path)
            conn.execute("""
                INSERT OR REPLACE INTO favourite_ratios
                    (track, vehicle_class, session_type, ratio)
                VALUES (?, ?, ?, ?)
            """, (track, vehicle_class, session_type, float(ratio)))
            conn.commit()
            conn.close()
            return True
        except (sqlite3.Error, TypeError, ValueError) as exc:
            logger.error("Error saving favourite ratio: %s", exc)
            return False

    def get_favourite_ratio(self, track: str, vehicle_class: str,
                            session_type: str) -> Optional[float]:
        """Return the favourite ratio for one combo/session, if any."""
        conn = connect_database(self.db_path)
        row = conn.execute("""
            SELECT ratio FROM favourite_ratios
            WHERE track = ? AND vehicle_class = ? AND session_type = ?
            LIMIT 1
        """, (track, vehicle_class, session_type)).fetchone()
        conn.close()
        return float(row[0]) if row else None

    def get_favourite_ratios(self, track: str, vehicle_class: str) -> Dict[str, float]:
        """Return all favourite ratios for a track/class keyed by session."""
        conn = connect_database(self.db_path)
        rows = conn.execute("""
            SELECT session_type, ratio FROM favourite_ratios
            WHERE track = ? AND vehicle_class = ?
        """, (track, vehicle_class)).fetchall()
        conn.close()
        return {session_type: float(ratio) for session_type, ratio in rows}

    def clear_favourite_ratio(self, track: str, vehicle_class: str,
                              session_type: str) -> bool:
        """Remove the favourite flag for one combo/session."""
        try:
            conn = connect_database(self.db_path)
            conn.execute("""
                DELETE FROM favourite_ratios
                WHERE track = ? AND vehicle_class = ? AND session_type = ?
            """, (track, vehicle_class, session_type))
            conn.commit()
            conn.close()
            return True
        except sqlite3.Error as exc:
            logger.error("Error clearing favourite ratio: %s", exc)
            return False

    def delete_favourite_track(self, track: str) -> bool:
        """Remove all favourite ratios for a track."""
        try:
            conn = connect_database(self.db_path)
            conn.execute("DELETE FROM favourite_ratios WHERE track = ?", (track,))
            conn.commit()
            conn.close()
            return True
        except sqlite3.Error as exc:
            logger.error("Error deleting track favourites: %s", exc)
            return False
    
    def database_exists(self) -> bool:
        """Check if database file exists"""
        return Path(self.db_path).exists()
    
    def get_all_tracks(self) -> List[str]:
        """Get all unique track names"""
        conn = connect_database(self.db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT DISTINCT track FROM data_points ORDER BY track")
        tracks = [row[0] for row in cursor.fetchall()]
        conn.close()
        return tracks
    
    def get_all_vehicle_classes(self) -> List[str]:
        """Get all unique vehicle class names"""
        conn = connect_database(self.db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT DISTINCT vehicle_class FROM data_points ORDER BY vehicle_class")
        vehicles = [row[0] for row in cursor.fetchall()]
        conn.close()
        return vehicles
    
    def get_data_points(
        self, 
        tracks: List[str], 
        vehicle_classes: List[str],
        show_qualifying: bool = True,
        show_race: bool = True,
        show_unknown: bool = True
    ) -> List[Tuple[float, float, str]]:
        """Get filtered data points from database"""
        if not tracks or not vehicle_classes:
            return []
        
        conn = connect_database(self.db_path)
        cursor = conn.cursor()
        
        track_placeholders = ','.join(['?' for _ in tracks])
        vehicle_placeholders = ','.join(['?' for _ in vehicle_classes])
        
        session_filters = []
        if show_qualifying:
            session_filters.append("session_type = 'qual'")
        if show_race:
            session_filters.append("session_type = 'race'")
        if show_unknown:
            session_filters.append("session_type = 'unknown'")
        
        if not session_filters:
            conn.close()
            return []
        
        session_clause = f"({' OR '.join(session_filters)})"
        
        query = f"""
            SELECT ratio, lap_time, session_type 
            FROM data_points 
            WHERE track IN ({track_placeholders}) 
            AND vehicle_class IN ({vehicle_placeholders})
            AND {session_clause}
            ORDER BY ratio
        """
        
        params = tracks + vehicle_classes
        cursor.execute(query, params)
        
        points = [(row[0], row[1], row[2]) for row in cursor.fetchall()]
        conn.close()
        
        return points

    def get_data_quality(self, track: str, vehicle_class: str) -> Dict[str, float]:
        """Return a 0-10 usability score for a car/track class combination.

        Distinct ratio coverage is weighted more heavily than raw volume. Extra
        samples at an already-covered ratio contribute only 25% of a new ratio.
        """
        conn = connect_database(self.db_path)
        row = conn.execute("""
            SELECT COUNT(*), COUNT(DISTINCT ROUND(ratio, 3))
            FROM data_points
            WHERE track = ? AND vehicle_class = ?
        """, (track, vehicle_class)).fetchone()
        conn.close()
        total = int(row[0] or 0)
        distinct = int(row[1] or 0)
        effective = distinct + 0.25 * max(0, total - distinct)
        coverage_score = min(distinct / 12.0, 1.0)
        volume_score = min(effective / 40.0, 1.0)
        score = round(10.0 * (0.65 * coverage_score + 0.35 * volume_score), 1)
        return {
            "score": score,
            "total_points": total,
            "distinct_ratios": distinct,
            "effective_points": round(effective, 1),
        }
    
    def get_stats(self) -> Dict[str, any]:
        """Get database statistics"""
        conn = connect_database(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute("SELECT COUNT(*) FROM data_points")
        total_points = cursor.fetchone()[0]
        
        cursor.execute("SELECT session_type, COUNT(*) FROM data_points GROUP BY session_type")
        by_type = dict(cursor.fetchall())
        
        cursor.execute("SELECT COUNT(DISTINCT track) FROM data_points")
        total_tracks = cursor.fetchone()[0]
        
        cursor.execute("SELECT COUNT(DISTINCT vehicle_class) FROM data_points")
        total_vehicle_classes = cursor.fetchone()[0]
        
        cursor.execute("SELECT COUNT(*) FROM race_sessions")
        total_races = cursor.fetchone()[0]
        
        cursor.execute("SELECT COUNT(*) FROM ai_results")
        total_ai_results = cursor.fetchone()[0]
        
        cursor.execute("SELECT COUNT(*) FROM formulas")
        total_formulas = cursor.fetchone()[0]
        
        conn.close()
        
        return {
            'total_points': total_points,
            'by_type': by_type,
            'total_tracks': total_tracks,
            'total_vehicle_classes': total_vehicle_classes,
            'total_races': total_races,
            'total_ai_results': total_ai_results,
            'total_formulas': total_formulas
        }
    
    def save_race_session(self, race_data: dict) -> Optional[str]:
        """Save a complete race session with ALL AI results"""
        conn = connect_database(self.db_path)
        cursor = conn.cursor()
        lock = get_database_lock(self.db_path)
        lock.acquire()
        
        try:
            timestamp = race_data.get('timestamp')
            if not timestamp:
                timestamp = datetime.now().isoformat()
            
            race_id = race_data.get('race_id')
            if not race_id:
                race_id = datetime.now().strftime("%Y%m%d_%H%M%S_%f")

            fingerprint = race_data.get('source_fingerprint')
            if fingerprint:
                cursor.execute(
                    "SELECT race_id FROM race_sessions WHERE source_fingerprint = ?",
                    (fingerprint,),
                )
                if cursor.fetchone():
                    logger.info("Skipping duplicate race result: %s", fingerprint)
                    return None
            
            cursor.execute("""
                INSERT INTO race_sessions (
                    race_id, timestamp, track_name, track_folder, aiw_file,
                    qual_ratio, race_ratio, user_name, user_vehicle,
                    user_best_lap, user_best_lap_sec, user_qualifying, user_qualifying_sec,
                    source_fingerprint
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                race_id,
                timestamp,
                race_data.get('track_name'),
                race_data.get('track_folder'),
                race_data.get('aiw_file'),
                race_data.get('qual_ratio'),
                race_data.get('race_ratio'),
                race_data.get('user_name'),
                race_data.get('user_vehicle'),
                race_data.get('user_best_lap'),
                race_data.get('user_best_lap_sec', 0.0),
                race_data.get('user_qualifying'),
                race_data.get('user_qualifying_sec', 0.0),
                fingerprint
            ))
            
            for ai in race_data.get('ai_results', []):
                cursor.execute("""
                    INSERT INTO ai_results (
                        race_id, slot, driver_name, vehicle, team,
                        qual_time, qual_time_sec, best_lap, best_lap_sec,
                        race_time, race_time_sec, laps
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    race_id,
                    ai.get('slot', 0),
                    ai.get('driver_name'),
                    ai.get('vehicle'),
                    ai.get('team'),
                    ai.get('qual_time'),
                    ai.get('qual_time_sec'),
                    ai.get('best_lap'),
                    ai.get('best_lap_sec'),
                    ai.get('race_time'),
                    ai.get('race_time_sec'),
                    ai.get('laps')
                ))
            
            conn.commit()
            return race_id
            
        except Exception as e:
            logger.error("Error saving race session: %s", e)
            conn.rollback()
            return None
        finally:
            conn.close()
            lock.release()
    
    def add_data_point(
        self, 
        track: str, 
        vehicle_class: str, 
        ratio: float, 
        lap_time: float, 
        session_type: str,
        vehicle_name: Optional[str] = None,
        ai_level: Optional[float] = None,
    ) -> bool:
        """Add a new data point to the database"""
        try:
            conn = connect_database(self.db_path)
            cursor = conn.cursor()
            with get_database_lock(self.db_path):
                cursor.execute("""
                    INSERT INTO data_points
                        (track, vehicle_class, vehicle_name, ratio, lap_time, session_type, ai_level)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (track, vehicle_class, vehicle_name, float(ratio), float(lap_time),
                      session_type, ai_level))
                conn.commit()
            conn.close()
            return True
        except Exception as e:
            print(f"Error adding data point: {e}")
            return False

    def add_data_points_batch(self, points: List[Tuple]) -> int:
        """Add multiple data points in batch"""
        if not points:
            return 0
        
        conn = connect_database(self.db_path)
        cursor = conn.cursor()
        
        added = 0
        with get_database_lock(self.db_path):
            for point in points:
                try:
                    track, vehicle_class, ratio, lap_time, session_type = point[:5]
                    vehicle_name = point[5] if len(point) > 5 else None
                    ai_level = point[6] if len(point) > 6 else None
                    cursor.execute("""
                        INSERT INTO data_points
                            (track, vehicle_class, vehicle_name, ratio, lap_time, session_type, ai_level)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                    """, (track, vehicle_class, vehicle_name, ratio, lap_time, session_type, ai_level))
                    added += 1
                except Exception as e:
                    logger.error("Error adding point: %s", e)
        
            conn.commit()
        conn.close()
        return added
    
    def get_race_sessions(self, track_name: str = None, limit: int = 50) -> List[Dict]:
        """Get race sessions, optionally filtered by track"""
        conn = connect_database(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        if track_name:
            cursor.execute("""
                SELECT * FROM race_sessions 
                WHERE track_name = ? 
                ORDER BY timestamp DESC LIMIT ?
            """, (track_name, limit))
        else:
            cursor.execute("SELECT * FROM race_sessions ORDER BY timestamp DESC LIMIT ?", (limit,))
        
        sessions = [dict(row) for row in cursor.fetchall()]
        conn.close()
        return sessions
    
    def get_ai_results_for_race(self, race_id: str) -> List[Dict]:
        """Get ALL AI results for a specific race"""
        conn = connect_database(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        cursor.execute("SELECT * FROM ai_results WHERE race_id = ? ORDER BY slot", (race_id,))
        results = [dict(row) for row in cursor.fetchall()]
        conn.close()
        return results
    
    def get_all_ai_times_for_track(self, track_name: str, session_type: str = "race") -> List[Tuple[float, float]]:
        """Get all AI times for a specific track"""
        conn = connect_database(self.db_path)
        cursor = conn.cursor()
        
        if session_type == "qual":
            query = """
                SELECT rs.qual_ratio, ar.qual_time_sec
                FROM race_sessions rs
                JOIN ai_results ar ON rs.race_id = ar.race_id
                WHERE rs.track_name = ? AND ar.qual_time_sec IS NOT NULL AND ar.qual_time_sec > 0
                ORDER BY rs.timestamp
            """
        else:
            query = """
                SELECT rs.race_ratio, ar.best_lap_sec
                FROM race_sessions rs
                JOIN ai_results ar ON rs.race_id = ar.race_id
                WHERE rs.track_name = ? AND ar.best_lap_sec IS NOT NULL AND ar.best_lap_sec > 0
                ORDER BY rs.timestamp
            """
        
        cursor.execute(query, (track_name,))
        results = [(row[0], row[1]) for row in cursor.fetchall() if row[0] is not None and row[1] > 0]
        conn.close()
        return results

    def get_ai_target_sample_counts(
        self, track_name: str, session_type: str
    ) -> Tuple[int, int]:
        """Return valid AI lap count and race count for target-band readiness."""
        conn = connect_database(self.db_path)
        if session_type == "qual":
            time_column = "ar.qual_time_sec"
        else:
            time_column = "ar.best_lap_sec"
        row = conn.execute(f"""
            SELECT COUNT({time_column}), COUNT(DISTINCT rs.race_id)
            FROM race_sessions rs
            JOIN ai_results ar ON rs.race_id = ar.race_id
            WHERE rs.track_name = ? AND {time_column} IS NOT NULL AND {time_column} > 0
        """, (track_name,)).fetchone()
        conn.close()
        return int(row[0] or 0), int(row[1] or 0)
    
    def get_formula(self, track: str, vehicle_class: str, session_type: str) -> Optional[Tuple[float, float]]:
        """Get formula parameters for a track, vehicle class, and session type"""
        conn = connect_database(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT a, b FROM formulas 
            WHERE track = ? AND vehicle_class = ? AND session_type = ?
        """, (track, vehicle_class, session_type))
        
        row = cursor.fetchone()
        conn.close()
        
        if row:
            return (row[0], row[1])
        return None


class DataImporter:
    """Handles importing data from legacy databases and CSV files"""
    
    def __init__(self, target_db: CurveDatabase):
        self.target_db = target_db
    
    def import_from_main_db(self, old_db_path: str = "live_ai_tuner.db") -> int:
        """Import data points from live_ai_tuner.db"""
        if not Path(old_db_path).exists():
            return 0
        
        conn = sqlite3.connect(old_db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        cursor.execute("SELECT track_name, ratio, midpoint FROM curve_points")
        rows = cursor.fetchall()
        conn.close()
        
        if not rows:
            return 0
        
        imported = 0
        for row in rows:
            track = row["track_name"]
            ratio = row["ratio"]
            lap_time = row["midpoint"]
            
            existing = self.target_db.get_data_points([track], ["Unknown"], True, True, True)
            exists = any(abs(r - ratio) < 0.001 and abs(t - lap_time) < 0.01 for r, t, _ in existing)
            
            if not exists:
                if self.target_db.add_data_point(track, "Unknown", ratio, lap_time, "unknown"):
                    imported += 1
        
        return imported
    
    def import_from_track_db(self, old_db_path: str = "track_formulas.db") -> int:
        """Import data points from track_formulas.db"""
        if not Path(old_db_path).exists():
            return 0
        
        conn = sqlite3.connect(old_db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT track_name, car_class, ratio, midpoint, ratio_type 
            FROM track_data_points
        """)
        rows = cursor.fetchall()
        conn.close()
        
        if not rows:
            return 0
        
        imported = 0
        for row in rows:
            track = row["track_name"]
            vehicle_class = row["car_class"] if row["car_class"] else "Unknown"
            ratio = row["ratio"]
            lap_time = row["midpoint"]
            session_type = row["ratio_type"] if row["ratio_type"] else "unknown"
            
            if session_type == 'qual':
                session_type = 'qual'
            elif session_type == 'race':
                session_type = 'race'
            else:
                session_type = 'unknown'
            
            existing = self.target_db.get_data_points([track], [vehicle_class], True, True, True)
            exists = any(abs(r - ratio) < 0.001 and abs(t - lap_time) < 0.01 for r, t, _ in existing)
            
            if not exists:
                if self.target_db.add_data_point(track, vehicle_class, ratio, lap_time, session_type):
                    imported += 1
        
        return imported
    
    def import_from_csv(self, csv_path: str = "historic.csv") -> int:
        """Import data points from historic.csv"""
        if not Path(csv_path).exists():
            return 0
        
        import csv
        
        imported = 0
        try:
            with open(csv_path, 'r', encoding='utf-8') as f:
                reader = csv.DictReader(f, delimiter=';')
                
                for row in reader:
                    track = row.get('Track Name', '')
                    if not track:
                        continue
                    
                    vehicle_class = row.get('User Vehicle', 'Unknown')
                    if not vehicle_class or vehicle_class == '0':
                        vehicle_class = row.get('Car', 'Unknown')
                    
                    try:
                        qual_ratio = float(row.get('Current QualRatio', '0'))
                        qual_best = float(row.get('Qual AI Best (s)', '0'))
                        qual_worst = float(row.get('Qual AI Worst (s)', '0'))
                        
                        if qual_ratio > 0 and qual_best > 0 and qual_worst > 0:
                            midpoint = (qual_best + qual_worst) / 2
                            
                            existing = self.target_db.get_data_points([track], [vehicle_class], True, True, True)
                            exists = any(abs(r - qual_ratio) < 0.001 and abs(t - midpoint) < 0.01 for r, t, _ in existing)
                            
                            if not exists:
                                if self.target_db.add_data_point(track, vehicle_class, qual_ratio, midpoint, "qual"):
                                    imported += 1
                    except (ValueError, KeyError):
                        pass
                    
                    try:
                        race_ratio = float(row.get('Current RaceRatio', '0'))
                        race_best = float(row.get('Race AI Best (s)', '0'))
                        race_worst = float(row.get('Race AI Worst (s)', '0'))
                        
                        if race_ratio > 0 and race_best > 0 and race_worst > 0:
                            midpoint = (race_best + race_worst) / 2
                            
                            existing = self.target_db.get_data_points([track], [vehicle_class], True, True, True)
                            exists = any(abs(r - race_ratio) < 0.001 and abs(t - midpoint) < 0.01 for r, t, _ in existing)
                            
                            if not exists:
                                if self.target_db.add_data_point(track, vehicle_class, race_ratio, midpoint, "race"):
                                    imported += 1
                    except (ValueError, KeyError):
                        pass
                        
        except Exception as e:
            print(f"Error reading CSV: {e}")
        
        return imported


def run_importer(db_path: str = "ai_data.db"):
    """Run the importer to migrate existing data"""
    print("\n" + "=" * 60)
    print("DATA IMPORTER - Migrate to Simple SQLite Structure")
    print("=" * 60)
    
    db = CurveDatabase(db_path)
    importer = DataImporter(db)
    
    total = 0
    
    print("\nImporting from live_ai_tuner.db...")
    total += importer.import_from_main_db()
    
    print("\nImporting from track_formulas.db...")
    total += importer.import_from_track_db()
    
    print("\nImporting from historic.csv...")
    total += importer.import_from_csv()
    
    if total > 0:
        stats = db.get_stats()
        print("\n" + "=" * 50)
        print("IMPORT SUMMARY")
        print("=" * 50)
        print(f"Total data points: {stats['total_points']}")
        print(f"Unique tracks: {stats['total_tracks']}")
        print(f"Unique vehicle classes: {stats['total_vehicle_classes']}")
        print(f"Total races: {stats['total_races']}")
        print(f"Total AI results: {stats['total_ai_results']}")
        print(f"Total formulas: {stats['total_formulas']}")
        print("\nBy session type:")
        for session_type, count in stats['by_type'].items():
            print(f"  {session_type}: {count}")
        print("=" * 50)
        print(f"\nSuccessfully imported {total} total data points to {db_path}")
    else:
        print("\nNo data was imported.")
    
    return total


if __name__ == "__main__":
    run_importer()
