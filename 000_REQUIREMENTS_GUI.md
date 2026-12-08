# GUI Requirements — GTR2 Dynamic AI

Status: authoritative description of the GUI as implemented in `dyn_ai`, `dyn_ai_setup`,
and `dyn_ai_visualizer` at version v1.1.0.

This file supersedes conflicting statements in `README.md`, `ARCHITECTURE.md`,
`Features.txt`, `RELEASE_NOTES.md`, `TODO.md`, and `KNOWN_ISSUES.md`.
The logic behind every screen is specified in `000_REQUIREMENTS_LOGIC.md`.

Conventions used below:

- **MUST** = current, observable behaviour that must be preserved unless deliberately changed.
- **MUST NOT** = behaviour the current program does not perform; do not assume it works.
- Rule ids (`GUI-xxx`) are stable references for change reviews.

---

## 1. Programs and technology

- **GUI-001** The product consists of three separate GUI programs:
  1. `dyn_ai` / `dyn_ai.exe` — live monitor and AI tuning main window.
  2. `dyn_ai_setup` / `dyn_ai_setup.exe` — setup and data-management window.
  3. `dyn_ai_visualizer` / `dyn_ai_visualizer.exe` — graph and formula editor.
- **GUI-002** `dyn_ai` and `dyn_ai_setup` MUST use Tkinter. `dyn_ai_visualizer` MUST use PyQt5
  plus pyqtgraph. The visualizer is the only program that may require PyQt5.
- **GUI-003** All three programs MUST use the dark visual theme
  (`#1e1e1e` background, `#2b2b2b` panels, green `#4CAF50`, orange `#FFA500`,
  red `#d20a0a` / `#f44336`, blue `#2196F3`, purple `#9C27B0`).
- **GUI-004** All three programs MUST remain usable at 1366×768. Main, setup, and
  visualizer windows size themselves from the screen size and expose scroll areas where
  needed. The current implementation still has known scaling problems at very low
  resolutions.

---

## 2. Main program — pre-run check window

- **GUI-010** Before the main window opens, `dyn_ai` MUST show a modal pre-run check
  window titled "Dynamic AI - Pre-Run Checks" (approximately 850×950).
- **GUI-011** The pre-run window MUST show a scrolling check log with coloured
  `CHECK` / `PASS` / `WARN` / `FAIL` / `INFO` / `DETAIL` lines.
- **GUI-012** The following checks MUST be run, in this order:
  1. `Vehicle Classes File` — `vehicle_classes.json` exists and is valid JSON.
  2. `Vehicle Classes Data` — root is a dict, at least one class, each class has a
     `vehicles` list.
  3. `GTR2 Base Path` — configured path exists and contains `GameData` and `UserData`.
  4. `GTR2 Executable` — `GTR2.exe` or `gtr2.exe` exists in the base path.
  5. `GTR2 PLR File` — an `Extra Stats` setting exists and equals `0`.
  6. `Vehicle Cache` — warning-only check for `.vehicle_scan_cache.json`.
- **GUI-013** Checks 1–5 are critical. Check 6 is a warning and MUST NOT block continuing.
- **GUI-014** When all critical checks pass and there are no warnings, the dialog MUST
  start the main program automatically after 3 seconds. Enter starts immediately;
  Escape cancels the auto-start.
- **GUI-015** When all critical checks pass with warnings, Continue MUST be enabled but
  auto-start MUST NOT run.
- **GUI-016** When a critical check fails, Continue MUST stay disabled, Retry MUST be
  enabled, and a guidance message MUST list what to fix.
- **GUI-017** If the PLR check fails, a "Fix PLR File (Set Extra Stats=0)" button MUST
  appear. It backs the PLR up, changes `Extra Stats` to `"0"`, reports the backup name,
  and offers to retry the checks.
- **GUI-018** If the vehicle-cache check fails, a "Setup" button MUST appear and launch
  `dyn_ai_setup`.
- **GUI-019** The pre-run window MUST also be shown by `dyn_ai_setup` and
  `dyn_ai_visualizer` before their main windows open. Note: in the current code only
  `dyn_ai` actually calls the pre-run check; the other two programs do not invoke it
  despite their module docstrings. Treat this as a known gap.
- **GUI-020** The pre-run window MUST show a short "How to Use" block:
  leave the program running, launch GTR2, complete qualifying and race, and let ratios
  be applied.

### Main window layout

- **GUI-030** The main window MUST show:
  - a `GTR` / `2` logo header;
  - a GTR2 logo block with a large `AI: <value>` label beneath it;
  - a Track row: `Track:` label, selected track label, and `Select Track` button;
  - a Car Class row: `Car Class:` label, selected class label, `Data: ...` label,
    `Select Car Class` button;
  - two side-by-side ratio panels: **Quali-Ratio** (left) and **Race-Ratio** (right);
  - a bottom control row;
  - a status bar.
- **GUI-031** The selected track MUST initially read `- No Track Selected -` and the
  selected class `- No Car Selected -`. After a race result is processed they MUST show
  the detected track and class. The track label and window title MUST use the in-game
  track name from the track's GDB `TrackName` field when available, falling back to the
  canonical `Folder/Stem` id. The window title MUST become
  `GTR2 Dynamic AI - <display name>` once a track is known.
- **GUI-032** The `Data:` label MUST show `-` when no track+class is selected. Otherwise
  it MUST show `Data: <score>/10 (<points> pts, <ratios> ratios)` using the data-quality
  score defined in the logic requirements.
- **GUI-030A** The large `AI: <value>` label beneath the GTR2 logo MUST show the GTR2
  PLR `AI Driver Strength` value (for example `120`) and MUST show `--` when the PLR value
  cannot be read. This is additional information and does not replace the
  Quali-Ratio/Race-Ratio displays.
- **GUI-033** Each ratio panel is scrollable and MUST contain, in order:
  - title (`Quali-Ratio` or `Race-Ratio`);
  - `Revert` button (initially disabled);
  - `Edit` button (disabled while automatic ratio calculation is ON);
  - `☆ Favourite` / `★ Favourite` button;
  - `Current Ratio:` label with the ratio in large monospace text, or `-`;
  - `last ratio read: <value>` or `last ratio read: --`;
  - `Expected Best Laptimes:` label with `AI: <best> - <worst>` or `AI: -- - --`;
  - `User: <time>` or `User: --`;
  - formula text `T = a / R + b`;
  - a Data Quality block (hidden when no formula/points exist) with
    Excellent/Good/Fair/Poor colouring, percentage, point count, and average error.
- **GUI-034** Times MUST be displayed as `M:SS.mmm`. Ratios MUST be displayed with six
  decimal places. Averages/errors use two or three decimal places as shown.
- **GUI-035** The bottom row MUST contain, left to right:
  - `Harvest Data ON` / `Harvest Data OFF`;
  - `Auto-Calculation` (green when ON, grey when OFF);
  - `Target: ...` AI-target button;
  - `Read Results Now (<n>s)`;
  - stretch space;
  - `Graphs`;
  - `Setup`;
  - `Exit` (red).
- **GUI-036** The status bar MUST initially read `Ready`. Status messages MUST auto-clear
  back to `Ready` after about 5 seconds. Errors, warnings and informational prompts MUST
  use modal Tk message boxes.
- **GUI-037** `Harvest Data` MUST default to ON on every launch. Turning it off stops
  data-point harvesting but MUST NOT stop result parsing, race-session storage, formula
  updates, or automatic ratio updates.
- **GUI-038** `Auto-Calculation` MUST default to ON on every launch. Turning it off MUST
  enable the panel `Edit` buttons and MUST change panel editing from automatic to manual.
  The setting is not persisted across launches.
- **GUI-038A** The `☆ Favourite` button MUST mark the currently displayed ratio for that
  session as a user favourite, write it to the AIW file, store it in the database, and
  switch to `★ Favourite` (gold). Clicking `★ Favourite` again MUST remove the favourite.
  A favourite ratio MUST NOT be changed automatically by result processing or by AI-target
  recalculation. Harvesting and formula updates MAY continue. A manual edit/revert on a
  favourite MUST update the stored favourite value.
- **GUI-038B** When a track/class/session has a favourite ratio and the user selects that
  combo, the panel MUST display the favourite ratio and the `★ Favourite` state.
- **GUI-039** `Read Results Now (<n>s)` MUST count down from the configured poll interval,
  reset the countdown when pressed, and request an immediate read. It MUST show `0s`
  at the end of the cycle rather than negative numbers.
- **GUI-040** The `Target: ...` button MUST show one of:
  - `Target: Top 25%` (green);
  - `Target: 25-50%` (lime);
  - `Target: 50-75%` (yellow);
  - `Target: Slowest 25%` (orange);
  - `Target: unavailable` when quartile targeting is selected but prerequisites are not met;
  - `Target: Current` when quartile targeting is disabled.
- **GUI-041** The `Graphs` and `Setup` buttons MUST disable and change text to `Loading...`
  while a launch is in progress. In the current implementation they are re-enabled as soon
  as the child process has been spawned, not when the child window closes.

### Main dialogs

- **GUI-050** `Select Track` MUST open a modal dialog titled "Select Track" with:
  a search entry, a scrollable single-selection list, a status label, and click-to-select.
  Clicking a row selects it and closes the dialog. Escape cancels.
- **GUI-051** The track list MUST be built from the database tracks **and every AIW file
  found under `GameData/Locations`**. Tracks with existing data MUST be shown in green;
  tracks with no data MUST be selectable and shown in grey. The list MUST display the
  canonical track id exactly as the visualizer does (for example
  `WatkinsGlen/Long/GlenLong`). The dialog status MUST show
  `Found <n> tracks (click to select)`; no matches shows `No tracks found`.
- **GUI-052** The track dialog search MUST filter the visible list case-insensitively and
  update the list as text is typed and when Enter is pressed. It MUST match both the GDB
  display name and the canonical id. A track with no data MUST still be findable.
- **GUI-053** `Select Car Class` MUST open a modal list of all classes from
  `vehicle_classes.json` unioned with classes present in the database. Each row MUST show
  `Class  [Data x.x/10]`. Classes with no data MUST be selectable and shown in grey.
  It MUST include a case-insensitive search field. Double-click or the Select button
  chooses a class.
- **GUI-054** The AI-target dialog MUST offer:
  - `Top 25% (fastest, hard)`;
  - `25% - 50%`;
  - `50% - 75%`;
  - `Slowest 25% (easy)`;
  - `Default (50%)`.
  The four band buttons MUST be disabled until the required AI sample counts are met.
  When not ready, the dialog MUST state how many more AI laps and races are needed.
  Choosing a band immediately saves the setting and recalculates both ratios.
- **GUI-055** The panel `Edit` dialog MUST show the track, AIW file name, a warning when
  the AIW file name does not match the track name, the current ratio, a numeric entry
  from `min_ratio` to `max_ratio`, a live "will write to/will write value" preview, and
  Cancel/Apply buttons. Enter applies. Applying while Auto-Calculation is ON MUST be
  rejected with a warning.
- **GUI-056** If the GTR2 base path is missing or invalid at startup, a base-path
  selection dialog MUST appear. It validates that `GameData` and `UserData` exist and
  warns if `UserData/Log/Results` does not exist yet. Cancel aborts main-window startup.

### Main window no-data states

- **GUI-060** With no track and no class selected, both panels MUST show `-` for the ratio,
  `last ratio read: --`, `AI: -- - --`, `User: --`, a default formula
  `T = 32.0000 / R + 70.0000`, and no Data Quality block.
- **GUI-061** With a track and class selected but no data points for that combo, the
  `Data:` label MUST show `0.0/10 (0 pts, 0 ratios)`. The panels MUST keep showing the
  default/current formula and any ratios that could be read from the AIW file. The user
  MUST be able to select such a combo from the track/class lists; the combo MUST be shown
  in grey in those lists. There is currently no dedicated "no data yet" empty-state
  illustration or guidance.
- **GUI-062** If the AIW file cannot be found for the selected track, the main window MUST
  keep the last known ratio values and report the problem through warnings/logs; it MUST
  NOT crash.

---

## 3. Setup program (`dyn_ai_setup`)

- **GUI-100** The setup window MUST be titled "Dynamic AI - Setup & Data Manager", start
  around 1200×850, and contain a tabbed notebook plus an `Exit` button.
- **GUI-101** Tabs MUST be, in order: `Configuration`, `Track Names`, `Vehicle Classes`,
  `Laptimes and Ratios`, `Race Data Import`, `Backup Restore`, `Logs`.
- **GUI-102** The setup window MUST NOT run the pre-run check in the current code. It
  creates the default config/database if missing and opens directly.

### Configuration tab

- **GUI-110** The Configuration tab MUST edit `cfg.yml` fields:
  `base_path` (directory browser), `db_path` (file browser), `poll_interval`,
  `min_ratio`, `max_ratio`, `nr_last_user_laptimes`, `outlier_method`
  (`std`/`iqr`/`percentile`/`none`), `outlier_threshold`, `outlier_min_points`.
- **GUI-111** It MUST provide `Save Configuration` and `Reload from cfg.yml` buttons,
  list changes in the confirmation, and notify other tabs after a save.
- **GUI-112** Tooltips MUST explain ratio limits, outlier settings, poll interval, and
  user-laptime history.
- **GUI-113** The Configuration tab MUST NOT expose `ai_target_enabled`,
  `ai_target_band`, `ai_target_min_laps`, or `ai_target_min_races`; these are edited only
  through the main window's AI-target dialog or by hand in `cfg.yml`.

### Track Names tab

- **GUI-120** The tab MUST use a split view: database track list on the left, actions on
  the right, and an `Exit` button available at the window level.
- **GUI-121** The left list MUST show only tracks present in the database, a
  `Refresh List` button, and a count `(n tracks)`. It MUST display the GDB `TrackName`
  with the canonical `Folder/Stem` id in parentheses when different.
- **GUI-122** Selecting a track MUST display `Track:`, `ID:` (when different),
  `Data points:`, `Race sessions:`, `Formulas:`, and `User laptimes:` counts.
- **GUI-123** `Get Canonical Name from AIW File` MUST let the user browse to an AIW file,
  show the derived canonical name `Folder/Stem`, and offer
  `Use This Canonical Name for Selected Track`.
- **GUI-124** `Rename Track` MUST accept a new name, warn when it is not `Folder/Stem`
  format, offer to merge when the target already exists, and confirm the affected row
  counts before renaming.
- **GUI-125** `Merge Tracks` MUST let the user pick a target track and multiple source
  tracks, confirm, and move their data to the target.
- **GUI-126** `Delete Track` MUST warn with affected counts and require confirmation.
  It is irreversible.
- **GUI-127** The tab MUST display total database track count in a status label.

### Vehicle Classes tab

- **GUI-130** The tab MUST use a three-column split view:
  - classes list with `Add Class`, `Rename`, `Delete`;
  - vehicles in the selected class with `Add Vehicle`, `Edit Vehicle`,
    `Remove Vehicle(s)`;
  - unassigned vehicles with `Add Selected to Class` and `Refresh`.
- **GUI-131** The selected class and vehicles lists MUST preserve selection when focus
  moves to another list.
- **GUI-132** The bottom MUST provide `Save` plus an `Import Cars from:` section showing
  the configured GTR2 path, an import button, progress bar, and status text.
- **GUI-133** Import MUST scan `GameData/Teams/**/*.car`/`*.CAR`, read `Description=`
  values, show progress, and refresh the unassigned list. It MUST also write
  `.vehicle_scan_cache.json`.
- **GUI-134** `Save` MUST write `vehicle_classes.json`, clear the vehicle scan cache, and
  reconcile stored data points whose `vehicle_name` changed class. It MUST report success
  or failure. Current reconciliation only touches `data_points`, not formulas or
  applied ratios.
- **GUI-135** Adding/removing/editing a class or vehicle persists immediately through the
  same save/reconcile operation; the bottom `Save` is needed for batch/import changes.
- **GUI-136** Deleting a class requires confirmation. Removing vehicles requires
  confirmation. Renaming a vehicle currently moves its existing data points to
  `Unknown` because only the JSON name changes; this is a known bug.

### Laptimes and Ratios tab

- **GUI-140** The tab MUST provide filters for Track, Vehicle Class, and Session
  (`All`, `qual`, `race`), with `Refresh Filters` and `Apply Filter`.
- **GUI-141** The table MUST show `ID`, `Track`, `Vehicle Class`, `Ratio`,
  `Lap Time (s)`, `Session`, `Created At`, and a count of found points.
- **GUI-142** The tab MUST support multi-selection, `Select All`, `Edit Selected`, and
  `Delete Selected`. Editing a multi-selection applies the first selected row's entered
  values to every selected row. Deleting requires confirmation.
- **GUI-143** Despite its name, this tab edits `data_points`; it does not edit the
  `user_laptimes` table and does not recompute formulas after edits/deletes.

### Race Data Import tab

- **GUI-150** The tab MUST accept a CSV file, auto-detect `;` versus `,`, show a
  20-row preview, and let the user choose qualifying and/or race import plus
  `Skip Duplicates`.
- **GUI-151** Import MUST use `Track Name` and `User Vehicle` strings directly; it does
  not map the vehicle to a vehicle class. It stores one midpoint point per session from
  `(AI Best + AI Worst) / 2`.
- **GUI-152** Import MUST show progress and a result summary of added/skipped counts.

### Backup Restore tab

- **GUI-160** The tab MUST list AIW backups found in `<database folder>/aiw_backups` and
  `./aiw_backups`, with `Refresh List`, `Restore Selected`, and `Restore All`.
- **GUI-161** Backups MUST be shown as
  `<track> - <original file> (backup: YYYY-MM-DD HH:MM:SS)`.
- **GUI-162** Restore MUST locate the AIW in `GameData/Locations` by matching the
  folder/name, and if not found MUST offer a Save As dialog. Restore operations MUST
  confirm first.
- **GUI-163** Current code scans only `*_ORIGINAL.AIW` (uppercase). Lowercase `.aiw`
  backups are not listed; this is a known gap.

### Logs tab

- **GUI-170** The Logs tab MUST display the current rotating log file, auto-refresh about
  once per second, and offer level filtering (`ERROR`, `WARNING`, `INFO`, `DEBUG`, `ALL`),
  max-lines, auto-scroll, `Refresh`, and `Clear Display`.
- **GUI-171** `Clear Display` clears only the widget, never the log files. It requires
  confirmation.

---

## 4. Visualizer program (`dyn_ai_visualizer`)

- **GUI-200** The visualizer window MUST be titled
  `Dynamic AI - Formula Visualizer - <track> - <class>` once selected, with non-default
  formulas appended as `[Qual: ... | Race: ...]`.
- **GUI-201** The window MUST size itself from the screen (1400×1000 at 1920×1080,
  1200×900 at ≥1366, otherwise 1000×700), with minimum 1000×800.
- **GUI-202** The top selector bar MUST show `Track: <display name>` + `Change`,
  `Car Class: <name>` + `Change`, and `Refresh Data`.
- **GUI-203** The main area MUST contain a pyqtgraph plot titled
  `Hyperbolic Curves: T = a / R + b`, X axis `Ratio (R)`, Y axis `Lap Time (seconds)`,
  default view X 0.4–2.0 and Y 50–200, with a legend and formula/median info line below.
- **GUI-204** Below the plot MUST be two side-by-side, scrollable session panels:
  `Qualifying Session` and `Race Session`.
- **GUI-205** Below that MUST be a selection info bar. Initially it MUST explain that
  clicking a point shows ratio/lap time, Ctrl+click selects multiple, and right-click
  opens delete options.
- **GUI-206** The visualizer MUST watch the SQLite database file and refresh automatically
  after external changes, with a 500 ms debounce. Because only the `.db` file is watched,
  WAL-only changes can be missed; the `Refresh Data` button remains the reliable fallback.
- **GUI-207** On first open, the visualizer MUST select the first available track/class
  and load it without requiring `Refresh Data`.

### Graph elements and interaction

- **GUI-210** The graph MUST draw:
  - qualifying curve in yellow, dashed grey when using the default formula;
  - race curve in orange, dashed grey when using the default formula;
  - qualifying data points as yellow circles;
  - race data points as orange squares;
  - points whose prediction error is more than 2.0 s as grey (invalid);
  - unknown-session points as magenta triangles;
  - historical user laps as blue triangles;
  - the median user lap as a pink diamond;
  - the latest user lap as a green triangle with text labels;
  - green dashed vertical/horizontal guides for latest user values.
- **GUI-211** The toolbar MUST provide `Selection Mode (Off/On)`, `Select All`,
  `Select All Qualifying`, `Select All Race`, `Select Invalid Points`,
  `Select All by Ratio`, `Clear Selection`, and `Delete Selected`.
- **GUI-212** Right-clicking the plot MUST offer `Delete Selected Points`,
  `Select All Points`, `Clear Selection`, and a checkable
  `Enable Selection Mode` item.
- **GUI-213** Clicking near a data point (within the picking threshold) MUST show its
  ID, session, ratio, lap time, and invalid status. Ctrl/Shift clicking toggles points in
  the multi-selection. In selection mode, plain clicks toggle points without clearing the
  selection.
- **GUI-214** Deleting selected points MUST confirm, delete only `data_points` rows, then
  reload the graph and panels. It MUST NOT automatically refit formulas.
- **GUI-215** `Select Invalid Points` MUST select all points whose absolute error versus
  the current formula exceeds 2.0 s and show their details. If none exist, it MUST say so.

### Session panels

- **GUI-220** Each session panel MUST show:
  - `Show on graph` checkbox (default checked);
  - `Latest Time:` value and `Edit` button;
  - `Median:` value;
  - `Formula:` text, `a:` and `b:` numeric editors;
  - `Current Ratio:` value;
  - `Calculate Ratio`, `Auto-Fit`, and `Lock` buttons;
  - a `Data Quality` block.
- **GUI-221** Editing `a` or `b` MUST update the formula text and graph as a preview but
  MUST NOT persist until `Calculate Ratio` is used or an Auto-Fit is accepted.
- **GUI-222** `Calculate Ratio` MUST require a user lap time. It computes the ratio,
  warns and asks before clamping out-of-range values, saves the formula if a/b were
  edited, writes the ratio to the AIW file, records the user lap, updates the formula
  with the point, and refreshes the display.
- **GUI-223** `Auto-Fit` MUST require at least 2 data points and a selected track/class.
  It shows a result dialog comparing old and new formulas, fit statistics, removed
  outliers, and a data-quality suggestion. Only pressing `Apply Formula` saves it.
  The formula is not written to the AIW file by Auto-Fit.
- **GUI-224** `Lock`/`Locked` MUST be visually distinct (purple unlocked, red locked).
  Locking disables a/b editing and Auto-Fit and persists the lock in the database.
  **Known gap:** the main `dyn_ai` processing path overwrites formulas without respecting
  this lock.
- **GUI-225** `Edit` on a user time MUST open a dialog with the current time, a numeric
  entry (10–500 s), Cancel/Apply, and Enter-to-apply. Applying records the new user lap
  and updates the formula; it does not write the AIW file.
- **GUI-226** The graph legend/text MUST identify the latest qualifying/race lap, the
  median, and the two formulas. Default formulas MUST be labelled `(default)`.

### Visualizer dialogs

- **GUI-230** `Change` track MUST open a modal list with a search entry and a
  single-selection list. `Change` class MUST open a searchable list showing
  `Class [Data x.x/10]`. Both dialogs MUST filter case-insensitively and MUST match the
  GDB display name as well as the canonical track id. The track list itself MUST display
  the canonical track id (for example `WatkinsGlen/Long/GlenLong`), the same format as
  the main screen's track selector.
- **GUI-231** The track/class dialogs MUST offer tracks/classes with no data as well.
  Tracks/classes with no data MUST be selectable and shown in grey. Selecting one MUST
  load the empty/default graph and panels, not crash.
- **GUI-232** The Auto-Fit result dialog MUST offer `Apply Formula` and
  `Keep Old Formula` and show old/new formulas, points used, outliers removed, average
  and maximum error, a fit-quality word, and the data-quality suggestion.

---

## 5. Cross-program GUI rules

- **GUI-300** The main program MUST be started first; setup and visualizer are launched
  from its `Setup` and `Graphs` buttons or run directly.
- **GUI-301** All long-running work (file polling, vehicle scanning, launching child
  programs) MUST not freeze the GUI. The main window uses a background file monitor and
  a thread-safe UI queue; setup uses worker threads for vehicle import.
- **GUI-302** Every destructive action MUST require confirmation: deleting data points,
  deleting/merging/renaming tracks, deleting classes/vehicles, restoring backups, clearing
  the log display, and fixing the PLR file.
- **GUI-303** The main program MUST show detected ratios and lap times with six-decimal
  ratios and `M:SS.mmm` times. The visualizer and setup MUST use the same formatting.
- **GUI-304** The GUI MUST never invent a successful ratio write. Failed AIW updates MUST
  produce an error message and leave the previous displayed value unchanged.
- **GUI-305** The setup and visualizer MUST remain usable while the main program is
  running, subject to the known database-lock/WAL caveats in the logic requirements.

---

## 6. Verified GUI gaps and outdated descriptions

These are current facts, not requirements:

- **GUI-400** The main track selector and visualizer selector list database tracks plus
  every AIW file on disk. Tracks with no data are shown in grey.
- **GUI-401** The main and visualizer track search filters by both the GDB display name
  and canonical id; a track with no data is findable. The car-class selector now also has
  a search field.
- **GUI-402** The visualizer can select a track/class with no data; selecting one loads
  the default/empty graph and panels.
- **GUI-403** The first visualizer combo now emits an initial selection and loads data
  without requiring `Refresh Data`.
- **GUI-404** Setup and Graphs buttons are re-enabled immediately after spawning the child
  process, not after the child closes; a second click can launch a second copy.
- **GUI-405** The configuration tab does not expose AI-target settings.
- **GUI-406** The visualizer's `auto_fit_requested` signal is connected but never emitted;
  Auto-Fit is handled entirely inside `SessionPanel`.
- **GUI-407** The main window displays `a` from the stored formula when one exists, and
  falls back to 32.0000 when none exists.
