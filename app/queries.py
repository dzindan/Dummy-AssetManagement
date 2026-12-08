"""Shared read queries over asset_items.

Branches get re-imported on different cadences (one branch's June report
might land while another's is still from April) and each new import for a
branch is a *full replacement* of that branch's equipment list (a device
missing from the new file means it's gone, not still current). So "current
state" is computed per branch: for each branch, take every row from that
branch's single most-recent batch, going by that batch's *reporting period*
(import_batches.period, "YYYY-MM" - the "Reporting month" field on the
import form), not by batch_id/import order. Files don't always get uploaded
in period order (a June report landing before a backfilled February one is
normal), so batch_id alone would make the actually-newer period look stale
just because it happened to be imported first - see queries.py's git
history for the bug report this fixed. batch_id only breaks a tie when the
exact same period gets re-imported (a correction supersedes the earlier
upload of that same month). This is NOT the same as "the rows in the
globally most-recent batch" (which would only cover whichever branch
happened to be imported last) or "the latest batch per asset_key" (which
would let a retired device linger forever just because it isn't mentioned
again). Rows whose branch couldn't be auto-resolved are grouped by their raw
branch_dept text instead, so they still surface as their own bucket rather
than disappearing from the "current" view.

All of the above is also per report source (import_batches.report_source):
a unit's own monthly report and its rows in the HO consolidated report are
two separate snapshots, each with its own latest batch, both "current".

Diffing (added/removed/changed) uses the same per-branch latest-batch idea:
it compares a branch's two most recent batches (by period) as full
snapshots - see get_previous_batch_for_branch().
"""

from __future__ import annotations

import re

from .asset_os import AD_MATCH_LABELS, NO_OS, PC_DEVICE_NAMES
from .db import REPORT_SOURCE_BRANCH

# --- Branch network vs Head Office (Dashboard / CCTV Dashboard scope) -------
# Every unit in `branches` is either part of the branch network (branches and
# their transaction offices) or a Head Office department/division/center.
# `branches.unit_group` holds a manual choice ('BRANCH' / 'HO', Settings >
# Branch Aliases > Unit Groups); NULL/blank means "decide from the name":
# BRANCH or TRANSACTION OFFICE as a word in eng_name -> BRANCH, anything
# else (departments, divisions, teams, centers, custom units) -> HO. One SQL
# expression, so the dashboards' filters and the Settings list can never
# disagree. Rows whose branch couldn't be resolved belong to neither group -
# they only show under "All".
UNIT_GROUP_BRANCH = "BRANCH"
UNIT_GROUP_HO = "HO"
UNIT_GROUP_LABELS = {UNIT_GROUP_BRANCH: "Branch", UNIT_GROUP_HO: "Head Office"}

# ?scope= values -> unit_group; "" (or anything unknown) = all units.
DASHBOARD_SCOPES = [("", "All"), ("branch", "Branches"), ("ho", "Head Office")]
# Chart/sheet titles per scope ("Item Count Trend - <this>").
SCOPE_TITLES = {"": "All Branches", "branch": "Branch Network", "ho": "Head Office"}
_SCOPE_GROUPS = {"branch": UNIT_GROUP_BRANCH, "ho": UNIT_GROUP_HO}


def auto_unit_group_sql(alias: str = "b") -> str:
    name = f"(' ' || UPPER(COALESCE({alias}.eng_name, '')) || ' ')"
    return (
        f"(CASE WHEN {name} LIKE '% BRANCH %' OR {name} LIKE '% TRANSACTION OFFICE %'"
        f" THEN '{UNIT_GROUP_BRANCH}' ELSE '{UNIT_GROUP_HO}' END)"
    )


def unit_group_sql(alias: str = "b") -> str:
    """SQL for a branches row's effective group: the manual choice, else the
    name rule (auto_unit_group_sql)."""
    return f"COALESCE(NULLIF({alias}.unit_group, ''), {auto_unit_group_sql(alias)})"


def normalize_scope(scope: str | None) -> str:
    return scope if scope in _SCOPE_GROUPS else ""


def scope_condition(branch_col: str, scope: str | None) -> str:
    """`<branch_col> IN (units of that group)`, or "" for all units. Built
    only from the fixed _SCOPE_GROUPS values, never from request text."""
    group = _SCOPE_GROUPS.get(scope or "")
    if not group:
        return ""
    return (
        f"{branch_col} IN (SELECT sb.branch_no FROM branches sb"
        f" WHERE {unit_group_sql('sb')} = '{group}')"
    )


def _and(*conds: str) -> str:
    """" WHERE a AND b" from the non-empty conditions, or ""."""
    conds = tuple(c for c in conds if c)
    return (" WHERE " + " AND ".join(conds)) if conds else ""


def current_assets_cte(batch_where: str = "", table: str = "asset_items") -> str:
    """The "current state per branch" CTE (see this module's docstring),
    shared between every plain caller below (`batch_where` empty, exactly
    today's CURRENT_ASSETS_CTE) and analytics.get_year_comparison_table's
    "as of a given cutoff" snapshot (`batch_where` a `WHERE ib.period <= ?`
    clause) - the two used to be two near-identical copies of this same SQL.
    `table` swaps in CURRENT_CCTV_CTE's `cctv_items` in place of
    `asset_items` - CCTV gear follows the exact same per-branch/latest-period
    "current state" rule, just from its own table.

    `batch_where`, when given, is inserted as raw SQL text right after the
    `branch_batches` JOIN, same as if it had been written directly into this
    string - always a small literal supplied by this module's own callers,
    never user input, so there's no injection risk in not parameterizing it
    the normal way. It must start with the `WHERE` keyword itself (as
    get_year_comparison_table's `WHERE ib.period <= ?` does) - it lands
    right after the JOIN's own `ON` clause with nothing else introducing a
    filter, so an AND-only fragment (the pattern get_current_assets uses
    below, appending to *its own* already-open WHERE further down the
    query) would silently attach to the JOIN condition instead of filtering
    as intended.

    Deliberately NOT the same as adding an unconditional "exclude NULL/empty
    period" filter here for every caller: an asset-report batch's period
    should always be resolved (see importer.py) but isn't guaranteed to be
    for old/legacy data, and a branch whose only batch has no period must
    still show up as "current" for callers that don't ask for a `batch_where`
    (get_current_assets and friends) - only a cutoff-bounded caller like the
    year snapshot needs to also exclude those, since "as of some past date"
    can't mean anything for a batch with no reporting period to compare
    against the cutoff."""
    return f"""
WITH branch_key AS (
    SELECT ai.*, COALESCE(NULLIF(ai.branch_no, ''), 'UNRESOLVED:' || ai.branch_dept) AS bkey
    FROM {table} ai
),
-- One row per (branch, batch) actually imported, paired with that batch's
-- own reporting period and source - kept to distinct (bkey, batch_id) pairs
-- so this stays cheap regardless of how many asset rows a batch has.
branch_batches AS (
    SELECT DISTINCT bk.bkey, bk.batch_id, ib.period, ib.report_source AS src
    FROM branch_key bk
    JOIN import_batches ib ON ib.id = bk.batch_id
    {batch_where}
),
-- One report per unit (user, 2026-11-11): the HO report now only puts a
-- whole block on a unit (Northern HO, a unit sending its own report - see
-- importer.import_ho_report), so a unit's newest month wins whichever file
-- it came from, and on the same month the unit's own report ('BRANCH' <
-- 'HO') beats the HO report's copy of it - never both (Northern counted
-- twice). Before, each source kept its own latest batch, for HO rows
-- spread over units by user.
latest_period AS (
    SELECT bkey, MAX(period) AS period
    FROM branch_batches
    GROUP BY bkey
),
latest_src AS (
    -- "IS", not "=": a NULL period (shouldn't happen for a real import - see
    -- importer.py, which always resolves one - but must not silently vanish
    -- from "current" if it ever does) needs NULL-safe equality, since SQL's
    -- "NULL = NULL" is never true and would drop every such row here.
    SELECT bb.bkey, bb.period, MIN(bb.src) AS src
    FROM branch_batches bb
    JOIN latest_period lp ON lp.bkey = bb.bkey AND lp.period IS bb.period
    GROUP BY bb.bkey
),
latest_batch AS (
    SELECT bb.bkey, MAX(bb.batch_id) AS batch_id
    FROM branch_batches bb
    JOIN latest_src ls ON ls.bkey = bb.bkey AND ls.period IS bb.period AND ls.src = bb.src
    GROUP BY bb.bkey
)
SELECT bk.*
FROM branch_key bk
JOIN latest_batch lb ON bk.bkey = lb.bkey AND bk.batch_id = lb.batch_id
"""


CURRENT_ASSETS_CTE = current_assets_cte()
CURRENT_CCTV_CTE = current_assets_cte(table="cctv_items")

_AS_OF_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def parse_as_of(value: str | None) -> str:
    """A "YYYY-MM" month for the "as of month" view, or "" (the latest)."""
    value = (value or "").strip()
    return value if _AS_OF_RE.match(value) else ""


def assets_cte(as_of: str = "", table: str = "asset_items") -> str:
    """The current-state CTE, or with `as_of` ("YYYY-MM") the state as of
    that month (user, 2026-11-12): each unit's newest report up to and
    including `as_of` - a unit with no report for that exact month shows its
    report from before it, like the latest view does. Every month's rows are
    kept (an import never drops an older month), so this needs no extra
    data. `as_of` is checked against _AS_OF_RE before it goes into the SQL
    text."""
    if not as_of:
        return CURRENT_ASSETS_CTE if table == "asset_items" else CURRENT_CCTV_CTE
    if not _AS_OF_RE.match(as_of):
        raise ValueError(f"bad month: {as_of!r}")
    return current_assets_cte(
        f"WHERE ib.period IS NOT NULL AND ib.period != '' AND ib.period <= '{as_of}'", table=table)


def get_report_periods(conn) -> list[str]:
    """Every reporting month on file, newest first (the "as of" choices)."""
    return [r["period"] for r in conn.execute(
        "SELECT DISTINCT period FROM import_batches WHERE period IS NOT NULL AND period != '' "
        "ORDER BY period DESC")]

# CCTV and DVR devices inside asset_items (user's request 2026-10-05): the
# Asset Dashboard / Branch Detail counts and charts leave them out - they're
# counted separately - while listings (Manage Assets, Branch Detail's Current
# Assets table, row exports, Lookup) still show every row. Only these device
# types: everything else, including a CCTV sheet's monitor (an LCD), stays
# an asset. Applied *after* picking each branch's latest batch, never
# before, so leaving these rows out can't make an older batch look
# "current".
CCTV_ASSET_DEVICE_NAMES = ("DVR/CCTV RECORDER", "CCTV")


def is_cctv_device(device_name: str | None) -> bool:
    """Python twin of cctv_gear_sql, for rows already fetched."""
    return (device_name or "") in CCTV_ASSET_DEVICE_NAMES


def cctv_gear_sql(device_col: str) -> str:
    """SQL condition: true when this device_name is CCTV/DVR (see
    CCTV_ASSET_DEVICE_NAMES). NULL device_name counts as not-CCTV, so
    `NOT (...)` never drops such a row by NULL logic."""
    names = ", ".join(f"'{n}'" for n in CCTV_ASSET_DEVICE_NAMES)
    return f"(COALESCE({device_col}, '') IN ({names}))"


def get_current_assets(conn, branch_no: str | None = None, user_id_norm: str | None = None, as_of: str = ""):
    """Current rows (or as of `as_of`, see assets_cte), each with its
    report's `period`."""
    sql = (f"SELECT bk.*, ib.period AS period FROM ({assets_cte(as_of)}) bk "
           "LEFT JOIN import_batches ib ON ib.id = bk.batch_id")
    conditions = []
    params: list = []
    if branch_no:
        conditions.append("bk.branch_no = ?")
        params.append(branch_no)
    if user_id_norm:
        conditions.append("bk.user_id_norm = ?")
        params.append(user_id_norm)
    if conditions:
        sql += " WHERE " + " AND ".join(conditions)
    sql += " ORDER BY bk.branch_dept, bk.device_name"
    return conn.execute(sql, params).fetchall()


def search_current_assets_by_serial(conn, serial_query: str, as_of: str = ""):
    """Case-insensitive partial match on serial_tag, scoped to each branch's
    current (latest-batch) snapshot - same "current state" semantics as
    get_current_assets. Used by Lookup's "Search by Serial Number" option to
    find who currently holds a given asset."""
    sql = (f"SELECT bk.*, ib.period AS period FROM ({assets_cte(as_of)}) bk "
           "LEFT JOIN import_batches ib ON ib.id = bk.batch_id"
           " WHERE bk.serial_tag != '' AND UPPER(bk.serial_tag) LIKE ?"
           " ORDER BY bk.branch_dept, bk.device_name")
    like = f"%{serial_query.strip().upper()}%"
    return conn.execute(sql, [like]).fetchall()


def get_current_asset_count(conn, cctv_gear: bool = False, scope: str | None = None) -> int:
    """Current assets excluding CCTV/DVR (the Dashboard's "Assets" total),
    or with `cctv_gear=True` only the CCTV/DVR rows left out of it.
    `scope`: see scope_condition."""
    cond = ("" if cctv_gear else "NOT ") + cctv_gear_sql("bk.device_name")
    sql = f"SELECT COUNT(*) AS c FROM ({CURRENT_ASSETS_CTE}{_and(cond, scope_condition('bk.branch_no', scope))})"
    return conn.execute(sql).fetchone()["c"]


NO_STATUS = "(NO STATUS)"
NO_DEVICE = "(UNKNOWN)"
# Manage Assets / CCTV filter values that stand for an empty field, so the Dashboard can link to them
BLANK_FILTER_VALUES = {"status": NO_STATUS, "device_name": NO_DEVICE}
STATUS_TILE_OTHERS = 6  # Dashboard: tiles for at most this many non-standard statuses


def get_current_status_table(conn, scope: str | None = None) -> dict:
    """The Dashboard's "Assets by Status" (user, 2026-12-08: "thống kê thiết bị theo status"): current
    assets, CCTV/DVR left out like the rest of the Dashboard, counted per status and per device type x
    status. Columns: the standard statuses in Settings order (shown even at 0), then any other status in
    use (most first), then NO_STATUS for an empty one.
    -> {statuses, totals {status: n}, total, rows [{device, counts {status: n}, total}] (most first),
        tiles [{label, n, hint, statuses, devices}]} - a tile opens Manage Assets filtered to its `statuses`
        (and to `devices` when CCTV/DVR gear has one of them, so the list holds exactly the tile's count;
        None = no device filter needed)."""
    cond = _and("NOT " + cctv_gear_sql("bk.device_name"), scope_condition("bk.branch_no", scope))
    status = "UPPER(TRIM(COALESCE(bk.status, '')))"
    device = f"COALESCE(NULLIF(TRIM(bk.device_name), ''), '{NO_DEVICE}')"
    counts: dict[str, dict[str, int]] = {}
    totals: dict[str, int] = {}
    for r in conn.execute(f"SELECT {device} AS device, {status} AS status, COUNT(*) AS n "
                          f"FROM ({CURRENT_ASSETS_CTE}{cond}) bk GROUP BY 1, 2"):
        name = r["status"] or NO_STATUS
        counts.setdefault(r["device"], {})
        counts[r["device"]][name] = counts[r["device"]].get(name, 0) + r["n"]
        totals[name] = totals.get(name, 0) + r["n"]
    standard = [r["name"].strip().upper() for r in
                conn.execute("SELECT name FROM status_standard_names ORDER BY rowid")]
    standard = [s for i, s in enumerate(standard) if s and s not in standard[:i]]
    others = sorted((s for s in totals if s not in standard and s != NO_STATUS), key=lambda s: (-totals[s], s))
    statuses = standard + others + ([NO_STATUS] if NO_STATUS in totals else [])
    rows = [{"device": d, "counts": c, "total": sum(c.values())} for d, c in counts.items()]
    rows.sort(key=lambda r: (-r["total"], r["device"]))
    # Tiles: every standard status, the STATUS_TILE_OTHERS busiest others, the rest summed in one tile - an
    # import full of odd status text would otherwise fill the page with tiles (the table keeps every column).
    shown, rest = others[:STATUS_TILE_OTHERS], others[STATUS_TILE_OTHERS:]
    if len(rest) == 1:
        shown, rest = others, []
    cctv_cond = _and(cctv_gear_sql("bk.device_name"), scope_condition("bk.branch_no", scope))
    cctv_statuses = {r[0] or NO_STATUS for r in conn.execute(
        f"SELECT DISTINCT {status} FROM ({CURRENT_ASSETS_CTE}{cctv_cond}) bk")}

    def tile(label, names, hint=""):
        names = [s for s in names if totals.get(s)]
        devices = None
        if cctv_statuses & set(names):
            devices = [r["device"] for r in rows if any(r["counts"].get(s) for s in names)]
        return {"label": label, "n": sum(totals.get(s, 0) for s in names), "hint": hint,
                "statuses": names, "devices": devices}

    tiles = [tile(s, [s]) for s in standard + shown]
    if rest:
        tiles.append(tile(f"OTHER ({len(rest)} statuses)", rest, ", ".join(f"{s}: {totals[s]}" for s in rest)))
    if NO_STATUS in totals:
        tiles.append(tile(NO_STATUS, [NO_STATUS], "status left blank in the report"))
    return {"statuses": statuses, "totals": {s: totals.get(s, 0) for s in statuses},
            "total": sum(totals.values()), "rows": rows, "tiles": tiles}


def get_current_cctv_count(conn, scope: str | None = None) -> int:
    sql = f"SELECT COUNT(*) AS c FROM ({CURRENT_CCTV_CTE}{_and(scope_condition('bk.branch_no', scope))})"
    return conn.execute(sql).fetchone()["c"]


def get_current_cctv_items_for_tree(conn, scope: str | None = None):
    """Every currently-reported CCTV item (see CURRENT_CCTV_CTE), one row
    per DVR/recorder/monitor, with its branch display name attached -
    backs the CCTV Dashboard's expandable per-branch tree (recorder count,
    camera/HDD totals per branch, with the individual rows underneath).
    Raw rows only; aggregation (parsing camera_count/hdd_count/hdd_capacity
    and grouping by branch) happens in the route, not here - the same
    messy free-text values shown in Manage CCTV, not something SQL should
    try to coerce into numbers."""
    cte = CURRENT_CCTV_CTE
    sql = f"""
    SELECT
        bk.bkey AS bkey,
        bk.branch_no AS branch_no,
        COALESCE(NULLIF(b.eng_name, ''), NULLIF(bk.branch_dept, ''), 'Unknown') AS display_name,
        bk.device_name AS device_name,
        bk.model_device AS model_device,
        bk.manufacturer AS manufacturer,
        bk.serial_tag AS serial_tag,
        bk.camera_count AS camera_count,
        bk.hdd_count AS hdd_count,
        bk.hdd_capacity AS hdd_capacity,
        bk.location AS location
    FROM ({cte}) bk
    LEFT JOIN branches b ON b.branch_no = bk.branch_no
    {_and(scope_condition('bk.branch_no', scope))}
    ORDER BY display_name, bk.device_name
    """
    return conn.execute(sql).fetchall()


def get_cctv_items_by_branch_period(conn, branch_no: str | None = None, scope: str | None = None):
    """Every CCTV item from each branch's most-recent batch *for each
    reporting period on file* (not just the single latest one - see
    CURRENT_CCTV_CTE's docstring on why "latest batch per (branch, period)"
    is the right unit here too), with its branch display name and period
    attached. Backs the CCTV Dashboard's per-branch tree's month-by-month
    breakdown - the same idea as analytics.get_branch_month_change_table,
    but split out per item instead of pre-summed, since the route needs to
    compute several different per-period totals (recorder count, parsed
    camera/HDD sums) from the same row set rather than just one count.
    `branch_no` narrows this to one branch - Branch Detail's own CCTV
    section; `scope` to one unit group (see scope_condition)."""
    sql = """
    WITH rows AS (
        SELECT
            ci.id, ci.batch_id,
            COALESCE(NULLIF(ci.branch_no, ''), 'UNRESOLVED:' || ci.branch_dept) AS bkey,
            ci.branch_no AS branch_no, ci.branch_dept AS branch_dept,
            ib.period AS period, ib.report_source AS src,
            ci.camera_count AS camera_count, ci.hdd_count AS hdd_count, ci.hdd_capacity AS hdd_capacity
        FROM cctv_items ci
        JOIN import_batches ib ON ci.batch_id = ib.id
        WHERE ib.period IS NOT NULL AND ib.period != ''
    ),
    latest AS (
        SELECT bkey, period, MAX(batch_id) AS batch_id FROM rows GROUP BY bkey, period, src
    )
    SELECT
        r.bkey AS bkey, r.branch_no AS branch_no, r.branch_dept AS branch_dept, r.period AS period,
        r.camera_count AS camera_count, r.hdd_count AS hdd_count, r.hdd_capacity AS hdd_capacity
    FROM rows r
    JOIN latest l ON r.bkey = l.bkey AND r.period = l.period AND r.batch_id = l.batch_id
    """
    params: tuple = ()
    sql += _and("r.branch_no = ?" if branch_no else "", scope_condition("r.branch_no", scope))
    if branch_no:
        params = (branch_no,)
    rows = conn.execute(sql, params).fetchall()
    names = {b["branch_no"]: b["eng_name"] for b in conn.execute("SELECT branch_no, eng_name FROM branches")}
    result = []
    for r in rows:
        display_name = (names.get(r["branch_no"]) or "").strip() or (r["branch_dept"] or "").strip() or "Unknown"
        result.append(
            {
                "bkey": r["bkey"], "branch_no": r["branch_no"], "display_name": display_name,
                "period": r["period"], "camera_count": r["camera_count"], "hdd_count": r["hdd_count"],
                "hdd_capacity": r["hdd_capacity"],
            }
        )
    return result


def get_current_branch_breakdown(conn, table: str = "asset_items", scope: str | None = None):
    """One row per branch (resolved branch_no when known, otherwise grouped
    by its raw branch_dept text - see CURRENT_ASSETS_CTE), with a
    dashboard-friendly display name and count. `branch_no` is empty for
    unresolved buckets, which the dashboard renders as plain text instead of
    a link to the branch detail page. `table="cctv_items"` backs the CCTV
    Dashboard's equivalent breakdown."""
    cte = CURRENT_ASSETS_CTE if table == "asset_items" else CURRENT_CCTV_CTE
    sql = f"""
    SELECT
        bk.bkey AS bkey,
        MAX(bk.branch_no) AS branch_no,
        COALESCE(NULLIF(MAX(b.eng_name), ''), NULLIF(MAX(bk.branch_dept), ''), 'Unknown') AS display_name,
        COUNT(*) AS c
    FROM ({cte}) bk
    LEFT JOIN branches b ON b.branch_no = bk.branch_no
    {_and(scope_condition('bk.branch_no', scope))}
    GROUP BY bk.bkey
    ORDER BY c DESC
    """
    return conn.execute(sql).fetchall()


UNRESOLVED_BRANCH_FILTER = "__unresolved__"


def get_branches_with_current_assets(conn, as_of: str = ""):
    """Only branches that actually have at least one current asset - used to
    populate the Manage Assets branch filter so a selection can never return
    zero rows just because that branch hasn't been imported (yet)."""
    sql = f"""
    SELECT DISTINCT b.branch_no, b.eng_name
    FROM ({assets_cte(as_of)}) bk
    JOIN branches b ON b.branch_no = bk.branch_no
    ORDER BY b.eng_name
    """
    return conn.execute(sql).fetchall()


def has_unresolved_current_assets(conn, as_of: str = "") -> bool:
    """Whether any current asset's branch text failed to auto-resolve to a
    branch_no - surfaced as a selectable "Unresolved" filter option so those
    rows are findable and fixable instead of just vanishing into a blank
    dashboard bucket."""
    sql = f"SELECT EXISTS (SELECT 1 FROM ({assets_cte(as_of)}) bk WHERE bk.branch_no = '') AS e"
    return bool(conn.execute(sql).fetchone()["e"])


_DEFAULT_LIST_ORDER = "COALESCE(b.eng_name, bk.branch_dept), bk.device_name, bk.id"


def order_by_sql(sort: str, sorts: dict[str, tuple[str, bool]], default: str) -> str:
    """ORDER BY body for `sort` (one of `sorts`' keys, optionally prefixed
    with "-" for descending - see app/sorting.py), falling back to `default`
    for a missing/unknown key. `sorts` maps key -> (SQL expression,
    reversed) - `reversed` flips the direction, e.g. Usage Duration
    ascending = newest handover date first. Blank values sort last either
    way; the default order stays on as the tie-breaker."""
    key = sort.removeprefix("-")
    if key not in sorts:
        return default
    expr, flipped = sorts[key]
    direction = "DESC" if sort.startswith("-") != flipped else "ASC"
    return f"({expr}) IS NULL OR ({expr}) = '', ({expr}) {direction}, {default}"


def _handover_date_key(col: str) -> str:
    """SQL turning a dd/mm/yyyy handover_date (text_utils.normalize_handover_date's
    form) into a sortable yyyymmdd; anything else ("NA", typos) -> NULL, so
    it sorts with the blanks at the end."""
    return (
        f"CASE WHEN {col} GLOB '[0-9][0-9]/[0-9][0-9]/[0-9][0-9][0-9][0-9]'"
        f" THEN substr({col}, 7, 4) || substr({col}, 4, 2) || substr({col}, 1, 2) END"
    )


def _leading_number(col: str) -> str:
    """SQL: the number a free-text count starts with ("14", "16 (2X8)"), NULL
    when it doesn't start with a digit - so those sort last."""
    return f"CASE WHEN trim({col}) GLOB '[0-9]*' THEN CAST(trim({col}) AS REAL) END"


def _ipv4_key(col: str) -> str:
    """SQL: a dotted IPv4 ("10.0.0.9") as a zero-padded "010.000.000.009", so
    10.0.0.9 sorts before 10.0.0.10; anything that isn't a.b.c.d -> NULL
    (sorts last). Only the first address of a "10.0.0.1, 10.0.0.2" cell
    counts."""
    rest = f"(TRIM({col}) || '.')"
    octets = []
    for _ in range(4):
        octets.append(f"CAST(substr({rest}, 1, instr({rest}, '.') - 1) AS INTEGER)")
        rest = f"substr({rest}, instr({rest}, '.') + 1)"
    return (
        f"CASE WHEN TRIM({col}) GLOB '[0-9]*.[0-9]*.[0-9]*.[0-9]*' "
        f"THEN printf('%03d.%03d.%03d.%03d', {', '.join(octets)}) END"
    )


# ?sort= keys for Manage Assets / Manage CCTV -> (SQL, reversed); see
# order_by_sql and app/sorting.py. Keys match the table's columns left to
# right.
ASSET_SORTS = {
    "branch": ("COALESCE(b.eng_name, bk.branch_dept)", False),
    "device": ("bk.device_name", False),
    "user_id": ("bk.user_id_raw", False),
    "full_name": ("bk.full_name", False),
    "ip": (_ipv4_key("bk.ip"), False),
    "model": ("bk.model_device", False),
    "serial": ("bk.serial_tag", False),
    "status": ("bk.status", False),
    "remark": ("bk.remark", False),
    "position": ("bk.position", False),
    "handover": (_handover_date_key("bk.handover_date"), False),
    # Shortest use first = newest handover date first.
    "usage": (_handover_date_key("bk.handover_date"), True),
    "period": ("ib.period", False),
}

_IS_PC = "bk.device_name IN ({})".format(", ".join(f"'{d}'" for d in PC_DEVICE_NAMES))
# Only PCs: a monitor/printer row carrying a PC's serial by mistake has no OS.
_OS_JOIN = (f"LEFT JOIN asset_os ao ON {_IS_PC} AND ao.serial_key = SERIAL_KEY(bk.serial_tag)"
            f" LEFT JOIN asset_os_ad ad ON {_IS_PC} AND ad.serial_key = SERIAL_KEY(bk.serial_tag)")
# A scan beats AD, unless the computer was used in AD after that scan (then
# AD's is newer) - only for a match by hostname, the sure one.
_AD_WINS = ("(ad.serial_key IS NOT NULL AND (ao.serial_key IS NULL"
            " OR (ad.matched_by = 'hostname' AND ad.last_logon > ao.scanned_at)))")
_OS_NAME = f"CASE WHEN {_AD_WINS} THEN ad.os_name ELSE ao.os_name END"
_OS_SOURCE = (f"CASE WHEN {_AD_WINS} THEN CASE ad.matched_by"
              + "".join(f" WHEN '{k}' THEN '{v}'" for k, v in AD_MATCH_LABELS.items())
              + " END WHEN ao.serial_key IS NOT NULL THEN 'Scan' END")
_OS_FILTER = f"CASE WHEN {_IS_PC} THEN COALESCE({_OS_NAME}, '{NO_OS}') END"
_OS_SELECT = (f", {_OS_NAME} AS os_name, {_OS_SOURCE} AS os_source,"
              f" CASE WHEN {_AD_WINS} THEN ad.os_version ELSE ao.os_version END AS os_version,"
              f" CASE WHEN {_AD_WINS} THEN '' ELSE ao.os_arch END AS os_arch,"
              f" CASE WHEN {_AD_WINS} THEN ad.hostname ELSE ao.hostname END AS os_hostname,"
              f" CASE WHEN {_AD_WINS} THEN ad.last_logon ELSE ao.scanned_at END AS os_seen_at")

ASSET_SORTS["os"] = (f"{_OS_NAME} || ' ' || CASE WHEN {_AD_WINS} THEN COALESCE(ad.os_version, '')"
                     " ELSE COALESCE(ao.os_version, '') END", False)

# A user's department = the unit of their branch code in the Aither ID list
# (users.branch_no -> branches). One Aither user per row at most: two user
# numbers can share a normalized one (an enabled one first).
NO_DEPARTMENT = "(No department)"
_DEPT_JOIN = """ LEFT JOIN users du ON du.user_no = (
        SELECT x.user_no FROM users x WHERE x.user_no_norm = bk.user_id_norm AND bk.user_id_norm != ''
        ORDER BY x.status, x.updated_at DESC, x.user_no LIMIT 1)
    LEFT JOIN branches db ON db.branch_no = du.branch_no"""
_DEPT_NAME = "COALESCE(NULLIF(db.eng_name, ''), db.local_name)"
_DEPT_SELECT = f", du.branch_no AS user_branch_no, {_DEPT_NAME} AS user_department"
_DEPT_FILTER = f"COALESCE(NULLIF({_DEPT_NAME}, ''), '{NO_DEPARTMENT}')"
ASSET_SORTS["department"] = (_DEPT_NAME, False)


def derived_cells(conn, asset_id: int):
    """One row's Department and OS, to redraw after an inline edit."""
    return conn.execute(f"SELECT bk.id{_OS_SELECT}{_DEPT_SELECT} FROM asset_items bk {_OS_JOIN}{_DEPT_JOIN}"
                        " WHERE bk.id = ?", (asset_id,)).fetchone()


def department_options(conn) -> list[str]:
    """Departments of the Aither users, for Manage Assets' filter."""
    return [NO_DEPARTMENT] + [r["name"] for r in conn.execute(
        f"SELECT DISTINCT {_DEPT_NAME} AS name FROM users du JOIN branches db ON db.branch_no = du.branch_no"
        f" WHERE COALESCE({_DEPT_NAME}, '') != '' ORDER BY 1")]


def os_coverage(conn) -> list[tuple[str, int]]:
    """Current PCs per OS source, for the OS from AD page."""
    counts = {r["src"] or NO_OS: r["n"] for r in conn.execute(
        f"SELECT {_OS_SOURCE} AS src, COUNT(*) AS n FROM ({CURRENT_ASSETS_CTE}) bk {_OS_JOIN}"
        f" WHERE {_IS_PC} GROUP BY 1")}
    return [(label, counts.get(label, 0)) for label in ("Scan", *AD_MATCH_LABELS.values(), NO_OS)]


CCTV_SORTS = {
    "branch": ("COALESCE(b.eng_name, bk.branch_dept)", False),
    "device": ("bk.device_name", False),
    "ip": (_ipv4_key("bk.ip"), False),
    "manufacturer": ("bk.manufacturer", False),
    "model": ("bk.model_device", False),
    "serial": ("bk.serial_tag", False),
    "status": ("bk.status", False),
    "cameras": (_leading_number("bk.camera_count"), False),
    "hdd_count": (_leading_number("bk.hdd_count"), False),
    # GB -> TB so "7452.04 GB" sorts next to "8TB", not above "24TB".
    "hdd_capacity": (
        f"({_leading_number('bk.hdd_capacity')}) / CASE WHEN UPPER(bk.hdd_capacity) LIKE '%G%' THEN 1024.0 ELSE 1 END",
        False,
    ),
    "location": ("bk.location", False),
    "remark": ("bk.remark", False),
}


def _search_current(conn, cte: str, filters: dict, in_filters: list[tuple[str, str, bool]], q_columns: list[str],
                    page: int, per_page: int | None, sort: str, sorts: dict,
                    extra_join: str = "", extra_select: str = ""):
    """The filter / count / page / sort shared by search_assets and search_cctv
    over the current rows (`cte`). `in_filters`: (filters key, column, compare
    upper-cased) for the multi-select filters, in order; `q_columns`: the
    columns the free-text box searches. -> (rows, total)."""
    where = []
    params: list = []

    branch_filters = filters.get("branch_no") or []
    real_branches = [b for b in branch_filters if b != UNRESOLVED_BRANCH_FILTER]
    branch_conditions = []
    if UNRESOLVED_BRANCH_FILTER in branch_filters:
        branch_conditions.append("bk.branch_no = ''")
    if real_branches:
        branch_conditions.append(f"bk.branch_no IN ({','.join('?' * len(real_branches))})")
    if branch_conditions:
        where.append("(" + " OR ".join(branch_conditions) + ")")
        params.extend(real_branches)

    for key, column, upper in in_filters:
        values = filters.get(key) or []
        if values:
            blank = BLANK_FILTER_VALUES.get(key)
            named = [v for v in values if v != blank]
            conds = []
            if named:
                # status / device_name trimmed, as the Dashboard counts them (a stray space in a report)
                target = f"TRIM({column})" if blank else column
                target = f"UPPER({target})" if upper else target
                conds.append(f"{target} IN ({','.join('?' * len(named))})")
                params.extend([v.strip().upper() for v in named] if upper else named)
            if blank and blank in values:
                conds.append(f"TRIM(COALESCE({column}, '')) = ''")
            where.append("(" + " OR ".join(conds) + ")")

    if filters.get("scope"):  # the Dashboard's Branches / Head Office switch (fixed SQL, see scope_condition)
        cond = scope_condition("bk.branch_no", filters["scope"])
        if cond:
            where.append(cond)

    if filters.get("q"):
        like = f"%{filters['q'].strip().upper()}%"
        where.append("(" + " OR ".join(f"UPPER({c}) LIKE ?" for c in q_columns) + ")")
        params.extend([like] * len(q_columns))

    where_sql = ("WHERE " + " AND ".join(where)) if where else ""
    from_sql = f"""
    FROM ({cte}) bk
    LEFT JOIN branches b ON b.branch_no = bk.branch_no
    LEFT JOIN import_batches ib ON ib.id = bk.batch_id
    {extra_join}
    {where_sql}
    """

    total = conn.execute(f"SELECT COUNT(*) AS c {from_sql}", params).fetchone()["c"]
    limit_sql = ""
    query_params = list(params)
    if per_page is not None:
        limit_sql = "LIMIT ? OFFSET ?"
        query_params += [per_page, max(page - 1, 0) * per_page]
    rows = conn.execute(
        f"""
        SELECT bk.*, b.eng_name AS branch_eng_name, ib.period AS period{extra_select}
        {from_sql}
        ORDER BY {order_by_sql(sort, sorts, _DEFAULT_LIST_ORDER)}
        {limit_sql}
        """,
        query_params,
    ).fetchall()
    return rows, total


def search_assets(conn, filters: dict, page: int = 1, per_page: int | None = None, sort: str = "",
                  as_of: str = ""):
    """Filterable view over *current* assets (see CURRENT_ASSETS_CTE
    docstring) for the standalone Manage Assets page - deliberately scoped
    to current state, like the rest of the app, so nobody accidentally
    edits a snapshot row that's already been superseded.

    `branch_no`, `device_name`, `model_device`, and `status` are each a *list* (possibly
    empty, meaning "no filter on this field") so the page can multi-select
    several values per field at once - e.g. Device = PC or LCD in one go,
    rather than one value at a time.

    `per_page=None` (the default) returns every matching row unpaginated -
    used by the Excel export, which dumps the full filtered set rather than
    just whatever page happens to be on screen. The Manage Assets page
    itself always passes a real page/per_page.

    `sort` is an ASSET_SORTS key (optionally "-" for descending); empty or
    unknown keeps the default branch, device order. `as_of`: see assets_cte.
    """
    return _search_current(
        conn, assets_cte(as_of), filters,
        [("device_name", "bk.device_name", False), ("model_device", "bk.model_device", False),
         ("status", "bk.status", True), ("period", "ib.period", False), ("os", _OS_FILTER, False),
         ("department", _DEPT_FILTER, False)],
        ["bk.serial_tag", "bk.model_device", "bk.full_name", "bk.user_id_raw", "bk.branch_dept", "bk.remark",
         "bk.position"],
        page, per_page, sort, ASSET_SORTS, _OS_JOIN + _DEPT_JOIN, _OS_SELECT + _DEPT_SELECT)


def get_branches_with_current_cctv(conn, as_of: str = ""):
    """CCTV counterpart of get_branches_with_current_assets - only branches
    that actually have at least one current CCTV item, for the Manage CCTV
    branch filter."""
    sql = f"""
    SELECT DISTINCT b.branch_no, b.eng_name
    FROM ({assets_cte(as_of, table="cctv_items")}) bk
    JOIN branches b ON b.branch_no = bk.branch_no
    ORDER BY b.eng_name
    """
    return conn.execute(sql).fetchall()


def search_cctv(conn, filters: dict, page: int = 1, per_page: int | None = None, sort: str = "",
                as_of: str = ""):
    """CCTV counterpart of search_assets - filterable view over *current*
    cctv_items rows for the standalone Manage CCTV page. `branch_no`,
    `device_name`, and `status` are each a list (possibly empty). `q`
    searches device_name/model/serial/location/manufacturer instead of the
    person-assigned fields search_assets covers (no user_id/full_name here -
    CCTV gear isn't assigned to anyone). `per_page=None` returns every
    matching row unpaginated, used by the Excel export. `sort` is a
    CCTV_SORTS key, like search_assets'."""
    return _search_current(
        conn, assets_cte(as_of, table="cctv_items"), filters,
        [("device_name", "bk.device_name", False), ("status", "bk.status", True)],
        ["bk.serial_tag", "bk.model_device", "bk.location", "bk.manufacturer", "bk.branch_dept", "bk.remark"],
        page, per_page, sort, CCTV_SORTS)


def find_duplicate_serials_in_batch(conn, batch_id: int, table: str = "asset_items"):
    """Serial numbers that appear more than once within one specific import
    batch - the same check the Cleaning Report shows right after upload,
    but re-derivable any time from `batch_id` alone (see
    routes/import_data.py's `result` view), so revisiting the report after
    editing/deleting a row still reflects reality instead of relying on the
    one-shot in-memory report from the original POST. `table` is
    "cctv_items" for a cctv_report batch, same idea as asset_items."""
    sql = f"""
    SELECT UPPER(serial_tag) AS norm_serial, COUNT(*) AS cnt
    FROM {table}
    WHERE batch_id = ? AND serial_tag != ''
    GROUP BY UPPER(serial_tag)
    HAVING COUNT(*) > 1
    ORDER BY norm_serial
    """
    dupes = conn.execute(sql, (batch_id,)).fetchall()

    results = []
    for d in dupes:
        rows = conn.execute(
            f"SELECT * FROM {table} WHERE batch_id = ? AND UPPER(serial_tag) = ?",
            (batch_id, d["norm_serial"]),
        ).fetchall()
        results.append(
            {
                "serial": rows[0]["serial_tag"] if rows else d["norm_serial"],
                "asset_ids": [r["id"] for r in rows],
                "rows": rows,
            }
        )
    return results


def find_unrecognized_in_batch(
    conn, batch_id: int, raw_column: str, alias_table: str, standard_table: str, table: str = "asset_items"
):
    """Distinct raw values in one batch (device_name_raw/status_raw/
    model_device_raw) that don't match any alias or standard name -
    re-derivable any time from `batch_id` alone, same reasoning as
    find_duplicate_serials_in_batch: the Cleaning Report is revisitable (see
    import_data.result), so this can't rely on the one-shot in-memory
    CleaningReport from the original import POST. `table` is "cctv_items"
    for a cctv_report batch - the alias/standard tables are shared either way."""
    known_aliases = {row["alias"] for row in conn.execute(f"SELECT alias FROM {alias_table}").fetchall()}
    known_standards = {row["name"] for row in conn.execute(f"SELECT name FROM {standard_table}").fetchall()}
    rows = conn.execute(
        f"SELECT DISTINCT {raw_column} AS v FROM {table} WHERE batch_id = ? AND {raw_column} != ''",
        (batch_id,),
    ).fetchall()
    return sorted(r["v"] for r in rows if r["v"] not in known_aliases and r["v"] not in known_standards)


def find_current_duplicate_serials(conn):
    """Serial numbers that appear more than once among *current* assets,
    across every branch - broader than the within-one-file check done at
    import time (importer._ingest_asset_rows), since duplicates can also
    come from two different branches' files both listing the same serial,
    or drift between separately-timed monthly imports. Returns
    [{"serial": ..., "rows": [...]}], one entry per duplicated serial."""
    # One query (2026-11-29): it used to run the current-assets CTE again for every duplicated
    # serial - 157 serials on the real data = 27 s for the page and again for its export (0.2 s now).
    # MATERIALIZED: the CTE is worked out once though it's read twice.
    rows = conn.execute(f"""
    WITH cur AS MATERIALIZED ({CURRENT_ASSETS_CTE}),
    dup AS (SELECT UPPER(serial_tag) AS norm FROM cur WHERE serial_tag != ''
            GROUP BY UPPER(serial_tag) HAVING COUNT(*) > 1)
    SELECT cur.*, b.eng_name AS branch_eng_name
    FROM cur
    JOIN dup ON dup.norm = UPPER(cur.serial_tag)
    LEFT JOIN branches b ON b.branch_no = cur.branch_no
    ORDER BY UPPER(cur.serial_tag), cur.id
    """).fetchall()
    results = []
    for r in rows:
        if not results or results[-1]["rows"][0]["serial_tag"].upper() != r["serial_tag"].upper():
            results.append({"serial": r["serial_tag"], "rows": []})
        results[-1]["rows"].append(r)
    return results


def inline_edit_suggestions(conn) -> dict:
    """Standard names offered as suggestions while editing a Device / Model /
    Status cell inline in Manage Assets / Manage CCTV (free text is still
    accepted - these just make the usual value one click away)."""
    def names(table):
        return [r["name"] for r in conn.execute(f"SELECT name FROM {table} ORDER BY name").fetchall()]
    return {
        "device_name": names("device_standard_names"),
        "model_device": names("model_standard_names"),
        "status": names("status_standard_names"),
    }


def find_existing_batch_for_branch_period(conn, branch_no: str, period: str, source: str = REPORT_SOURCE_BRANCH):
    """Most recent existing import batch for this branch already stamped
    with this period, if any - used to warn before importing a file that
    would otherwise silently add a second (or third...) import on top,
    e.g. from forgetting to change the Reporting Month field away from
    today's pre-filled default. Only batches of the same report source
    count: the HO report's rows for a unit never replace its own report."""
    return conn.execute(
        """
        SELECT ib.id, ib.imported_at, ib.label, COUNT(ai.id) AS row_count
        FROM import_batches ib
        JOIN asset_items ai ON ai.batch_id = ib.id
        WHERE ai.branch_no = ? AND ib.period = ? AND ib.report_source = ?
        GROUP BY ib.id
        ORDER BY ib.id DESC
        LIMIT 1
        """,
        (branch_no, period, source),
    ).fetchone()


def get_user_asset_history(conn, user_id_norm: str):
    """Every asset row ever seen for a user across *all* import batches,
    newest period first - deliberately spans full history (unlike
    get_current_assets, which only looks at each branch's latest batch), so
    a user's month-to-month equipment changes stay visible even after a
    later import supersedes them."""
    sql = """
    SELECT ai.*, ib.period AS period, ib.imported_at AS imported_at, ib.label AS batch_label
    FROM asset_items ai
    JOIN import_batches ib ON ib.id = ai.batch_id
    WHERE ai.user_id_norm = ?
    ORDER BY ib.period DESC, ai.batch_id DESC, ai.device_name
    """
    return conn.execute(sql, [user_id_norm]).fetchall()


def get_serial_history(conn, serial_tag: str):
    """Every period's snapshot of one serial-tagged device, oldest first -
    the raw material for a custody timeline (see
    user_history._build_custody_segments). A serial is the only asset
    identity that stays stable across a hand-over (importer._asset_key()'s
    no-serial fallback key bakes user_id_norm into the key itself, so a
    no-serial device's identity changes the moment it's reassigned - this
    function only makes sense for serialed devices). Deduped to the latest
    batch per period, same convention as analytics.py/diffing.py, unlike
    get_user_asset_history() above (which intentionally spans every batch)."""
    sql = """
    WITH rows AS (
        SELECT ai.*, ib.period AS period, ib.label AS batch_label
        FROM asset_items ai
        JOIN import_batches ib ON ib.id = ai.batch_id
        WHERE UPPER(ai.serial_tag) = ? AND ib.period IS NOT NULL AND ib.period != ''
    ),
    latest AS (
        SELECT period, MAX(batch_id) AS batch_id FROM rows GROUP BY period
    )
    SELECT r.* FROM rows r
    JOIN latest l ON r.period = l.period AND r.batch_id = l.batch_id
    ORDER BY r.period
    """
    return conn.execute(sql, [serial_tag.strip().upper()]).fetchall()


def get_latest_batch(conn, kind: str = "asset_report"):
    return conn.execute(
        "SELECT * FROM import_batches WHERE kind = ? ORDER BY id DESC LIMIT 1",
        (kind,),
    ).fetchone()


def get_branch(conn, branch_no: str):
    """Look up one branch row by its branch_no PK - the single shared home
    for what used to be seven independent copies of this same lookup
    scattered across diffing.py, importer.py, and several routes."""
    if not branch_no:
        return None
    return conn.execute("SELECT * FROM branches WHERE branch_no = ?", (branch_no,)).fetchone()


def get_branches_in_batch(conn, batch_id: int) -> list[str]:
    rows = conn.execute(
        "SELECT DISTINCT branch_no FROM asset_items WHERE batch_id = ? AND branch_no != ''",
        (batch_id,),
    ).fetchall()
    return [r["branch_no"] for r in rows]


def get_previous_batch_for_branch(conn, branch_no: str, before_batch_id: int) -> int | None:
    """The batch that came before `before_batch_id` for this branch, by
    reporting period rather than raw batch_id/import order - same reasoning
    as CURRENT_ASSETS_CTE above. Diffing a backfilled, out-of-period-order
    import (e.g. uploading February after June is already on file) must
    compare against whatever period actually precedes it, not just
    whichever batch happened to be imported most recently in wall-clock
    time."""
    period_row = conn.execute(
        "SELECT ib.period, ib.report_source FROM asset_items ai JOIN import_batches ib ON ib.id = ai.batch_id "
        "WHERE ai.batch_id = ? LIMIT 1",
        (before_batch_id,),
    ).fetchone()
    if period_row is None:
        return None
    # One report per unit and month (user, 2026-11-11, like
    # current_assets_cte / analytics._walk_by_source): the month before,
    # whichever file it came from - the unit's own report ('BRANCH' < 'HO')
    # before the HO report's copy of it.
    row = conn.execute(
        """
        SELECT ai.batch_id
        FROM asset_items ai
        JOIN import_batches ib ON ib.id = ai.batch_id
        WHERE ai.branch_no = ? AND ib.period < ?
        ORDER BY ib.period DESC, ib.report_source ASC, ai.batch_id DESC
        LIMIT 1
        """,
        (branch_no, period_row["period"]),
    ).fetchone()
    return row["batch_id"] if row else None


def get_batch_assets_for_branch(conn, batch_id: int, branch_no: str):
    return conn.execute(
        "SELECT * FROM asset_items WHERE batch_id = ? AND branch_no = ?",
        (batch_id, branch_no),
    ).fetchall()


def search_handover_records(conn, filters: dict):
    """Filterable hand-over history - shared by the History page and its
    Excel export (routes/history.py) so both run the exact same query
    instead of the export copy-pasting the page's WHERE-building. `filters`
    is the same {"user_no", "branch_no", "date_from", "date_to"} shape
    History already builds from request.args. LEFT JOINs branches for
    eng_name (the page itself only shows the raw branch_no) since a
    downloaded report is more useful with the readable branch name."""
    where = ["1=1"]
    params: list = []
    if filters.get("user_no"):
        where.append("hr.user_no LIKE ?")
        params.append(f"%{filters['user_no']}%")
    if filters.get("branch_no"):
        where.append("hr.branch_no = ?")
        params.append(filters["branch_no"])
    if filters.get("date_from"):
        where.append("hr.ho_date >= ?")
        params.append(filters["date_from"])
    if filters.get("date_to"):
        where.append("hr.ho_date <= ?")
        params.append(filters["date_to"])

    sql = f"""
        SELECT hr.*, b.eng_name AS branch_eng_name
        FROM handover_records hr
        LEFT JOIN branches b ON b.branch_no = hr.branch_no
        WHERE {" AND ".join(where)}
        ORDER BY hr.id DESC
    """
    return conn.execute(sql, params).fetchall()
