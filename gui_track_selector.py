#!/usr/bin/env python3
"""
Track selector dialog for Live AI Tuner - Tkinter version
Provides manual track selection from available AIW files
"""

import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path
from typing import Optional, List
import logging

from core_track_scanner import get_available_tracks, get_tracks_with_data
from core_track_utils import get_track_display_name

logger = logging.getLogger(__name__)


class TrackSelectorDialog:
    """Dialog for manually selecting a track from available AIW files - simple click to select"""
    
    def __init__(self, parent, base_path: Path, db_path: str = None):
        self.parent = parent
        self.base_path = base_path
        self.db_path = db_path
        self.selected_track = None
        self.dialog = None
        self.track_listbox = None
        self.search_var = None
        self.search_entry = None
        self.tracks = []
        self.filtered_tracks = []
        self.display_names = {}
        self.tracks_with_data = set()
    
    def show(self) -> Optional[str]:
        """Show the dialog and return the selected track canonical ID"""
        self.dialog = tk.Toplevel(self.parent)
        self.dialog.title("Select Track")
        self.dialog.geometry("450x400")
        self.dialog.minsize(400, 350)
        self.dialog.configure(bg='#2b2b2b')
        self.dialog.transient(self.parent)
        self.dialog.grab_set()
        
        self.setup_ui()
        self.scan_tracks()
        if self.search_entry:
            self.search_entry.focus_set()
        
        # Bind Escape key to close without selection
        self.dialog.bind('<Escape>', lambda e: self.cancel())
        
        self.dialog.wait_window()
        return self.selected_track
    
    def setup_ui(self):
        main_frame = tk.Frame(self.dialog, bg='#2b2b2b', padx=20, pady=20)
        main_frame.pack(fill=tk.BOTH, expand=True)
        
        title = tk.Label(main_frame, text="Select Track", bg='#2b2b2b',
                         fg='#FFA500', font=('Arial', 16, 'bold'))
        title.pack(pady=(0, 15))
        
        info_label = tk.Label(main_frame, text="Click on a track to select it. Press ESC to cancel.",
                              bg='#2b2b2b', fg='#888', font=('Arial', 10))
        info_label.pack(pady=(0, 10))
        
        # Search frame
        search_frame = tk.Frame(main_frame, bg='#2b2b2b')
        search_frame.pack(fill=tk.X, pady=(0, 10))
        
        tk.Label(search_frame, text="Search:", bg='#2b2b2b', fg='white').pack(side=tk.LEFT, padx=(0, 10))
        self.search_var = tk.StringVar()
        self.search_var.trace_add('write', lambda *args: self.filter_tracks())
        search_entry = tk.Entry(search_frame, textvariable=self.search_var, bg='#3c3c3c',
                                 fg='white', font=('Arial', 10), relief=tk.FLAT)
        search_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        # Some Tk builds/themes do not fire the variable trace reliably for the
        # first keystroke, so filter explicitly on key/Return as well.
        search_entry.bind('<KeyRelease>', lambda e: self.filter_tracks(self.search_entry.get()))
        search_entry.bind('<Return>', lambda e: self.filter_tracks(self.search_entry.get()))
        search_entry.bind('<KP_Enter>', lambda e: self.filter_tracks(self.search_entry.get()))
        self.search_entry = search_entry
        
        # Track list with scrollbar
        list_frame = tk.Frame(main_frame, bg='#2b2b2b')
        list_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 10))
        
        scrollbar = tk.Scrollbar(list_frame)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        
        self.track_listbox = tk.Listbox(list_frame, bg='#1e1e1e', fg='#4CAF50',
                                         font=('Courier', 11), selectmode=tk.SINGLE,
                                         yscrollcommand=scrollbar.set)
        self.track_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.config(command=self.track_listbox.yview)
        
        # Bind click to select and close
        self.track_listbox.bind('<ButtonRelease-1>', self.on_track_selected)
        
        # Status label
        self.status_label = tk.Label(main_frame, text="", bg='#2b2b2b', fg='#888',
                                      font=('Arial', 9))
        self.status_label.pack(pady=(0, 10))
    
    def scan_tracks(self):
        """Scan for available tracks using the unified scanner"""
        if not self.base_path or not self.base_path.exists():
            self.status_label.config(text="Base path not configured", fg='#f44336')
            return
        
        self.tracks = get_available_tracks(self.base_path, self.db_path)
        self.tracks_with_data = get_tracks_with_data(self.db_path)
        self.display_names = {
            track: get_track_display_name(track, self.base_path) for track in self.tracks
        }
        
        if not self.tracks:
            self.status_label.config(text="No tracks found", fg='#f44336')
            return
        
        self.filtered_tracks = self.tracks.copy()
        self.update_listbox()
        self.status_label.config(text=f"Found {len(self.tracks)} tracks (click to select)")
    
    def filter_tracks(self, search_text=None):
        """Filter tracks based on search text (display name or canonical id)."""
        if search_text is None:
            search_text = self.search_var.get()
        search_text = str(search_text or "").strip().lower()
        if search_text:
            self.filtered_tracks = [
                t for t in self.tracks
                if search_text in t.lower() or search_text in self.display_names.get(t, t).lower()
            ]
        else:
            self.filtered_tracks = self.tracks.copy()
        self.update_listbox()
        if self.tracks:
            self.status_label.config(
                text=f"Showing {len(self.filtered_tracks)} of {len(self.tracks)} tracks"
            )
    
    def update_listbox(self):
        """Update the listbox with filtered tracks."""
        self.track_listbox.delete(0, tk.END)
        self.track_listbox.config(fg='#4CAF50')
        for track in self.filtered_tracks:
            index = self.track_listbox.size()
            # Match the visualizer selector: show the canonical track id exactly.
            self.track_listbox.insert(tk.END, track)
            if track not in self.tracks_with_data:
                self.track_listbox.itemconfig(index, fg='#888888')
        if not self.filtered_tracks:
            self.track_listbox.insert(tk.END, "No tracks found")
            self.track_listbox.config(fg='#888')
    
    def on_track_selected(self, event):
        """Handle track selection - select on click and close"""
        selection = self.track_listbox.curselection()
        if selection and self.filtered_tracks:
            idx = selection[0]
            if idx < len(self.filtered_tracks):
                self.selected_track = self.filtered_tracks[idx]
                self.dialog.destroy()
    
    def cancel(self):
        """Cancel the selection"""
        self.selected_track = None
        self.dialog.destroy()
