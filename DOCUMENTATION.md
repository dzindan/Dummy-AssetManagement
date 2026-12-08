# Asset Management Tool — Documentation

An offline IT asset management and hand-over form tool built for Shinhan Bank
Vietnam's branch equipment tracking. It runs as a small local web app (no
internet connection required), and can optionally be shared by several
computers on the same office network.

---

## 1. What it does

1. **Cleans and normalizes** messy per-branch Excel asset reports (inconsistent
   sheet names, column order, and device-name spellings) into one consistent
   database.
2. **Looks up a user by ID, or an asset by Serial/Service Tag**, and
   generates a printable Hand-Over / Receiving form (`.docx`), pre-filled
   from the asset and user data, with a full review step before anything is
   finalized, and a permanent log of every hand-over.
3. **Detects month-to-month changes** automatically, right on the Import
   Data page, the moment a new monthly report is uploaded (added / removed /
   changed equipment per branch, vs. that branch's previous import),
   exportable to Excel.
4. **Visualizes trends**: the Dashboard's "Assets by Branch (by month)" table
   shows every branch's asset count for each month (Jan-Dec) of a selectable
   reporting year, with every month's actual added/removed vs. the one
   before it (matched by asset identity, not a naive count difference - see
   §4). A separate "Year Comparison" panel shows each year's end-of-year
   total and its change vs. the year before. Click a branch name for its own
   page — the same idea broken down by device type (still a rolling 6-month
   window there),
   alongside the trend chart, current asset list (linking to **Manage
   Assets** for filtering/editing), and Excel export.
5. **Tracks a user's equipment over time**: the **User History** page shows
   every month a person appears in an import, with what was added/removed
   compared to the previous month — e.g. June: A1/A2/A3 → July: B1/B2/B3.
   Each added/removed device also shows who it came from / went to. The
   same page can instead search by **Serial / Service Tag** (Device
   Handover History): one device's chain of holders over time, one row per
   continuous stretch with the same user. Both modes export to Excel.
6. Can run on **one computer as a shared server**, with everyone else on the
   same network just opening a browser — no install needed on their end.
7. **Data storage location is configurable** (Settings → Data Storage
   Location) — redirect the database and generated files to a different
   drive or a shared network folder at any time; existing data is moved
   automatically.
8. **Every import is logged** (Import Data → View Import History) — a
   permanent audit trail of every branch-codes/user-IDs/asset-report/Total
   Asset import ever run, with timestamp, source file, row count, and
   success/error.
9. **Catches duplicate-content files before importing them**: if two files
   selected for the same Monthly Asset Reports upload are byte-for-byte
   identical (the same report saved under two names, a duplicate download,
   etc.), a confirmation step lets you pick which one to actually import
   instead of silently importing the same data twice.
10. **Warns before re-importing the same period**: if a file's branch
    already has an import recorded for the Reporting Month you're about to
    use (most often from forgetting to change that field away from today's
    pre-filled default), a warning shows the existing import's date and row
    count before anything happens. Each such file has an **Import** tickbox
    (unticked = **skipped**), and the files with no conflict are listed
    separately and always imported - so a bulk import with a few
    already-imported branches can skip those and still bring in the rest.
    **Import All Anyway** imports every file (adds a new import on top,
    nothing overwritten), or go back and fix the month. This
    only catches "same branch, same period" - it can't tell whether the
    *content* actually changed, so an intentional corrected re-upload for
    the same month still shows this warning; that's expected.
11. **Saves every diff report permanently**: the `asset_diff_report.xlsx`
    produced by a Monthly Asset Reports import (see #3) is automatically
    archived to disk the moment it's generated — Import Data → **Saved Diff
    Reports** lists every one ever produced, newest first, with a Download
    link, so it can be pulled up again without re-importing or hunting for
    the original Cleaning Report page.
12. **Grouped navigation**: the top menu collapses related pages into
    dropdowns — **Assets** (Manage Assets, Manage CCTV, User History,
    Network Check, CUCM Phone Scan, Disposal Check) and **Hand-Over** (Lookup & Hand-Over,
    History) — alongside standalone Asset Dashboard, CCTV Dashboard, Import
    Data, and Settings links, so related functionality
    lives in one place instead of a long flat list. The **Settings** page itself is split into
    tabs (My Account, General, Branch Aliases, Device / Status / Model
    Mapping, CUCM, Data & System) showing one group at a time. Each panel
    in `settings.html` carries `data-settings-tab`. The mapping tabs show
    their unmapped counts as badges. The open tab is remembered in
    sessionStorage, so a Save (POST-redirect-GET) lands back on it, and a
    redirect with a panel's `#id` (e.g. `#device-mapping`) opens that
    panel's tab. A tab with nothing the account may see isn't offered.
13. **Network Check** (Assets → Network Check): either picks a branch and
    pings every IP address recorded against that branch's current assets
    ("By branch"), or pings every address in a free-typed IP range/CIDR
    ("By IP range", e.g. to sweep a subnet for devices that were never
    imported at all - see §Network Check comparison below). For every
    machine that responds, pulls its PC serial number/model, monitor serial
    number/model, MAC address, and currently logged-on user straight off the
    network (no agent installed on the target - `ping`, `quser`, and
    PowerShell `Get-WmiObject` over WMI/RPC) and compares the serials/models/user
    against what was imported, flagging MATCH / MISMATCH / N/A per field
    (MAC address is shown for reference only - nothing imported records one
    to compare against). Exports to Excel. Each mismatched value gets its own
    **Update** button - clicking it writes the live-scanned value into the
    database immediately (no re-import needed); **Update All Mismatches** /
    **Ignore All** above the table apply that same action in bulk once
    every mismatch on screen has been reviewed. Every actual write is
    recorded to `network_check_log`, viewable from the page's **View Update
    Log** link (when, which asset, old value, new value).
    This only works for machines reachable from wherever the tool is
    running - same LAN or VPN, WMI/RPC not blocked by firewall, and an
    account with admin rights on the target machines; an unreachable branch
    just shows every IP as "No response," which is a network/permissions
    condition, not a data problem. See §4 for how live results are matched
    against imported rows.
    A **Scan hardware** checkbox (checked by default) can be unchecked to
    skip the WMI hardware queries entirely - by far the slowest step per
    host - for a much faster pass when only "is it alive / who's logged in"
    is needed. The hardware-derived columns show "Not scanned" instead of a
    bare "-" when this is off, so that's never confused with a live read
    that came back empty.
14. **Export duplicates to Excel**: wherever duplicate serials are shown -
    the per-import Cleaning Report, and the system-wide Duplicate Check
    page - an **Export to Excel** link downloads exactly those flagged rows
    (Serial, Branch, Device, Model, Full Name, User ID, Status, Asset ID).
15. **Bulk delete**: Manage Assets, Duplicate Check, and the Cleaning
    Report's duplicate section all have row checkboxes, a "select all on
    this page" checkbox, and a **Delete Selected** button - for clearing
    out several duplicate/junk rows in one action instead of one at a time.
16. **Multi-select filters on Manage Assets**: Branch, Device, and Status
    are each a checkbox dropdown instead of a single dropdown - pick several
    branches, several device types, or several statuses at once (OR'd
    together within each field, AND'd across fields), instead of filtering
    one value at a time.
17. **Status Mapping** and **Model Mapping** (Settings): full parity with
    Device Name Mapping - a standard list (Status seeded with WAREHOUSE/
    USING LOCAL/USING INTERNET; Model seeded with ~40 common models grouped
    by manufacturer: Dell, HP, Cisco, Samsung, Synkey, Kodak, Lenovo,
    Logitech), an alias table for known spelling variants, and an
    **Unmapped** pool (drag-and-drop or dropdown+Assign, same UI as
    devices) for anything a cleaning report doesn't recognize. Unlike
    Device Name Mapping, both are normalized **at import time** - the
    Status/Model columns get rewritten to their canonical form, with the
    original text preserved in `status_raw`/`model_device_raw` for
    traceability (same pattern as `device_name_raw`). Manage Assets' Status
    filter and the asset edit form's suggestion dropdown both read from the
    Status standard list; existing rows imported before this feature
    existed were retroactively queued into the Unmapped pools on first
    startup after upgrading (see §4), so nothing already in the database is
    invisible to it. A **"Check All for Unmapped Values"** button (top of
    the mapping section) re-runs that same startup self-heal on demand for
    all three columns (Device/Status/Model) against every current asset -
    for values that bypassed import entirely (hand-edited in Manage Assets)
    or a database that's never been restarted since an alias was added.
18. **Login + role-based permissions** (Settings → Manage Users & Roles):
    every user logs in; a one-time `/setup` page creates the first Admin
    account on an empty database. Three built-in roles (Viewer/Editor/
    Admin) are seeded automatically, and an Admin can create additional
    **custom roles** with any combination of permissions. Any account can
    self-service a forgotten password via a **security question** (Settings
    → My Account → pick one of 5 fixed questions and set an answer; "Forgot
    password?" on the login page asks it back) rather than needing another
    Admin to reset it. See §8 for what this login system does and doesn't
    cover.
19. **Handover Date normalization**: whatever shape the source value came in
    - a full date, just a year, just a month+year, or nothing at all - the
    stored value is always either **dd/mm/yyyy** or the literal string
    **"NA"**, at every write path (import, manual Asset Edit, the hand-over
    form's own stamping). See §4 for the exact rules and how existing data
    migrates.
20. **Usage Duration** column (Manage Assets, Branch Detail, and their
    Excel exports, right next to Handover Date): a computed "how long has
    this been in use" figure - a plain calendar-year count (current year
    minus the Handover Date's own year), not a day-accurate elapsed time. A
    blank/"NA"/unparseable Handover Date shows as blank rather than a bogus
    "0 years". See §4 for where the year is actually read from.
21. **Activity Log** (Settings → Activity Log): a general-purpose audit
    trail (`activity_log` table, `db.log_activity()`) for every hand-edit
    that doesn't already have its own dedicated log page - Manage Assets
    edits (field-level old/new value, only for fields that actually
    changed) and deletes, Settings/Mapping changes (branch aliases, device/
    status/model standard names and aliases, data storage location), and
    Users & Roles changes (accounts, roles, permissions). Records who did
    it (`performed_by`, the logged-in account's username) and when.
    Filterable by category, exportable to Excel. Imports keep their own
    Import History (§ import_log, now also recording `imported_by`) and
    Network Check keeps its own log - this doesn't duplicate either. Hand-
    over forms record who generated them in `handover_records.created_by`
    directly rather than through this table, since History already is
    their dedicated log.
22. **CUCM Phone Scan** (Assets → CUCM Phone Scan): queries a Cisco Call
    Manager (CUCM) directly over its AXL/RisPort70 API for currently-
    registered IP phones (by extension mask, IP mask, or model), rather
    than only checking phones already sitting in imported data - finds
    phones CUCM knows about even before they're imported into Manage
    Assets. Each phone's serial number is scraped from its own embedded web
    page (CUCM's API doesn't expose serial numbers). Cross-checks every
    scanned phone against the current Manage Assets state by IP: Serial and
    Model both get a MATCH/MISMATCH/NOT IMPORTED badge - Model comparison
    runs the live model name through the same Model Mapping standard-name
    table used at import time, not an ad-hoc rule. An **Auto-split scan**
    option splits the query across configurable number-mask ranges
    (Settings → CUCM Connection) to work around CUCM's ~1000-device-per-
    request limit. Connection details (CUCM IP, AXL username/password,
    optional local WSDL path, auto-split ranges) live in Settings → CUCM
    Connection - the AXL password is never written in plaintext to the
    Activity Log, only that it changed, nor stored in clear text: since
    2026-12-01 (user) it is DPAPI-encrypted for this machine in
    local_settings.json (`cucm_axlpassword_enc`, `cucm.save_axl_password` /
    `axl_password`), never in settings.json or a backup; a clear-text one
    (older version, restored backup) is encrypted and removed at start /
    first read; a PC sharing the data folder enters it once itself.
23. **CCTV tracking**: a branch's monthly asset report file often has a
    separate CCTV sheet (DVRs/recorders and monitors, with camera count,
    HDD count, HDD capacity, location). Importing the file picks it up
    automatically as its own `cctv_report` batch - no separate upload. Three
    places show it:
    - **CCTV Dashboard** (top menu): the same layout as the Asset
      Dashboard, but for CCTV - a trend line chart per device type plus
      a **Cameras** series, one small chart per type, a Year Comparison
      panel, and a **Compare by Branch** tree (one row per branch with
      DVR/Recorder count and Camera / HDD Count / HDD Capacity totals;
      expand for the individual units and a month-by-month breakdown with
      +/- deltas). **Export to Excel** downloads the Compare by Branch data
      plus the trend sheet.
    - **Manage CCTV** (Assets → Manage CCTV): the CCTV version of Manage
      Assets - a paginated, filterable table (branch, device, status,
      free-text search) with Edit / Delete / bulk delete (needs the
      `edit_assets` permission) and Excel export. Edits and deletes go to
      the Activity Log under the "Manage CCTV" category.
    - **Branch Detail**: a CCTV section under the asset trend chart
      (summary tiles, its own trend chart, month table, CCTV Breakdown by
      status) and a separate **Export CCTV to Excel** button.

    DVRs/monitors from the CCTV sheet also appear in Manage Assets as
    ordinary equipment (see §4 CCTV), so a branch's inventory includes its
    recording gear. Editing a device's shared fields (serial, model,
    status, ...) in either Manage CCTV or Manage Assets updates the other
    one too.

    **Deleting** (user's rule 2026-10-09, `db.delete_asset_rows`): deleting
    a device in Manage Assets or Manage CCTV deletes it on **both sides**
    (the CCTV <-> asset mirror) and in **every month** (same branch_no +
    asset_key, as hand fixes), expanded until nothing new is linked; the
    confirm box says so and every deleted row is logged with its period and
    why it went ("selected" / "same device, other month" / "linked ...").
    In a month that already has a row of that key being deleted no other
    row of the same key is added, so two no-serial twins (same user/model)
    in one month stay apart. Duplicate Check and the import's Cleaning
    Report delete only the row and its linked row (their rows share a
    serial on purpose). A later monthly import that still lists the device
    brings it back for that month.

    **CCTV and DVR devices are counted separately from assets** (user's
    request 2026-10-05): the Asset Dashboard's Assets total, its trend
    charts, Assets by Branch table, Year Comparison and Excel export, and
    Branch Detail's asset count, trend chart, month table and Device Type
    Breakdown all leave devices named `DVR/CCTV RECORDER` or `CCTV` out.
    Everything else stays an asset - including a CCTV sheet's monitor. The Dashboard shows it on its own
    "CCTV / DVR (counted separately)" tile (links to the CCTV Dashboard);
    Branch Detail's header says "(+ N CCTV/DVR counted separately)".
    Listings are unchanged - Manage Assets, Branch Detail's Current Assets
    table, row exports and Lookup still show every row. See §4 CCTV.
24. **Disposal Check** (Assets → Disposal Check, 2026-10-08): upload a
    disposal / fixed-asset inventory list exported from Aither (FA/WT list:
    Branch ID, FA/WT Name, Ref. Number, Classification, Serial number/
    Specification, Inventory Status, Remark/Suggestion, GAD opinion) and
    check it item by item against this app, by serial (`app/disposal.py`,
    `routes/disposal_check.py`). Read-only - nothing in the database
    changes.
    - Every sheet with a header row (top 10 rows) holding a Serial column
      and a Name or Ref. Number column is read; a second header line under
      merged cells (blank, or Aither repeating the header text) is skipped.
      An item on several sheets (same Ref. Number - Aither's sheet2 of new
      working tools is also copied under sheet1) counts once, remark/GAD
      merged.
    - By default only items **marked for disposal** are shown: "Disposal"
      (or "thanh lý") in Remark/Suggestion or GAD opinion; one click shows
      the whole list.
    - Result per item, worst first: **Still in use** (in the branch's
      current assets but status USING ..., user shown), **Different
      branch** (current at another branch than the list's Branch ID),
      **Not in current assets** (imported before; last period/branch/status
      shown), **Not in the app** (never imported), **Duplicate serial on the
      list** (another list item - marked or not - has the same serial; e.g.
      a PC to dispose carrying a printer's serial in Aither), **OK** (current,
      same branch, not USING), **No serial - not checked** ("N/A":
      furniture, software...). A duplicate is also noted on worse results.
    - Badges filter by result; each app match links to its asset's edit
      page; **Export to Excel** downloads the current view (list columns +
      result, note and the app's branch/device/model/user/status/period).
    - **History** (on the same page): every check is saved in
      `disposal_checks` (data.db) - when, who, file name, branch IDs,
      item / marked counts, result counts, and every item's result as it was
      at check time (`items_json`). Opening an old check (`/disposal-check/
      <id>`) shows that snapshot, not a re-check against today's data (user's
      choice 2026-10-08) - re-upload the list for a fresh check. The uploaded
      file is kept in the uploads folder (`disposal_<random>.xlsx`, column
      `stored_name`) and can be downloaded again from the result page.
    - First real list (8064 Tran Duy Hung, Oct 2026): 520 items, 53 marked
      for disposal - 25 OK, 8 still in use, 3 duplicate serials, 17 without
      serial.
25. **Branches vs Head Office on the Dashboards** (2026-10-14): the Asset
    Dashboard and the CCTV Dashboard each have an **All / Branches / Head
    Office** switch at the top (`?scope=`, `""` / `branch` / `ho`). It
    narrows the whole page - tiles, both by-month tables, Year Comparison,
    every trend chart, Recent Hand-Over Forms, the CCTV Compare by Branch
    tree - and its **Export to Excel** (file name gets `_branch` / `_ho`).
    The selected report year and sort carry over; the CCTV tile on the Asset
    Dashboard opens the CCTV Dashboard on the same scope.
    - **Which unit is which** (`queries.unit_group_sql`, one SQL expression
      used by every filter and by Settings, so they can't disagree):
      `branches.unit_group` if set by hand (`BRANCH` / `HO`), otherwise by
      name - "BRANCH" or "TRANSACTION OFFICE" as a whole word in `eng_name`
      = Branch, anything else (departments, divisions, teams, every
      "... CENTER", HEAD OFFICE, custom C-units) = Head Office. On the real
      data 2026-10-14: 55 Branch / 94 Head Office units; 2026-10-15 HNCMC
      (7905, HA NOI CORPORATE MARKETING CENTER) set to Branch by hand -
      the user counts 56 branches (it sends its own branch-style report).
    - **Settings → Branch Aliases → Unit Groups** (`#unit-groups`) lists
      every unit with an Auto (→ what the name gives) / Branch / Head
      Office choice and a filter box; Save writes only changed units, each
      logged to the Activity Log (`Changed unit group`, AUTO ↔ BRANCH/HO).
      Needs `manage_mappings`. Re-importing the branch code list keeps
      the choice (its upsert doesn't touch `unit_group`).
    - **Rows whose branch didn't resolve** belong to neither group - they
      only count under All. So All = Branches + Head Office + unresolved.
    - The scope value is matched against a fixed list
      (`queries.normalize_scope`) and the SQL is built only from those fixed
      values; anything else means All.
26. **Branch reports and the HO report are imported separately**
    (2026-10-15): Import Data section 3 takes a unit's own monthly report,
    section 4 the HO consolidated `Monthly Report ddmmyyyy.xlsx`. Each
    refuses the other's file (`importer.find_ho_report_sheet`: the HO file's
    "Equipment list detail" sheet has a `Dept` column besides `BRANCH /
    DEPT`). Every batch records which path made it in
    `import_batches.report_source` (`BRANCH` / `HO`), and "current state",
    trends, month tables, Branch Detail and diffs keep the two apart - see
    §4 "Report source". Before this, the HO report had only been loaded
    once by a one-off script (2026-10-01), and its few September rows for
    HO CHI MINH BRANCH (8009, two staff whose devices sit at HO) replaced
    that branch's own August report: the Dashboard showed 6 assets instead
    of 310.
    - **HO import** (`importer.import_ho_report`, route
      `import_data.upload_ho_reports`): one batch per unit. A row's unit,
      the rule the user set for the first HO import (2026-10-01): its USER
      ID's unit in the User IDs list, else the `Dept` column, else `BRANCH
      / DEPT`, each mapped through the branch list (aliases, exact names -
      no guessing); a candidate that is a unit sending its own monthly
      report is skipped, and a row with nothing but such units is left out
      (shown per unit on the result). Rows nothing maps stay unresolved and
      queue in Settings → Branch Aliases. Period: the form's Reporting
      month, or blank = the date in the file name.
    - Exception (user's call, 2026-10-15): SCMC sites are counted by
      location - a `BRANCH / DEPT` that maps to a unit named `SCMC ...`
      (C001 SCMC PICO, C002 GOLDEN PALACE, C003 DALI, ...) comes before the
      user's unit; otherwise most of those devices would land on 8160 SMART
      CREDIT MARKETING CENTER, the unit of their users.
    - **Replaced 2026-11-11 (user)** - the two rules above no longer apply.
      Now: a row whose `BRANCH / DEPT` maps to Northern Head Office (8136,
      "NORTHERN HO") or to a unit that sends its own monthly report (e.g.
      HNCMC 7905) goes to that unit; EVERY other row is HEAD OFFICE (8061) -
      SCMC sites, Contact Center, RAMC... included - with its `Dept` column
      stored as the row's Position (the `BRANCH / DEPT` text when `Dept` is
      empty, e.g. "SCMC PICO"). The user's unit no longer matters. A unit's
      own report for a month is the truth for it: the HO import leaves out
      that unit's rows when its own report for the period is already in
      (`skipped_own_report`), and `import_asset_report` deletes the HO
      report's rows of that unit + period when its own report comes in
      later (`importer.drop_ho_rows`). Period: **the month folder the file
      sits in** - the date in the name is when it was sent, so a blank
      Reporting month = the month before it (`ho_report_period`:
      "Monthly Report 18092026" = 2026-08; was 2026-09).
    - Since 2026-10-07 the branch list match is exact, while the first HO
      import used substring guessing; many `Dept` texts ("CREDIT PLANNING",
      "ICT DEV", "DS", ...) no longer map and fall through to `BRANCH /
      DEPT` (mostly HEAD OFFICE 8061) unless aliased. Only rows whose user
      isn't in the User IDs list are affected. 2026-10-15: 53 aliases added
      for these texts - names that clearly match a unit, the rest by the
      unit most of the users writing that text belong to. "DS" (Shinhan DS,
      which substring guessing had put on 7906 FUND SERVICE TEAM), rooms,
      warehouses and ties (ICTD, RETAIL LENDING, CMC, ...) are left
      unaliased on purpose and fall to HEAD OFFICE.

---

## 2. Architecture

- **Backend**: Python + Flask, serving server-rendered HTML (Jinja2
  templates) — no separate frontend build step.
- **Storage**: split across `data.db` (business data), `logs.db` (audit
  logs, attached to `data.db` via `ATTACH DATABASE` inside
  `get_connection()` so every existing transaction boundary is unchanged),
  `settings.json` (portable settings), and `local_settings.json`
  (machine-local: `secret_key` and the two folder paths — fixed at
  `%LOCALAPPDATA%\AssetManagementTool\`, never redirected, never copied on
  migration). See §5 for the full layout and why it's split this way; §8
  for the DB's concurrency characteristics. Chosen because this is a
  small-team internal tool.
- **Charts**: interactive line charts, one line per device type, with
  clickable device/branch slicer chips (hiding a line rescales the y-axis
  to the lines that are left), plus a grid of small one-series charts, one
  per device type, beneath each combined chart. Hand-rolled (`app/charts.py` shapes the data server-side into a
  small JSON payload; `app/static/trend_chart.js` draws the SVG and wires
  hover/click client-side) — no JS charting library, so the app stays fully
  offline with nothing to bundle or fetch.
- **Hand-over documents**: generated with `docxtpl`, from a template that is
  the bank's actual `HAND OVER FORM - 2025.docx`, edited in place (not
  rebuilt from scratch) so its fonts, logo, and layout are untouched — see
  §6.
- **Packaging**: PyInstaller `--onefile` produces a single
  `AssetManagementTool.exe` that bundles the Python runtime, all templates,
  static assets, and the docx template. No Python installation is required
  on a machine that just runs the `.exe`.

### Project layout

```
app/
  __init__.py        Flask app factory (blueprint registration, version footer)
  version.py           APP_VERSION string, shown in every page footer
  network.py            get_lan_ip() - LAN IP detection for shared-server mode
  paths.py               Where the exe's writable data lives (see §5)
  db.py                   Schema + connection helper (WAL mode, busy timeout)
  importer.py             Excel ingestion: header detection, branch resolution,
                           device-name normalization
  queries.py               "Current state" queries (see §4)
  diffing.py                Per-branch two-batch diff (added/removed/changed)
  analytics.py               Item-count-by-month trend queries
  charts.py                   Trend-chart JSON payload + stable per-name
                                 color hashing (SVG itself is drawn by
                                 app/static/trend_chart.js, client-side)
  cctv_metrics.py              Parses CCTV free-text camera/HDD fields into
                                 totals + month-over-month deltas (§4 CCTV)
  handover.py                  Hand-over .docx rendering + history logging +
                                 stamping asset_items.handover_date (§6)
  text_utils.py                 Tiny string/date helpers (IP cleaning,
                                 normalize_handover_date, usage_duration_years,
                                 ...) shared across importer/db/routes
  scanner.py                     Network Check's ping/quser/WMI probes
  cucm.py                         CUCM AXL/RisPort70 client for CUCM Phone
                                   Scan (§1 #22) - connection config lives in
                                   the settings table, not a file
  routes/                       One module per page (dashboard, import_data,
                                 lookup, history, settings, branch_detail,
                                 asset_edit, user_history, network_check,
                                 cucm_scan, user_admin, cctv_dashboard,
                                 cctv_edit) - asset_edit.py
                                 serves both the Manage Assets list/filter
                                 page and the single-asset edit form
                                 (cctv_edit.py does the same for Manage
                                 CCTV);
                                 update_compare.py is now just the Excel
                                 diff-export endpoint (see §4 - the upload +
                                 diff flow itself lives on Import Data)
  templates/                     Jinja2 HTML - all UI text in English
  static/                          style.css, app.js (auto-uppercase),
                                     trend_chart.js (Dashboard/Branch Detail/
                                     CCTV Dashboard interactive charts), logo
templates_docx/
  handover_template.docx           Generated by scripts/build_handover_template.py
scripts/
  build_handover_template.py        Regenerates the docx template (see §6)
main.py                              Production entrypoint (binds 0.0.0.0)
main_devserver.py                     Dev-only entrypoint (localhost, fixed port)
build.spec                            PyInstaller spec
```

---

## 3. Source data expected

- `Asset reports/*.xlsx` — one branch/month per file. Sheet names and column
  layouts vary between files; the importer auto-detects the equipment sheet
  by scanning the first ~10 rows of every sheet for a header row containing
  at least `DEVICE NAME` + a serial-number column (tolerating aliases like
  `SERIAL/SERVICE TAG`, `NOTE` vs `REMARK`, a plain `BRANCH` column vs
  `BRANCH / DEPT`, etc. — see `HEADER_ALIASES` in `importer.py`). If a file
  has no separate "Branch/TO/Center Name:" label row (some files only carry
  the branch name in its own per-row column), the importer falls back to the
  first non-empty value in that column as the file's branch hint, so it
  still resolves instead of landing entirely in the "unresolved" bucket.
  A file can also carry a **CCTV sheet** (headers like `NUMBER OF CAMERA
  CONNECTED`, `NUMBER OF HARD DISK`, `CAPACITY OF ALL HARD DISK`,
  `LOCATION`, `PRODUCTION` for manufacturer - see `CCTV_FIELD_ALIASES`);
  both sheets are imported, each as its own batch (§4 CCTV).
  A row whose Device Name or Serial cell is just that column's header
  label ("Device Name", "Serial Number", ... - a repeated header row or a
  template's sample row) is skipped, not imported as a device
  (`importer._is_repeated_header_row`), and counted separately on the
  Cleaning Report.
- `IDFromAither/*.xlsx` — two files: a branch master list (`Branch No`,
  `Local/Eng Branch Name`) and a user/banker list (`Branch ID`, `User No`,
  `User Name`...). Import Data has a dedicated upload for each
  (**Branch Codes** / **User IDs**), so picking the wrong file for the wrong
  slot fails immediately with a clear "unrecognized layout" error instead of
  silently guessing; the "import all from folder" shortcut still
  auto-detects each file's type, since that path is for a whole folder of
  mixed files at once.
- `Monthly Report ddmmyyyy.xlsx` (from HO, not kept in this folder) — the
  Head Office consolidated equipment list, all HO units in one
  "Equipment list detail" sheet. Its own upload (Import Data → section 4),
  see §1 #26.
- `Total Asset - *.xlsx` — an aggregate of every branch across several
  months in one sheet (has `Month`/`Years` columns). Used once, as a
  historical baseline, via Import Data → section 3.
- `HAND OVER FORM - *.docx` — the hand-over form template. Only needed once,
  by `scripts/build_handover_template.py`, to produce
  `templates_docx/handover_template.docx`.

None of these original files are ever modified by the app.

---

## 4. Data model & key design decisions

Tables (see `app/db.py` for the full schema):

- `branches`, `users` — loaded from the ID master files. `branches.unit_group`
  (`BRANCH` / `HO` / NULL = decide by name) is the Dashboards' Branches /
  Head Office split - see §1 #25.
- `import_batches` — one row per import. Carries `period` ("YYYY-MM"): the
  month the data is *about*, distinct from `imported_at` (when it was
  actually imported). Set explicitly at upload time (defaults to the current
  month); this is what the trend charts group by. `kind` says what the
  batch holds - e.g. `asset_report` (rows in `asset_items`) or
  `cctv_report` (rows in `cctv_items`). `report_source` says which import
  path made it: `BRANCH` (a unit's own monthly report, Total Asset history
  - the default) or `HO` (the HO consolidated report, §1 #26). Added
  2026-10-15; the migration marks the earlier HO batches (`branch_hint` =
  "HO Monthly Report") as `HO`.
- `asset_items` — every row from every import, ever (nothing is deleted).
  `device_name` is the normalized/canonical name; `device_name_raw` keeps
  what the source file actually said.
- `cctv_items` — the CCTV equivalent of `asset_items`, one row per
  DVR/recorder/monitor from a CCTV sheet. No user fields (CCTV gear isn't
  assigned to a person); instead `manufacturer`, `camera_count`,
  `hdd_count`, `hdd_capacity`, `location` - all stored as the file's own
  free text (see §4 CCTV for how they're totalled). `asset_item_id` points
  at the linked `asset_items` row, so edits can sync between the two.
- `handover_records` — one row per generated hand-over form, written only
  when the user clicks **Confirm & Download** on the Review page (see §6).
- `branch_aliases` — user-editable configuration (Settings page). Portable
  settings (`ict_rep_*`, `cucm_*`) and machine-local settings (`secret_key`,
  folder paths) no longer live in a `settings` table — see §5.
- `device_standard_names` — the editable master list of recognized device
  types (seeded with common ones, but fully add/rename/delete-able in
  Settings → Device Name Mapping).
- `device_aliases` — maps a raw spelling variant (e.g. "IPPHONE") to one
  entry in `device_standard_names` (e.g. "IP PHONE").
- `status_standard_names` / `status_aliases` / `status_unmapped` and
  `model_standard_names` / `model_aliases` / `model_unmapped` — full parity
  with the device tables: a standard list, an alias table mapping raw
  spelling variants to a standard name, and an unmapped-value queue with an
  occurrence count. Managed in Settings → Status Mapping / Model Mapping.
  Model is seeded with ~40 common models grouped by manufacturer (Dell, HP,
  Cisco, Samsung, Synkey, Kodak, Lenovo, Logitech) plus a conservative set
  of obvious spacing/typo aliases - real asset report data has ~217
  distinct raw model strings, so most of the long tail starts out in the
  Unmapped pool rather than being guessed at.
- `device_unmapped` — a raw device name seen during import that didn't match
  any standard name or alias, with an occurrence count. Surfaces in the
  Device Name Mapping UI until someone assigns it; disappears automatically
  once it's mapped (or added as its own standard name).
- `branch_unresolved` — the same idea as `device_unmapped`, but for branch
  labels: a free-text branch hint from an import that didn't match any
  branch (even a renamed copy of the same file, or a genuinely new label),
  with an occurrence count. Surfaces in Settings → Branch Name Aliases →
  "Unresolved Branch Labels" until assigned. Branches normally come from the
  official master list; when a label is a real unit that list doesn't have,
  a new **custom unit** can be typed instead (see "Custom units" below).
- `diff_reports` — one row per auto-saved `asset_diff_report.xlsx` (see §1
  #11): `period`, the `batch_ids` it was built from, the branches it covers,
  and the `file_path` on disk under `exports/diff_reports/`. Written by
  `import_data._save_diff_report` right after a Monthly Asset Reports (or
  Total Asset baseline) import produces at least one diff — not on every
  page view, only once per actual import.

**Query performance / indexes** (`app/db.py`): every foreign-key-ish column
that gets filtered or joined on has an index - `asset_items(batch_id)`,
`asset_items(asset_key)`, `asset_items(user_id_norm)`, `asset_items(branch_no)`,
plus `asset_items(branch_no, batch_id)` specifically for the `CURRENT_ASSETS_CTE`
join below, which is by far the most frequently run query in the app
(Dashboard, Manage Assets, Lookup, Branch Detail, and Duplicate Check all go
through it). `users.user_no_norm` (indexed) exists for the same reason:
`importer.find_user()` used to fall back to pulling and normalizing every
row in Python (a full ~8,000-row scan) whenever a typed User ID didn't
exactly match the stored format (e.g. missing a leading zero) - now that
fallback is an indexed lookup instead. `user_no_norm` is populated at
import time (`import_user_file`) and backfilled once for any database
upgraded from before this column existed (`db._backfill_user_no_norm`,
same one-time-catch-up pattern as the Status/Model Unmapped backfills
above). `normalize_user_id` itself lives in `text_utils.py`, not
`importer.py`, specifically so `db.py` can call it for this backfill
without a circular import.

**"Current state" is computed per branch, not globally** (`app/queries.py`):
for each branch, take every row from that branch's single most-recent
batch **by reporting period** (`import_batches.period`, "YYYY-MM" — the
"Reporting month" field on the import form), not by `batch_id`/import order.
`batch_id` only breaks a tie when the exact same period gets re-imported (a
correction supersedes the earlier upload of that month). This matters
because (a) branches get re-imported on independent schedules — a global
"latest batch" would only reflect whichever branch happened to be imported
last, hiding everyone else — (b) each monthly import is a *full replacement*
of that branch's list, so a device missing from the new file means it's
gone, not still current — and (c) files don't always land in period order
(a June report arriving before a backfilled February one is normal), so
ordering by `batch_id` alone would make an actually-newer period look stale
just because it happened to be imported first. `get_previous_batch_for_branch`
(used for diffing) follows the same period-first rule when picking a
branch's "previous" snapshot to compare against.

**"As of month" view** (2026-11-12): Manage Assets, Manage CCTV, Lookup and
Branch Detail (and their Excel exports) have an "As of month" select. A
month picked there shows the same per-branch rule bounded to that month
(`queries.assets_cte(as_of)`, i.e. `current_assets_cte("WHERE ib.period <=
'<month>'")`): each branch's newest report up to and including it, so a
branch that didn't send a report for that exact month shows its report from
before it (the Period column / "from the ... report" note says which). No
extra storage: an import never drops an older month, every month's rows are
already kept (~16-17k rows, ~5-6 MB a month). `listing.as_of_month` reads
`?as_of=` (validated "YYYY-MM"; the newest month or later means the latest
view). A past month is read-only: no inline edit, Edit or Delete, and Lookup
shows the user's assets then but builds a hand-over only from the latest
data. Branch Detail's trend chart and by-month table always cover every
month.

**Report source** (since 2026-11-11, §1 #26): ONE report per unit - the
newest period wins whichever source it came from, and on the same period
the unit's own report (`BRANCH`) beats the HO report's copy (`latest_src`
in `current_assets_cte`; `analytics._walk_by_source` and the by-device
table keep one source per unit and month the same way, and so do the trend
charts (`_branch_trend_sql` / `_all_branches_trend_sql`: `month_src` picks
the source per unit and month before the batch), Branch Detail's
device-by-month table (per month for the whole branch, not per device type -
a device only in the HO copy doesn't count next to the own report) and
`get_previous_batch_for_branch` (the month before, any source, own report
first - reviewed 2026-11-12). Both sources for one unit and month only
happen with data from before `drop_ho_rows`, or a file covering several
branches. The HO report now
only puts whole blocks on a unit (Northern, units with own reports), so
adding the two together counted Northern twice. What follows is the
2026-10-15 design it replaced: all of the above was per unit *and*
per `import_batches.report_source`. A unit can have rows from its own
monthly report (`BRANCH`) and from the HO consolidated report (`HO`); each
source keeps its own latest batch and both count as current, so neither
replaces the other. The same split applies wherever one batch per unit and
period is picked: the trend charts, the by-month tables (each source is
diffed against its own previous report and the cells added back together -
`analytics._walk_by_source`, so a month with only the HO rows doesn't show
the unit's own devices as removed; a row's sort count is each source's
latest count added up), Branch Detail's tables, the CCTV per-period query,
`get_previous_batch_for_branch` and the period-conflict check before an
import.

**Branch name resolution** (`importer.resolve_branch`): asset report files
label their branch with a free-text string that often doesn't match the
official branch master list verbatim (spacing differences like "HANOI" vs
"HA NOI"). `normalize_branch_text` also expands the **"T.O" abbreviation**
(matched with a word boundary, so it only fires on the literal token "T.O"
or "T.O." - never inside an unrelated word like "AUTO") to its full
"TRANSACTION OFFICE" before any comparison happens, so a label like "South
Saigon T.O" resolves automatically against a branch master eng_name like
"...TRANSACTION OFFICE" without a manual alias - the space-insensitive
matching below absorbs remaining spelling differences ("Saigon" vs "Sai
Gon") on top of that. **No guessing** (user rule, 2026-10-07): a label
maps only through the branch list - (1) the alias table (manual mappings),
(2) a branch code from the list written in the label, (3) exactly one
branch whose local or English name equals the label, ignoring case,
accents, spaces and punctuation ("South saigon T.O" = SOUTH SAI GON
TRANSACTION OFFICE). Anything else - "Pham Hung" (list: PHAM HUNG BRANCH),
"HCMC", a name two codes share (two RISK MANAGEMENT DIVISION codes) - stays
**unresolved** and is mapped by hand in Settings > Branch Aliases, once.
A single-branch report file is **cross-checked** (`_file_branch`, also
used by the pre-import period check): the branch code in the **file name**
(e.g. "HCMC BRANCH 8009 - ...xlsx"; exactly one distinct code that exists
in the list - years are not codes), the sheet's "Branch Name:" **label**,
and the most common value of the **BRANCH / DEPT column** are each mapped
through the list as above. Sources that don't map are skipped; the ones
that map must agree. If two point to different branches the file stays
unresolved and the import result says so ("file name / label / BRANCH
column point to different branches"), listing each source and what it
mapped to (`CleaningReport.branch_checks` / `branch_conflict`). A CCTV
sheet's BRANCH/DEPT column is not a source (it holds device names and
department text). The earlier rule took the best
substring match and silently sent "HCMC" (HO CHI MINH BRANCH 8009's own
report) to HCM CARD CENTER 8079, "ICT" to DISTRICT 11 and "HO" to CAN THO
(tests: `tests/test_branch_resolve.py`). A single-branch report file
resolves its branch **once per file** from the sheet's own label and stamps
every row with it, rather than trusting each row's often-terse per-row
branch text. Genuinely novel abbreviations/nicknames still need a manual
alias in Settings, same as before.

**Device/status/model normalization** (`importer._normalize_via_alias_table`,
used by `normalize_device_name`/`normalize_status`/`normalize_model_device`):
one shared implementation, since all three fields get the exact same
treatment - look up the alias table (seeded with common variants); anything
that doesn't match an alias or a standard name passes through uppercased
as-is (so no data is lost) and is recorded in the matching `*_unmapped`
table, flagged in that import's Cleaning Report with a direct link to the
mapping UI. Unlike device names, Status and Model also keep the original
text in `status_raw`/`model_device_raw` before normalization overwrites the
column - added when this system was extended past devices, so a database
created before that has these columns backfilled empty for old rows (see
`db._add_missing_columns`) and every existing distinct Status/Model value
gets a one-time pass into the Unmapped pool on first startup after
upgrading (`db.backfill_unmapped`, covers Device too), since those rows
never had a chance to be flagged at their own import time - the same
function Settings' **Check All for Unmapped Values** button
(`routes/settings.py` `rescan_unmapped`) calls again on demand, for values
that bypass import entirely (e.g. a Device/Status/Model hand-edited in
Manage Assets).

**Excel-style inline editing** (Manage Assets and Manage CCTV, user's request
2026-10-02): for accounts with `edit_assets`, the table is marked
`data-inline-edit` and each editable cell carries `data-field` + its raw
`data-value`. Click selects a cell; typing, Enter, F2 or double-click edits
it; Enter saves and moves down, Tab / Shift+Tab save and move right/left,
arrows move, Esc cancels, leaving the cell saves; Delete/Backspace opens it
empty (nothing is saved until Enter/Tab/leaving). Each cell is saved on its
own straight away: `POST /assets/<id>/cell` / `POST /cctv/<id>/cell` with
JSON `{field, value}` (`asset_edit.edit_cell` / `cctv_edit.edit_cell`), which
run the very same `_apply_edit` as the Edit page - so uppercasing, the
Activity Log, Branch/Dept re-resolving the branch, the CCTV <-> asset sync
and hand fixes (above/below) all behave identically; only that one field
changes. The reply carries the saved value, the branch label (the Branch
column edits the row's Branch/Dept text and shows the branch it now
resolves to) and, for Manage Assets, the recomputed Usage Duration; the
cell flashes green, or turns red with the reason on failure, and any
messages (e.g. "Moved to branch 002 ...") pop up bottom-right. Device /
Model / Status cells suggest the standard names (`<datalist>` from
`queries.inline_edit_suggestions`) but accept free text. Fields that
aren't table columns still go through the Edit button. **IP** has been a
Manage Assets column since 2026-10-06 (user's request): inline-editable,
sortable in numeric address order (`queries._ipv4_key`, also used by
Manage CCTV), shown in Branch Detail's Current Assets, and in every
asset-rows export (`exports.ASSET_ROW_COLUMNS` - Manage Assets, Branch
Detail, User History). Only each branch's current month is listed, so only
those rows can be edited inline. Not done yet: pasting a block copied from Excel, Ctrl+Z.
JS in `app/static/app.js`, styles in `style.css`. Tests:
`tests/test_inline_edit.py`.

**Export for AssetExplorer** (user's request 2026-11-23; laid out like AE's
own template since 2026-11-27): a button next to Manage Assets' Export to
Excel downloads the same rows (filters, sort, As of month) as **one .xlsx
with a sheet per AssetExplorer asset group**, named and laid out exactly like
the import template the user exported from their AE (`XLSForAssets.xls`,
kept out of git): Computers (45 columns), IT Assets (22), Components (18),
Non IT Assets (18), Mobile Devices (29) - only the groups with rows
(`app/assetexplorer.py` `GROUP_COLUMNS`, route
`asset_edit.export_assetexplorer`). The user first asked for CSV; CSV has no
sheets, so they agreed to the .xlsx.
- Group by AM device (`DEVICE_GROUP`, user's pick 2026-11-27): PC, NOTEBOOK,
  SERVER PC -> Computers; TABLET -> Mobile Devices; LCD, KEYBOARD, COMPUTER
  MOUSE, RAM, SSD, PORTABLE HDD, HEADSET, WEBCAM, SPEAKER, MICROPHONE,
  ADAPTER, ACCESSORIES -> Components; PAPER SHREDDER, CURRENCY COUNTER,
  CURRENCY VERIFIER, BANKNOTE BANDING MACHINE, TABLET STAND -> Non IT Assets;
  anything else (printers, phones, pinpads, CCTV, new devices...) -> IT Assets.
- Filled: Product (= Model; blank -> "<DEVICE> - UNKNOWN MODEL"), Asset
  Name, Location (= the report's Branch/Dept text), Asset State, User Login
  Name (= the user ID, only when it is 3-10 digits - the reports' User ID
  cells also hold WAREHOUSE, branch names, titles: 242 of 17 488 rows),
  User (= `FULL NAME(USER ID)`, user 2026-11-23), Department (= the user's
  department, see below; else Position), Site (= branch English name), Org
  Serial Number (+ Serial Number on Mobile Devices), IP Address, Operating
  System (Computers, last scan), Description (AM's device first - the
  template has no Product Type column, the group is the sheet - then status,
  handover date, remark, period). Every other template column is there,
  blank. Mobile Devices has no Description column. Written with
  `exports._append`: a branch's "=..." stays text, never a formula. A
  column with nothing to say is a truly empty cell (None) - openpyxl writes
  "" as an empty string cell, which an importer may read as a bad number /
  date in Purchase Cost or the date columns.
- Asset Name = `<branch no>-<device>-<serial>`; no serial -> `...-NOSN-<code>`
  (a hash of asset_key + model + user, so it stays the same next month - row
  ids don't); several rows with one name get `-2`, `-3`, worked out over all
  current rows in a fixed order, whatever the filter / sort
  (`asset_names`). Unresolved branch -> `UNRESOLVED-...`.
- Asset State (`assetexplorer.STATE_MAP`): USING LOCAL / USING INTERNET /
  USING LOCAL/ITN / RENTAL / RGM / GM / DGM / CGM -> In Use; WAREHOUSE,
  RETURN -> In Store; BROKEN -> In Repair; LOST, SENT TO KOREAN -> Disposed;
  anything else -> In Use if the row has a user, else In Store.
- Products / Sites must exist in AE (or be created by its import).
- Measured on the dev PC's data (17 488 current rows): 2.5 s to read, 6 s to
  write, 1.9 MB.
Tests: `tests/test_assetexplorer_export.py`.

**Department of a user** (user's request 2026-11-25): the unit of the
user's branch code in the Aither ID list (`users.branch_no` ->
`branches.eng_name`, joined by `user_id_norm` in `queries.search_assets`) -
nothing stored, so a new ID import updates it. Manage Assets: Department
column (branch code in the tooltip), sort and filter ("(No department)" =
no such user); Excel adds User Branch Code + Department. It is the person's
unit, not the row's Branch (HO report rows sit on 8061). An As of month view
shows today's. Tests: `tests/test_user_department.py`.

**Operating System** (user's request 2026-11-25, `app/asset_os.py`): the
reports carry no OS, so Network Check reads it - Caption / Version /
OSArchitecture / InstallDate from the `Win32_OperatingSystem` query
`scanner.get_uptime` already made - and shows it in its results and Excel.
Each machine whose PC serial was read too ("Scan hardware" on) is saved as
it is scanned in `asset_os`, one row per `text_utils.serial_key(serial)`:
the latest successful read, never blanked by a failed scan. It is not an
`asset_items` column because every import replaces those rows;
`queries.search_assets` joins it by serial (SQL function `SERIAL_KEY`,
PC / NOTEBOOK / SERVER PC rows only). Placeholder serials ("To be filled by
O.E.M.", ...) are not saved - they would match many PCs. Manage Assets has
the column "OS" (read-only, sortable, source and date in the tooltip)
and an OS filter, with "(No OS info)" for PCs without one; both exports
carry it. An As of month view also shows the latest known OS, not the OS
back then. The standalone IP Scanner (IS) has not been given the same change yet.
Tests: `tests/test_asset_os.py`.

**OS from AD** (2026-11-25, `app/ad_os.py`, Network Check > OS from AD tab,
permission `network_check`): reads every enabled computer with an
operatingSystem through ADSI as the app's own account (read-only, no RSAT;
Domain / DC optional) and replaces `asset_os_ad`. AD has no serials, so a
computer is matched to a PC's serial by (1) the machine name WMI gave with
that serial in a scan, (2) unless "Match by IP" is unticked: its IP
(ipHostNumber / an IP in the description, else its DNS name) -> the only
current PC *in use* with that IP (one in the warehouse keeps its old IP in
the reports) and the only recent (45 days) computer there - the
bank's AD has only hostname and IP to go by (user, 2026-11-25), (3) a
current PC's serial (7+ characters with a digit) in its name / description /
serialNumber - only if exactly one. `search_assets`
shows the scan's OS, unless AD's lastLogonTimestamp is after the scan (only
for hostname matches, which are limited to PCs in use). A failed read, or
one that matches nothing, keeps the previous one. Runs as a
background job (`jobs.ad_runner`). Tests: `tests/test_ad_os.py`.

**OS from AAL** (user, 2026-12-01: "import DNS PC lấy từ app AAL, rồi tự map
theo IP"; `app/aal_dns.py`, Network Check > OS from AAL tab): the same
matching from what AD Audit Log (AAL) already keeps - its `ad_computers`
(enabled, not deleted, with an OS) with the IP its DNS name leads to (A
records of the AD-integrated zone, with when the PC registered them =
`dns_ts`, else asked from DNS by AAL). Nothing is asked from AD or DNS here
(`match(..., resolve=aal_dns.no_lookup)`: AAL's IP or none). For "by IP" a
computer counts as seen lately when it logged on *or* refreshed its DNS
record in the last 45 days. The result replaces `asset_os_ad` like an AD
read (same labels, "AD (by IP)" ...); the message says when AAL read AD and
DNS, and warns when that is over 24 hours ago or AAL has no IPs yet.
The file: setting `aal_db_path` (per PC, `LOCAL_SETTING_KEYS`; Save path
needs `manage_settings`, Import needs `network_check`) = AAL's adaudit.db or
its folder; empty = the AAL of the Windows account the app runs as
(`%LOCALAPPDATA%\ADAuditLog\location.json`'s data folder, else that folder) -
in server mode the server's. Opened read-only (`mode=ro`; a WAL file that
can't be opened that way - a read-only share - is read from a temporary
copy, only up to `MAX_COPY` = 1 GB with its -wal: AAL keeps its event logs in
the same file; bigger = use the Excel export). Only AAL's own
adaudit.db has the computers, not the aal-<DC>.db copies the DCs publish.
Runs on `jobs.ad_runner` (kind `aal_os`), one at a time with AD reads.
Or an Excel file AAL exported (user, 2026-12-01: "thêm option chọn file
excel export ra từ aal"; AD Computers > Export to Excel, "Import file",
`aal_dns.read_workbook`): for a PC that can't reach AAL's database. Its
"AD Computers" sheet is found by the header names "Name" and "Operating
system" (others optional: DNS name, IP (DNS), OS version, Status, Last
logon, Description - columns may be moved or the file re-saved); rows with
Status Disabled / Deleted from AD are left out; its "Filter" sheet gives
when AAL read AD. It has no DNS record times, so "seen lately" is by last
logon only. Read in memory, not kept; zip-bomb guard as every workbook
(`safezip`); 200 000 rows at most. Sheets are read whatever size they say
they are (`reset_dimensions`: a file re-saved by another tool may state a
wrong one, and read-only openpyxl would quietly stop there); a name Excel
turned into a number reads as "12345", not "12345.0".
Tests: `tests/test_aal_dns.py`.

**Sorting tables** (user's request 2026-10-06): every table header can be
clicked to sort - ascending, descending, then back to the original order,
with a ⇅ / ▲ / ▼ arrow showing which.
- **Manage Assets / Manage CCTV sort on the server** (`app/sorting.py`):
  they're paginated, so sorting only the rows on screen would look right
  while being wrong. `?sort=<key>` / `?sort=-<key>` picks an ORDER BY from
  a whitelist (`queries.ASSET_SORTS` / `CCTV_SORTS`; an unknown key keeps
  the default branch, device order, which also stays on as the
  tie-breaker). Blank values sort last both ways. Handover Date sorts by
  the dd/mm/yyyy date ("NA" and typos last); Usage Duration is the same key
  reversed (shortest use first). Cameras / HDD Count / HDD Capacity sort by
  the number the free text starts with, capacity converted GB -> TB. The
  header links (`templates/_sort.html`, `sort_url` Jinja global) keep every
  filter and reset to page 1; the Filter form carries the sort in a hidden
  field, paging keeps it, and Export to Excel exports in the same order.
- **Every other table sorts in the browser** (app.js, "Click-to-sort
  tables"): only `<tbody>` rows move, so a `<tfoot>` Total row stays put.
  A column sorts as numbers when every non-blank cell is one ("17,083",
  "24 TB", GB converted to TB; only the text before a cell's first `<br>`,
  so a "120 / +3 -1" month cell sorts by its count), as dates when all are
  dd/mm/yyyy, otherwise as Vietnamese-aware text with digits compared as
  numbers (IPs, "Branch 9" < "Branch 10"). Blank, "-" and "NA" / "N/A" /
  "#N/A" count as empty and go last - so a handover-date column, mostly
  "NA", still sorts as dates. Skipped: headers that are
  already server-sort links (incl. the Dashboard's Branch / Dept, whose
  sort the export follows), header cells with a checkbox, blank headers,
  and tables with `data-no-sort` (the CCTV per-metric month table), a
  multi-row header, rowspan cells or under 2 rows. A client-side sort is
  not remembered across reloads.
- **CCTV Dashboard's Compare by Branch** is a list of `<details>`, not a
  table: a "Sort by" bar (Branch, DVR/Recorder, Cameras, HDD Count, HDD
  Capacity) reorders it from each node's `data-sort-*` values - names A-Z
  first, numbers largest first, the next click reverses it; branches with
  no parsed value go last.
Tests: `tests/test_table_sort.py` (server side).

**Table zoom** (Manage Assets / Manage CCTV, user's request 2026-10-02 - wide
tables meant scrolling left and right all the time): a "Table zoom" bar
above the table with - / + (10% steps, 40-150%), the current level (click
= back to 100%) and **Fit width** (shrinks the table until every column fits
the screen - table width at 100% vs. the scroll box). Ctrl + mouse wheel
over the table zooms just the table instead of the whole page. Uses CSS
`zoom` on the `<table>`, so clicks, column resizing and inline editing work
at any level; page text, filters and menus keep their size. The bottom
"shadow" scrollbar sizes itself from the table's rendered width so it
follows the zoom. Remembered per page + table in localStorage
(`tablezoom:<path>:<table id>`). Applies to every `table[data-resizable-table]`.

**Column widths** (same tables, user's request 2026-10-02): drag the divider
on a header cell's right edge (now drawn as a visible line, with a 9px grab
area that highlights on hover); **double-click the divider** to fit that
column to its widest content, Excel-style (the column is narrowed first and
measured with each cell's `scrollWidth`, so it can shrink as well as grow;
capped at 600px). The bar above the table adds **Auto-fit columns** (every
column at once) and **Reset columns** (forget the saved widths, back to the
default auto layout). Dragging converts mouse movement into the table's own
CSS pixels using the current table zoom, so the edge follows the mouse at
any zoom level. Widths are still saved per page + table
(`colwidths:<path>:<table id>`).

**Fixing an unmapped value by hand** (`db.apply_hand_fix`, user's request
2026-10-02): some unmapped values aren't a name to map globally - e.g. one
HCMC DVR whose DEVICE NAME cell says "Không sử dụng" ("not in use"); mapping
that text to DVR everywhere would be wrong for any other file. Before,
editing the row in Manage Assets/CCTV didn't make it leave Unmapped:
`prune_stale_unmapped` only drops a value once *no* row carries it, and the
same device's older months (which those pages never show - they list the
latest month only) still did; the next month's file brought it back too.
Now, when a Device / Model / Status is edited by hand **and its old value is
still in that field's Unmapped queue**, the edit is treated as a correction
of bad source text for that physical asset:
- it's copied to the asset's rows in the other months (same `branch_no` +
  `asset_key`, still carrying the old value) and to the linked rows on the
  other side (CCTV <-> asset mirror), every month - then the value leaves
  Unmapped;
- it's remembered in `hand_fixes` (per table, branch, asset_key, field,
  old -> new); after each sheet is imported,
  `db.apply_hand_fixes_to_batch` corrects that asset's new row (the
  asset_key is still computed from the file's own text, so month-to-month
  tracking keeps matching) and prunes Unmapped.
No alias is created. Logged as "Fixed by hand (this asset, all months +
future imports)". Tests: `tests/test_hand_fix.py`.

**Device and Model edits always apply to every month** (user's rule,
2026-10-06 - `db.ALWAYS_FIX_FIELDS`): what a physical device *is* doesn't
change from month to month, so editing an asset's Device or Model - in
Manage Assets / Manage CCTV, the Edit page or an inline cell - is treated
as the correction above even when the old value was already a mapped /
standard name (before, e.g. PORTABLE HDD -> SSD on the latest month left
the earlier months on PORTABLE HDD). **Status** still follows the old rule:
changing a mapped status (USING LOCAL -> BROKEN) is a real change for that
month only. Details:
- On import, a Device/Model fix applies to its asset (branch_no + asset_key)
  whatever the new row says, not only when it still says `from_value` - a
  mapping changed since the fix can make the file's text come out as a
  different name, which would otherwise undo the fix.
- Fixing again (A -> B, then B -> C) re-points the earlier fix to C, so
  the next file never depends on which of two chained fixes runs first; a
  fix that lands back on its own from_value is dropped.
- Re-mapping an alias in Settings skips rows with a hand fix for that
  field (`settings._resync_alias_rows`) - the hand edit wins.
- The 3 PORTABLE HDD -> SSD edits made before this rule were re-applied on
  2026-10-06 (19 earlier-month rows; backup
  `data.db.bak-before-ssd-backfill-2026-10-06` in the data folder).

**Unicode `UPPER()`**: mapping/unmapping in Settings re-points existing rows
with SQL like `WHERE device_name = UPPER(device_name_raw)`, and the Manage
Assets / Manage CCTV search compares `UPPER(column) LIKE ?`. SQLite's
built-in `UPPER()` only uppercases ASCII, so for Vietnamese text
(`Máy cuốn thếp`) it never matched what the importer stored (Python's
`str.upper()` -> `MÁY CUỐN THẾP`): a mapped Vietnamese name changed only
future imports, and searches missed lowercase Vietnamese rows. Fixed
2026-10-02 by overriding `UPPER` on every connection with Python's
(`db.get_connection` / `db._unicode_upper`), so every existing query works
unchanged; NULL stays NULL. Cost: a full-table search takes ~0.6 s instead
of ~0.35 s on ~140k rows. No index uses `UPPER()`, so nothing depends on the
built-in. Tests: `tests/test_unicode_upper.py`.

The **Cleaning Report's unrecognized-device/status/model badges are
re-derived live** from `asset_items` (`queries.find_unrecognized_in_batch`)
whenever the report is viewed, the same way `find_duplicate_serials_in_batch`
already worked - both exist because the Cleaning Report became revisitable
by `batch_ids` (see the multi-file-import fix), so nothing about it can
depend on the one-shot in-memory report object from the original POST.

**Renaming a standard name into an existing one merges instead of crashing**
(`settings._rename_or_merge_standard`, shared by the Device/Status/Model
"Rename" buttons): `name` is a `PRIMARY KEY` on all three standard-name
tables, so a plain `UPDATE ... SET name = ?` throws a `UNIQUE constraint
failed` (surfaced to the user as an unhandled 500) the moment someone
renames an entry to a name that already exists as its own standard entry -
e.g. renaming "TV" into an existing "TABLET" entry. Since that's a
perfectly reasonable thing to want (combining two standard entries that
turned out to mean the same thing), the rename routes check for this first
and merge instead: every alias that pointed at the old name gets moved
over to the target name, the old name itself is kept on as an alias of the
target (so a raw value that still says the old name in some future import
keeps resolving correctly), and the now-redundant old standard entry is
removed - only falling back to a plain rename when the target name doesn't
already exist.

**Handover Date normalization** (`text_utils.normalize_handover_date`,
called from `importer._ingest_asset_rows` at import time, `asset_edit.edit`
for manual corrections, and `handover.apply_handover_date` when a hand-over
form is generated - every write path for this column funnels through this
one function): `asset_items.handover_date` is always in exactly one of two
shapes - **dd/mm/yyyy**, or the literal string **"NA"** - regardless of how
incomplete the source value was:
- A full date, in any of the same formats the importer has always accepted
  (`dd/mm/yyyy`, `mm/dd/yyyy`, `yyyy-mm-dd`, `dd-mm-yyyy`, or an actual
  Excel date/datetime cell) -> reformatted to dd/mm/yyyy.
- A bare 4-digit year (`"2020"`) -> `01/01/2020`. Common for old/legacy
  handovers where nobody recorded the exact day, only "sometime that year."
- A month+year, either order and either separator (`"03/2020"` or
  `"2020-03"`, `"2020/03"`) -> `01/03/2020`. The month is range-checked
  (1-12) so a value that only *looks* like month+year doesn't get silently
  misparsed into a nonsense date.
- Blank/`None`, or a "no value" placeholder someone typed instead (`NA`,
  `N/A`, `NONE`, `NULL`, `-`, `--`, `N.A`, `N.A.`, case-insensitive) -> the
  literal string `"NA"` - not `""`, so every table cell/export shows
  something explicit rather than looking like a blank still waiting to be
  filled in.
- Anything else that doesn't match one of the shapes above (free text, a
  typo, a format nobody anticipated) is kept as its original raw text
  rather than dropped or mangled - same "never silently lose a real value"
  rule as the device/status/model normalization above.

This is a **display-format convention, not a sortable one** - dd/mm/yyyy is
what Manage Assets, Branch Detail, their Excel exports, and the diff report
show as-is, and nothing in the app needs to sort or range-filter by it
(unlike `handover_records.ho_date` below). `usage_duration_years` (§1 #20)
reads the year back out of this format by taking its **last 4 characters**,
not the first 4 - a leftover of the previous ISO (`YYYY-MM-DD`) convention
this replaced, where the year came first instead.

**Existing data migrates once, silently** (`db._renormalize_handover_dates`,
called from `init_db()` on every startup - same one-time-per-value pattern
as `_clean_existing_ip_data`/`_renormalize_model_device` above): every
distinct existing `handover_date` value, including blank and actual SQL
`NULL` (`NULL` gets its own `UPDATE ... WHERE handover_date IS NULL`
branch, since SQL's `NULL = NULL` is never true and a plain `WHERE
handover_date = ?` would never match it), is re-run through
`normalize_handover_date` and rewritten if the result changed. A database
that predates this feature has every row - still in the old ISO convention
`_parse_date` used to write - rewritten to dd/mm/yyyy the first time the
app starts after upgrading; cheap no-op on every later startup once nothing
is left to convert.

**Not the same column as `handover_records.ho_date`** (the Hand-Over
History log table, written by `handover.record_handover` and shown on the
History page): that column deliberately stays **ISO** (`YYYY-MM-DD`),
since History's date-range filter (`queries.py`) compares it with
`>=`/`<=` and a dd/mm/yyyy string wouldn't sort the way a real date needs
to. `handover.resolve_ho_date` (which always receives a full date from an
HTML `<input type=date>`, so none of the partial-date cases above ever
apply to it) is the shared parser behind both call sites: `record_handover`
keeps its own `.isoformat()` for the history row, while
`apply_handover_date` - which stamps the *asset's* `handover_date`, a
different column entirely - uses `.strftime("%d/%m/%Y")` to match this
convention instead.

**User-name normalization** (`importer._ingest_asset_rows`): the same idea,
but for people. An asset report's free-text "FULL NAME" column is whatever
the branch typed - spacing, punctuation, and even wrong names entirely
(copy-paste mistakes between rows) all happen in practice - while the
IDFromAither user list (`users.user_name`) is the authoritative record for
that person, keyed by User No. Every row's `full_name` is standardized to
the Aither spelling whenever its `user_id_norm` resolves to a known user;
the report's own text is preserved separately as `full_name_raw` for
traceability (never shown in the UI, same as `device_name_raw`). Unmatched
IDs (shared equipment, contractors not yet in Aither, etc.) keep the
report's own name, just uppercased for consistency. This has caught real
data entry errors in practice (e.g. a report listing the wrong person
entirely for a given User No, most likely from a copy-pasted row).

**Network Check comparison** (`app/scanner.py` + `routes/network_check.py`):
`scanner.py` is kept in sync with a standalone internal IP Scanner tool this
same author maintains separately - `ping`/`ping -a`/`quser`/PowerShell
`Get-WmiObject` run as subprocesses per target IP, no extra dependency
beyond the stdlib and openpyxl (already used elsewhere); when that tool
gains a new capability (e.g. MAC address lookup via
`Win32_NetworkAdapterConfiguration`), the same function is ported over here
so both tools stay capable of the same live queries. Manual concurrency
selection from that tool is *not* exposed here - always `DEFAULT_CONCURRENCY`
(20) - but target-range parsing (`scanner.parse_targets`: single IP, CIDR,
full or short dash range, comma/newline-separated, capped at `MAX_TARGETS`
= 1024) *is* ported, for the page's **By IP range** mode (see below).

Network Check's target list comes from one of two places, chosen by a radio
on the page (`start_scan`'s `mode` field, `"branch"` or `"range"`):
- **By branch** (the original/default mode): every current asset row for
  the selected branch with a non-empty `ip` is grouped by that IP (a PC and
  its monitor typically share the same person's IP) - same as before this
  mode existed.
- **By IP range**: `scanner.parse_targets()` parses the free-typed
  range/CIDR into the target list directly, with no branch involved at all.
  The comparison snapshot is still built from imported data - but from
  *every* current asset across *every* branch (`get_current_assets(conn)`
  with no `branch_no` filter), not scoped to one branch - so a scanned IP
  that happens to match a known asset (in any branch) still gets the full
  MATCH/MISMATCH/Update treatment below; an IP with nothing imported for it
  just comes back with every `*_match` as `None` and every `imported_*`
  field blank - a plain live scan, which is the point: finding devices that
  were never imported at all. `branch_no` is stored as `""` for a range
  scan (same convention as an unresolved/unmatched branch elsewhere in the
  app) and `branch_label` becomes a generated string like `"Custom IP range
  (37 addresses)"` instead of a real branch name - used as-is for the
  on-screen progress text, the `network_check_log` scope for anything
  applied from that scan, and the Excel export filename.

Once the target list is built (either way), every host is scanned
concurrently, then `compare_result()` matches: the live BIOS serial
(`Win32_BIOS.SerialNumber`) *and* the live `Win32_ComputerSystem.Model`
against whichever imported row's `device_name` is PC/NOTEBOOK/SERVER PC
(serial vs `serial_tag`, model vs `model_device`); the live `WmiMonitorID`
serial(s) *and* model(s) (`UserFriendlyName`) against the imported LCD
row's `serial_tag`/`model_device`; and the live logged-on session
username(s) (`DOMAIN\user` stripped to just `user`) against the imported
row's `user_id_norm`. Model comparisons reuse the same loose-equality
normalization as the serial ones (`_normalize_serial`: strip everything
but A-Z0-9, uppercase) since model text varies in spacing/punctuation
between what WMI reports and what got typed into the imported report (e.g.
"OptiPlex 7040" vs "OPTIPLEX-7040") - that's a difference worth ignoring,
not flagging as a mismatch. Each comparison is `None` ("N/A") when there's
nothing on one side to compare - either nothing was imported for that field
(e.g. no LCD row for that IP, or an imported row with no `model_device`
value),
*or* the live read itself came back empty (machine offline, or reachable by
`ping` but WMI/RPC blocked by firewall so hardware/session queries fail) -
rather than a false MISMATCH. This distinction matters for the Update
button below: it only ever offers a value that was actually read live.
The live MAC address is shown alongside these as plain information, not a
MATCH/MISMATCH field - nothing in the imported asset data records a MAC
address to compare it against. Scan state lives in an in-memory dict keyed
by a scan ID (same pattern the standalone tool used), not the database -
it's a live, ephemeral network snapshot, not something to persist across
restarts.

**Applying a Network Check mismatch** (`network_check.apply_updates`,
`UPDATABLE_FIELDS`): `compare_result()` also returns which `asset_items`
id(s) each field would need to write to - `pc_asset_ids`/`monitor_asset_ids`
are the single matched PC/LCD row (shared by both the serial and model field
for that device type), while `user_asset_ids` is *every* row at
that IP (a PC and its monitor are treated as one desk/person, so correcting
the assigned user corrects it everywhere at that IP, not just one device).
Clicking a mismatch's **Update** button (or **Update All Mismatches**)
POSTs `{ip, field, asset_ids, value}` pairs to `/network-check/scan/<id>/
apply`, which writes `serial_tag` (for pc_serial/monitor_serial),
`model_device` (for pc_model/monitor_model), or `user_id_raw` (for user)
directly - mirroring how Manage Assets' own edit
form treats `user_id_raw` as a plain field, not re-deriving `user_id_norm`
or the Aither-canonical `full_name` the way import-time normalization does
(see the user-name normalization note above). Every actual change (skipped
if the value already matches) is logged to `network_check_log` with the
old and new value, and the in-memory scan snapshot is mutated in place so
the same scan's next poll immediately shows MATCH without re-scanning.
**Ignore All** is client-side only - it just stops showing Update buttons
for that scan session; nothing is written or logged.

**Duplicate export and bulk delete** (`asset_edit.build_duplicates_workbook`,
`asset_edit.bulk_delete`): the same workbook builder backs both duplicate
export links - `asset_edit.export_duplicates` (system-wide, from
`find_current_duplicate_serials`) and `import_data.export_duplicates`
(scoped to one import's `batch_ids`, from `find_duplicate_serials_in_batch`)
- the only difference is whether each row carries a joined
`branch_eng_name` or falls back to raw `branch_dept` text. Bulk delete is a
single shared route (`POST /assets/bulk-delete`, an `asset_ids` list) used
from three pages (Manage Assets, Duplicate Check, Cleaning Report); the
front end (`app.js`) builds and submits a throwaway `<form>` from whichever
checkboxes share a `data-bulk-delete-checkbox-class` value, rather than
wrapping the whole table in a `<form>` - the duplicate-check tables already
have their own per-row delete `<form>`s, and HTML doesn't allow nesting
forms. "Select all" only affects checkboxes currently rendered on screen -
Manage Assets is unpaginated (the full filtered result set renders at
once), so this covers every row currently visible under the active
per-column header filters.

**Period-conflict warning** (`importer.peek_asset_report_branch`,
`queries.find_existing_batch_for_branch_period`,
`import_data._check_period_conflicts`): before actually importing, each
file's branch is resolved via a lightweight peek - re-opens and re-parses
just enough of the workbook (header detection + branch hint, no row
ingestion, no batch created) to answer "which branch would this become,"
deliberately duplicating rather than sharing code with the real
`import_asset_report` ingest path so a change made for this check can never
affect what actually gets imported. If that branch already has a batch
stamped with the period about to be used, `import_period_warning.html`
shows the existing import's date/label/row count before anything is
written. Every conflicting file gets an **Import** tickbox, unticked by
default, plus a tick-all box; the files without a conflict are listed under
"Not imported for this period yet" and are always imported. Both buttons
post to `confirm_period_import`, which runs no more checks: **Import (N new
+ ticked)** (`mode=selected`) imports the non-conflicting files plus the
ticked ones (`import_conflict`; the page also sends every conflicting path
as `conflict_files` so the route knows which unticked files to drop), and
**Import All Anyway** (`mode=all`) imports everything. Skipped files are
listed in a flash message and their temp upload copies removed (folder
files are never touched); if every file was skipped nothing is imported
and it goes back to Import Data with "Nothing imported". **Cancel** imports
nothing (user's request 2026-10-01: skip the duplicates in a bulk import
and keep the rest). This check runs
*after* the duplicate-content-file check (a different question - "are two
of these files byte-identical" vs. "does this branch already have this
period") - both can fire in the same upload, one after the other. All
three asset-report entry points (direct upload, the folder shortcut, and
confirming past a duplicate-content prompt) funnel into one shared
`_run_asset_report_imports` for the actual import + cleanup, so the check
only had to be wired in once per entry point rather than duplicating the
import loop three times.

**Month-over-month change tracking** (`analytics._walk_period_changes`,
backing the Dashboard's branch table and the Branch Detail device table):
for a given branch (or device type within a branch), each month's set of
`asset_key`s is diffed against the *previous* month's set it has data for -
added = present now but not before, removed = present before but not now.
This is deliberately **not** a plain count difference: swapping 5 devices
for 5 different ones nets to a count delta of zero but is real asset
movement, and only an identity-based diff (the same approach `diffing.py`
and User History already use) catches that. It's also why summing each
month's *count* into a running "Total" would be wrong - a branch having 400
assets in June and 400 in July is not "800 assets total".

Two different display rules sit on top of that diff, one per consumer:

- **Branch Detail's device-type table** (`analytics._limit_to_recent_months`):
  only the **6 most recent months** are shown as columns, and only the
  **single most recent month** carries an added/removed indicator (comparing
  it to the month right before it) - older visible columns show a plain
  count with no delta, since this table answers "what changed most
  recently" for one branch, not a full historical audit trail (that's what
  User History and the per-import diff on the Import Data page are for).
- **Dashboard's branch table** (`analytics._prepare_year_columns`): shows a
  fixed **Jan-Dec** for a selectable reporting year, and *every* populated
  column carries its own added/removed indicator, diffed against whatever
  period actually precedes it in the data (which can be outside the
  selected year - January's delta compares against December of the year
  before). A `year` query param on both `/` and `/export` picks the year;
  it defaults to the most recent year with data. `get_available_report_years()`
  drives the selector by scanning `import_batches.period` for distinct
  `YYYY` prefixes. Rows default to the latest count, largest first; the
  **Branch / Dept** header is clickable and cycles through A-Z
  (`sort=branch`), Z-A (`sort=-branch`) and back to the default
  (`dashboard._sort_month_table`, case-insensitive; the "Unresolved" row
  always stays last). The sort is kept when the year changes and is
  applied to `/export` too, so the Excel file matches the screen. A
  separate **Year Comparison** panel
  (`analytics.get_year_comparison_table`) shows one row per year - that
  year's end-of-year snapshot count (bounded `period <= "YYYY-12"`, same
  per-branch latest-period logic as `CURRENT_ASSETS_CTE` in queries.py, just
  time-bounded) and its change vs. the year before.
- **Dashboard's "Assets by Status (current)"** (user's request 2026-12-08,
  `queries.get_current_status_table`): the first panel under the tiles -
  current assets (`CURRENT_ASSETS_CTE`, CCTV/DVR left out, so its total is
  the Assets tile) counted per status: one small tile per status with its
  share ("<0.1%" for a few / ">99.9%" for nearly all - never a misleading
  "0.0%" / "100.0%"); tiles for at most STATUS_TILE_OTHERS (6) non-standard
  statuses, the rest summed into one "OTHER (n statuses)" tile (hover = each
  one; a single leftover keeps its own tile) so an import full of odd status
  text can't fill the page - the table keeps every column. Then a device
  type x status table with a Total column right after Device (15+ status
  columns: it would be off-screen at the end) and a Total row. Every one
  of the 118 linked cells was checked equal to what Manage Assets lists
  for it on the 2026-12-08 data.
  Columns: the standard statuses (Settings > Status Mapping, in their
  order, shown even at 0), then every other status in use (most first),
  then "(NO STATUS)" for a blank one; statuses are compared trimmed and
  uppercased. Follows the ?scope= switch. Every tile and every count links
  to Manage Assets (user, 2026-12-08: "bấm vào từng loại status thì lọc
  luôn ra chi tiết"): a tile filters to its status(es) - the OTHER tile to
  all of its statuses - plus the device types that have them only when
  CCTV/DVR gear shares one of those statuses (else the list would hold the
  DVRs too); a count filters to device + status. Under Branches / Head
  Office the link carries `scope=` and Manage Assets applies it as a filter
  (`filters["scope"]` -> `scope_condition`, any other value ignored), says
  "Only <group> units" with a "Show every unit" link and keeps it in its
  form + exports. "(NO STATUS)" / "(UNKNOWN)" are filter values meaning a
  blank status / device name (`BLANK_FILTER_VALUES`, listed in Manage
  Assets' filters when such rows exist); status and device filters compare
  trimmed, so a stray space in a report can't drop a row from the list.
  Checked: all 327 links (13+12+5 tiles, All / Branches / Head Office) open
  exactly their count on the 2026-12-08 data. Also a "By Status (current)"
  sheet in `/export`. ~0.2-0.4 s on 17 000 current assets.
- **Dashboard's device-type table** ("Assets by Device Type (by month)",
  user's request 2026-10-06, `analytics.get_device_month_change_table`):
  the branch table turned around - one row per device type summed across
  every branch, same selected year, same identity-based +added/-removed,
  busiest type first, CCTV/DVR left out; also a "By Device Type <year>"
  sheet in `/export`. Clicking a device type opens Manage Assets filtered
  to it (`/assets/?device_name=...` - current assets, since that page only
  lists each branch's latest month). **Branch Detail** does the same for
  that branch (`filter_link` macro in `branch_detail.html`): a device type
  in Month by Month or Device Type Breakdown opens Manage Assets filtered to
  branch + device, a Breakdown count adds that column's status, and the
  CCTV Breakdown opens Manage CCTV the same way. "(UNKNOWN)" (blank in the
  data) stays plain text there. The changes are worked out **per branch** (each
  branch's devices vs. that branch's own previous report) and then summed
  (`_device_changes_across_branches`) - diffing the all-branches total
  instead would count every device of a branch that hasn't sent this
  month's file yet as removed (2026-09 had 71 of 127 branches in). A
  branch's first report adds to the count but not to added/removed. Totals
  can be a few above the branch table's (9-13 a month on 2026-10-06 data):
  a serial listed under two device types in one branch and month is one
  asset in the branch table but counts under each type here. Both tables
  are built from one shared query (`fetch_month_change_rows`, ~0.7 s).
  Shared cell / Total-row markup: `change_cell` / `total_row` macros at the
  top of `dashboard.html`. Tests: `tests/test_cctv_gear_split.py`.

**The Cleaning Report is revisitable, not a one-shot response**
(`GET /import/result?batch_ids=1,2,3`, importer's `upload_asset_reports` /
`upload_total_asset` / `import_from_folder` all redirect there after
processing, rather than rendering the report directly): everything on the
page - stats, duplicates, the diff - is recomputed live from `batch_ids`
alone, not read from the in-memory report objects created during the
original upload. That's what lets every **Edit**/**Delete** link on the page
point its `next` back at that same URL: fixing one duplicated row out of a
multi-file import and returning shows every other file's results exactly as
before, instead of landing back on an empty Import Data page (the original
in-memory-only version lost everything else in the batch the moment you
navigated away to edit a single row).

**Diff Excel export** (`update_compare.export`, `asset_diff_report.xlsx`):
the "Details" sheet's columns mirror the source asset report's own column
names/order (Branch/Dept, Device Name, Model, User ID, Full Name, Serial,
Status, Remark, Position, Handover Date, IP), with the resolved branch and
the change columns (Type / Field Changed / Old / New) appended at the end -
so a changed/added/removed row can be located and cross-checked against the
original spreadsheet without guessing which physical asset it refers to,
instead of only showing Device + Serial.

**Duplicate-content file check** (`import_data._group_by_content`, runs
before any parsing/importing happens): every file selected for a Monthly
Asset Reports upload (manual upload or the "import from folder" shortcut)
is hashed (SHA-256 of the raw bytes); if two or more files in the same
submission hash identically, importing is paused and a confirmation page
lists each such group, letting you pick exactly one file per group to
import - the others are skipped, not imported as if they were separate new
data. This is a plain byte-hash comparison, so it only catches genuinely
identical files (e.g. the same report re-saved or re-downloaded under a
different name) - two files with the same *data* but different formatting
or a re-saved timestamp won't match, and will need to be caught by eye like
before.

**Duplicate serial detection**: within a single import, if the same serial
number appears on more than one row, every occurrence is flagged in that
import's Cleaning Report - shown as a full side-by-side table of each
duplicated row's actual data (device, model, full name, user ID, branch/dept,
status), not just the serial and a count, since the two rows often turn out
to genuinely differ (e.g. one assigned to a person and marked in use, the
other unassigned and marked broken) rather than being an exact copy-paste.
Each row has its own **Edit** link straight into `/assets/<id>/edit` to fix
whichever one is wrong, and a **Delete** link (with a confirmation prompt) to
remove it outright when it's simply a bad duplicate - the same Edit link is
also on every asset row on the Branch Detail and Manage Assets pages for
general corrections. Every editable field there is force-uppercased on save
(except Handover Date, which is a date, not free text), matching the
all-caps convention used everywhere else data ends up on a printed form or
report.

**Duplicate Check** (`/assets/duplicates`, linked from Import Data, Manage
Assets, and every Cleaning Report): the same idea as the above, but scoped to
*every current asset across all branches* instead of just the rows from one
just-uploaded file - catches duplicates that arise from two different
branches' files listing the same serial, or drift between separately-timed
monthly imports, which the per-import check can't see. Run it any time, not
just right after an import.

**Manage Assets** (`/assets/`): a single filterable, unpaginated table over
*every currently-assigned asset* across all branches (server-side: branch,
device, status, and a free-text search over serial/model/name/user ID/dept;
client-side: a dropdown filter per column, built from the distinct values
actually present in the rendered rows), with an Edit link per row. This is what clicking a branch name on the Dashboard
now opens (pre-filtered to that branch) — its old destination, the Branch
Detail page (trend chart + Excel export), is still one click further via a
link shown when a single branch is filtered. The Branch filter dropdown only
lists branches that actually have a current asset (rather than every branch
in the master list), plus an **"(Unresolved / unmatched)"** option whenever
some current assets' branch text failed to auto-resolve to a branch_no —
selecting it surfaces exactly those rows so they can be fixed (via a Settings
alias, or by editing the row's Branch/Dept text directly) instead of
disappearing into an unlabeled "Unknown" bucket on the Dashboard with no way
to drill into it.

**Import History** (`/import/history`, linked from Import Data): a permanent
log of every import ever run - branch codes, user IDs, monthly asset
reports, and each Total Asset baseline period - independent of
`import_batches` (which only exists to drive "current state"/diffing for
asset reports). Every importer function logs to this table on both success
and failure, so a bad file (wrong layout, unreadable, etc.) still leaves an
audit trail instead of vanishing.

**User Asset History** (`/user-history/`): unlike every other view in this
app, which only shows *current* state, this one deliberately shows a user's
**entire history** across every import batch they ever appeared in, newest
period first. Each period lists what changed since the previous one they
appeared in (Added / Removed), so a swap like "June: A1, A2, A3 → July: B1,
B2, B3" is visible at a glance without cross-referencing two exports by
hand. Every Added item with a serial is also annotated with who held it
before ("from"), and every Removed item with who got it next ("to") -
reading one user's history answers "where did this come from / go to"
without a second search. Items with no serial are left unannotated.

The same page's **search by Serial / Service Tag** mode (`?search_by=serial`,
the Device Handover History) uses the same engine directly:
`queries.get_serial_history` returns one snapshot of the device per period
(deduped to the latest batch per period, like analytics.py/diffing.py -
unlike the user mode, which deliberately spans every batch), oldest first,
and `user_history._build_custody_segments` collapses consecutive periods
held by the same `user_id_norm` into one segment (From Period → To Period,
User, Branch, Device, Model, Status). Each segment boundary is a hand-over.
The user mode's from/to annotations are just `_find_neighbor` looking up
the segment before/after the user's own segment in that same list. This
only works for devices with a serial: `importer._asset_key()`'s no-serial
fallback builds `user_id_norm` into the key, so a device without a serial
gets a new identity when it changes hands and there's no chain to follow.
`/user-history/export` honours `search_by` too - the user mode exports
one row per (period, asset) with an Added/Removed column, and the serial
mode exports the segment table.

**Trend charts and trend sheets in Excel exports**: the Dashboard, Branch
Detail and CCTV Dashboard each show one combined line chart plus
one small chart per device type (`charts.per_series_trend_payloads`,
colored by the same `_assign_colors` call as the combined chart so a
device's small chart always matches its line color). Their Excel
exports mirror this with an **Item Count Trend** sheet
(`exports.write_trend_matrix_sheet` - a period × device-type count
matrix - plus `add_trend_line_chart` and `add_solo_item_charts`, native
Excel line charts). The CCTV versions (the CCTV Dashboard export, and Branch
Detail's CCTV export, whose sheet is named "CCTV Item Count Trend") add a
**Cameras** series,
the same best-effort free-text camera total the on-page CCTV chart uses.
Charts and sheets are both skipped when there are fewer than 2 periods of
history.

The CCTV charts (CCTV Dashboard, Branch Detail's CCTV section) keep the 7
busiest device types and fold the rest into **OTHER**
(`analytics.MAX_SERIES`, matching the 8-slot palette). The asset charts on
the **Dashboard** and **Branch Detail** pass `max_series=None` (page, Branch
Detail's device-by-month table and both Excel exports) and show **every** IT
device type - ~43 across all branches on real data. Colors past
the palette's 7 free slots come from `charts._extra_color` (golden-angle
hues, deterministic by rank). With more than 8 series the chip bar gets
**Show all / Hide all**, and the hover tooltip flows into 2-3 columns.

**CCTV** (`importer._ingest_cctv_rows`, `cctv_metrics.py`,
`routes/cctv_dashboard.py`, `routes/cctv_edit.py`):

- **Shared with the asset rows (2026-11-09)**: `importer._RowCleaner` does
  what both row importers did word for word - the device / status / model
  through their alias tables (unknown values queued for Settings), branch
  resolution, the IP, the repeated serials and the report's lists. Manage
  Assets and Manage CCTV share `routes/listing.py` (paging, the one-branch
  banner, the Edit form's lists) and `queries._search_current` (filters,
  count, page, sort); each keeps only its own filters and searched columns.

- **Sheet detection**: `detect_equipment_sheets` keeps the best-scoring
  sheet *per kind* - at most one regular equipment sheet and one CCTV sheet
  per file - rather than a single global best, which used to silently drop
  the CCTV sheet. A header row counts as CCTV when it has any of
  `camera_count`/`hdd_count`/`hdd_capacity`/`location` on top of the
  normal required DEVICE NAME + serial columns. Only the best sheet of each
  kind is taken so stray copy sheets ("Sheet5", "To print") don't import
  the same equipment twice.
- **Which branch a CCTV sheet belongs to**: a report file is one
  branch's report, so when the file also has an equipment (OA) sheet whose
  branch resolved, the CCTV sheet uses **that** branch
  (`import_asset_report`'s `file_branch`). Only a file with no resolvable
  equipment sheet falls back to the CCTV sheet's own label / BRANCH/DEPT
  column. The CCTV sheet's own label proved unreliable in real files: Ha
  Dong's said "ICT PLANNING" (the managing department, which is also branch
  8129), so its DVR showed up as an "ICT PLANNING DEPARTMENT" row on the
  Dashboard; District 7's said "ICT" and matched District 11. Existing data
  was corrected on 2026-09-24 (9 CCTV rows + their Manage Assets copies,
  logged in the Activity Log).
- **Where the rows stop**: CCTV sheets usually end with a "NUMBER OF CAMERA
  CONNECTED / Qty" summary table down to a "Grand Total" row. It's a
  legend, not equipment, and it isn't always separated by a blank row.
  Import stops at the first row whose row-number (`NO` / `NO.` / `STT`)
  column is blank, or at the first fully blank row if the sheet has no
  such column.
- **Normalization**: device/status/model go through the same alias tables
  as `asset_items`, so Settings' existing mapping pools cover CCTV values
  too, and renaming/merging a standard name updates both tables. Branch
  resolution works the same way (including the retroactive
  `reresolve_unresolved_assets` fix). Identity is `_cctv_asset_key`: the
  serial if there is one, otherwise branch + device + model (no user
  component, unlike `_asset_key`).
- **Mirroring into `asset_items`**: every CCTV row is also inserted into the
  same file's `asset_report` batch with just the plain equipment fields,
  so Manage Assets, the Asset Dashboard and Branch Detail list recording
  gear (the asset *counts/charts* leave the DVR/CCTV devices out again -
  see "CCTV/DVR vs. asset counts" below). It's skipped when a row with the same serial is already in
  that batch (the same DVR listed on both the OA sheet and the CCTV
  sheet). A file with *only* a CCTV sheet gets an `asset_report` batch
  created just to hold the mirrored rows. The asset sheet is always
  processed first so the serials to dedupe against are known.
- **CCTV/DVR vs. asset counts** (2026-10-05): an `asset_items` row is left
  out of the asset counts when its device is one of
  `queries.CCTV_ASSET_DEVICE_NAMES` (`DVR/CCTV RECORDER`, `CCTV`) - only
  those device types, by the user's rule; everything else, including the
  LCD monitors mirrored from CCTV sheets, stays an asset.
  `queries.cctv_gear_sql` builds the condition; `analytics._not_cctv_gear`
  applies it to every count over `asset_items`
  (`get_current_asset_count(cctv_gear=True)` gives the separate tile's
  number; `queries.is_cctv_device` is the same test for rows already
  fetched, e.g. Branch Detail's count/breakdown). It's always applied to the *final* SELECT, after each branch's
  latest batch per period has been picked from all rows - filtering first
  would let an older batch look "current" for a branch whose newest file
  had only a CCTV sheet. Renaming either standard device name in Settings
  means updating that tuple too. Tests: `tests/test_cctv_gear_split.py`.
- **Current state and trends**: exactly the same per-branch/latest-period
  rules as assets (`CURRENT_CCTV_CTE` is
  `current_assets_cte(table="cctv_items")`; the analytics functions take
  `table="cctv_items"`), and the CCTV Dashboard's year selector only
  offers years that have `cctv_report` batches.
- **Camera / HDD totals are best-effort**: `camera_count`, `hdd_count` and
  `hdd_capacity` are free text in the source files ("24TB", "16TB (2X8TB)
  Total", "7452.04 GB", "21.86T", ...). `cctv_metrics` takes the first
  integer for counts and the first `<number> TB/GB/T` for capacity (GB is
  divided by 1024 to get TB) and sums whatever parses. A total shows as
  "-" only when *no* row parsed - a partial parse still sums what it
  could, so one typo doesn't blank out a whole branch. The **Cameras**
  trend series is this camera total per period, not a device count.
  Month-over-month changes here are plain number differences (vs.
  whatever period comes before on record), not the identity-based
  added/removed used for assets, since individual cameras/HDDs have no
  identity to track.
- **Manage CCTV edits**: everything in `EDITABLE_FIELDS` is uppercased on
  save, and each changed field gets its own Activity Log entry (category
  `cctv`) with old/new value, same as Manage Assets.
- **Editing Branch/Dept moves the row** (`importer.branch_for_edited_dept`,
  both Manage Assets and Manage CCTV): the Dashboard, Branch Detail and the
  Branch filter group by `branch_no`, which the import sets once. When the
  Branch/Dept text is changed by hand, `branch_no` is re-resolved from the
  new text exactly like an import (aliases, then name matching) and the row
  moves to that branch ("Moved to branch ..." message, Activity Log entry
  for `branch_no`); the new `branch_no` is also copied to the linked
  CCTV/Asset row (it's in `CCTV_ASSET_SYNCED_FIELDS`). Text that doesn't
  match any branch keeps the old `branch_no` and shows a warning. Before
  this, a hand-corrected Branch/Dept changed only the displayed text. Note
  that "current state" is per branch by latest period, so moving a device
  off a branch for good means fixing every month's row, not just the
  latest one.
- **Edits stay in sync between Manage CCTV and Manage Assets**
  (`cctv_items.asset_item_id`, `db.sync_cctv_asset_link`): each CCTV row
  records the `asset_items` row it was mirrored into at import - or, for a
  DVR also listed on the OA sheet, that OA row (same serial). Editing
  Device, Model, Serial, Status, Branch/Dept, IP or Remark on either side
  copies just the fields that changed to the other side, with its own
  Activity Log entry ("... (synced from CCTV #n)" / "(synced from Asset
  #n)"). User/handover fields and camera/HDD fields exist on only one side
  and are never copied. Deletes are *not* synced - deleting on one side
  leaves the other row in place. Databases from before this column
  existed are linked once on startup (`db._backfill_cctv_asset_links`):
  by serial within the same import's asset batch, and for rows with no
  serial, by walking the mirrored rows from the end and matching the raw
  device/model/status text. A row it can't match safely is left unlinked
  (edits there just don't sync).

**Mapping changes reach every month** (fixed 2026-10-06 - Device, Status and
Model alike, both `asset_items` and `cctv_items`):
- **Re-mapping an alias** (`settings._resync_alias_rows`): every row with
  that raw text moves to the new standard name if it still shows what the
  mapping gave it - its own raw text *or the name the alias pointed to
  before*. The old guard only matched raw text, so after a re-map earlier
  months kept the old name and only new imports got the new one. Rows
  edited by hand to something else, and rows with a hand fix for that
  field, are left alone. Raw text is compared trimmed + uppercased, same as
  the importer.
- **Renaming / merging a standard name** (`settings._rename_standard_rows`)
  now also renames it on every row and in `hand_fixes` - before, only the
  alias table changed (CARD READER -> ID CARD READER on 2026-09-22 left
  2,624 Jan-Aug rows on CARD READER).
- **Default standard names / aliases seed a new database only**
  (`db.init_db`: only when that standard table is empty). They used to be
  re-inserted on every startup, which brought renamed/merged defaults back
  (CARD READER, SAMSUNG S22A330NHE, DELL P2212HB) as standard names that an
  alias also pointed away from.
- Data corrected 2026-10-06 (user-approved; Activity Log "data fix via
  Claude"; snapshot before it: `release/AssetManagementTool_DATA_2026-10-06_0957.zip`):
  CARD READER -> ID CARD READER (2,624 rows); Samsung models moved to
  Samsung's own model names (the "L...XXV" retail code minus the L and the
  region suffix): S22A330 -> **SAMSUNG S22A330NHE** (1,944), the 27"
  LS27D300GAEXXV split out of the 22" model -> **SAMSUNG S27D300GAE** (9),
  the 2024 22" IPS S22D300GAE split out of the 2015 TN S22D300NY ->
  **SAMSUNG S22D300GAE** (112 + 140), LS22D300NY -> **SAMSUNG S22D300NY**
  (58); the leftover DELL P2212HB standard name merged into DELL P2212H.
  Tests: `tests/test_mapping_resync.py`.

**Device Name Mapping UI** (Settings → Device Name Mapping): the standard
list is fully editable (add/rename/delete). Unmapped names appear as small
cards you can either **drag onto** the standard name they belong to, or
assign with the dropdown-and-button next to each card (identical outcome —
dragging is a shortcut, not a requirement). Each card also has a second,
inline option to type a brand-new standard name and assign it in one step
("Create & Assign") — equivalent to adding it in the Standard Device Names
box above and then mapping it, just without leaving the card. Deleting a
standard name that still has aliases moves those raw names back into the
unmapped pool rather than losing them.

**Branch Name Mapping** (Settings → Branch Name Aliases → "Unresolved
Branch Labels"): the branch equivalent of the above. Every time a branch
label fails to resolve during import - a genuinely new label, or just a
renamed copy of a file whose sheet-level label was never in the master list
to begin with - it's recorded with an occurrence count instead of silently
producing an "Unresolved" bucket on the Dashboard with no way back. Each
entry has a dropdown of existing branches and an **Assign** button (no
drag-and-drop here - the branch list is ~140 entries long, too many for a
bucket grid to make sense) which creates the alias and clears the entry.

**Custom units** (user's request 2026-10-02, e.g. Smart Credit Marketing
Center has several sites - SCMC PICO, SCMC GOLDEN PALACE... - that the
official list only knows as one code, 8160, but which should be counted
separately by the name in the file): next to each unresolved label's
dropdown is a name box pre-filled with the label. Leaving the dropdown
empty and pressing Assign creates that name as a new unit
(`importer.create_custom_branch`: code `C001`, `C002`... - official codes
are always digits, `importer.is_custom_branch`) and maps the label to it.
"Add Alias Manually" has the same "...or a new unit" box. Picking a branch
in the dropdown always wins over the name box. Typing a name that already
exists (any branch, ignoring case/spacing) reuses that branch instead of
making a duplicate. Custom units live in `branches` like any other, so the
Dashboard, filters and Branch Detail treat them the same; the branch file
import only upserts official codes, so it never overwrites or removes
them. The alias table marks them "(C001, custom unit)". Logged as "Added
custom unit".

After either kind of assign,
future imports using that same label resolve automatically from then on -
and, importantly, `importer.reresolve_unresolved_assets` also retroactively
fixes every already-imported row for that label immediately, rather than
leaving it stuck as "Unresolved" until the next re-import. This checks two
things, since a hint can end up unresolved either way: a row's own
`branch_dept` text (multi-branch imports, e.g. Total Asset baseline, where
each row is resolved independently), and `import_batches.label` (regular
single-branch report files, which stamp *every* row with one file-level
resolution - so a row's own raw text can legitimately differ from the label
that actually drove its resolution, e.g. label "South saigon T.O" but a
row's own `branch_dept` just says "SOUTH SAIGON"). Unlike device names,
there's no "create a new branch" option - branches only ever come from the
official IDFromAither master list, so assigning to one of the existing
branches is the only valid action. A **Dismiss** button is also available
for a one-off typo that's already been fixed at the source and won't recur.

---

## 5. Where data lives

Everything the app writes — the databases, settings, generated hand-over
`.docx` files, and temporary upload files — lives in:

```
%LOCALAPPDATA%\AssetManagementTool\
  data.db              (+ -wal/-shm) business data: branches, users,
                        import_batches, asset_items, cctv_items,
                        handover_records, alias/standard-name/unmapped
                        tables, accounts/roles/permissions, diff_reports
  logs.db              (+ -wal/-shm) import_log, activity_log,
                        network_check_log — attached to data.db via
                        ATTACH DATABASE inside get_connection(), so every
                        existing write transaction spans both unchanged
  settings.json         portable settings: ict_rep_name, ict_rep_id,
                         cucm_ip, cucm_axluser,
                         cucm_riswsdl, cucm_scan_prefixes
  local_settings.json    machine-local: secret_key, asset_reports_folder,
                          id_files_folder, aal_db_path, cucm_axlpassword_enc (DPAPI),
                          — always at this fixed default
                          location, never in a redirected data folder,
                          never moved or copied (see below)
  handovers\   (every generated hand-over form)
  uploads\     (temporary, cleaned up after each import)
  exports\
```

This split exists so migrating to a new machine only needs `data.db` +
`logs.db` + `settings.json` copied over — `secret_key` regenerates
automatically and the two local folder paths get re-entered once in
Settings, rather than dragging along machine-local config that would be
meaningless (or harmful, for `secret_key`) on another machine. A legacy
single `app.db` is migrated automatically and losslessly on first launch
(`db._migrate_legacy_single_file_db()`): the original file is preserved as
`app.db.pre-split-backup`, never deleted.

This is **independent of where the `.exe` itself is placed**, so it keeps
working even if the exe sits in a read-only folder. It also means: **the
database is per-machine**, unless you're using the shared-server mode in
§7 — running the exe on two different computers gives each its own
separate, empty-until-imported database.

### Changing where data lives

Settings → Data Storage Location lets you redirect most of the above to any
other folder (a drive with more space, a shared network path, etc.):

- Enter a full path and click **Change Location**. The app verifies the
  folder is writable, then moves `data.db`/`logs.db` (and their `-wal`/
  `-shm` sidecar files if present), `settings.json`, `handovers/`,
  `exports/`, and `uploads/` there — nothing already imported is lost.
  Existing files already in the *target* folder (e.g. switching back to a
  folder used before) are never overwritten. `local_settings.json` is
  deliberately **not** in this list — it never moves, staying at the fixed
  default location by design (same rationale as the `data_location.json`
  pointer below).
- The pointer to the current location is itself always kept at the default
  `%LOCALAPPDATA%\AssetManagementTool\data_location.json`, since that's the
  one place guaranteed to exist before any choice is made. The change takes
  effect immediately — no restart needed.
- **Reset to Default** points back at `%LOCALAPPDATA%\AssetManagementTool`
  without moving files back automatically — do that by hand first if you
  want to keep using that data.
- If you point two machines at the same network folder, be aware this still
  relies on SQLite's WAL mode over that filesystem, which is only reliable
  on filesystems with proper file locking — prefer the shared-server model
  in §7 for multi-machine use unless you've verified your network share
  supports it.

---

## 6. The hand-over form, in detail

### Generating a form (Lookup & Hand-Over page)

0. Search by **User ID** (the usual case) or by **Serial / Service Tag** —
   useful when you have an asset in hand but not its assigned user. A serial
   search lists every current asset matching that number with its current
   holder, and a "Build Hand-Over" link to switch straight into the normal
   User ID flow for that person.
1. Enter a User ID → shows the person's name/branch/status and every asset
   currently assigned to them.
2. Pick which assets to include, and for each one, its **Hand-Over
   Condition** (`NEW` or `WAREHOUSE`) — this is independent of the asset's
   day-to-day operational status shown next to it.
3. Set the **Hand-Over Date** (defaults to today, editable), the **Type**
   (`ASSIGNMENT`/`TEMP` = handing equipment *out*; `RETURN` = receiving it
   *back* — labelled accordingly so the direction is unambiguous), the
   **Reason**, the Receiving Party / ICT Representative details (all
   auto-uppercased as you type), and the two **Signature** names (default to
   the Receiving Party / ICT Rep above, but independently editable in case
   the actual signer is someone else).
4. **Review** shows the complete form exactly as it will be generated.
   Nothing is saved yet.
5. **Confirm & Download** is the only action that renders the `.docx` and
   writes a row to the hand-over history — clicking Review, or navigating
   away, never logs anything. It also stamps every included asset's
   `handover_date` in Manage Assets with the form's own Hand-Over Date
   (`handover.apply_handover_date()`) — previously only the history log knew
   this date; Manage Assets kept whatever an import last carried, often
   blank. Logged to Activity Log like a manual edit, only when the value
   actually changes (re-generating a form with the same date doesn't spam
   the log).

### The template itself

`scripts/build_handover_template.py` starts from the real
`HAND OVER FORM - 2025.docx` and edits it **in place**, run by run —
replacing only the specific text runs that hold variable values with Jinja
placeholders (`{{ receiving_name }}`, etc.), and using a docxtpl row-loop
(`{%tr for item in assets %}` / `{%tr endfor %}`) for the repeating
equipment table. It never rebuilds the document from scratch, so the
original fonts, the Shinhan logo embedded in the page header, margins, and
column widths all survive untouched.

One final pass forces every run in the document to **Times New Roman**,
except the checkbox-glyph runs (`□`/`☑`/`☐`), which must stay **MS Gothic**
or the glyphs won't render — the source document's own default theme font
(Calibri) otherwise leaks through in a few places (the equipment table body,
some paragraphs) that don't set `rFonts` explicitly.

To regenerate the template (e.g. if the bank issues a new form design), edit
`scripts/build_handover_template.py` to match the new file's structure and
run `python scripts/build_handover_template.py`.

### QR code and form number

Every generated form carries a **QR code** and a **form number**
(`HO-000123`, `handover.form_number()` - the `handover_records.id`,
zero-padded) in the page header, top-left; the Shinhan logo already owns
top-right. It exists so a signed, scanned copy can later be matched back to
its `handover_records` row automatically, e.g. by a tool that sorts the
scanned PDFs into folders, instead of having someone read every form.

- **Payload** (`handover.qr_payload()`), ASCII, `|`-separated, version first
  so the format can change later:
  `AMHO1|<record id>|<ho_date YYYY-MM-DD>|<user_no>|<ho_type>`, e.g.
  `AMHO1|123|2026-10-14|1001|ASSIGNMENT`. The id alone identifies the form;
  the date/user/type let a reader sort a scan (and sanity-check the id)
  without access to this database. `user_no`/`ho_type` keep only
  `[0-9A-Za-z._-]`.
- **On every page**: it's in the header, which all pages share, so each page
  of a 2-page form - or of a batch scan of many forms - identifies itself.
- **Layout untouched**: an 18 mm floating image (`wp:anchor`, 6 mm from the
  page's top edge, aligned to the left margin, square wrap) - it ends above
  where the logo opposite already ends, so no body text moves. Verified in
  Word: forms with 6-10 assets paginate identically with and without it.
  The QR was read back from simulated scans (150 and 300 dpi, blurred,
  skewed 2°) on every page.
- **Added in code, not in the template**: `_add_header_qr()` runs on the
  in-memory copy docxtpl renders from, so
  `templates_docx/handover_template.docx` and
  `scripts/build_handover_template.py` are unchanged. It must run *before*
  `tpl.render()`: docxtpl re-reads each header's XML into a fresh part while
  rendering, and python-docx keeps handing back the old (cached) part, so
  header edits made after rendering are silently dropped from the saved file.
- **The id must exist before rendering**, so `handover.create_handover()`
  inserts the `handover_records` row first (with an empty `docx_path`),
  renders, fills in `docx_path`, and only then commits - if rendering fails
  the row is rolled back, so History never lists a form without a file.
- QR image generated with **segno** (pure Python, writes the PNG itself - no
  Pillow), error correction level M.
- The saved file name now starts with the form number:
  `HANDOVER_HO-000123_<user>_<timestamp>.docx`.
- The form number is shown on the "Hand-Over Form Generated" page and as the
  first column of Hand-Over History and its Excel export. Forms generated
  before this change have an id too, so they show a number, but their
  printed copies carry no QR.

---

## 7. Running it

### Central server (client/server - the way it's meant to run, 2026-11-02)

One server holds the only database; everyone else just opens its address
in a browser (nothing installed on their PCs). Decided with the user:
SQLite stays (on the server's local disk), sign-in will be with AD
accounts, Network Check / CUCM scan run from the server, ~5 people.

On the server (once, from an elevated command prompt):

```
AssetManagementTool.exe init-server --data-dir D:\AMData [--port 8737]
AssetManagementTool.exe make-cert
AssetManagementTool.exe install-task --user DOMAIN\svc-am
schtasks /Run /TN "Asset Management Tool"
```

- `init-server` writes `%ProgramData%\AssetManagementTool\server.json`
  (`app/server_config.py`): `data_dir` (must be a local disk - never a
  share: SQLite's live files aren't safe over SMB), `host`, `port`,
  `threads`, `tls_cert`/`tls_key`. `--config <file>` / `AM_SERVER_CONFIG`
  point at another file.
- `serve` (`app/server.py`) runs the app under **cheroot** (a production
  WSGI server, 8 threads) instead of Flask's development server - no
  browser, log in `<data_dir>\logs\server.log` (rotated). **The exe has
  no console window** (`build.spec` `console=False`, 2026-11-05): commands
  print into the command prompt that started them (`main._attach_console`;
  cmd doesn't wait for them, so the prompt comes back first). `serve` says
  where its log is, lets go of that prompt and carries on in the background.
  `stop` ends it (`server.stop_server`: the pid in `<data_dir>\server.pid`,
  checked to still be this app, then taskkill; elevated when it runs as
  another account). `install-task` asks the password in Windows' own box.
- AD sign-in from the first start: `init-server --ad-group "CORP\AM Users"
  [--ad-role Viewer]` saves them in server.json and the first `serve` copies
  them into the app's settings (`auth.apply_server_ad`), once: Users & Roles
  > AD sign-in decides after that. The local admin made on `/setup` stays
  as the way in when AD is down.
- In server mode **everything** lives in `data_dir`: `data.db`, `logs.db`,
  `settings.json`, `local_settings.json` (secret_key), handovers, exports,
  uploads. `%LOCALAPPDATA%`, `data_location.json` and Settings > Data
  Storage Location play no part (`paths.use_server_data_dir`); an
  unreachable data_dir is an error page, never a silent fallback to an
  empty database elsewhere.
- `install-task` registers the scheduled task "Asset Management Tool" (at
  the server's start, as the given account - a domain service account, so
  Network Check / CUCM scan reach other PCs as it; no time limit, restarts
  3 times on failure) and an inbound firewall rule for the port (domain +
  private profiles). `remove-task` deletes both.
- `GET /health` (no login): `{"status": "ok", "version": ...}`, 503 when the
  database can't be opened - for a monitoring check.
- Uploads over the 64 MB limit are drained before the 413 page, so the
  browser shows the message instead of "connection reset".

#### AD sign-in (`app/winauth.py`, Settings > Users & Roles > AD sign-in)

**Deleting an account (2026-11-06).** Users & Roles > Accounts > Delete frees
the name so it can be made again. Refused for your own account, the last
account with Manage Users, and the last active Admin with an app password.
Logs keep its name: nothing refers to `accounts.id`. An account made by the AD
group comes back at its next sign-in while the person stays in the group.

**Set per account (2026-11-05).** Users & Roles > Accounts: Add Account with
Sign-in = AD (`DOMAIN\username`, no password), or "Use AD" / "Use app password"
on an account. Such an account has `ad_listed = 1` and signs in whether or not
it is in the access group, which is now optional: empty = only these accounts.
An account the group's first sign-in made has `ad_listed = 0` and is refused
once out of the group. The name is checked with AD when the server is on a
domain; the SID binds it, or the first sign-in does. The last active Admin with
an app password can't be switched: it is the way in when AD is down.


Set on the server the first time it runs (nothing hard-coded): on/off,
the domain used for a bare "username", **the AD group whose members may
use the app** (access is granted by group membership, like AAL / SG), and
the role a new AD account starts with (Viewer by default). The account is
made on its first sign-in (`accounts.auth_source = 'ad'`, `ad_sid`, no
password stored - `password_hash` is the `"!ad"` marker no password ever
matches); its role is then changed in the table as before. Taken out of
the group = refused at the next sign-in; deactivated here = refused too.
The app's own accounts keep working - keep one Admin among them in case
AD is down.

- **Windows sign-in (SSO)**: since 2026-12-03 (user: "opening the app asks for a sign-in") `/login`
  shows the form first - no automatic `/sso`; the form's "sign in with this Windows session" link
  starts it. A sign-in is bound to this start of the app (`auth.RUN`, kept in the session): a
  restart of the app (also the central server) asks everyone again. `/sso` answers `401 WWW-Authenticate: Negotiate`, the browser
  sends the logged-on Windows user's Kerberos ticket (or NTLM, 2 rounds on
  the same keep-alive connection - the handshake is kept per client
  address + port, `winauth.NegotiateServer`), SSPI on the server checks it
  and gives the token: user SID / name + all group SIDs (nested expanded).
  A browser that can't (not a domain PC, site not in the Local intranet
  zone) gets the 401 body, which links / refreshes to the form. After a
  sign-out the form shows (no Windows sign-in straight back in).
  **Switch user** (top bar, 2026-12-02, user): `POST /switch-user` signs out and opens the form at
  once (`/login?form=1`). The form shows the names signed in with on this browser as buttons (cookie
  `am_recent_users` (MM: `mm_recent_users`), signed with the app key, names only, newest first, max 6, 90 days, cleared by Logout (Switch user keeps it); written by `routes/auth._remember_name` after
  `login_account` - form, AD or SSO sign-in; only accounts that are still active are offered). Same in
  MM. Switch user / Logout with a session already gone (idle) go to the form, not the CSRF refusal page.
  Session cookie renamed `session` -> `am_session` (2026-12-02: a browser shares 127.0.0.1's cookies
  across ports, SG's overwrote AM's): everyone signs in again once after this update.
  For it to be silent on the clients: the address must be in the browsers'
  **Local intranet** zone (a dotless name like `http://amserver:8737` is by
  default; an FQDN needs the GPO "Site to Zone Assignment List"); for
  Kerberos rather than NTLM register the SPN to the service account:
  `setspn -S HTTP/amserver DOMAIN\svc-am` and `setspn -S HTTP/amserver.corp.local DOMAIN\svc-am`.
  Since 2026-11-09 the server gives people the dotless address
  (`app/sso_client.py`: Settings and the console show `https://AMSERVER:8737`,
  not the full DNS name, when the certificate holds the short name - it does
  by default). The full name or an IP is the Internet zone, where Edge /
  Chrome pop up a username + password box instead of signing in. Users &
  Roles > AD sign-in shows, on the central server only, the address, the
  GPO "Site to Zone Assignment List" entries (`https://name` = 1), the
  `setspn` lines and a .reg file (`/settings/users/sso-client.reg`, UTF-16)
  that puts both names in the current user's Local intranet zone on one PC
  (HKCU ZoneMap\Domains, no admin rights; ignored where the GPO "use only
  machine settings" is on). It warns when the certificate has no dotless
  name. Tests: `tests/test_sso_client.py`.
- **On by default, everyone gets a Viewer account (2026-11-09)**: with no
  account yet the app still opens /setup (the first Admin, app password).
  After that `ad_enabled` defaults to on and the new setting `ad_open`
  ("Anyone with a Windows account", default on): whoever opens the app is
  signed in with their Windows session, and with no AD group a person with
  no account gets one on that first sign-in with `ad_default_role` (Viewer
  when unset); the page then says which role and to ask an administrator
  for more (`auth.tell_new_ad_account`, after `login_account` since that
  starts a fresh session). With an AD group only its members get one, as
  before; untick both for the hand-picked accounts only. The first Admin
  signing in on their own PC also gets their Windows account as a Viewer -
  Sign out shows the form (no Windows sign-in straight back in), or give
  that Windows account the Admin role and keep the app-password Admin for
  when AD is down. An `ad_enabled` saved earlier is kept (off stays off),
  but `ad_open` is new: a server upgraded from an earlier version with AD
  on and no group lets anyone in as a Viewer from then on, until an
  administrator unticks "Anyone with a Windows account".
- **The desktop app serves with cheroot too** (`lifecycle.serve_local`, not
  werkzeug `app.run`): werkzeug answers `Connection: close`, so NTLM's 2nd
  round came on a new connection and SSPI said "the token supplied to the
  function is invalid". Checked in Chrome on this PC: a fresh session on
  http://localhost / http://127.0.0.1 signs in as the Windows user, no box.
- **The form**: `DOMAIN\user`, `user@domain` or `user` (+ the default
  domain) with the AD password -> `LogonUser` (network logon) on the
  server. A name that's an app account with an app password signs in the
  old way; anything else goes to AD when AD sign-in is on.
- Forgot-password / Reset password don't apply to AD accounts (their
  password is the Windows one).
- Tested for real on a workgroup PC (local Windows account through the same
  SSPI path, group "Everyone"); never on the bank's domain yet.

#### Security: HTTPS, CSRF, lockout (P4b, 2026-11-03)

- **HTTPS with a self-signed certificate**: `AssetManagementTool.exe make-cert
  [--names amserver,amserver.corp.local,10.0.0.5]` (or `init-server --https`),
  `app/tls.py` + `server_config.make_self_signed`. Without `--names` the
  certificate names this server's short name, FQDN, IPv4 addresses,
  localhost (RSA 2048, SHA-256, 5 years). It writes, in
  `%ProgramData%\AssetManagementTool\tls\`: `server.crt` / `server.key`
  (set as `tls_cert`/`tls_key` in server.json; the key's ACL = Administrators,
  SYSTEM, whoever made it, + the service account at `install-task`) and
  `AssetManagementTool.cer`, which goes into the clients' **Trusted Root
  Certification Authorities** (GPO: Computer Configuration > Policies >
  Windows Settings > Security Settings > Public Key Policies, or on each PC
  as admin `certutil -addstore Root AssetManagementTool.cer`) - otherwise
  every browser warns "Not secure". Running it again makes a new pair (the
  old one kept as `*.old`): the clients then need the new .cer. Restart the
  server after. The log names the certificate and its SHA-256 at each start;
  plain HTTP logs a warning. Clients use `https://amserver:8737` - `http://`
  to that port is just a connection error.
- Session cookie: `HttpOnly`, `SameSite=Lax`, and `Secure` over HTTPS
  (`create_server_app`). Every response: `X-Frame-Options: SAMEORIGIN`,
  `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`.
- **CSRF** (`app/csrf.py`, `static/csrf.js`): a per-session token in
  `<meta name="csrf-token">` of every page (base.html + the 3 standalone
  pages); csrf.js adds it to every POST form (`csrf_token` field - also
  forms built by script and `.submit()`ted) and every same-site non-GET
  `fetch()` (`X-CSRF-Token` header). Any POST without it -> 400 ("reload and
  try again", JSON for fetch). New templates/scripts need nothing extra;
  only XMLHttpRequest isn't covered (none in the app). Tests post without a
  page, so they use `create_app(csrf=False)`.
- **Lockout** (`app/throttle.py`, in memory): 5 failed sign-ins for one name
  (`CORP\nva` = `nva@corp` = `nva`) or 20 from one address within 15 min ->
  refused for 15 min, even the right password - and an AD name isn't
  passed to `LogonUser` meanwhile, so guessing here can't lock the person's
  Windows account. Forgot password: 5 wrong answers per name, 10 name
  look-ups per address (the question text can't be harvested). Failures are
  logged to server.log.
- **Sessions end when the password changes**: the session keeps a mark of
  the password hash (`auth.session_account`); an admin's Reset password or
  a Forgot-password reset signs out that account's other sessions (one's
  own reset keeps one's own session).
- **2026-09-22 audit fixes**: the CUCM AXL password is never sent to the
  browser (blank field = keep it); **CUCM's certificate is pinned** instead
  of TLS checks switched off process-wide - trusted on the first scan
  (SHA-256 in settings `cucm_cert_sha256`, shown in Settings > CUCM
  Connection), any other certificate refused with a clear message; "Trust
  CUCM's new certificate" (or a new CUCM IP) forgets it. The diff report's
  file name keeps only `[0-9A-Za-z_-]` from the period.

#### Server mode pages: uploads, no desktop-only parts (P2, 2026-11-03)

`server_mode` (`paths.is_server_mode()`) is in every template. On the
central server:
- **Files only come in by upload.** "Import all from folder" and Settings >
  Default Import Folders (folders of the PC running the app) are left out,
  `/import/from-folder` is refused, and save_general doesn't touch those two
  settings. Instead every multi-file input marked `data-folder-pick`
  (monthly asset reports, HO report, and the new "Import ID Files" form
  `/import/id-files` - branch + user files together, each kind detected
  from its header like the folder import) gets a **"Choose a folder…"**
  button (`app.js`): the browser uploads the Excel files directly in the
  picked folder - not its subfolders (last months' folders), not `~$`
  Office lock files. The server also drops any non-Excel file
  (`_excel_uploads`). Desktop mode keeps both ways.
- Settings > Data Storage Location only shows the server's data folder (set
  in server.json); Open Data Folder / Change Location / Reset to Default
  are left out and their routes refused (`settings._desktop_only`). Share
  With Other Computers shows the server's address. The "can't reach the
  data folder" banner and the database error page talk about server.json.
- **Fixed (both modes):** the duplicate-file / period-conflict confirmation
  pages used to send back raw file paths that were then read and - for an
  upload - **deleted** (`os.remove`), so anyone allowed to import could make
  the app delete any file the account running it can. Now every path sent
  back goes through `import_data._checked_path`: an upload's copy only by
  its own random name (`<32 hex>.<ext>`) inside the uploads folder, a folder
  import's file only directly inside the configured folder (and folder
  imports don't exist on the server). The saved upload's extension is
  sanitized too.

#### Imports one at a time, in the background (P3, 2026-11-03)

Every import (branch codes, user IDs, ID files, monthly asset reports - by
upload, after the duplicate / period-conflict pages, or from the folder -
HO report, Total Asset history) is a **job** (`app/jobs.py`): the request
saves the uploads, runs the quick checks (duplicate content, period
conflicts - still in the request, they need an answer), then hands the
import itself to `jobs.runner` and redirects to `/import/jobs/<id>`.
- One at a time, in order (`JobRunner._run_lock`): nobody's import
  interleaves with another's, and every diff compares against a finished
  state. On the central server (`IMPORT_JOBS_BACKGROUND`, set by
  `create_server_app`) a worker thread runs them; the job page says
  "Waiting to import…" (whose import is running, how many before yours) or
  "Importing…", polls `/import/jobs/<id>/status` and then shows the usual
  result (Cleaning Report / ID import result). On the desktop the job runs
  inline in the request - same pages, no waiting.
- What an import used to `flash()` is `jobs.notify()`: kept on the job and
  flashed when its owner opens the result. An exception fails only that
  job ("The import failed: ..." + the trace in server.log); the next one
  runs. Temp upload copies are removed either way.
- Only the job's owner sees it (others get 404); Import Data lists the
  imports in progress for everyone. Jobs live in memory: a server restart
  forgets them (Import History still has every finished import). Settings
  > Reset Imported Data is refused while an import runs or waits.
- Tried for real (server mode, 3 real monthly reports -> 6 batches): the
  upload answers in ~5 s (the checks read each workbook), the import then
  runs in the background.

#### Scans from the server (P5)

Network Check and CUCM Phone Scan run on the server, so the PCs/phones are
reached from there, as the scheduled task's account (shown on the Network
Check page: `scan_identity()`; it needs admin rights on the PCs).

- **Network Check** already scanned in its own threads while the page
  polls; now each scan has an `owner` (someone else's scan id answers 404
  on status / stop / apply / export), **one running scan per person**
  (409) and **`MAX_RUNNING_SCANS` = 3** at once (429) - each scan runs 20
  ping/quser/PowerShell probes of its own. Finished scans are kept
  (`KEEP_FINISHED_SCANS` = 30, at most 12 h) and the page reopens the
  person's latest one from any PC (`data-last-scan`, used when the tab has
  no saved scan of its own). Closing the page doesn't stop a scan. Other
  people's running scans are listed on the page.
- **CUCM Phone Scan** is a job on `jobs.cucm_runner` (a second JobRunner,
  separate from imports): one at a time across the server - RisPort allows
  only a few requests a minute, two auto-split scans at once would both
  hit that. On the server (`CUCM_SCAN_BACKGROUND`) the Scan button
  redirects to `/cucm-scan/jobs/<id>` (the import job page with scan
  wording), which shows the result when done; on the desktop it runs in
  the request as before. Results kept for Export are the owner's only, 30
  at most. A background scan's result is only on its job page, so the CUCM
  page links back to it: "yours, open" next to a running / waiting scan,
  and "Your last scan" (`JobRunner.latest_done`) once it's finished.
- `network_check_log.applied_by` (added by ALTER) records who clicked
  Update, on both pages; the Update Log shows it.
- Scans live in memory - a server restart forgets them (the log keeps every
  applied update).

#### Backups and restore (P6)

`app/backup.py`. A backup is one zip,
`AssetManagementTool_BACKUP_<date>_<time>_<kind>.zip`, holding `data.db` and
`logs.db` (snapshots from SQLite's online backup API - consistent while
people keep working, rows still only in `-wal` included, each one
`PRAGMA integrity_check`ed and saved as a plain non-WAL file),
`settings.json`, the files the database points to (`KEPT_FOLDERS`:
`handovers/`, `exports/diff_reports/` = saved Diff Reports,
`uploads/disposal_*` = Disposal Check originals) and `backup.json`
(version, host, time and every table's row count).
- It never holds `local_settings.json` (the server's secret key), the rest
  of `exports/` (one-off downloads), or the rest of `uploads/` (workbooks
  waiting for an import to be confirmed).
- It does hold password hashes (the CUCM AXL password no longer: it is
  DPAPI-encrypted in local_settings.json since 2026-12-01), so
  the backup folder should be readable only by admins and the service
  account.
- The source is opened read-only (`?mode=ro`). It falls back to a normal
  connection for a hot journal and for UNC paths, since SQLite refuses a
  `file://server/` URI.
- Work folders (`.backup-*` / `.restore-*`) and `.zip.part` files left over
  by a killed run are removed by the next backup once they are 6 h old.
- Settings lists the backup folder at most once a minute
  (`list_backups_cached`), because an unreachable share can take seconds to
  answer.
- `handover_records.docx_path` and `diff_reports.file_path` store full
  paths. Downloads therefore fall back to the same file name in today's
  folder (`paths.find_moved_file`), which matters after a move to the
  server or a Data Storage Location change.

- server.json: `backup_dir` (empty = `<data_dir>\backups`; Settings warns
  that a dead disk then takes both, so set another disk or a share:
  `init-server ... --backup-dir \\fs01\AMBackup`), `backup_time` (default
  `02:00`), `backup_keep` (default 14, **per kind**: nightly / manual /
  pre-restore / pre-import / desktop).
- `serve` starts `backup.Nightly`. It backs up every night at `backup_time`,
  and also 2 minutes after the start when the newest backup is over 24 h
  old (the server was off, or this is its first start). It waits in steps
  of at most 5 minutes, so sleep and clock changes don't throw it off.
  `stop()` ends it.
- The outcome goes to `<data_dir>\backup_status.json`. **Settings > Data &
  System > Backups** (server only, `#backups`) shows the folder, the
  schedule, the last backup or last error, the newest 15 zips and a
  **Back up now** button (manage_settings, logged in the Activity Log).
- CLI: `backup` (works while the server runs), `backup --desktop --to
  <folder>` (this PC's own data, any Data Storage Location), `list-backups`,
  `restore --from <zip>`.
- **Restore** only runs with the server stopped: it refuses when the port
  answers. It first makes a `pre-restore` backup of what it replaces. It
  then unpacks and checks the zip; entries outside data.db / logs.db /
  settings.json / backup.json / handovers/ are skipped, and so is any `..`
  path. Next it removes the old `-wal`/`-shm`, swaps the files in, merges
  `handovers/`, runs `init_db()` (this version's columns and fix-ups) and
  prints the row-count comparison.
- A damaged source is refused before anything changes. If the swap fails,
  the message says whether anything was already replaced; when something
  was, it names the `restore --from <pre-restore zip>` that undoes it.

#### Moving the current database onto the server (P7)

`import-desktop-data --from <source>`. The source is a backup zip (`backup
--desktop`), an old `AssetManagementTool_DATA_*.zip` (the same files at the
top; its instructions text is ignored), or a data folder
(`%LOCALAPPDATA%\AssetManagementTool` or a copy of one, snapshotted the same
way). It works like restore, with two differences:

- It refuses when the server already has assets, CCTV rows, hand-overs or
  imports, unless `--replace` is given. A `pre-import` backup is still made
  first.
- `backup.reconcile()` compares row counts table by table and must match,
  except for the tables the app makes again by itself (`REBUILT_TABLES`:
  roles/permissions, the `*_unmapped` lists, `branch_unresolved`,
  `sqlite_sequence`). logs.db may only grow. A mismatch exits with code 3.
- The server's own AD sign-in settings (`SERVER_SETTING_KEYS`, which live
  in settings.json) are kept over the PC's. AD accounts the server made
  before are replaced along with its old data and are made again at first
  sign-in.

Steps:
1. On the PC, close the app and run `AssetManagementTool.exe backup
   --desktop --to D:\Temp`.
2. Copy the zip to the server; it holds the bank's data, so keep it where
   the data folder may be.
3. On the server, run `schtasks /End /TN "Asset Management Tool"`, then
   `AssetManagementTool.exe import-desktop-data --from <zip>`, then
   `schtasks /Run ...`.
4. Sign in with the PC's local account; AD accounts are made on first
   sign-in. Re-enter nothing: the folder settings are desktop-only.

Tried 2026-11-03 with the real desktop data, into a temp server folder
(deleted afterwards):
- Every table matched: 140,120 asset rows, 957 CCTV rows, 7,947 users,
  1,471 batches, 3,678 import-log rows. It took ~6 s.
- The source data.db was unchanged (same md5).
- `serve` then answered /health. A `backup` made while it ran gave 10.4 MB,
  and `restore` was refused because the port answered.

#### Review fixes (2026-11-04)

- **AD default domain** (Users & Roles > AD sign-in, "Domain" left blank):
  `winauth.computer_domain()` is the workstation's NetBIOS domain
  (`NetWkstaGetInfo` langroup), not the first label of the DNS domain -
  they often differ (example.com.vn vs CONTOSO), and LogonUser with a wrong
  domain only says "incorrect password". Off a domain: the computer name.
- **An AD name given to someone else** (old account deleted in AD, same
  sAMAccountName, another SID) no longer takes over the old account and its
  role: an account is matched by SID; by name only while it has no SID yet.
  A clash is refused ("already named ... rename it"); a rename in AD onto a
  name another account has is refused too, not a 500.
- **install-task**: lifting the task's 72 h time limit (else the server
  stops after 3 days) needs the account + password again for a task stored
  with a password - passed by environment, never on a command line; its
  result is checked and a failure printed as a WARNING with what to untick.
- **make-cert after install-task**: the new key is granted to the task's
  account (`server.task_user()`, from the task XML), or the server couldn't
  read it at its next start. The key file is locked down before anything is
  written to it (ProgramData lets Users read by inheritance).
- **Redirects** after sign-in and after saving an asset / CCTV row
  (`?next=` / the form's "next") go only to a path of this app
  (`auth.safe_next`): no `//`, no backslash (`/\evil.com` is another site
  to a browser), no control characters. Pages send `request.full_path`,
  not the full URL.
- **Network Check targets: plain IPs only.** `ipaddress` accepts an IPv6
  scope id - `fe80::1%x'; <command>; '` passed `_validate_ip`, and the
  uptime / hardware scripts put the IP inside '...': any user allowed to
  scan could run commands on the central server as its service account.
  `scanner._PLAIN_IP_TEXT` (hex digits, `.`, `:` only) now in both
  `parse_targets` and `_validate_ip` (tests/test_scanner_targets.py). The
  same scanner code lives in IP Scanner (IS) - it needs the same fix.
- **Excel exports keep text as text** (`exports._append`, every sheet
  write): openpyxl writes a string starting with "=" as a formula - a
  remark / name "=HYPERLINK(...)" in an imported report ran when the export
  was opened; such cells are typed as text, and the control characters an
  xlsx can't hold (they failed the whole export) dropped
  (tests/test_export_text.py).
- **Files the database names are served only from their own folder.**
  `paths.find_moved_file` (hand-over docx_path, diff report file_path)
  gives a stored path only when it is in that folder, else the same file
  name in it; `paths.file_in` (Disposal Check's stored_name) takes a plain
  file name only. A database brought in by import-desktop-data / restore
  could name any file of the server (`..\..\tls\server.key`, or a full
  path) and History / Disposal Check would have handed it out
  (tests/test_stored_paths.py).

#### Security updates

Dependencies pinned in requirements.txt, indirect ones with security fixes too (2026-11-04: built on Python 3.14.10, OpenSSL 3.5.9, Expat 2.9.0; Flask 3.1.3, Werkzeug 3.1.9, cryptography 50.0.2, urllib3 2.8.0, certifi 2026.10.23). Check before a release: `pip-audit -r requirements.txt` and python.org for a newer 3.14.x - the exe carries the interpreter and its OpenSSL, so a new build is what delivers their fixes. defusedxml is installed so openpyxl refuses XML bombs (Expat alone stops them too, slower).

### Single computer

Just run `AssetManagementTool.exe` (or `python main.py` from source). It
prints a `127.0.0.1` URL and opens it in your default browser automatically.

### Shared across several computers on the same network

Pick **one** computer to act as the server (any of them; it just needs to
stay on and keep the app open while others are using it):

1. Run the exe there as normal. It has no window: the browser opens on the
   `127.0.0.1` address, and the LAN one, e.g. `http://192.168.1.50:8737`
   (for everyone else), is on the Settings page under "Share With Other
   Computers". Running it again opens the browser on the same copy
   (`app/lifecycle.py`).
2. If Windows Firewall prompts to allow the app, allow it on **Private
   networks** — otherwise other computers can't reach it.
3. On every other computer: just open that LAN address in any browser. No
   install needed.

All data (branches, assets, hand-over history) is now genuinely shared —
everyone is reading and writing the same database on the server machine.
The server computer must stay powered on and keep the app running for
others to use it; **Quit** next to Logout stops it for everyone.

This uses SQLite in WAL mode with a 30-second lock-wait timeout
(`app/db.py`), which comfortably handles a handful of people browsing/
looking things up while occasionally one of them runs an import — see §8
for the caveat. If the data folder (Settings → Data Storage Location) is a
network path (UNC or a mapped drive), `get_connection()` detects it
(`paths.is_network_path`) and falls back to the plain rollback-journal mode
instead of WAL, since WAL's shared-memory locking isn't reliable over
SMB/NFS - same lock-wait behavior, just without WAL's extra reader/writer
concurrency.

---

### Never to the internet (2026-11-27, security review)

- `app/netguard.py` (`block_outbound_sockets`, from `create_app`): a Python
  socket in this process connects / sends only to loopback, private (10.x,
  172.16-31.x, 192.168.x, fc00::/7) or link-local addresses - a name is
  resolved and every address must be. The internet is refused before a byte
  goes (a library phoning home, a setting pointed outside). Server settings
  are checked with `require_internal` when saved.
- CUCM: `cucm.check_cucm_settings` on save and before every scan - the CUCM
  host inside the network; RIS WSDL only a local file or `https://` on the
  CUCM host itself (the session sends the AXL password to every URL zeep
  fetches); zeep `forbid_entities` / `forbid_external`.
- `app/safezip.py`: `openpyxl.load_workbook` wrapped - a workbook declaring
  over 300 MB unpacked (zip bomb) is refused before it is read.
- Content-Security-Policy on every response (`create_app` `_security_headers`):
  scripts / images / fetch / form posts / frames only from this app
  (`'unsafe-inline'` kept: the templates use inline handlers). Checked in
  Chrome with a ReportingObserver: no violation on 12 pages.
- `tests/test_netguard.py`.

### Whole-app review (2026-11-29, v2026-11-29.1)

Every GET page as Admin / Editor / Viewer on a copy of the real data, every POST route with empty and junk
forms, every page with junk query values (network / AD / CUCM / data-folder routes left out). Found and fixed:

- **Duplicate Check** (`queries.find_current_duplicate_serials`): one query (`WITH cur AS MATERIALIZED`)
  instead of the current-assets CTE again per duplicated serial - 27-30 s -> 0.2 s on the real data (157
  serials), same rows; inside a serial the rows are ordered by id. `tests/test_duplicates.py`.
- **Hand-over form**: `tpl.render(ctx, autoescape=True)` - docxtpl writes values into the XML as they are:
  "IT & OPS" lost its "&", "<VAN>" became an XML element, serial "SN<1>" printed "SN1>". Every context value is
  plain text (the boxes are characters). `test_handover.test_text_with_xml_characters_comes_out_as_typed`.
- **Confirm before delete**: `<form data-confirm="...">` + one capture-phase listener in `app.js`, instead of
  `onsubmit="return confirm('... {{ value }} ...')"` - the browser decodes `&#39;` back to a quote before the
  script runs, so a serial like O'NEIL deleted the asset without asking, and a crafted one in an imported
  report ran script. `test_duplicates.test_no_template_value_inside_inline_script` keeps `{{` out of every
  `on...=` attribute. Checked in Chrome (cancel keeps, OK deletes).
- **`dom_utils.escapeHtml`** escapes `"` and `'` too: `trend_chart.js` puts device / branch names into
  `aria-label="..."`.
- **Network Check / CUCM "Update"** (`apply_updates`): only the rows that scan matched (Network Check: the
  asset ids in the scan's snapshot for that IP; CUCM: `scan_id` required, the asset that scan matched, and
  the value CUCM gave) - any asset id and value used to be written, so "Network Check" alone could change any
  branch's assets. Malformed JSON items are skipped, not a 500. `tests/test_cucm_apply.py`, `test_scans_p5`.
- **CCTV Dashboard export**: the "By Month" sheet goes through `exports._append` - a branch name starting with
  "=" became a formula.
- **Accounts**: `user_admin._existing_role_id` - a non-number role gave a 500, an id with no role behind it
  was saved (the account then matched no role). **`listing.parse_page`** caps at `MAX_PAGE` - a huge
  `?page=` overflowed SQLite's OFFSET (500).
- Second pass (v2026-11-29.2): a Viewer posting to every POST route (forms and JSON, real ids) and opening
  every GET page leaves data.db unchanged; broken files to every upload route. One 500: a broken .xlsx on
  Disposal Check - openpyxl failed with the file still open and `os.remove` raised PermissionError. Uploads
  are removed with `paths.remove_upload` (gc + retry, else logged), and Disposal Check removes only after its
  except block (the exception's traceback holds the reader). `test_a_broken_xlsx_is_reported_and_removed`.

## 8. Known limitations

- **Login + role-based permissions.** The app requires a login (`app/auth.py`,
  `app/routes/auth.py`) - first launch on an empty database walks through a
  one-time `/setup` page to create the initial Admin account. Every account
  has exactly one role; three built-ins are seeded automatically (Viewer:
  browse only, Editor: day-to-day import/edit/hand-over/network-check/
  mapping work, Admin: everything including Settings > Users & Roles),
  and an Admin can define additional **custom roles** with any combination
  of permissions from there. Read access itself isn't gated - anyone logged
  in can view any page; permissions control *write* actions (import, edit/
  delete assets, generate hand-overs, run Network Check, manage the device/
  status/model/branch mapping tables, change settings, manage other
  accounts). Accepted limitations of this login system, not solved by
  design:
  - **No TLS.** The bundled Flask server is a development server with no
    HTTPS - credentials and session cookies travel in cleartext on the LAN,
    same trust model as every other request this app already makes. Only
    use it on a trusted local network; never expose the LAN URL to the
    internet.
  - **No brute-force/lockout protection** on the login form - acceptable
    for a small internal team on a private LAN, not suitable if this ever
    became internet-facing.
  - **No CSRF tokens**, consistent with the rest of the app (none exists
    anywhere else in it either).
  - **Password reset without an existing session** works two ways: another
    Admin can reset anyone's password from Settings → Users & Roles (needs
    `manage_users`), or the account holder can self-service it with a
    **security question** (`app/routes/auth.py`'s `/forgot-password`,
    `app/routes/settings.py`'s `set_security_question_route`) - one of 5
    fixed, deliberately lighthearted questions (`auth.SECURITY_QUESTIONS`),
    chosen and answered from Settings → My Account; only the answer's hash
    is stored, like a password. Unlike the one-time recovery key this
    replaced, the question/answer is reusable and isn't cleared after a
    successful reset. An account with neither an active Admin nor a saved
    security question has no self-service recovery path short of editing
    `accounts.password_hash` directly in `data.db`.
- **SQLite concurrency.** Reads are unaffected by a concurrent writer (WAL
  mode), but two people importing large files (like the Total Asset
  baseline) at the exact same moment could see a "database is locked" error
  if one write takes longer than the 30s timeout. In practice, avoid running
  two large imports simultaneously.
- **Per-machine database unless shared.** Running the exe on two computers
  independently (not in the shared-server setup of §7) gives each its own
  separate database — they do not sync with each other.
- **Branch/device name matching is heuristic.** New branch or device-name
  spellings not seen before may need a manual alias added in Settings; the
  Cleaning Report flags anything that didn't auto-resolve.

**SQLite in the exe** (2026-11-25): `build.spec` bundles `vendor/sqlite3.dll`
(3.54.1, from sqlite.org, SHA3-256 checked) instead of Python 3.14's 3.50.4,
which has the WAL-reset corruption bug (https://sqlite.org/wal.html). Running
from source still uses Python's own. Drop it once Python ships >= 3.51.3.

## 9. Troubleshooting a rebuild that "didn't take"

Two footguns to know about if you ever rebuild the exe yourself:

1. **PyInstaller caches `build/` across runs.** Deleting only
   `dist/AssetManagementTool.exe` and rebuilding can silently reuse a stale
   cached analysis, producing a "new" exe that still runs old code. Always
   delete both `build/` and `dist/` (and any `__pycache__` folders) before
   rebuilding:
   ```
   rm -rf build dist
   find . -iname "__pycache__" -exec rm -rf {} +
   pyinstaller build.spec --noconfirm --clean
   ```
2. **A running process is unaffected by rebuilding the exe on disk.** If a
   copy of the app is already running (it has no window: Quit, or Task Manager),
   rebuilding `AssetManagementTool.exe` does nothing for that already-running
   process — it keeps whatever code it loaded at startup. Always fully close
   every running instance (check Task Manager for `AssetManagementTool.exe`)
   before launching the freshly-built one.

Every page's footer shows a `Build <version>` string (`app/version.py`) —
bump it when you make a change, so you can visually confirm which build is
actually running after a rebuild.
