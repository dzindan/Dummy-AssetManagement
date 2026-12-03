// Table tools - the same file in SG, AAL, AM and MM (user, 2026-12-03: "every table in every app: search,
// sort, export; every page scrolls, with buttons to the top and the bottom").
//
// Every <table> with a header row (<thead>, or a first row of <th> only) and body rows gets a small bar
// above it: Filter (the rows shown, any column, Vietnamese accents ignored), a count, and Excel (.xlsx of
// the rows shown). Its header cells sort the body rows when clicked (asc, desc, back to the page's order) -
// unless a column sorts already (a server sort link, AM's own client sort). Left alone: tables marked
// data-no-tools, tables whose body holds inputs (forms), tables with row spans (sort / filter only).
// Tables added later (lookups filled in by JS) get the tools when they appear. A filter or a sort applies
// to the rows on this page only - a list paged by the server keeps its own search / export.
(function () {
  "use strict";
  if (window.__tableTools) return;
  window.__tableTools = true;

  var collator = new Intl.Collator("vi", { numeric: true, sensitivity: "base" });
  var NUM = /^([+-]?(?:\d{1,3}(?:,\d{3})+|\d*)(?:\.\d+)?)\s*(TB|GB|MB|%|s)?$/i;
  var DMY = /^(\d{1,2})\/(\d{1,2})\/(\d{4})/;
  var BLANK = { "": 1, "-": 1, "NA": 1, "N/A": 1, "#N/A": 1 };

  function fold(text) {
    return (text || "").normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/đ/g, "d").replace(/Đ/g, "D")
      .toLowerCase();
  }

  function cellText(cell) {
    if (!cell) return "";
    var c = cell;  // a plain cell is read as is; a copy only to drop buttons / read inputs (much faster)
    if (cell.querySelector("script, style, .tt-skip, .sort-arrow, .tt-arrow, button, input, select, textarea")) {
      c = cell.cloneNode(true);
      // what the user sees in a control, read from the live one (a copy may not keep the choice made)
      var live = cell.querySelectorAll("input, select, textarea");
      c.querySelectorAll("input, select, textarea").forEach(function (n, i) {
        var o = live[i], shown = "";
        if (o.tagName === "SELECT") shown = o.selectedIndex >= 0 ? o.options[o.selectedIndex].text : "";
        else if (o.type === "checkbox" || o.type === "radio") shown = "";  // a row picker, not data
        else if (o.type !== "hidden" && o.type !== "password") shown = o.value || "";
        n.replaceWith(document.createTextNode(shown));
      });
      c.querySelectorAll("script, style, .tt-skip, .sort-arrow, .tt-arrow, button").forEach(function (n) { n.remove(); });
    }
    return (c.textContent || "").replace(/\s+\n/g, "\n").trim();
  }

  function headerRow(table) {
    if (table.tHead && table.tHead.rows.length) return table.tHead.rows[table.tHead.rows.length - 1];
    var first = table.rows[0];
    if (first && first.cells.length && Array.prototype.every.call(first.cells, function (c) {
      return c.tagName === "TH";
    })) return first;
    return null;
  }

  function bodyRows(table, head) {
    var rows = [];
    Array.prototype.forEach.call(table.tBodies, function (b) {
      Array.prototype.forEach.call(b.rows, function (r) { if (r !== head) rows.push(r); });
    });
    return rows;
  }

  function cellAt(row, col) {
    var i = 0;
    for (var n = 0; n < row.cells.length; n++) {
      var cell = row.cells[n];
      if (i === col) return cell;
      i += cell.colSpan || 1;
      if (i > col) return null;
    }
    return null;
  }

  // --- sort ---------------------------------------------------------------------------------------------
  function sortKey(cell) {
    if (!cell) return null;
    if (cell.dataset && cell.dataset.sortValue !== undefined) return cell.dataset.sortValue || null;
    // a plain cell (text, links, spans): its text as is - no copy of the cell (5000 rows: much faster)
    var plain = !cell.querySelector("br, div, p, li, script, style, .tt-skip, button, input, select, textarea");
    var first = (plain ? cell.textContent : cellText(cell)).split("\n").map(function (s) { return s.trim(); })
      .filter(Boolean)[0] || "";
    return BLANK[first.toUpperCase()] ? null : first;
  }

  function keysFor(rows, col) {
    var texts = rows.map(function (r) { return sortKey(cellAt(r, col)); });
    var filled = texts.filter(function (t) { return t !== null; });
    if (filled.length && filled.every(function (t) { return NUM.test(t) && /\d/.test(t); })) {
      return texts.map(function (t) {
        if (t === null) return null;
        var m = t.match(NUM);
        var v = parseFloat(m[1].replace(/,/g, ""));
        var unit = (m[2] || "").toUpperCase();
        return unit === "GB" ? v / 1024 : unit === "MB" ? v / 1048576 : v;
      });
    }
    if (filled.length && filled.every(function (t) { return DMY.test(t); })) {
      return texts.map(function (t) {
        var m = t && t.match(DMY);
        return m ? Number(m[3] + m[2].padStart(2, "0") + m[1].padStart(2, "0")) : null;
      });
    }
    return texts;
  }

  function sortBy(table, head, th, col) {
    var rows = bodyRows(table, head);
    if (!table._ttOrder) table._ttOrder = rows.slice();
    var state = th.dataset.ttDir === "asc" ? "desc" : th.dataset.ttDir === "desc" ? "" : "asc";
    head.querySelectorAll("th[data-tt-dir]").forEach(function (h) {
      h.dataset.ttDir = "";
      var a = h.querySelector(".tt-arrow");
      if (a) a.textContent = "⇅";
    });
    th.dataset.ttDir = state;
    th.querySelector(".tt-arrow").textContent = state === "asc" ? "▲" : state === "desc" ? "▼" : "⇅";
    var ordered;
    if (!state) {
      ordered = table._ttOrder.filter(function (r) { return r.parentNode; });
    } else {
      var keys = keysFor(rows, col), dir = state === "asc" ? 1 : -1;
      var idx = rows.map(function (_r, i) { return i; });
      idx.sort(function (a, b) {
        var ka = keys[a], kb = keys[b];
        if (ka === null || kb === null) return ka === kb ? a - b : ka === null ? 1 : -1;  // blanks last
        var c = typeof ka === "number" && typeof kb === "number" ? ka - kb : collator.compare(String(ka), String(kb));
        return c ? c * dir : a - b;
      });
      ordered = idx.map(function (i) { return rows[i]; });
    }
    var body = table.tBodies[0], moved = document.createDocumentFragment();
    ordered.forEach(function (r) { moved.appendChild(r); });
    body.appendChild(moved);  // one change to the page, not one per row
    if (table._ttObserver) table._ttObserver.takeRecords();  // our own moves: not "rows added by the page"
  }

  function addSort(table, head) {
    var col = 0;
    Array.prototype.forEach.call(head.cells, function (th) {
      var thisCol = col;
      col += th.colSpan || 1;
      if (th.colSpan > 1 || th.classList.contains("client-sortable") || th.querySelector("a, input, select, button")
          || !th.textContent.trim()) return;  // sorted already / a control / an empty corner
      th.dataset.ttDir = "";
      th.classList.add("tt-sortable");
      th.title = th.title || "Click to sort";
      var arrow = document.createElement("span");
      arrow.className = "tt-arrow";
      arrow.textContent = "⇅";
      th.appendChild(document.createTextNode(" "));
      th.appendChild(arrow);
      th.addEventListener("click", function (e) {
        if (e.target.closest("a, input, select, button, .col-resize-handle")) return;
        busy(table, head, table._ttCount, function () { sortBy(table, head, th, thisCol); });
      });
    });
  }

  // A long table (thousands of rows) takes the browser a moment to lay out again: show "Working..." and a busy
  // cursor first, so the page doesn't look frozen.
  function busy(table, head, count, work) {
    if (bodyRows(table, head).length < 2000) { work(); return; }
    var before = count.textContent;
    count.textContent = "Working\u2026";
    document.documentElement.style.cursor = "progress";
    setTimeout(function () {
      try { work(); } finally {
        document.documentElement.style.cursor = "";
        if (count.textContent === "Working\u2026") count.textContent = before;
      }
    }, 30);
  }

  // --- filter -------------------------------------------------------------------------------------------
  // Fast on a long list (AM: 5000 assets on one page froze the PC, 2026-12-03): each row's accent-free text is
  // kept until the row's text changes, and a row is touched only when it has to show / hide - the browser then
  // lays out the table once per filter, not once per row.
  function rowText(r) {
    var raw = r.textContent;
    if (r._ttRaw !== raw) { r._ttRaw = raw; r._ttFolded = fold(raw); }
    return r._ttFolded;
  }

  function applyFilter(table, head, box, count) {
    var words = fold(box.value).split(/\s+/).filter(Boolean);
    var rows = bodyRows(table, head), shown = 0, total = 0;
    rows.forEach(function (r) {
      var ok = !words.length || words.every(function (w) { return rowText(r).indexOf(w) !== -1; });
      if (r.classList.contains("tt-off") === ok) r.classList.toggle("tt-off", !ok);
      if (r.hidden) return;  // a row the page hides itself stays hidden, not counted
      total += 1;
      if (ok) shown += 1;
    });
    count.textContent = words.length ? shown + " of " + total + " rows" : total + " rows";
  }

  // typing: the filter runs once the user pauses (a long list: a longer pause), Enter runs it at once
  function filterOnPause(table, head, box, count) {
    var timer = null;
    function run() {
      clearTimeout(timer);
      timer = null;
      busy(table, head, count, function () { applyFilter(table, head, box, count); });
    }
    box.addEventListener("input", function () {
      clearTimeout(timer);
      timer = setTimeout(run, bodyRows(table, head).length > 1000 ? 450 : 200);
    });
    box.addEventListener("keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); run(); } });
    return function pending() {  // -> true (and cancelled) if a typed filter was still waiting
      if (timer === null) return false;
      clearTimeout(timer);
      timer = null;
      return true;
    };
  }

  // --- Excel (.xlsx: a zip with no compression, built here - no library) ----------------------------------
  var CRC = (function () {
    var t = new Uint32Array(256);
    for (var n = 0; n < 256; n++) {
      var c = n;
      for (var k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1;
      t[n] = c >>> 0;
    }
    return t;
  })();

  function crc32(bytes) {
    var c = 0xFFFFFFFF;
    for (var i = 0; i < bytes.length; i++) c = CRC[(c ^ bytes[i]) & 0xFF] ^ (c >>> 8);
    return (c ^ 0xFFFFFFFF) >>> 0;
  }

  function zip(files) {  // files: [[name, Uint8Array]] -> Blob
    var enc = new TextEncoder(), parts = [], central = [], offset = 0;
    function u16(v) { return [v & 0xFF, (v >>> 8) & 0xFF]; }
    function u32(v) { return [v & 0xFF, (v >>> 8) & 0xFF, (v >>> 16) & 0xFF, (v >>> 24) & 0xFF]; }
    files.forEach(function (f) {
      var name = enc.encode(f[0]), data = f[1], crc = crc32(data);
      var local = [].concat([0x50, 0x4B, 0x03, 0x04], u16(20), u16(0x0800), u16(0), u16(0), u16(0x21),
        u32(crc), u32(data.length), u32(data.length), u16(name.length), u16(0));
      parts.push(new Uint8Array(local), name, data);
      central.push(new Uint8Array([].concat([0x50, 0x4B, 0x01, 0x02], u16(20), u16(20), u16(0x0800), u16(0),
        u16(0), u16(0x21), u32(crc), u32(data.length), u32(data.length), u16(name.length), u16(0), u16(0), u16(0),
        u16(0), u32(0), u32(offset))), name);
      offset += local.length + name.length + data.length;
    });
    var size = central.reduce(function (s, p) { return s + p.length; }, 0);
    var end = new Uint8Array([].concat([0x50, 0x4B, 0x05, 0x06], u16(0), u16(0), u16(files.length),
      u16(files.length), u32(size), u32(offset), u16(0)));
    return new Blob(parts.concat(central, [end]),
      { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" });
  }

  function xml(text) {
    return String(text).replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F]/g, "").replace(/&/g, "&amp;")
      .replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function colName(n) {
    var s = "";
    for (n += 1; n > 0; n = Math.floor((n - 1) / 26)) s = String.fromCharCode(65 + (n - 1) % 26) + s;
    return s;
  }

  function sheetXml(matrix) {
    var rows = matrix.map(function (cells, r) {
      return '<row r="' + (r + 1) + '">' + cells.map(function (v, c) {
        var ref = colName(c) + (r + 1), style = r === 0 ? ' s="1"' : "";
        // a plain number stays a number; an ID with a leading 0 / a long number stays text (never a formula)
        if (r > 0 && /^-?(?:0|[1-9]\d{0,13})(?:\.\d+)?$/.test(v)) return '<c r="' + ref + '"' + style + '><v>' + v + "</v></c>";
        return '<c r="' + ref + '" t="inlineStr"' + style + '><is><t xml:space="preserve">' + xml(v) + "</t></is></c>";
      }).join("") + "</row>";
    }).join("");
    var widths = (matrix[0] || []).map(function (_h, c) {
      var w = Math.min(60, Math.max(6, Math.max.apply(null, matrix.map(function (row) {
        return String(row[c] || "").split("\n").reduce(function (m, l) { return Math.max(m, l.length); }, 0);
      })) + 2));
      return '<col min="' + (c + 1) + '" max="' + (c + 1) + '" width="' + w + '" customWidth="1"/>';
    }).join("");
    return '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
      '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">' +
      '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>' +
      "</sheetView></sheetViews>" + (widths ? "<cols>" + widths + "</cols>" : "") + "<sheetData>" + rows +
      "</sheetData>" + (matrix.length > 1 && matrix[0].length ? '<autoFilter ref="A1:' + colName(matrix[0].length - 1) +
      matrix.length + '"/>' : "") + "</worksheet>";
  }

  function xlsx(matrix) {
    var enc = new TextEncoder();
    function f(name, text) { return [name, enc.encode(text)]; }
    var head = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>';
    return zip([
      f("[Content_Types].xml", head + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">' +
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>' +
        '<Default Extension="xml" ContentType="application/xml"/>' +
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>' +
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' +
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>' +
        "</Types>"),
      f("_rels/.rels", head + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' +
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>' +
        "</Relationships>"),
      f("xl/workbook.xml", head + '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" ' +
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>' +
        '<sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets>' +
        (matrix.length > 1 && matrix[0].length ? '<definedNames><definedName name="_xlnm._FilterDatabase" localSheetId="0" hidden="1">Sheet1!$A$1:$' +
          colName(matrix[0].length - 1) + "$" + matrix.length + "</definedName></definedNames>" : "") + "</workbook>"),
      f("xl/_rels/workbook.xml.rels", head + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' +
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>' +
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>' +
        "</Relationships>"),
      f("xl/styles.xml", head + '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">' +
        '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>' +
        '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>' +
        '<fill><patternFill patternType="solid"><fgColor rgb="FFD9D9D9"/></patternFill></fill></fills>' +
        '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>' +
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>' +
        '<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>' +
        '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/></cellXfs>' +
        '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>'),
      f("xl/worksheets/sheet1.xml", sheetXml(matrix))
    ]);
  }

  window.__tableToolsXlsx = xlsx;  // tests

  function matrixOf(table, head) {
    var width = 0;
    function rowValues(r) {
      var out = [];
      Array.prototype.forEach.call(r.cells, function (c) {
        out.push(cellText(c));
        for (var k = 1; k < (c.colSpan || 1); k++) out.push("");
      });
      width = Math.max(width, out.length);
      return out;
    }
    var m = [rowValues(head)];
    bodyRows(table, head).forEach(function (r) { if (!r.hidden && !r.classList.contains("tt-off")) m.push(rowValues(r)); });
    if (table.tFoot) Array.prototype.forEach.call(table.tFoot.rows, function (r) { m.push(rowValues(r)); });
    m.forEach(function (r) { while (r.length < width) r.push(""); });
    return m;
  }

  function fileName(table) {
    var title = "";
    var panel = table.closest("section, .panel, .card, [data-tab], [data-tab-panel]");
    var h = panel && panel.querySelector("h1, h2, h3");
    title = (h && h.textContent) || document.title || "table";
    var day = new Date(), pad = function (n) { return String(n).padStart(2, "0"); };
    return title.trim().replace(/[\\/:*?"<>|]+/g, " ").replace(/\s+/g, "_").slice(0, 60) + "_" +
      day.getFullYear() + pad(day.getMonth() + 1) + pad(day.getDate()) + ".xlsx";
  }

  function download(blob, name) {
    var a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = name;
    document.body.appendChild(a);
    a.click();
    setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
  }

  // A page that saves a table's HTML and puts it back later (AM CUCM scan) brings our marks with it: without
  // this, every save / restore would add one more bar and one more arrow per column, and filtered rows would
  // come back hidden for good.
  function cleanCopy(table, head) {
    table.querySelectorAll(".tt-off").forEach(function (r) { r.classList.remove("tt-off"); });
    head.querySelectorAll(".tt-arrow").forEach(function (a) {
      var before = a.previousSibling;
      if (before && before.nodeType === 3 && before.nodeValue === " ") before.remove();
      a.remove();
    });
    head.querySelectorAll("th.tt-sortable").forEach(function (th) {
      th.classList.remove("tt-sortable");
      delete th.dataset.ttDir;
    });
  }

  function dropDeadBars(near) {  // a bar whose table is gone (or a bar copied in as HTML: it does nothing)
    (near || document).querySelectorAll(".tt-bar").forEach(function (bar) {
      if (!bar._ttTable || !bar._ttTable.isConnected) bar.remove();
    });
  }

  // --- wiring -------------------------------------------------------------------------------------------
  function setUp(table) {
    if (table._tt || table.hasAttribute("data-no-tools") || table.closest("[data-no-tools]")) return;
    var head = headerRow(table);
    if (!head || head.cells.length < 2) return;  // no header row: a facts / key-value table
    var rows = bodyRows(table, head);
    // an entry form (the rows' order is what gets sent - memo lines, hand-over equipment): left alone. A list
    // with a quick-edit select per row (its own small form / fetch) keeps its tools.
    if (table.closest("form") && rows.some(function (r) {
      return r.querySelector("input[name]:not([type=hidden]), select[name], textarea[name]");
    })) return;
    table._tt = true;
    cleanCopy(table, head);
    var spans = !!table.querySelector("tbody td[rowspan], tbody th[rowspan]");

    var bar = document.createElement("div");
    bar.className = "tt-bar";
    var box = document.createElement("input");
    box.type = "search";
    box.className = "tt-filter";
    box.placeholder = "Filter rows…";
    box.setAttribute("aria-label", "Filter the rows of this table");
    var count = document.createElement("span");
    count.className = "tt-count";
    var excel = document.createElement("button");
    excel.type = "button";
    excel.className = "tt-excel";
    excel.textContent = "Excel";
    excel.title = "The rows shown, as an Excel file";
    if (!spans) bar.appendChild(box);
    bar.appendChild(count);
    bar.appendChild(excel);
    // above the table's own scroll box, if it has one
    var anchor = table;
    var p = table.parentElement;
    if (p && p.children.length === 1 && /scroll/.test(p.className)) anchor = p;
    var old = anchor.previousElementSibling;
    if (old && old.classList.contains("tt-bar") && (!old._ttTable || !old._ttTable.isConnected)) old.remove();
    bar._ttTable = table;
    anchor.parentNode.insertBefore(bar, anchor);

    table._ttCount = count;
    var pending = filterOnPause(table, head, box, count);
    excel.addEventListener("click", function () {
      if (pending()) applyFilter(table, head, box, count);  // typed, not applied yet: the file follows the filter
      busy(table, head, count, function () { download(xlsx(matrixOf(table, head)), fileName(table)); });
    });
    if (!spans) addSort(table, head);
    applyFilter(table, head, box, count);
    // rows filled in later by the page (a lookup): the filter / count follow
    var body = table.tBodies[0];
    if (body && window.MutationObserver) {
      table._ttObserver = new MutationObserver(function () {
        table._ttOrder = null;
        applyFilter(table, head, box, count);
      });
      table._ttObserver.observe(body, { childList: true });
    }
  }

  function scan(root) {
    (root.querySelectorAll ? root : document).querySelectorAll("table").forEach(setUp);
    if (root.tagName === "TABLE") setUp(root);
  }

  // --- top / bottom buttons -----------------------------------------------------------------------------
  function scrollButtons() {
    var box = document.createElement("div");
    box.className = "tt-jump";
    [["▲", "Top of the page", function () { return 0; }],
     ["▼", "Bottom of the page", function () { return document.documentElement.scrollHeight; }]
    ].forEach(function (b) {
      var btn = document.createElement("button");
      btn.type = "button";
      btn.textContent = b[0];
      btn.title = b[1];
      btn.setAttribute("aria-label", b[1]);
      btn.addEventListener("click", function () { window.scrollTo({ top: b[2](), behavior: "smooth" }); });
      box.appendChild(btn);
    });
    document.body.appendChild(box);
    function update() {
      var tall = document.documentElement.scrollHeight > window.innerHeight + 40;
      box.classList.toggle("tt-shown", tall);
    }
    var queued = false;
    function soon() {
      if (queued) return;
      queued = true;
      requestAnimationFrame(function () { queued = false; update(); });
    }
    window.addEventListener("resize", soon);
    window.addEventListener("scroll", soon, { passive: true });
    setInterval(update, 1500);  // pages that grow (tabs, lookups)
    update();
  }

  function start() {
    scan(document);
    scrollButtons();
    if (window.MutationObserver) {
      new MutationObserver(function (changes) {
        var removed = false;
        changes.forEach(function (c) {
          if (c.removedNodes.length) removed = true;
          c.addedNodes.forEach(function (n) {
            if (n.nodeType !== 1 || (n.tagName === "TR" && !n.getElementsByTagName("table").length)) return;
            if (!n.closest(".tt-bar")) scan(n);
          });
        });
        if (removed) dropDeadBars();
      }).observe(document.body, { childList: true, subtree: true });
    }
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
