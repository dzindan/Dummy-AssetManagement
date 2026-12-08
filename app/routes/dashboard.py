from flask import Blueprint, render_template, request

from ..analytics import (
    fetch_month_change_rows,
    get_all_branches_item_trend,
    get_available_report_years,
    get_branch_month_change_table,
    get_device_month_change_table,
    get_year_comparison_table,
    resolve_report_year,
)
from ..charts import per_series_trend_payloads, trend_chart_payload
from ..db import get_connection
from ..exports import (
    add_solo_item_charts,
    add_trend_line_chart,
    build_workbook,
    send_workbook,
    write_sheet,
    write_trend_matrix_sheet,
)
from ..queries import (
    DASHBOARD_SCOPES,
    SCOPE_TITLES,
    NO_STATUS,
    get_current_asset_count,
    get_current_status_table,
    get_latest_batch,
    normalize_scope,
    scope_condition,
)

bp = Blueprint("dashboard", __name__)

# "Assets by Branch (by month)" sort, from the ?sort= query param. Missing /
# unknown = the default order get_branch_month_change_table already returns
# (current count, largest first). Clicking the Branch / Dept header cycles
# default -> A-Z -> Z-A -> default (see NEXT_BRANCH_SORT).
BRANCH_SORTS = {"branch": False, "-branch": True}  # value = descending
NEXT_BRANCH_SORT = {"": "branch", "branch": "-branch", "-branch": ""}


def _branch_sort_param() -> str:
    sort = request.args.get("sort", "")
    return sort if sort in BRANCH_SORTS else ""


def _sort_month_table(rows: list[dict], sort: str) -> list[dict]:
    """Sort by branch name; the "Unresolved" row (no branch_no) always stays
    last whichever direction, since it isn't a branch name at all."""
    if not sort:
        return rows
    named = sorted((r for r in rows if r["branch_no"]), key=lambda r: r["label"].upper(),
                   reverse=BRANCH_SORTS[sort])
    return named + [r for r in rows if not r["branch_no"]]


def _where(cond: str) -> str:
    return f" WHERE {cond}" if cond else ""


@bp.route("/")
def index():
    # ?scope=branch / ho: the whole page - tiles, tables, charts, export -
    # narrowed to the branch network or the Head Office units (see
    # queries.unit_group_sql); "" = everything, as before.
    scope = normalize_scope(request.args.get("scope"))
    conn = get_connection()
    try:
        branch_count = conn.execute(
            "SELECT COUNT(*) c FROM branches" + _where(scope_condition("branch_no", scope))
        ).fetchone()["c"]
        user_count = conn.execute(
            "SELECT COUNT(*) c FROM users" + _where(scope_condition("branch_no", scope))
        ).fetchone()["c"]

        latest_asset_batch = get_latest_batch(conn)
        # CCTV/DVR devices aren't part of the asset total, charts or tables
        # below - shown on their own tile instead (see
        # queries.CCTV_ASSET_DEVICE_NAMES).
        asset_count = get_current_asset_count(conn, scope=scope)
        cctv_gear_count = get_current_asset_count(conn, cctv_gear=True, scope=scope)
        status_table = get_current_status_table(conn, scope=scope)

        handover_where = _where(scope_condition("branch_no", scope))
        handover_count = conn.execute(
            "SELECT COUNT(*) c FROM handover_records" + handover_where
        ).fetchone()["c"]
        recent_handovers = conn.execute(
            "SELECT * FROM handover_records" + handover_where + " ORDER BY id DESC LIMIT 5"
        ).fetchall()

        # Every device type, no OTHER bucket (see analytics.MAX_SERIES).
        all_periods, _items, all_matrix = get_all_branches_item_trend(conn, max_series=None, scope=scope)

        available_years = get_available_report_years(conn)
        selected_year = resolve_report_year(request.args.get("year"), available_years)
        change_rows = fetch_month_change_rows(conn, scope=scope)  # shared by both month tables
        month_periods, month_table, month_column_totals, month_column_added, month_column_removed = (
            get_branch_month_change_table(conn, selected_year, rows=change_rows)
        )
        branch_sort = _branch_sort_param()
        month_table = _sort_month_table(month_table, branch_sort)
        _p, device_table, device_column_totals, device_column_added, device_column_removed = (
            get_device_month_change_table(conn, selected_year, rows=change_rows)
        )

        year_comparison = get_year_comparison_table(conn, scope=scope)

        unmapped_device_count = conn.execute("SELECT COUNT(*) c FROM device_unmapped").fetchone()["c"]
    finally:
        conn.close()

    all_branches_chart_data = trend_chart_payload(all_periods, all_matrix)
    device_trend_charts = per_series_trend_payloads(all_periods, all_matrix)

    return render_template(
        "dashboard.html",
        active_page="dashboard",
        scope=scope,
        scopes=DASHBOARD_SCOPES,
        scope_label=dict(DASHBOARD_SCOPES)[scope],
        scope_title=SCOPE_TITLES[scope],
        branch_count=branch_count,
        user_count=user_count,
        asset_count=asset_count,
        cctv_gear_count=cctv_gear_count,
        handover_count=handover_count,
        latest_asset_batch=latest_asset_batch,
        recent_handovers=recent_handovers,
        all_branches_chart_data=all_branches_chart_data,
        device_trend_charts=device_trend_charts,
        unmapped_device_count=unmapped_device_count,
        available_years=available_years,
        selected_year=selected_year,
        month_periods=month_periods,
        month_table=month_table,
        branch_sort=branch_sort,
        next_branch_sort=NEXT_BRANCH_SORT[branch_sort],
        month_column_totals=month_column_totals,
        month_column_added=month_column_added,
        month_column_removed=month_column_removed,
        device_table=device_table,
        device_column_totals=device_column_totals,
        device_column_added=device_column_added,
        device_column_removed=device_column_removed,
        year_comparison=year_comparison,
        status_table=status_table,
        no_status=NO_STATUS,
    )


def _write_status_sheet(wb, table: dict) -> None:
    """Current assets by status: device type x status, with a Total row (like the Dashboard's panel)."""
    columns = [("Device", "device"), ("Total", "total")]
    columns += [(s, lambda r, s=s: r["counts"].get(s, 0)) for s in table["statuses"]]
    rows = table["rows"] + [{"device": "Total", "counts": table["totals"], "total": table["total"]}]
    write_sheet(wb.create_sheet("By Status (current)"), columns, rows)


@bp.route("/export")
def export():
    """Branch x month and device type x month asset-count tables for the
    selected year (one sheet each), re-computed the same way as the
    Dashboard itself (see get_branch_month_change_table)
    rather than reusing state passed from index() - matches how every other
    export route in this app re-queries instead of caching across requests."""
    scope = normalize_scope(request.args.get("scope"))
    conn = get_connection()
    try:
        available_years = get_available_report_years(conn)
        selected_year = resolve_report_year(request.args.get("year"), available_years)
        change_rows = fetch_month_change_rows(conn, scope=scope)
        month_periods, month_table, _totals, _added, _removed = get_branch_month_change_table(
            conn, selected_year, rows=change_rows)
        month_table = _sort_month_table(month_table, _branch_sort_param())  # same order as on screen
        _p, device_table, _totals, _added, _removed = get_device_month_change_table(
            conn, selected_year, rows=change_rows)
        all_periods, _all_items, all_matrix = get_all_branches_item_trend(conn, max_series=None, scope=scope)
        status_table = get_current_status_table(conn, scope=scope)
    finally:
        conn.close()

    columns = [("Branch", "label")]
    for i, period in enumerate(month_periods):
        columns.append((period, lambda r, i=i: (r["cells"][i]["count"] if r["cells"][i] else 0)))

    wb = build_workbook(f"Assets by Branch by Month {selected_year}", columns, month_table)
    write_sheet(wb.create_sheet(f"By Device Type {selected_year}"), [("Device", "item")] + columns[1:], device_table)
    _write_status_sheet(wb, status_table)

    items = list(all_matrix.keys())
    if len(all_periods) >= 2 and items:
        ws = write_trend_matrix_sheet(wb, "Item Count Trend", all_periods, items, all_matrix)
        add_trend_line_chart(ws, f"Item Count Trend - {SCOPE_TITLES[scope]}", len(all_periods), len(items),
                             "A" + str(len(all_periods) + 3))
        add_solo_item_charts(ws, items, len(all_periods), len(all_periods) + 20)

    suffix = f"_{scope}" if scope else ""
    return send_workbook(wb, f"assets_by_branch_by_month_{selected_year}{suffix}.xlsx")
