# Logic Requirements — GTR2 Dynamic AI

Status: authoritative description of the logic and data rules implemented in `dyn_ai`,
`dyn_ai_setup`, and `dyn_ai_visualizer` at version v1.1.0.

This file supersedes conflicting statements in `README.md`, `ARCHITECTURE.md`,
`Features.txt`, `RELEASE_NOTES.md`, `TODO.md`, and `KNOWN_ISSUES.md`.
The screen-level behaviour is specified in `000_REQUIREMENTS_GUI.md`.

Conventions:

- **MUST** = current, observable rule that must be preserved unless deliberately changed.
- **MUST NOT** = behaviour the current program does not perform; do not assume it works.
- Rule ids (`LOG-xxx`) are stable references for change reviews.

---

## 1. Product scope

- **LOG-001** The product reads GTR2 race/qualifying result files, extracts AI lap times,
  stores data points, fits the model `T = a / R + b`, and writes `QualRatio` / `RaceRatio`
  into GTR2 AIW files.
- **LOG-002** The three GUI programs share one SQLite database (`db_path`) and one
  configuration file (`cfg.yml`). They may run concurrently; SQLite is opened with a
  30 s busy timeout and WAL mode.
- **LOG-003** A fourth, headless entry point `dyn_ai_cli.py` exists for batch importing
  result files and optionally applying ratios. It is not part of the three-GUI product
  but must obey the same data and formula rules.
- **LOG-004** `simulation.py` and `tests/` are development harnesses, not runtime
  components.

---

## 2. Configuration

- **LOG-010** Configuration is YAML in `cfg.yml`. Missing keys are filled from defaults
  and written back automatically.
- **LOG-011** Recognised keys and defaults:

  | Key | Default | Meaning |
  |---|---|---|
  | `base_path` | `""` | GTR2 installation root (contains `GameData`, `UserData`) |
  | `db_path` | `ai_data.db` | SQLite database path |
  | `poll_interval` | `5.0` | Seconds between result-directory scans |
  | `min_ratio` | `0.5` | Lower clamp for written ratios |
  | `max_ratio` | `1.5` | Upper clamp for written ratios |
  | `nr_last_user_laptimes` | `1` | User laps kept per (track, class, session) |
  | `outlier_method` | `std` | `std`, `iqr`, `percentile`, or `none` |
  | `outlier_threshold` | `2.0` | Threshold passed to outlier detection |
  | `outlier_min_points` | `3` | **Loaded but currently unused by fitting** |
  | `ai_target_enabled` | `false` | Enables quartile target bands |
  | `ai_target_band` | `top_25` | `top_25`, `second_25`, `third_25`, `bottom_25` |
  | `ai_target_min_laps` | `8` | Minimum AI lap samples before a band is active |
  | `ai_target_min_races` | `2` | Minimum races before a band is active |

- **LOG-012** `base_path` and `db_path` are resolved relative to the process working
  directory, not relative to `cfg.yml`. The shipped `cfg.yml` uses `base_path: test_mocks`
  and `db_path: ai_data.db`, so the programs must be started from the folder containing
  those entries.
- **LOG-013** The configuration tab writes the keys listed in `GUI-110`; AI-target keys
  are written by the main window's AI-target dialog or by hand.
- **LOG-014** `outlier_min_points` is not passed to `fit_hyperbolic`. Curve fitting always
  requires at least four points before outlier filtering runs and at least two points
  after filtering; otherwise the original points are used.
- **LOG-015** The shipped `cfg.yml` currently sets `nr_last_user_laptimes: 5`, while the
  code default is `1`. Both are valid; the configured value wins.
- **LOG-016** The main window additionally reads GTR2's PLR `AI Driver Strength` value and
  displays it as `AI Level (PLR): <value>`. This value is independent of the AIW
  QualRatio/RaceRatio values written by this tool. If no PLR/value is found, the display
  shows `--`. It is refreshed at startup and after result processing.

---

## 3. Startup and data-file locations

- **LOG-020** `dyn_ai` startup order:
  1. Initialise rotating logging.
  2. Load config with defaults.
  3. Create config if missing.
  4. If the database is missing, ask whether to create an empty database.
  5. Run the pre-run check; abort on cancel/failure.
  6. Build and show the main window.
- **LOG-021** `dyn_ai_setup` and `dyn_ai_visualizer` create the config/database if missing
  and open directly. Their module docstrings mention pre-run checks, but the current
  `main()` functions do not call them.
- **LOG-022** Result files live in `<base_path>/UserData/Log/Results`. The directory is
  created on daemon start if absent.
- **LOG-023** Logs live in `<working directory>/logs` and rotate by session filename
  `dyn_ai_YYYYMMDD_HHMMSS_mmm.log`. Only the two newest log files are retained.
- **LOG-024** User-editable data files (`cfg.yml`, `vehicle_classes.json`,
  `.vehicle_scan_cache.json`) are looked up in this order: executable directory when
  frozen, PyInstaller `_MEIPASS`, current working directory. In development this normally
  means the project working directory.
- **LOG-025** AIW backups are written to `<database folder>/aiw_backups`, named
  `<aiw_stem>_ORIGINAL<original_suffix>` (for example `Monza_ORIGINAL.AIW`). A backup is
  created only once, before the first modification.
- **LOG-026** `vehicle_classes.json` is a map of class name to
  `{"classes": [...], "vehicles": [...]}`. Only the `vehicles` list is used for
  classification; `classes` is informational.
- **LOG-027** `.vehicle_scan_cache.json` stores `gtr2_path`, `scan_timestamp`,
  `all_vehicles`, `defined_vehicles`, and `missing_vehicles`. It is deleted whenever
  vehicle classes are saved.

---

## 4. Result-file monitoring

- **LOG-030** The file monitor polls the results directory every `poll_interval` seconds.
  It does **not** watch a fixed `raceresults.txt`.
- **LOG-031** On each poll it inspects every regular file in the directory, sorts by
  modification time descending, and selects the newest file that parses as complete race
  results.
- **LOG-032** A file is parseable only if `RaceData.has_data()` is true. That requires:
  a track name, an existing AIW path, a user vehicle, at least one positive user lap
  time, at least one AI result, and at least one positive AI lap time.
- **LOG-033** Parseability is cached by `(path, mtime_ns, size)`. Files that do not parse
  are remembered and skipped until they change.
- **LOG-034** The monitor remembers `(path, mtime_ns, size)` of the last file it accepted.
  An unchanged accepted file is not processed again automatically.
- **LOG-035** On startup the monitor records the current newest parseable file as already
  seen, so that file is not processed until it changes, unless the user presses
  `Read Results Now`.
- **LOG-036** `Read Results Now` forces a read even when the file state is unchanged.
  Duplicate database suppression (LOG-051) still applies.
- **LOG-037** Only the newest parseable file is processed. If two or more new sessions
  appear between polls, older ones are skipped.
- **LOG-038** Processing runs on a background thread. GUI updates are marshalled through a
  queue/`after()`; DB writes and AIW writes are thread-safe via per-path locks.

---

## 5. Result parsing

- **LOG-040** Parsing reads the whole file with UTF-8 errors ignored.
- **LOG-041** `[Race]` must contain `AIDB=<path>`; `Scene=<path>` supplies the raw track
  folder. The track name is derived from the AIDB path (LOG-060).
- **LOG-042** The AIW path is resolved from `AIDB` with case-insensitive segments. If that
  fails, it falls back to searching by track name.
- **LOG-043** `[Slot0]` is the user. Slots `1+` are AI drivers.
- **LOG-044** Each slot supplies `Driver=`, `Vehicle=`, `Team=`, `QualTime=`, `BestLap=`,
  `RaceTime=`, and `Laps=` when present.
- **LOG-045** Times accept `H:MM:SS`, `MM:SS`, and plain seconds; invalid times become
  zero/`None` and are ignored.
- **LOG-046** Qualifying best/worst AI are the min/max of all positive AI `QualTime`s;
  race best/worst are the min/max of all positive AI `BestLap`s.
- **LOG-047** `QualRatio` and `RaceRatio` are read from the `[Waypoint]` section of the
  resolved AIW file. AIW bytes may contain NULs; NULs are stripped before decoding.
- **LOG-048** `RaceData.source_fingerprint` is SHA-256 of the file content with CRLF
  normalised to LF. `race_id` is `result-<first 32 hex chars>`. This is the duplicate key.
- **LOG-049** `RaceData.validation_errors()` reports missing track, missing AIW, missing
  user vehicle, missing user lap time, missing AI results, or missing AI lap times.
  Incomplete results are not processed.

---

## 6. Track identity

- **LOG-060** The canonical track id is the path below `GameData/Locations` without the
  `.AIW` extension. Two-part layouts are `Folder/Stem` (for example
  `Estoril/3Estoril`); nested layouts keep the full path (for example
  `WatkinsGlen/Long/GlenLong`).
- **LOG-061** The same canonical string is the key used in `data_points.track`,
  `race_sessions.track_name`, `formulas.track`, `user_laptimes.track`, and
  `applied_ratios.track`.
- **LOG-062** `race_sessions.track_folder` retains the raw scene parent folder, and
  `race_sessions.aiw_file` retains the AIW filename.
- **LOG-063** Track lookup accepts a canonical id (`Folder/Stem` or nested
  `Folder/Subfolder/Stem`), a legacy id, or a plain folder name. It matches folder names
  case-insensitively and then stems, and refuses to guess when a folder contains multiple
  AIW layouts.
- **LOG-064** `get_available_tracks()` returns database tracks plus every canonical
  `Folder/Stem` id found from AIW files under `GameData/Locations`. `data_points` is the
  primary database source; if it is empty, `race_sessions` is used; `formulas` tracks are
  added. Tracks with no data are therefore selectable and are marked grey in the selectors.
- **LOG-064A** The user-visible track name in headers/titles is taken from the GDB file next
  to the AIW (`TrackName = ...`), not from the database. Canonical `Folder/Stem` (or nested
  `Folder/Subfolder/Stem`) remains the internal key for `data_points`, `race_sessions`,
  `formulas`, `user_laptimes`, `applied_ratios`, and `favourite_ratios`. If no
  GDB/TrackName is found, the canonical id is displayed in the header.
- **LOG-064B** Track selector lists display the canonical id exactly, including nested
  layouts (`WatkinsGlen/Long/GlenLong`), matching the visualizer's list format. Search in
  the main and visualizer track dialogs matches both the GDB display name and the canonical
  id, case-insensitively. It filters while typing and on Enter. Car-class dialogs also have
  a case-insensitive search field.
- **LOG-065** Renaming/merging/deleting a track in setup updates `data_points`,
  `race_sessions.track_name`, `formulas`, `user_laptimes`, `applied_ratios`, and
  `favourite_ratios`. It does not update `race_sessions.track_folder`,
  `race_sessions.aiw_file`, or the AIW filename.
- **LOG-066** Future race results are always keyed from the AIDB path below Locations
  (full nested path + stem). The user-visible header name comes from the GDB `TrackName`,
  so a GDB rename is picked up automatically without duplicating data. Manually changing
  the canonical database key in setup is only stable when the chosen name still resolves to
  the same AIW file; arbitrary display names should be changed in the GDB, not in the
  database.
- **LOG-067** Setup can derive a canonical name by browsing to an AIW file. The user can
  copy that name into the rename field.

---

## 7. Vehicle classification

- **LOG-070** Vehicle names come from the `Description=` fields of `GameData/Teams/**/*.car`
  and `*.CAR`.
- **LOG-071** Classification normalises names by lower-casing, replacing non-alphanumeric
  characters with spaces, and collapsing whitespace.
- **LOG-072** Exact normalised matches win. If a name matches more than one class, the
  result is `Unknown`.
- **LOG-073** If there is no exact match, partial substring matches are tried. A unique
  partial match wins; multiple partial matches produce `Unknown`.
- **LOG-074** Unmapped or missing vehicles become `Unknown`. A user may also have an
  explicit `Unknown`/`OTHER` class.
- **LOG-075** Data points are stored with both `vehicle_class` (derived by this rule) and
  `vehicle_name` (the raw AI/user vehicle string).
- **LOG-076** The main window can override the detected class manually. A manual class
  selection persists until another class is chosen or the program restarts; it is not
  auto-reset when the track changes.
- **LOG-077** The setup vehicle tab uses a simpler exact-lower-case lookup for its own UI;
  runtime classification always uses LOG-071…073.
- **LOG-078** When a vehicle is moved between classes and saved, existing `data_points`
  with a matching `vehicle_name` are reassigned to the new class. Formulas for the old
  and new class on the affected tracks are deleted so they are rebuilt from the moved
  points; applied ratios and favourites are not changed by this operation.
- **LOG-079** When a vehicle is renamed in setup, the JSON name changes and the stored
  `data_points.vehicle_name` is updated to the new name. A rename within the same class
  does not delete that class's formulas.

---

## 8. Database schema and persistence

- **LOG-080** SQLite is opened with `timeout=30`, `PRAGMA busy_timeout=30000`,
  `PRAGMA journal_mode=WAL`, and `PRAGMA foreign_keys=ON` when using
  `core_database.connect_database`. Some setup tabs use a bare `sqlite3.connect`, so
  foreign keys are not enforced there.
- **LOG-081** `data_points` stores one AI lap observation:
  `id, track, vehicle_class, vehicle_name, ratio, lap_time, session_type, created_at`.
  `session_type` is `qual`, `race`, or legacy `unknown`.
- **LOG-082** `race_sessions` stores one processed result file:
  `race_id, timestamp, track_name, track_folder, aiw_file, qual_ratio, race_ratio,
  user_name, user_vehicle, user_best_lap, user_best_lap_sec, user_qualifying,
  user_qualifying_sec, source_fingerprint, created_at`.
- **LOG-083** `ai_results` stores per-driver results for a race:
  `id, race_id, slot, driver_name, vehicle, team, qual_time, qual_time_sec, best_lap,
  best_lap_sec, race_time, race_time_sec, laps`.
  It has no `vehicle_class` column, so AI time queries are track-wide, not class-filtered.
- **LOG-084** `formulas` stores one current formula per
  `(track, vehicle_class, session_type)`:
  `a, b, confidence, data_points_used, avg_error, max_error, vehicles_in_class,
  created_at, last_used, a_value, is_locked, locked_by_user, lock_reason, quality_score,
  distinct_ratio_groups, ratio_spread`, with a UNIQUE key on the combo.
- **LOG-085** `formula_history` records the previous `a/b/confidence/points` each time a
  formula is replaced. The API `get_formula_history()` exists but no GUI currently calls it.
- **LOG-086** `user_laptimes` stores `track, vehicle_class, session_type, lap_time, ratio,
  timestamp, created_at`. It is trimmed to `nr_last_user_laptimes` newest entries per
  combo on every insert.
- **LOG-087** `applied_ratios` stores `track, vehicle_class, session_type, ratio,
  applied_at`. The newest row per combo is the "last applied" ratio.
- **LOG-087A** `favourite_ratios` stores `track, vehicle_class, session_type, ratio,
  created_at`, with one row per combo/session. A row means the ratio is frozen and must
  not be changed by automatic processing or AI-target recalculation. The ratio is written
  to the AIW file when the favourite is created and when a manual edit/revert changes it.
- **LOG-088** `save_race_session()` inserts the session and all AI rows in one transaction.
  It refuses a duplicate `source_fingerprint` and returns `None`.
- **LOG-089** `add_data_point()`/`add_data_points_batch()` do not de-duplicate; duplicate
  result files are prevented at the race-session level.
- **LOG-090** Indexes exist on track, class, session, race fingerprint, race timestamp,
  AI race id, and applied-ratio combo.

---

## 9. Data harvesting

- **LOG-100** If `Harvest Data` is ON, every AI driver lap in a processed result becomes
  one `data_points` row per session: `(track, class(vehicle), ratio, lap_time, session)`
  plus `vehicle_name`.
- **LOG-101** Qualifying points use the AI `QualTime` and the `QualRatio` read from the
  AIW. Race points use the AI `BestLap` and the `RaceRatio`.
- **LOG-102** Harvesting does not depend on the user's class; each AI vehicle is classified
  independently.
- **LOG-103** If `Harvest Data` is OFF, the race session is still stored, formulas are still
  updated, and automatic ratio calculation still runs.
- **LOG-104** Data quality for a (track, class) is a 0–10 score:
  - `total` = number of data points;
  - `distinct` = number of distinct ratios rounded to 3 decimals;
  - `effective = distinct + 0.25 * max(0, total - distinct)`;
  - `coverage = min(distinct / 12, 1)`;
  - `volume = min(effective / 40, 1)`;
  - `score = round(10 * (0.65 * coverage + 0.35 * volume), 1)`;
  - also returns `total_points`, `distinct_ratios`, `effective_points`.
- **LOG-105** Data quality is shown in the main window and used as a 0–10 label in track
  and class selectors. It is not used to gate ratio calculation.

---

## 10. User lap times

- **LOG-110** A user lap is added to `user_laptimes` with the ratio active at the time of
  the lap (the last known read/applied ratio, or `1.0` if none is known).
- **LOG-111** After each insert, old rows beyond `nr_last_user_laptimes` for that combo are
  deleted by oldest timestamp.
- **LOG-112** In automatic result processing and in the CLI engine, the "effective user
  time" for ratio calculation is the **median** of stored user laps for the combo. If the
  history is empty, the freshly detected user time is used. The visualizer's manual
  `Calculate Ratio` button uses the displayed user time directly.
- **LOG-113** With `nr_last_user_laptimes = 1`, the median is the single latest value and
  provides no outlier protection.
- **LOG-114** User laps are added both when a result is processed and when the visualizer
  writes a manually calculated ratio or edits a lap time.
- **LOG-115** Race processing adds a user lap only when the corresponding user time is
  positive.

---

## 11. Mathematical model

- **LOG-120** The model is `T = a / R + b`, equivalently `R = a / (T - b)`.
- **LOG-121** `a` controls curve steepness; `b` is the theoretical minimum time as `R`
  grows. Constants: `DEFAULT_A_VALUE = 32.0`, `MIN_A = 1.0`, `MAX_A = 300.0`,
  `MIN_B = 10.0`, `MAX_B = 2000.0`.
- **LOG-122** `ratio_from_time()` returns `None` when `T - b <= 0` or `a <= 0`.
  `time_from_ratio()` returns `b` when `R <= 0` or `a <= 0`.
- **LOG-123** Written ratios are clamped to configured `min_ratio`/`max_ratio` (normally
  0.5–1.5). The math module carries fallback bounds 0.3–3.0, but all runtime paths pass
  the config limits.
- **LOG-124** `b` computed from a single point is clamped to 10–2000.
- **LOG-125** Curve fitting (`fit_hyperbolic`) uses `scipy.optimize.curve_fit` when
  available, with optional outlier filtering and optional `a` optimisation. If SciPy is
  unavailable (as in the packaged builds that exclude SciPy), fitting returns `None` and
  callers fall back as described below.
- **LOG-126** Outlier methods:
  - `std`: error > mean + threshold × standard deviation (minimum 4 points);
  - `iqr`: error > Q3 + threshold × IQR (minimum 6 points);
  - `percentile`: error above the given error percentile (minimum 4 points);
  - `none`: no filtering.
  Filtering always passes `min_points=4`. If filtering leaves fewer than two points, the
  original unfiltered points are used.
- **LOG-127** Data-quality metrics used by the visualizer/Auto-Fit:
  - ratio groups within ±0.02 of a group centre;
  - `distinct_ratio_groups` = number of groups;
  - `ratio_spread` = max ratio − min ratio;
  - `effective_points` = sum over groups of `1 + min(2, log2(count))`;
  - `quality_score = 0.6 * min(1, groups/8) + 0.4 * min(1, spread/1)`.
- **LOG-128** `should_suggest_manual_adjustment()` proposes manual review when average
  error > 1.5 s, max error > 3.0 s, R² < 0.7 with ≥5 points, too few distinct ratios,
  spread < 0.15, or average error > 0.8 s over ≥8 points.
- **LOG-129** Formula confidence from a multi-point fit is
  `0.7 * fit_confidence + 0.3 * quality_score`, clamped 0.3–0.95, where fit confidence is
  based on R² thresholds (0.95/0.85/0.70/else → 0.95/0.85/0.70/0.50).

---

## 12. Main processing pipeline

The GUI main window does **not** call `AutopilotManager.process_new_data()` (the engine
path used by the CLI). It implements the pipeline directly, as follows.

- **LOG-140** On a valid new result:
  1. Update the track, user times, AI best/worst, and read ratios in the UI.
  2. Persist the race session and AI results; abort if the fingerprint was already seen.
  3. If Harvest Data is ON, add one data point per AI driver and session.
  4. Update formulas for the current track/class from the new AI times.
  5. If Auto-Calculation is ON, add user laps, compute target times, calculate and clamp
     new ratios, write them to the AIW file, and save them to `applied_ratios` — unless
     that session is marked as a favourite, in which case the ratio is left untouched.
  6. Refresh the display and status.
- **LOG-140A** A favourite ratio prevents automatic result processing and AI-target
  recalculation from changing that session's ratio. User-lap storage, data-point
  harvesting, and formula updates still run.
- **LOG-141** Formula update in the main window (`_update_formula_from_new_data`) uses
  `a = 32.0` and computes `b` as the average of `T_ai - a / current_ratio` over all AI
  times for the session (best, worst, and every AI driver), then clamps `b`.
  It saves confidence `0.7` when at least two AI times exist, otherwise `0.5`.
- **LOG-142** The main-window formula update **overwrites** any existing formula lock and
  does not preserve its `a`, `vehicles_in_class`, quality metadata, or history semantics.
  This conflicts with the visualizer's formula locking feature.
- **LOG-143** The main window loads the stored formula's `a` and `b` for display. If no
  valid formula exists, it falls back to `a = 32.0`, `b = 70.0`.
- **LOG-144** The main window reads AI best/worst for the current **track only**, not per
  vehicle class, because `ai_results` has no class column.
- **LOG-145** Auto-calculation is independent for qualifying and race. Either can update
  without the other being present.
- **LOG-146** A new ratio is written only if it differs from the last known ratio by more
  than `0.000001` or the last ratio is unknown.
- **LOG-147** Out-of-range calculated ratios are clamped, written, and reported with a
  warning dialog. The written value is always the clamped value.
- **LOG-148** Successful writes set the panel's previous ratio value and enable `Revert`.
  Because panel updates themselves also record a previous value, an automatic change can
  enable Revert without a manual edit.
- **LOG-149** Race processing updates formulas even if the newly detected user class is
  still being propagated to the UI; the formula/class used can lag the race result by one
  GUI callback. The data points themselves use the per-driver class correctly.

---

## 13. Formula storage and updates

- **LOG-150** `FormulaManager` loads all valid formulas into memory at startup and reloads
  on demand (`reload_formulas`).
- **LOG-151** Saving a formula inserts the previous values into `formula_history`, then
  `INSERT OR REPLACE`s the current row.
- **LOG-152** Locking/unlocking saves a new formula row with `is_locked`/`locked_by_user`
  set and records history. Locking preserves `a`, `b`, confidence and metrics.
- **LOG-153** `update_formula_with_point()` respects a user lock: it returns the existing
  formula unchanged. Otherwise it:
  - creates a formula from one point (`a = 32`, `b` from the point) when none exists;
  - otherwise reads all `data_points` for the combo, appends the supplied point, and fits
    with the existing `a` fixed and no outlier filtering.
- **LOG-154** The CLI's `AutopilotEngine.process_race_data()` respects locks and uses
  `update_formula_with_point()`; the main GUI does not use this path.
- **LOG-155** Locked formulas still allow ratio recalculation from the locked `a/b` in the
  CLI engine; locking freezes the curve, not the ratio.
- **LOG-156** `update_formula_a_value()` exists but no GUI calls it. The visualizer edits
  `a` by saving a new formula directly.
- **LOG-157** Formula history retrieval is implemented but not exposed in any GUI.

---

## 14. AI target bands

- **LOG-160** AI targeting is a global setting (`ai_target_enabled`, `ai_target_band`,
  `ai_target_min_laps`, `ai_target_min_races`) stored in `cfg.yml`.
- **LOG-161** During normal result processing, when targeting is disabled, the target time
  is the effective user time (median of stored laps, or the current result's user time as
  fallback). When the user re-applies the target dialog's `Default (50%)` option, the
  latest stored user lap is used instead.
- **LOG-162** When targeting is a quartile band and enough samples exist, the target is the
  empirical order statistic of all AI lap times for the track/session:
  - `top_25` → position 0.125;
  - `second_25` → 0.375;
  - `third_25` → 0.625;
  - `bottom_25` → 0.875;
  interpolated between adjacent sorted times.
- **LOG-163** Readiness requires at least `ai_target_min_laps` valid AI laps and
  `ai_target_min_races` distinct races for the track/session. The sample counts are
  track-wide, not per class.
- **LOG-164** If a band is selected but not ready, the target falls back to the midpoint
  `best + 0.5 * (worst - best)` in the engine's helper, but the GUI's `get_target_time_for_combo`
  reports `active=False` and returns the fallback user time. The GUI therefore keeps using
  the user's time and displays `Target: unavailable`.
- **LOG-165** `min_drivers_per_race = ceil(min_ai_laps / max(1, min_ai_races))` is computed
  and reported but is not used to gate readiness.
- **LOG-166** Choosing a band in the main dialog immediately:
  1. saves `ai_target_enabled`/`ai_target_band` to `cfg.yml`;
  2. uses the latest valid stored user lap (or the most recent result's user time) for
     qual and race independently;
  3. computes the target time and then the ratio from the current formula;
  4. clamps, writes the AIW file, saves `applied_ratios`, and updates the panels.
  Sessions marked as favourites are skipped unchanged.
- **LOG-167** `Default (50%)` is a misleading label: it disables quartile targeting and
  maps the user's latest time through the formula. It does not force a 50% position.
- **LOG-168** If no valid user lap exists for a session, that session is skipped and the
  status reports the missing session(s).

---

## 15. AIW reading and writing

- **LOG-170** Reading a ratio looks only inside the `[Waypoint]` section, case-insensitively,
  and accepts optional parentheses around the number.
- **LOG-171** Writing a ratio replaces **every** occurrence of `QualRatio=` / `RaceRatio=`
  in the file (case-insensitive), not just the `[Waypoint]` one.
- **LOG-172** Before writing, `ensure_aiw_has_ratios()` adds missing `QualRatio = 1.000000`
  and `RaceRatio = 1.000000` after `[Waypoint]` (or after `BestAdjust` when present). It
  creates the original backup first.
- **LOG-173** Writes are atomic: content is written to a temporary file in the same folder,
  fsynced, renamed over the target, and the directory is fsynced where supported.
- **LOG-174** After writing, the file is re-read and the new value must be found; otherwise
  the update is reported as failed.
- **LOG-175** Read-only AIW files are rejected before writing.
- **LOG-176** Missing or ambiguous AIW layouts are not guessed. The main manual-edit path
  has an additional recursive first-match fallback; that fallback can choose arbitrarily
  when several AIWs exist.
- **LOG-177** AIW writes can fail while GTR2 holds the file; there is no retry beyond the
  atomic-write retry of the temporary file replacement.

---

## 16. Applied ratios and restoration

- **LOG-180** Every ratio written by the main window (automatic, AI target, manual edit,
  revert, favourite confirmation) is saved to `applied_ratios`.
- **LOG-180A** Creating a favourite writes the currently displayed ratio to the AIW file
  (with backup), records it in `applied_ratios`, and stores it in `favourite_ratios`.
  Removing a favourite deletes only the `favourite_ratios` row.
- **LOG-181** The visualizer does **not** save `applied_ratios` when it writes a ratio.
  Consequently the main window's "last applied" value can be stale after a visualizer edit.
- **LOG-182** When a track/class is selected manually, the main window:
  1. reads the current AIW ratios;
  2. then overrides each session with the newest `applied_ratios` value for that
     (track, class, session), when one exists;
  3. then overrides a session with its `favourite_ratios` value when one exists.
  The `last ratio read` line continues to show the AIW value.
- **LOG-183** If no saved applied ratio exists, the AIW value is used.
- **LOG-184** The main window keeps a cached AIW path per track after a result or manual
  track selection; other code paths re-resolve the AIW when the cache is missing/stale.

---

## 17. Manual ratio editing and revert

- **LOG-190** Manual editing from the main panels is allowed only when Auto-Calculation is
  OFF. Otherwise the user gets an "Auto-Ratio Enabled" warning and nothing is written.
- **LOG-191** The entered value is clamped to the configured ratio limits. If clamping
  occurs, the user is warned and the clamped value is written.
- **LOG-192** Manual edits write the AIW, update the panel/last-read value, record
  `applied_ratios`, and store the previous value for Revert. If the session is a
  favourite, the stored favourite ratio is updated to the new value. Manual edits do
  **not** add a user lap and do **not** update the formula.
- **LOG-193** Revert writes the previous value to the AIW, records it in `applied_ratios`,
  updates the panel, and disables itself. If the session is a favourite, the stored
  favourite ratio is updated. It does not add data or update formulas.
- **LOG-194** If no track exists, manual edit/revert reports that an AIW file cannot be
  found. If the track exists but the AIW cannot be resolved, the write is refused.

---

## 18. Visualizer logic

- **LOG-200** The visualizer lists tracks from the database plus every AIW file on disk,
  and classes from `vehicle_classes.json` plus `data_points`/`formulas` for the selected
  track. Tracks/classes with no data are selectable and shown in grey. Selecting one
  shows the default/empty graph and panels.
- **LOG-201** Class rows show the same data-quality score as the main window.
- **LOG-202** The visualizer watches the `.db` file and reloads current data/formulas/graph
  after external changes. It ignores change notifications caused by its own writes; a
  re-entrancy flag plus a debounce timer prevents loops. WAL-only changes are not watched.
- **LOG-203** "Invalid" points are points whose current-formula prediction differs from the
  actual lap time by more than 2.0 s. Invalid points are grey, selectable as a group, and
  deletable. This status is visual only; it does not change data automatically.
- **LOG-204** Point selection supports single, Ctrl/Shift multi-select, selection mode,
  select-all, select-all-qual, select-all-race, select-invalid, and select-all-with-same-ratio.
- **LOG-205** Deleting points removes only `data_points` rows for the selected ids. It does
  not refit or delete formulas. The user must use Auto-Fit afterwards.
- **LOG-206** Editing a point through selection is not supported; points can only be viewed
  and deleted from the graph.
- **LOG-207** `Calculate Ratio` in a session panel:
  1. requires a user time;
  2. computes `R = a / (T - b)`;
  3. clamps to config limits with confirmation;
  4. saves the current a/b formula if the user edited it;
  5. resolves and writes the AIW ratio;
  6. updates the stored favourite ratio if the session is a favourite;
  7. adds the user lap to `user_laptimes`;
  8. calls `update_formula_with_point()` with that ratio/time;
  9. reloads the display and updates lock status.
- **LOG-208** `Edit` on a user time adds a `user_laptimes` row at the current ratio and
  calls `update_formula_with_point()`, then reloads the median and graph. It does not write
  the AIW.
- **LOG-209** Auto-Fit is implemented inside `SessionPanel`:
  1. requires ≥2 data points;
  2. reads all points for the combo;
  3. computes data-quality metrics;
  4. fits with configured outlier method and `optimize_a=True`;
  5. retries without outliers if the first fit fails;
  6. falls back to `a = 32` and mean `b` with manual error statistics if SciPy is missing;
  7. shows the result dialog;
  8. on `Apply Formula`, saves the formula to the database and updates the panel.
  It does not write the AIW file. The connected `FormulaVisualizer.on_auto_fit` handler is
  dead code because `auto_fit_requested` is never emitted.
- **LOG-210** Locking a formula from the visualizer persists `is_locked` / `locked_by_user`.
  It disables panel a/b editing and Auto-Fit. It does not stop the main program from
  overwriting the formula (LOG-142) or from recalculating the ratio.
- **LOG-211** `show on graph` toggles curve/data visibility per session without changing
  stored data.
- **LOG-212** A formula is "default" when no valid formula exists. Default curves are
  dashed grey and labelled `(default)`; otherwise curves use the qualifying/race colours.
- **LOG-213** The visualizer's current ratio label shows the latest stored user-lap ratio
  for the selected combo (or the AIW-applied ratio passed by the main window), not
  necessarily the current AIW value.
- **LOG-214** When the graph is first opened with an initial track/class passed from the
  main window, the visualizer emits the selection after a 100 ms timer. Without initial
  arguments, the first auto-selected combo may not emit a selection; pressing Refresh
  fixes it.

---

## 19. Setup data-maintenance logic

- **LOG-220** Track rename updates `data_points.track`, `race_sessions.track_name`,
  `formulas.track`, `user_laptimes.track`, `applied_ratios.track`, and
  `favourite_ratios.track` in one transaction. It does not update `race_sessions.track_folder`
  or `race_sessions.aiw_file`.
- **LOG-221** Track merge is implemented as "update every source row to the target track".
  Source formulas are deleted rather than moved, so a target formula for the same
  class/session is not overwritten and the merged data can be refitted later. Source
  favourites are deleted; applied ratios are moved to the target track.
- **LOG-222** Track delete removes `data_points`, associated `ai_results`, `race_sessions`,
  `formulas`, `user_laptimes`, `applied_ratios`, and `favourite_ratios` for the track.
- **LOG-223** Vehicle class reconciliation runs when `vehicle_classes.json` is saved:
  it detects vehicles that changed class, updates `data_points.vehicle_class` for rows
  with a matching `vehicle_name`, and deletes formulas for the old and new class on the
  affected tracks. It does not update `applied_ratios` or `user_laptimes`, and it cannot
  move legacy rows with NULL `vehicle_name`.
- **LOG-224** Because formulas are keyed by class, moving data points between classes
  deletes the old and new class formulas on affected tracks so they can be rebuilt from
  the moved/remaining data. There is no automatic refit in the setup tab itself.
- **LOG-225** Moving a vehicle out of all classes sends its data points to `Unknown`.
- **LOG-226** Renaming a vehicle updates its `data_points.vehicle_name` to the new name;
  it does not move points to `Unknown`.
- **LOG-227** The setup data-point editor (`Laptimes and Ratios`) can change a point's
  track, class, ratio, time, or session, or delete points. It does not update formulas,
  applied ratios, user laps, or data-quality caches.
- **LOG-228** CSV import inserts `User Vehicle` directly as `vehicle_class` and a midpoint
  time. It does not run vehicle classification and does not invalidate formulas.
- **LOG-229** Backup restore copies `<stem>_ORIGINAL<suffix>` back to the matching AIW.
  It finds the track by folder/name, offers Save As when not found, and does not update
  `applied_ratios` or in-memory ratios.

---

## 20. CLI logic

- **LOG-240** `dyn_ai_cli.py --file <path>` or `--directory <dir>` imports results without
  a GUI. Without `--apply` it only harvests sessions/points; with `--apply` it also calls
  `AutopilotManager.process_new_data()` for each file.
- **LOG-241** The CLI uses the same config, database, extractor, classification, and
  duplicate fingerprint rules as the GUI.
- **LOG-242** The CLI targets quartile bands from the same config keys and reports ratio
  success per file.

---

## 21. Logging and diagnostics

- **LOG-250** All three programs initialise rotating file logging plus a console handler.
  The main program explicitly sets `DEBUG` on the root logger; the UI itself logs mostly
  at INFO/DEBUG.
- **LOG-251** The file monitor, extractor, AIW resolver, formula engine, and setup actions
  log their decisions, including AIW ambiguity, parse failures, clamping, and duplicate
  results.
- **LOG-252** The setup Logs tab reads the newest `dyn_ai_*.log`, filters by level, and
  keeps up to the user-selected number of lines. It never edits or deletes log files
  except via the log manager's two-file retention rule.

---

## 22. Cross-component consistency rules

- **LOG-260** The same track/class/session string keys must be used by main, setup,
  visualizer, and CLI. Track id is the canonical path below Locations
  (`Folder/Stem` or nested `Folder/Subfolder/Stem`); session is `qual`/`race`; class is the
  classification result or `Unknown`. The user-visible header track name is the GDB
  `TrackName`, resolved on display only.
- **LOG-260A** The main window shows `AI Level (PLR)` from the PLR `AI Driver Strength`.
  This is independent from the two AIW ratios and is additional information only.
- **LOG-261** The database is the single source of truth for data points, formulas,
  user laps, applied ratios, and favourite ratios. The AIW file is the source of truth for
  the ratio currently used by GTR2.
- **LOG-262** The main window prefers the stored "last applied" ratio for display, then a
  favourite ratio if one exists, while the AIW file is authoritative for what the game
  will use. These can diverge after an external/visualizer edit.
- **LOG-263** Formula ownership is split: the main GUI writes formulas with a fixed
  `a = 32`; the visualizer/CLI can write fitted `a/b` and locks. There is currently no
  single enforcement point for locks or `a` preservation.
- **LOG-264** A vehicle move changes data-point ownership and deletes affected class
  formulas. Applied ratios and favourites are not changed by the move.
- **LOG-265** Track display names come from GDB `TrackName`; database keys remain
  canonical paths below Locations. Renaming a canonical database key is only safe when it
  still resolves to the same AIW file.
- **LOG-266** The auto-calculation toggle is a global runtime switch and is not persisted.
  A per-combo favourite is persistent, freezes only that session's ratio, and skips both
  automatic result processing and AI-target recalculation for that session.

---

## 23. Verified logic gaps and outdated descriptions

- **LOG-300** `ARCHITECTURE.md` says the Autopilot Engine is the core processing path for
  the main window. In reality the GUI has its own pipeline (LOG-140…149); the engine path
  is used only by the CLI and by the visualizer's formula/ratio helpers.
- **LOG-301** `ARCHITECTURE.md` implies the main window respects formula locks/quality;
  it does not (LOG-142).
- **LOG-302** `ARCHITECTURE.md` lists `outlier_min_points` as an active setting; it is
  loaded but unused (LOG-014).
- **LOG-303** `ARCHITECTURE.md`/`Features.txt` say manual track selection uses available
  AIW files; both selectors now do so, including no-data tracks (LOG-064).
- **LOG-304** `core_formula.py` is legacy and imports names (`hyperbolic`,
  `predict_ratios`, `fit_curve`, etc.) that no longer exist in `core_math.py`. No runtime
  module imports it; only old tests do. It must not be treated as current functionality.
- **LOG-305** `get_results_file_path()` is a legacy fixed `raceresults.txt` path and is not
  used by the monitor.
- **LOG-306** `ai_results` lacks the `vehicle_class` column that some code checks for, so
  AI time ranges and target bands are track-wide rather than class-specific.
- **LOG-307** Track rename/merge/delete now maintain `applied_ratios` and
  `favourite_ratios`. Visualizer ratio writes still do not maintain `applied_ratios`
  (LOG-181).
- **LOG-308** Formula lock state can be silently overwritten by new race results from the
  main program (LOG-142).
- **LOG-309** Vehicle moves now delete affected class formulas and renames update stored
  `vehicle_name`; legacy rows with NULL `vehicle_name` still cannot be moved.
- **LOG-310** `vehicle_classes.json` written by setup and read by runtime can resolve to
  different files if the programs are launched from different working directories; the
  setup tab falls back to the current directory when its preferred import fails
  (LOG-024 and GUI-134).
- **LOG-311** The packaged executables exclude SciPy, so curve fitting normally uses the
  fallback fixed-`a` path rather than a true two-parameter fit.
- **LOG-312** The visualizer's `FormulaVisualizer.on_auto_fit` path is dead code; Auto-Fit
  is handled in `SessionPanel` (LOG-209).
- **LOG-313** The main track selector now lists filesystem AIW files, so a fresh
  database can still show tracks with no data. Track/class search filters both display
  names and canonical ids.
- **LOG-314** The main window's `AI Level (PLR)` display reads the PLR on startup and after
  result processing; it does not watch the PLR file in real time.
