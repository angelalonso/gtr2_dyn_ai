#!/usr/bin/env python3
"""
Dynamic AI - Formula Visualizer (Standalone)
Shows curve graphs and formula management
Runs its own pre-run checks before starting
"""

import sys
import logging
import sqlite3
import argparse
from pathlib import Path

from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QFrame, QMessageBox, QListWidget, QListWidgetItem,
    QAbstractItemView, QDialog, QDialogButtonBox, QLineEdit, QScrollArea
)
from PyQt5.QtCore import Qt, QFileSystemWatcher, QTimer, pyqtSignal
from PyQt5.QtGui import QScreen, QColor, QBrush

from core_database import CurveDatabase
from core_config import (
    get_db_path, get_config_with_defaults, create_default_config_if_missing,
    get_base_path, get_ratio_limits, get_plr_ai_level
)
from core_autopilot import get_vehicle_class, load_vehicle_classes, AutopilotManager
from core_math import DEFAULT_A_VALUE, fit_hyperbolic, ratio_from_time, clamp_ratio, get_formula_string, calculate_b_from_point
from core_aiw_utils import update_aiw_ratio, find_aiw_file_by_track, ensure_aiw_has_ratios
from core_user_laptimes import UserLapTimesManager
from core_track_scanner import find_aiw_file_for_track, get_available_tracks, get_tracks_with_data
from core_track_utils import get_track_display_name
from gui_curve_graph import CurveGraphWidget
from gui_session_panel import SessionPanel
from gui_common import setup_dark_theme
from core_common import get_data_file_path


logger = logging.getLogger(__name__)


class TrackClassSelector(QWidget):
    """Widget for selecting track and vehicle class"""
    
    selection_changed = pyqtSignal(str, str)
    
    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.all_tracks = []
        self.all_classes_for_track = {}
        self.class_quality_for_track = {}
        self.track_display_names = {}
        self.tracks_with_data = set()
        self.current_track = ""
        self.current_class = ""
        self.base_path = get_base_path()
        
        self.setup_ui()
        
    def setup_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(15)
        
        track_group = QFrame()
        track_group.setStyleSheet("background-color: #2b2b2b; border-radius: 5px; padding: 8px;")
        track_layout = QHBoxLayout(track_group)
        track_layout.setContentsMargins(10, 5, 10, 5)
        
        track_layout.addWidget(QLabel("Track:"))
        self.track_label = QLabel("- Select Track -")
        self.track_label.setStyleSheet("color: #FFA500; font-weight: bold;")
        track_layout.addWidget(self.track_label)
        
        self.select_track_btn = QPushButton("Change")
        self.select_track_btn.setFixedWidth(70)
        self.select_track_btn.setStyleSheet("background-color: #2196F3;")
        self.select_track_btn.clicked.connect(self.select_track)
        track_layout.addWidget(self.select_track_btn)
        
        layout.addWidget(track_group)
        
        class_group = QFrame()
        class_group.setStyleSheet("background-color: #2b2b2b; border-radius: 5px; padding: 8px;")
        class_layout = QHBoxLayout(class_group)
        class_layout.setContentsMargins(10, 5, 10, 5)
        
        class_layout.addWidget(QLabel("Car Class:"))
        self.class_label = QLabel("- Select Class -")
        self.class_label.setStyleSheet("color: #FF6600; font-weight: bold;")
        class_layout.addWidget(self.class_label)
        
        self.select_class_btn = QPushButton("Change")
        self.select_class_btn.setFixedWidth(70)
        self.select_class_btn.setStyleSheet("background-color: #2196F3;")
        self.select_class_btn.clicked.connect(self.select_class)
        class_layout.addWidget(self.select_class_btn)
        
        layout.addWidget(class_group)
        layout.addStretch()
        
        self.refresh_btn = QPushButton("Refresh Data")
        self.refresh_btn.setStyleSheet("background-color: #4CAF50;")
        self.refresh_btn.clicked.connect(self.refresh_data)
        layout.addWidget(self.refresh_btn)
    
    def load_data(self):
        """Load available tracks and classes from database and filesystem"""
        if not self.db.database_exists():
            self.all_tracks = get_available_tracks(self.base_path, None)
        else:
            self.all_tracks = get_available_tracks(self.base_path, self.db.db_path)

        self.tracks_with_data = get_tracks_with_data(
            self.db.db_path if self.db.database_exists() else None
        )
        self.track_display_names = {
            track: get_track_display_name(track, self.base_path) for track in self.all_tracks
        }

        class_mapping = load_vehicle_classes()
        mapping_classes = set(class_mapping.keys())

        if self.db.database_exists():
            conn = sqlite3.connect(self.db.db_path)
            cursor = conn.cursor()

            for track in self.all_tracks:
                cursor.execute("""
                    SELECT DISTINCT vehicle_class FROM data_points
                    WHERE track = ? AND vehicle_class IS NOT NULL
                """, (track,))
                all_vehicles = [row[0] for row in cursor.fetchall()]

                try:
                    cursor.execute("""
                        SELECT DISTINCT vehicle_class FROM formulas
                        WHERE track = ? AND vehicle_class IS NOT NULL
                    """, (track,))
                    formula_vehicles = [row[0] for row in cursor.fetchall()]
                    all_vehicles.extend([v for v in formula_vehicles if v not in all_vehicles])
                except sqlite3.OperationalError:
                    pass

                class_set = set(all_vehicles) | mapping_classes
                self.all_classes_for_track[track] = sorted(class_set)
                self.class_quality_for_track[track] = {
                    vehicle_class: self.db.get_data_quality(track, vehicle_class)
                    for vehicle_class in class_set
                }

            conn.close()
        else:
            for track in self.all_tracks:
                self.all_classes_for_track[track] = sorted(mapping_classes)
                self.class_quality_for_track[track] = {
                    vehicle_class: {"score": 0.0, "total_points": 0, "distinct_ratios": 0}
                    for vehicle_class in mapping_classes
                }

        if self.all_tracks and not self.current_track:
            self.current_track = (sorted(self.tracks_with_data)[0]
                                  if self.tracks_with_data else self.all_tracks[0])
            self.track_label.setText(self._display_name(self.current_track))
            self._update_classes_for_track()

    def _display_name(self, track: str) -> str:
        return self.track_display_names.get(track, track) or track

    def _display_track(self, track: str) -> str:
        display = self._display_name(track)
        if display and display != track:
            return f"{display}  ({track})"
        return display or track

    def _update_classes_for_track(self):
        """Update the available classes for the current track"""
        if self.current_track in self.all_classes_for_track:
            track_classes = self.all_classes_for_track[self.current_track]
            if track_classes:
                if self.current_class not in track_classes:
                    quality = self.class_quality_for_track.get(self.current_track, {})
                    with_data = [
                        cls for cls in track_classes
                        if int(quality.get(cls, {}).get("total_points", 0)) > 0
                    ]
                    self.current_class = (with_data or track_classes)[0]
                self.class_label.setText(self.current_class)
            else:
                self.current_class = ""
                self.class_label.setText("- No Classes -")
    
    def select_track(self):
        """Open dialog to select a track"""
        if not self.all_tracks:
            QMessageBox.warning(self, "No Tracks", "No tracks available in database.")
            return
        
        dialog = QDialog(self)
        dialog.setWindowTitle("Select Track")
        dialog.setModal(True)
        dialog.setMinimumWidth(450)
        
        layout = QVBoxLayout(dialog)
        
        search_label = QLabel("Search:")
        layout.addWidget(search_label)
        
        search_edit = QLineEdit()
        search_edit.setPlaceholderText("Type to filter tracks...")
        layout.addWidget(search_edit)
        
        list_widget = QListWidget()
        list_widget.setSelectionMode(QAbstractItemView.SingleSelection)
        layout.addWidget(list_widget)

        def populate(filter_text: str = ""):
            list_widget.clear()
            needle = filter_text.lower()
            for track in self.all_tracks:
                display = self._display_track(track)
                if needle and needle not in track.lower() and needle not in display.lower():
                    continue
                item = QListWidgetItem(track)
                item.setData(Qt.UserRole, track)
                item.setForeground(QBrush(QColor(
                    "#4CAF50" if track in self.tracks_with_data else "#888888"
                )))
                list_widget.addItem(item)
            for i in range(list_widget.count()):
                item = list_widget.item(i)
                if item.data(Qt.UserRole) == self.current_track:
                    list_widget.setCurrentItem(item)
                    break

        populate()
        search_edit.textChanged.connect(populate)
        
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        
        if dialog.exec_() == QDialog.Accepted and list_widget.currentItem():
            selected = list_widget.currentItem().data(Qt.UserRole)
            if selected and selected != self.current_track:
                self.current_track = selected
                self.track_label.setText(self._display_name(selected))
                self._update_classes_for_track()
                self.selection_changed.emit(self.current_track, self.current_class)
    
    def select_class(self):
        """Open dialog to select a vehicle class"""
        if self.current_track not in self.all_classes_for_track:
            QMessageBox.warning(self, "No Classes", "No vehicle classes available for this track.")
            return
        
        track_classes = self.all_classes_for_track[self.current_track]
        if not track_classes:
            QMessageBox.warning(self, "No Classes", "No vehicle classes available for this track.")
            return
        
        dialog = QDialog(self)
        dialog.setWindowTitle("Select Vehicle Class")
        dialog.setModal(True)
        dialog.setMinimumWidth(450)
        
        layout = QVBoxLayout(dialog)
        
        label = QLabel("Select a vehicle class to display:")
        layout.addWidget(label)

        search_edit = QLineEdit()
        search_edit.setPlaceholderText("Type to filter classes...")
        layout.addWidget(search_edit)
        
        list_widget = QListWidget()
        list_widget.setSelectionMode(QAbstractItemView.SingleSelection)
        layout.addWidget(list_widget)

        def populate(filter_text: str = ""):
            list_widget.clear()
            needle = filter_text.lower()
            for cls in track_classes:
                if needle and needle not in cls.lower():
                    continue
                quality = self.class_quality_for_track.get(self.current_track, {}).get(cls, {})
                score = quality.get("score", 0.0)
                item = QListWidgetItem(f"{cls}  [Data {score:.1f}/10]")
                item.setData(Qt.UserRole, cls)
                item.setForeground(QBrush(QColor(
                    "#4CAF50" if score > 0.0 else "#888888"
                )))
                list_widget.addItem(item)
            for i in range(list_widget.count()):
                item = list_widget.item(i)
                if item.data(Qt.UserRole) == self.current_class:
                    list_widget.setCurrentItem(item)
                    break

        populate()
        search_edit.textChanged.connect(populate)
        
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        
        if dialog.exec_() == QDialog.Accepted and list_widget.currentItem():
            selected = list_widget.currentItem().data(Qt.UserRole)
            if selected != self.current_class:
                self.current_class = selected
                self.class_label.setText(selected)
                self.selection_changed.emit(self.current_track, self.current_class)
    
    def refresh_data(self):
        """Refresh the track and class lists"""
        self.load_data()
        self.selection_changed.emit(self.current_track, self.current_class)
    
    def get_current_track(self) -> str:
        return self.current_track
    
    def get_current_class(self) -> str:
        return self.current_class


class FormulaVisualizer(QMainWindow):
    """Standalone Formula Visualizer window with real-time data"""

    def __init__(self, config_file: str = "cfg.yml",
                 initial_track: str = "", initial_vehicle_class: str = ""):
        super().__init__()
        self.config_file = config_file
        self.config = get_config_with_defaults(config_file)
        self.db_path = get_db_path(config_file)
        self.db = CurveDatabase(self.db_path)
        self.base_path = get_base_path(config_file)
        self.min_ratio, self.max_ratio = get_ratio_limits(config_file)
        
        vehicle_classes_path = get_data_file_path("vehicle_classes.json")
        self.class_mapping = load_vehicle_classes(vehicle_classes_path)
        
        self.autopilot_manager = AutopilotManager(self.db)
        self.autopilot_manager.set_ratio_limits(self.min_ratio, self.max_ratio)
        
        from core_config import get_nr_last_user_laptimes
        max_laptimes = get_nr_last_user_laptimes(config_file)
        self.user_laptimes_manager = UserLapTimesManager(self.db_path, max_laptimes)
        self.autopilot_manager.set_user_laptimes_manager(self.user_laptimes_manager)
        
        self.current_track = ""
        self.current_vehicle_class = ""
        self.current_ai_level = get_plr_ai_level(config_file)
        
        self.qual_a = DEFAULT_A_VALUE
        self.qual_b = 70.0
        self.race_a = DEFAULT_A_VALUE
        self.race_b = 70.0
        self.qual_is_default = True
        self.race_is_default = True
        
        self.user_qual_time = None
        self.user_race_time = None
        self.median_qual_time = None
        self.median_race_time = None
        self.last_qual_ratio = None
        self.last_race_ratio = None
        
        self.qual_best_ai = None
        self.qual_worst_ai = None
        self.race_best_ai = None
        self.race_worst_ai = None
        
        self.user_qual_history = []
        self.user_race_history = []
        
        # Flag to prevent recursive reloads
        self._is_loading = False
        self._pending_refresh = False

        screen = QApplication.primaryScreen()
        if screen:
            screen_geometry = screen.availableGeometry()
            screen_width = screen_geometry.width()
            screen_height = screen_geometry.height()
        else:
            screen_width = 1920
            screen_height = 1080
        
        if screen_width >= 1920 and screen_height >= 1080:
            window_width = 1400
            window_height = 1000
        elif screen_width >= 1366:
            window_width = 1200
            window_height = 900
        else:
            window_width = 1000
            window_height = 700
        
        x = (screen_width - window_width) // 2
        y = (screen_height - window_height) // 2
        
        self.setWindowTitle("Dynamic AI - Formula Visualizer")
        self.setGeometry(x, y, window_width, window_height)
        self.setMinimumWidth(1000)
        self.setMinimumHeight(800)

        self.setup_ui()
        self.setup_db_watcher()
        
        self.qual_panel.lock_toggled.connect(self.on_lock_toggled)
        self.race_panel.lock_toggled.connect(self.on_lock_toggled)
        
        self.curve_graph.points_deleted.connect(self.on_points_deleted)
        
        self.selector.load_data()
        if initial_track in self.selector.all_tracks:
            self.selector.current_track = initial_track
            self.selector.track_label.setText(self.selector._display_name(initial_track))
            self.selector._update_classes_for_track()
            self.current_track = initial_track
            if initial_vehicle_class in self.selector.all_classes_for_track.get(initial_track, []):
                self.selector.current_class = initial_vehicle_class
                self.selector.class_label.setText(initial_vehicle_class)
                self.current_vehicle_class = initial_vehicle_class
        QTimer.singleShot(100, self._emit_initial_selection)

    def _emit_initial_selection(self):
        if not self.current_track:
            self.current_track = self.selector.get_current_track()
        if not self.current_vehicle_class:
            self.current_vehicle_class = self.selector.get_current_class()
        if self.current_track and self.current_vehicle_class:
            self.on_selection_changed(self.current_track, self.current_vehicle_class)

    # ------------------------------------------------------------------
    # Database file watcher
    # ------------------------------------------------------------------

    def setup_db_watcher(self):
        """Watch the SQLite database file for changes made by other processes."""
        self._watcher = QFileSystemWatcher(self)
        if Path(self.db_path).exists():
            self._watcher.addPath(self.db_path)
            logger.debug(f"Watching database: {self.db_path}")
        
        self._watcher.fileChanged.connect(self._on_db_file_changed)
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(500)
        self._refresh_timer.timeout.connect(self._do_full_refresh)

    def _on_db_file_changed(self, path: str):
        """Handle database file change - only reload if not in the middle of our own update"""
        if self._is_loading:
            logger.debug("Ignoring db change during our own update")
            return
        
        if path not in self._watcher.files() and Path(path).exists():
            self._watcher.addPath(path)
        
        self._refresh_timer.start()

    def _do_full_refresh(self):
        """Full refresh from database - only if not in loading state"""
        if self._is_loading:
            self._pending_refresh = True
            return
        
        if self.current_track and self.current_vehicle_class:
            logger.debug("Database change detected - refreshing visualizer")
            self._is_loading = True
            try:
                self.load_current_data()
                self.update_all_display()
                if self.curve_graph:
                    self.curve_graph.load_data()
                    self.curve_graph.full_refresh()
            finally:
                self._is_loading = False
                
                if self._pending_refresh:
                    self._pending_refresh = False
                    QTimer.singleShot(100, self._do_full_refresh)

    # ------------------------------------------------------------------
    # Data loading
    # ------------------------------------------------------------------

    def load_current_data(self):
        """Load the current data from the database based on selected track/class"""
        if self._is_loading:
            return
        
        if not self.current_track or not self.current_vehicle_class:
            return
        
        self._is_loading = True
        
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            try:
                cursor.execute("PRAGMA table_info(formulas)")
                formula_columns = [col[1] for col in cursor.fetchall()]
            except sqlite3.OperationalError:
                formula_columns = []
            
            qual_formula = self._get_formula_direct(cursor, self.current_track, self.current_vehicle_class, "qual", formula_columns)
            if qual_formula:
                if not self.qual_panel.formula_modified:
                    self.qual_a = qual_formula[0]
                    self.qual_b = qual_formula[1]
                    self.qual_is_default = False
            else:
                if not self.qual_panel.formula_modified:
                    self.qual_a = DEFAULT_A_VALUE
                    self.qual_b = 70.0
                    self.qual_is_default = True
            
            race_formula = self._get_formula_direct(cursor, self.current_track, self.current_vehicle_class, "race", formula_columns)
            if race_formula:
                if not self.race_panel.formula_modified:
                    self.race_a = race_formula[0]
                    self.race_b = race_formula[1]
                    self.race_is_default = False
            else:
                if not self.race_panel.formula_modified:
                    self.race_a = DEFAULT_A_VALUE
                    self.race_b = 70.0
                    self.race_is_default = True
            
            cursor.execute("""
                SELECT lap_time, ratio FROM user_laptimes 
                WHERE track = ? AND vehicle_class = ? AND session_type = 'qual'
                ORDER BY timestamp DESC LIMIT 1
            """, (self.current_track, self.current_vehicle_class))
            qual_row = cursor.fetchone()
            if qual_row:
                self.user_qual_time = qual_row[0]
                self.last_qual_ratio = qual_row[1]
            else:
                self.user_qual_time = None
                self.last_qual_ratio = None
            
            cursor.execute("""
                SELECT lap_time, ratio FROM user_laptimes 
                WHERE track = ? AND vehicle_class = ? AND session_type = 'race'
                ORDER BY timestamp DESC LIMIT 1
            """, (self.current_track, self.current_vehicle_class))
            race_row = cursor.fetchone()
            if race_row:
                self.user_race_time = race_row[0]
                self.last_race_ratio = race_row[1]
            else:
                self.user_race_time = None
                self.last_race_ratio = None
            
            cursor.execute("""
                SELECT lap_time, ratio FROM user_laptimes 
                WHERE track = ? AND vehicle_class = ? AND session_type = 'qual'
                ORDER BY timestamp ASC
            """, (self.current_track, self.current_vehicle_class))
            self.user_qual_history = cursor.fetchall()
            
            cursor.execute("""
                SELECT lap_time, ratio FROM user_laptimes 
                WHERE track = ? AND vehicle_class = ? AND session_type = 'race'
                ORDER BY timestamp ASC
            """, (self.current_track, self.current_vehicle_class))
            self.user_race_history = cursor.fetchall()
            
            cursor.execute("""
                SELECT lap_time FROM user_laptimes 
                WHERE track = ? AND vehicle_class = ? AND session_type = 'qual'
            """, (self.current_track, self.current_vehicle_class))
            qual_times = [row[0] for row in cursor.fetchall()]
            self.median_qual_time = self._calculate_median(qual_times) if qual_times else None
            
            cursor.execute("""
                SELECT lap_time FROM user_laptimes 
                WHERE track = ? AND vehicle_class = ? AND session_type = 'race'
            """, (self.current_track, self.current_vehicle_class))
            race_times = [row[0] for row in cursor.fetchall()]
            self.median_race_time = self._calculate_median(race_times) if race_times else None
            
            self.qual_best_ai, self.qual_worst_ai = self._get_ai_times_for_track(self.current_track, "qual", self.current_vehicle_class)
            self.race_best_ai, self.race_worst_ai = self._get_ai_times_for_track(self.current_track, "race", self.current_vehicle_class)
            
            conn.close()
        finally:
            self._is_loading = False

    def _get_formula_direct(self, cursor, track: str, vehicle_class: str, session_type: str, formula_columns: list):
        if 'updated_at' in formula_columns:
            order_by = "ORDER BY updated_at DESC"
        else:
            order_by = "ORDER BY rowid DESC"
        
        query = f"""
            SELECT a, b FROM formulas 
            WHERE track = ? AND vehicle_class = ? AND session_type = ?
            {order_by}
            LIMIT 1
        """
        
        try:
            cursor.execute(query, (track, vehicle_class, session_type))
            row = cursor.fetchone()
            if row:
                return row
        except sqlite3.OperationalError:
            pass
        
        return None

    def _get_ai_times_for_track(self, track: str, session_type: str, vehicle_class: str):
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute("PRAGMA table_info(ai_results)")
        columns = [col[1] for col in cursor.fetchall()]
        
        if 'vehicle_class' in columns:
            if session_type == "qual":
                cursor.execute("""
                    SELECT MIN(ar.qual_time_sec), MAX(ar.qual_time_sec) FROM ai_results ar
                    JOIN race_sessions rs ON ar.race_id = rs.race_id
                    WHERE rs.track_name = ? AND ar.vehicle_class = ? AND ar.qual_time_sec > 0
                """, (track, vehicle_class))
            else:
                cursor.execute("""
                    SELECT MIN(ar.best_lap_sec), MAX(ar.best_lap_sec) FROM ai_results ar
                    JOIN race_sessions rs ON ar.race_id = rs.race_id
                    WHERE rs.track_name = ? AND ar.vehicle_class = ? AND ar.best_lap_sec > 0
                """, (track, vehicle_class))
        else:
            if session_type == "qual":
                cursor.execute("""
                    SELECT MIN(ar.qual_time_sec), MAX(ar.qual_time_sec) FROM ai_results ar
                    JOIN race_sessions rs ON ar.race_id = rs.race_id
                    WHERE rs.track_name = ? AND ar.qual_time_sec > 0
                """, (track,))
            else:
                cursor.execute("""
                    SELECT MIN(ar.best_lap_sec), MAX(ar.best_lap_sec) FROM ai_results ar
                    JOIN race_sessions rs ON ar.race_id = rs.race_id
                    WHERE rs.track_name = ? AND ar.best_lap_sec > 0
                """, (track,))
        
        row = cursor.fetchone()
        conn.close()
        return (row[0], row[1]) if row[0] is not None else (None, None)

    def _calculate_median(self, values):
        if not values:
            return None
        values.sort()
        n = len(values)
        if n % 2 == 0:
            return (values[n//2 - 1] + values[n//2]) / 2
        return values[n//2]

    def update_all_display(self):
        """Update all display elements with current data"""
        if self._is_loading:
            return
        
        if not self.current_track or not self.current_vehicle_class:
            return
        
        if hasattr(self, 'qual_panel'):
            self.qual_panel.set_current_track_class(self.current_track, self.current_vehicle_class)
            self.race_panel.set_current_track_class(self.current_track, self.current_vehicle_class)
        
        if hasattr(self, 'qual_panel'):
            self.qual_panel.set_formula_is_default(self.qual_is_default)
            self.qual_panel.update_formula(self.qual_a, self.qual_b)
            self.qual_panel.update_user_time(self.user_qual_time)
            self.qual_panel.update_median_time(self.median_qual_time)
            self.qual_panel.update_ratio(self.last_qual_ratio)
            self.qual_panel.update_current_ratio(self.last_qual_ratio)
        
        if hasattr(self, 'race_panel'):
            self.race_panel.set_formula_is_default(self.race_is_default)
            self.race_panel.update_formula(self.race_a, self.race_b)
            self.race_panel.update_user_time(self.user_race_time)
            self.race_panel.update_median_time(self.median_race_time)
            self.race_panel.update_ratio(self.last_race_ratio)
            self.race_panel.update_current_ratio(self.last_race_ratio)
        
        if hasattr(self, 'curve_graph') and self.curve_graph:
            self.curve_graph.set_formula_is_default("qual", self.qual_is_default)
            self.curve_graph.set_formula_is_default("race", self.race_is_default)
            self.curve_graph.set_formulas(self.qual_a, self.qual_b, self.race_a, self.race_b)
            self.curve_graph.update_current_info(
                track=self.current_track,
                vehicle=self.current_vehicle_class,
                qual_time=self.user_qual_time,
                race_time=self.user_race_time,
                qual_ratio=self.last_qual_ratio,
                race_ratio=self.last_race_ratio,
                qual_history=self.user_qual_history,
                race_history=self.user_race_history,
                median_qual_time=self.median_qual_time,
                median_race_time=self.median_race_time
            )
            self.curve_graph.update_graph()
        
        self.update_formula_lock_status()
        
        title = f"Dynamic AI - Formula Visualizer - {self.selector._display_name(self.current_track)} - {self.current_vehicle_class}"
        if not self.qual_is_default or not self.race_is_default:
            formulas = []
            if not self.qual_is_default:
                formulas.append(f"Qual: {get_formula_string(self.qual_a, self.qual_b)}")
            if not self.race_is_default:
                formulas.append(f"Race: {get_formula_string(self.race_a, self.race_b)}")
            if formulas:
                title += f" [{' | '.join(formulas)}]"
        self.setWindowTitle(title)

    def on_points_deleted(self, deleted_points):
        logger.info(f"Points deleted: {len(deleted_points)} point(s)")
        self.autopilot_manager.reload_formulas()
        self.load_current_data()
        self.update_all_display()
        if self.curve_graph:
            self.curve_graph.load_data()
            self.curve_graph.full_refresh()

    # ------------------------------------------------------------------
    # Formula locking
    # ------------------------------------------------------------------

    def on_lock_toggled(self, session_type: str, is_locked: bool):
        if not self.current_track or not self.current_vehicle_class:
            if session_type == "qual":
                self.qual_panel.set_locked_status(False)
            else:
                self.race_panel.set_locked_status(False)
            QMessageBox.warning(self, "No Selection", "Please select a track and vehicle class first.")
            return
        
        if is_locked:
            success = self.autopilot_manager.lock_formula(self.current_track, self.current_vehicle_class, session_type, "")
            if not success:
                if session_type == "qual":
                    self.qual_panel.set_locked_status(False)
                else:
                    self.race_panel.set_locked_status(False)
                QMessageBox.warning(self, "Lock Failed", "Could not lock formula. It may not exist yet.")
        else:
            success = self.autopilot_manager.unlock_formula(self.current_track, self.current_vehicle_class, session_type)
            if not success:
                if session_type == "qual":
                    self.qual_panel.set_locked_status(True)
                else:
                    self.race_panel.set_locked_status(True)
                QMessageBox.warning(self, "Unlock Failed", "Could not unlock formula.")
    
    def update_formula_lock_status(self):
        if not self.current_track or not self.current_vehicle_class:
            return
        
        qual_locked = self.autopilot_manager.is_formula_locked(self.current_track, self.current_vehicle_class, "qual")
        self.qual_panel.set_locked_status(qual_locked)
        
        race_locked = self.autopilot_manager.is_formula_locked(self.current_track, self.current_vehicle_class, "race")
        self.race_panel.set_locked_status(race_locked)

    # ------------------------------------------------------------------
    # UI setup
    # ------------------------------------------------------------------

    def setup_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        current_level = "--" if self.current_ai_level is None else f"{self.current_ai_level:g}"
        self.ai_level_label = QLabel(f"Current player AI level: {current_level}")
        self.ai_level_label.setStyleSheet("color: #4CAF50; font-weight: bold;")

        selector_layout = QHBoxLayout()
        self.selector = TrackClassSelector(self.db, self)
        self.selector.selection_changed.connect(self.on_selection_changed)
        selector_layout.addWidget(self.selector)
        selector_layout.addWidget(self.ai_level_label)
        layout.addLayout(selector_layout)

        self.curve_graph = CurveGraphWidget(self.db, self)
        self.curve_graph.point_selected.connect(self.on_point_selected)
        layout.addWidget(self.curve_graph, stretch=3)

        middle_layout = QHBoxLayout()
        middle_layout.setSpacing(15)

        qual_scroll = QScrollArea()
        qual_scroll.setWidgetResizable(True)
        qual_scroll.setStyleSheet("QScrollArea { border: none; background-color: transparent; }")
        
        self.qual_panel = SessionPanel("qual", "Qualifying Session", self.db, self)
        self.qual_panel.formula_preview.connect(self.on_qual_formula_preview)
        self.qual_panel.formula_changed.connect(self.on_qual_formula_changed)
        self.qual_panel.show_data_toggled.connect(self.on_show_data_toggled)
        self.qual_panel.calculate_ratio.connect(self.on_calculate_ratio)
        self.qual_panel.auto_fit_requested.connect(self.on_auto_fit)
        self.qual_panel.lap_time_edited.connect(self.on_lap_time_edited)
        qual_scroll.setWidget(self.qual_panel)
        middle_layout.addWidget(qual_scroll)

        race_scroll = QScrollArea()
        race_scroll.setWidgetResizable(True)
        race_scroll.setStyleSheet("QScrollArea { border: none; background-color: transparent; }")
        
        self.race_panel = SessionPanel("race", "Race Session", self.db, self)
        self.race_panel.formula_preview.connect(self.on_race_formula_preview)
        self.race_panel.formula_changed.connect(self.on_race_formula_changed)
        self.race_panel.show_data_toggled.connect(self.on_show_data_toggled)
        self.race_panel.calculate_ratio.connect(self.on_calculate_ratio)
        self.race_panel.auto_fit_requested.connect(self.on_auto_fit)
        self.race_panel.lap_time_edited.connect(self.on_lap_time_edited)
        race_scroll.setWidget(self.race_panel)
        middle_layout.addWidget(race_scroll)

        layout.addLayout(middle_layout, stretch=1)

        info_frame = QFrame()
        info_frame.setStyleSheet("background-color: #2b2b2b; border-radius: 5px; padding: 5px;")
        info_layout = QHBoxLayout(info_frame)
        info_layout.setContentsMargins(10, 5, 10, 5)
        
        info_layout.addWidget(QLabel("Selected Data Point:"))
        self.info_text = QLabel("Click on any data point to see its ratio and lap time. Ctrl+Click to select multiple. Right-click for delete options.")
        self.info_text.setStyleSheet("color: #4CAF50; font-family: monospace;")
        self.info_text.setWordWrap(True)
        info_layout.addWidget(self.info_text, stretch=1)
        
        layout.addWidget(info_frame)

    # ------------------------------------------------------------------
    # Signal handlers
    # ------------------------------------------------------------------

    def on_point_selected(self, track: str, session_type: str, ratio: float, lap_time: float):
        minutes = int(lap_time) // 60
        seconds = lap_time % 60
        self.info_text.setText(
            f"Track: {track} | Session: {session_type} | "
            f"Ratio: {ratio:.6f} | Lap Time: {minutes}:{seconds:06.3f}"
        )

    def on_selection_changed(self, track: str, vehicle_class: str):
        if not track or not vehicle_class:
            return
        
        logger.info(f"Selection changed: track={track}, class={vehicle_class}")
        
        self.current_track = track
        self.current_vehicle_class = vehicle_class
        
        self.qual_panel.set_current_track_class(track, vehicle_class)
        self.race_panel.set_current_track_class(track, vehicle_class)
        self.qual_panel.formula_modified = False
        self.race_panel.formula_modified = False
        
        if self.curve_graph:
            self.curve_graph.current_track = track
            self.curve_graph.selected_classes = [vehicle_class]
            self.curve_graph.user_qual_time = None
            self.curve_graph.user_race_time = None
            self.curve_graph.user_qual_ratio = None
            self.curve_graph.user_race_ratio = None
            self.curve_graph.user_qual_history = []
            self.curve_graph.user_race_history = []
            self.curve_graph.median_qual_time = None
            self.curve_graph.median_race_time = None
            self.curve_graph.median_qual_ratio = None
            self.curve_graph.median_race_ratio = None
        
        self.load_current_data()
        self.update_all_display()
        
        if self.curve_graph:
            self.curve_graph.load_data()
            self.curve_graph.full_refresh()

    def on_qual_formula_preview(self, session_type: str, a: float, b: float):
        """Live preview of formula changes - updates graph only, no save"""
        self.qual_a = a
        self.qual_b = b
        self.qual_is_default = False
        if self.curve_graph:
            self.curve_graph.set_formula_is_default("qual", False)
            self.curve_graph.qual_a = a
            self.curve_graph.qual_b = b
            self.curve_graph.update_graph()

    def on_race_formula_preview(self, session_type: str, a: float, b: float):
        """Live preview of formula changes - updates graph only, no save"""
        self.race_a = a
        self.race_b = b
        self.race_is_default = False
        if self.curve_graph:
            self.curve_graph.set_formula_is_default("race", False)
            self.curve_graph.race_a = a
            self.curve_graph.race_b = b
            self.curve_graph.update_graph()

    def on_qual_formula_changed(self, session_type: str, a: float, b: float):
        """Save formula to database when explicitly accepted"""
        self.qual_a = a
        self.qual_b = b
        self.qual_is_default = False
        if self.curve_graph:
            self.curve_graph.set_formula_is_default("qual", False)
            self.curve_graph.qual_a = a
            self.curve_graph.qual_b = b
            self.curve_graph.update_graph()
        
        if self.current_track and self.current_vehicle_class:
            from core_autopilot import Formula
            formula = Formula(
                track=self.current_track,
                vehicle_class=self.current_vehicle_class,
                a=a,
                b=b,
                session_type="qual",
                confidence=0.7
            )
            if formula.is_valid():
                existing = self.autopilot_manager.formula_manager.get_formula_by_class(
                    self.current_track, self.current_vehicle_class, "qual"
                )
                if existing and existing.is_locked:
                    formula.is_locked = existing.is_locked
                    formula.locked_by_user = existing.locked_by_user
                    formula.lock_reason = existing.lock_reason
                self.autopilot_manager.formula_manager.save_formula(formula)
                logger.info(f"Saved qual formula for {self.current_track}/{self.current_vehicle_class}: {get_formula_string(a, b)}")

    def on_race_formula_changed(self, session_type: str, a: float, b: float):
        """Save formula to database when explicitly accepted"""
        self.race_a = a
        self.race_b = b
        self.race_is_default = False
        if self.curve_graph:
            self.curve_graph.set_formula_is_default("race", False)
            self.curve_graph.race_a = a
            self.curve_graph.race_b = b
            self.curve_graph.update_graph()
        
        if self.current_track and self.current_vehicle_class:
            from core_autopilot import Formula
            formula = Formula(
                track=self.current_track,
                vehicle_class=self.current_vehicle_class,
                a=a,
                b=b,
                session_type="race",
                confidence=0.7
            )
            if formula.is_valid():
                existing = self.autopilot_manager.formula_manager.get_formula_by_class(
                    self.current_track, self.current_vehicle_class, "race"
                )
                if existing and existing.is_locked:
                    formula.is_locked = existing.is_locked
                    formula.locked_by_user = existing.locked_by_user
                    formula.lock_reason = existing.lock_reason
                self.autopilot_manager.formula_manager.save_formula(formula)
                logger.info(f"Saved race formula for {self.current_track}/{self.current_vehicle_class}: {get_formula_string(a, b)}")

    def on_show_data_toggled(self, session_type: str, show: bool):
        if self.curve_graph:
            if session_type == "qual":
                self.curve_graph.set_show_qualifying(show)
            else:
                self.curve_graph.set_show_race(show)

    def on_calculate_ratio(self, session_type: str, user_time: float):
        if not self.current_track:
            QMessageBox.warning(self, "No Track", "No track selected. Please select a track first.")
            return
        
        if not self.current_vehicle_class:
            QMessageBox.warning(self, "No Vehicle Class", "No vehicle class selected. Please select a class first.")
            return
        
        a = self.qual_a if session_type == "qual" else self.race_a
        b = self.qual_b if session_type == "qual" else self.race_b
        
        new_ratio = ratio_from_time(user_time, a, b)
        
        if new_ratio is None:
            QMessageBox.warning(self, "Calculation Error", 
                f"Cannot calculate ratio: T - b = {user_time:.3f} - {b:.2f} = {user_time - b:.3f} (must be positive)")
            return
        
        min_ratio, max_ratio = get_ratio_limits(self.config_file)
        clamped_ratio = clamp_ratio(new_ratio, min_ratio, max_ratio)
        
        if clamped_ratio != new_ratio:
            reply = QMessageBox.question(self, "Ratio Out of Range",
                f"The calculated ratio = {new_ratio:.6f} is outside the allowed range "
                f"({min_ratio} - {max_ratio}).\n\n"
                f"The ratio will be clamped to {clamped_ratio:.6f}.\n\nDo you want to continue?",
                QMessageBox.Yes | QMessageBox.No)
            if reply != QMessageBox.Yes:
                return
            new_ratio = clamped_ratio
        
        logger.info(f"Looking for AIW file for track: {self.current_track}")
        logger.info(f"Base path: {self.base_path}")
        
        # Use find_aiw_file_for_track which handles both canonical and folder names
        aiw_path = find_aiw_file_for_track(self.current_track, self.base_path)
        
        # If not found, try using just the folder name (first part of canonical ID)
        if not aiw_path or not aiw_path.exists():
            folder_name = self.current_track.split('/')[0] if '/' in self.current_track else self.current_track
            logger.info(f"Trying folder name only: {folder_name}")
            aiw_path = find_aiw_file_for_track(folder_name, self.base_path)
        
        if not aiw_path or not aiw_path.exists():
            # Last resort: try recursive search
            logger.info("Trying recursive search for AIW file...")
            locations_dir = self.base_path / "GameData" / "Locations"
            if not locations_dir.exists():
                locations_dir = self.base_path / "GAMEDATA" / "Locations"
            
            if locations_dir.exists():
                for ext in [".AIW", ".aiw"]:
                    for aiw_file in locations_dir.rglob(f"*{ext}"):
                        logger.info(f"Found possible AIW: {aiw_file}")
                        aiw_path = aiw_file
                        break
                    if aiw_path:
                        break
        
        if not aiw_path or not aiw_path.exists():
            QMessageBox.warning(self, "AIW Not Found", 
                f"Could not find AIW file for track: {self.current_track}\n\n"
                f"Base path: {self.base_path}\n\n"
                f"Please ensure the track folder exists in GameData/Locations/")
            return
        
        logger.info(f"Found AIW file: {aiw_path}")
        
        ratio_name = "QualRatio" if session_type == "qual" else "RaceRatio"
        backup_dir = Path(self.db_path).parent / "aiw_backups"
        
        ensure_aiw_has_ratios(aiw_path, backup_dir)
        
        if update_aiw_ratio(aiw_path, ratio_name, new_ratio, backup_dir):
            if self.db.get_favourite_ratio(
                    self.current_track, self.current_vehicle_class, session_type
            ) is not None:
                self.db.set_favourite_ratio(
                    self.current_track, self.current_vehicle_class,
                    session_type, new_ratio
                )
            if session_type == "qual":
                self.last_qual_ratio = new_ratio
                self.qual_panel.update_ratio(new_ratio)
                self.qual_panel.update_current_ratio(new_ratio)
            else:
                self.last_race_ratio = new_ratio
                self.race_panel.update_ratio(new_ratio)
                self.race_panel.update_current_ratio(new_ratio)
            
            self.user_laptimes_manager.add_laptime(
                self.current_track, self.current_vehicle_class, session_type,
                user_time, new_ratio
            )
            
            self.autopilot_manager.formula_manager.update_formula_with_point(
                self.current_track, self.current_vehicle_class, session_type,
                new_ratio, user_time, self.min_ratio, self.max_ratio
            )
            
            self.load_current_data()
            self.update_all_display()
            
            QMessageBox.information(self, "Success", 
                f"{ratio_name} updated to {new_ratio:.6f} in {aiw_path.name}\n\n"
                f"Formula has been updated with this data point.")
        else:
            QMessageBox.critical(self, "Update Failed", 
                f"Failed to update {ratio_name} in the AIW file.")

    def on_auto_fit(self, session_type: str):
        if not self.current_track or not self.current_vehicle_class:
            QMessageBox.warning(self, "No Data", 
                "No track or vehicle class selected. Please select a track and class first.")
            return
        
        is_locked = self.autopilot_manager.is_formula_locked(self.current_track, self.current_vehicle_class, session_type)
        if is_locked:
            QMessageBox.warning(self, "Formula Locked", 
                "This formula is locked. Unlock it first to use Auto-Fit.")
            return
        
        logger.info(f"Auto-fit for {session_type} on {self.current_track}/{self.current_vehicle_class}")
        
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        session_filter = "qual" if session_type == "qual" else "race"
        query = """
            SELECT ratio, lap_time FROM data_points
            WHERE track = ? AND vehicle_class = ? AND session_type = ?
        """
        params = [self.current_track, self.current_vehicle_class, session_filter]
        selected_levels = self.curve_graph.ai_level_filter
        if selected_levels:
            level_clauses = []
            if "unknown" in selected_levels:
                level_clauses.append("ai_level IS NULL")
            numeric_levels = [
                level for level in selected_levels if level != "unknown"
            ]
            if numeric_levels:
                placeholders = ",".join("?" * len(numeric_levels))
                level_clauses.append(f"ai_level IN ({placeholders})")
                params.extend(numeric_levels)
            query += " AND (" + " OR ".join(level_clauses) + ")"
        query += " ORDER BY ratio"
        cursor.execute(query, params)
        
        rows = cursor.fetchall()
        conn.close()
        
        if len(rows) < 2:
            QMessageBox.warning(self, "Insufficient Data", 
                f"Need at least 2 data points to fit a curve.\n\n"
                f"Found {len(rows)} points for {self.current_track}/{self.current_vehicle_class}/{session_type}")
            return
        
        ratios = [row[0] for row in rows]
        times = [row[1] for row in rows]
        
        from core_config import get_outlier_settings
        outlier_config = get_outlier_settings(self.config_file)
        
        optimize_a = len(rows) <= 3
        
        a, b, stats = fit_hyperbolic(
            ratios, times,
            fixed_a=None,
            outlier_method=outlier_config['method'],
            outlier_threshold=outlier_config['threshold'],
            optimize_a=optimize_a,
            min_ratio_limit=self.min_ratio,
            max_ratio_limit=self.max_ratio
        )
        
        if a is not None and b is not None:
            existing = self.autopilot_manager.formula_manager.get_formula_by_class(
                self.current_track, self.current_vehicle_class, session_filter
            )
            is_locked = existing.is_locked if existing else False
            lock_reason = existing.lock_reason if existing else ""
            
            if session_type == "qual":
                self.qual_a = a
                self.qual_b = b
                self.qual_is_default = False
                self.qual_panel.set_formula_is_default(False)
                self.qual_panel.update_formula(a, b)
                self.qual_panel.set_calc_button_modified(False)
                if self.curve_graph:
                    self.curve_graph.set_formula_is_default("qual", False)
            else:
                self.race_a = a
                self.race_b = b
                self.race_is_default = False
                self.race_panel.set_formula_is_default(False)
                self.race_panel.update_formula(a, b)
                self.race_panel.set_calc_button_modified(False)
                if self.curve_graph:
                    self.curve_graph.set_formula_is_default("race", False)
            
            if self.curve_graph:
                self.curve_graph.set_formulas(self.qual_a, self.qual_b, self.race_a, self.race_b)
                self.curve_graph.update_graph()
            
            from core_autopilot import Formula
            formula = Formula(
                track=self.current_track,
                vehicle_class=self.current_vehicle_class,
                a=a,
                b=b,
                session_type=session_filter,
                confidence=0.7,
                data_points_used=stats.points_used,
                avg_error=stats.avg_error,
                max_error=stats.max_error,
                is_locked=is_locked,
                locked_by_user=is_locked,
                lock_reason=lock_reason
            )
            self.autopilot_manager.formula_manager.save_formula(formula)
            
            outlier_msg = ""
            if stats.outliers_removed > 0:
                outlier_msg = f"\nRemoved {stats.outliers_removed} outlier(s)."
            
            opt_msg = ""
            if stats.a_optimized:
                opt_msg = f"\nA was optimized from {stats.original_a:.2f} to {stats.new_a:.2f}."
            
            QMessageBox.information(self, "Auto-Fit Complete", 
                f"Fitted curve for {session_type.upper()} using {stats.points_used} data points.\n\n"
                f"Formula: {get_formula_string(a, b)}\n"
                f"Average error: {stats.avg_error:.3f}s\n"
                f"Max error: {stats.max_error:.3f}s{outlier_msg}{opt_msg}\n\n"
                f"The formula has been saved to the database.")
        else:
            QMessageBox.warning(self, "Fit Failed", 
                f"Could not fit a curve to the {len(rows)} data points.\n\n"
                f"Please ensure you have at least 2 valid data points.")

    def on_lap_time_edited(self, session_type: str, new_time: float):
        if self.current_track and self.current_vehicle_class:
            current_ratio = self.last_qual_ratio if session_type == "qual" else self.last_race_ratio
            if current_ratio is None:
                current_ratio = 1.0
            
            self.user_laptimes_manager.add_laptime(
                self.current_track, self.current_vehicle_class, session_type,
                new_time, current_ratio
            )
            
            self.autopilot_manager.formula_manager.update_formula_with_point(
                self.current_track, self.current_vehicle_class, session_type,
                current_ratio, new_time, self.min_ratio, self.max_ratio
            )
            
            median_time = self.user_laptimes_manager.get_median_laptime_for_combo(
                self.current_track, self.current_vehicle_class, session_type
            )
            if median_time:
                if session_type == "qual":
                    self.median_qual_time = median_time
                    self.qual_panel.update_median_time(median_time)
                else:
                    self.median_race_time = median_time
                    self.race_panel.update_median_time(median_time)
            
            self.load_current_data()
            if self.curve_graph:
                self.curve_graph.update_current_info(
                    track=self.current_track,
                    vehicle=self.current_vehicle_class,
                    qual_time=self.user_qual_time,
                    race_time=self.user_race_time,
                    qual_ratio=self.last_qual_ratio,
                    race_ratio=self.last_race_ratio,
                    qual_history=self.user_qual_history,
                    race_history=self.user_race_history,
                    median_qual_time=self.median_qual_time,
                    median_race_time=self.median_race_time
                )
                self.curve_graph.update_graph()
            
            self.update_formula_lock_status()


def main():
    parser = argparse.ArgumentParser(description="Dynamic AI Formula Visualizer")
    parser.add_argument("--track", default="")
    parser.add_argument("--vehicle-class", default="")
    args = parser.parse_args()
    create_default_config_if_missing()
    db_path = get_db_path()
    if not Path(db_path).exists():
        CurveDatabase(db_path)

    logging.getLogger().setLevel(logging.INFO)
    
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    
    setup_dark_theme(app)

    window = FormulaVisualizer(
        initial_track=args.track,
        initial_vehicle_class=args.vehicle_class,
    )
    window.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
