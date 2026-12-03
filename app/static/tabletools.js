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
    var c = cell.cloneNode(true);
    c.querySelectorAll("script, style, .tt-skip, .sort-arrow, button").forEach(function (n) { n.remove(); });
    c.querySelectorAll("input, select, textarea").forEach(function (n) {
      n.replaceWith(document.createTextNode(n.value || ""));
    });
    return (c.innerText !== undefined ? c.innerText : c.textContent || "").replace(/\s+\n/g, "\n").trim();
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
    var first = cellText(cell).split("\n")[0].trim();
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
    var body = table.tBodies[0];
    ordered.forEach(function (r) { body.appendChild(r); });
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
        sortBy(table, head, th, thisCol);
      });
    });
  }

  // --- filter -------------------------------------------------------------------------------------------
  function applyFilter(table, head, box, count) {
    var words = fold(box.value).split(/\s+/).filter(Boolean);
    var rows = bodyRows(table, head), shown = 0;
    rows.forEach(function (r) {
      if (r._ttHiddenByPage === undefined) r._ttHiddenByPage = r.hidden;  // hidden by the page itself: stays
      var text = fold(r.textContent);
      var ok = words.every(function (w) { return text.indexOf(w) !== -1; });
      r.hidden = r._ttHiddenByPage || !ok;
      if (!r.hidden) shown += 1;
    });
    count.textContent = words.length ? shown + " of " + rows.length + " rows" : rows.length + " rows";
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
    bodyRows(table, head).forEach(function (r) { if (!r.hidden) m.push(rowValues(r)); });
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
    anchor.parentNode.insertBefore(bar, anchor);

    box.addEventListener("input", function () { applyFilter(table, head, box, count); });
    excel.addEventListener("click", function () { download(xlsx(matrixOf(table, head)), fileName(table)); });
    if (!spans) addSort(table, head);
    applyFilter(table, head, box, count);
    // rows filled in later by the page (a lookup): the filter / count follow
    var body = table.tBodies[0];
    if (body && window.MutationObserver) {
      new MutationObserver(function () {
        table._ttOrder = null;
        bodyRows(table, head).forEach(function (r) { if (!r._ttSeen) { r._ttSeen = true; r._ttHiddenByPage = r.hidden; } });
        applyFilter(table, head, box, count);
      }).observe(body, { childList: true });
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
    window.addEventListener("resize", update);
    window.addEventListener("scroll", update, { passive: true });
    setInterval(update, 1500);  // pages that grow (tabs, lookups)
    update();
  }

  function start() {
    scan(document);
    scrollButtons();
    if (window.MutationObserver) {
      new MutationObserver(function (changes) {
        changes.forEach(function (c) {
          c.addedNodes.forEach(function (n) { if (n.nodeType === 1 && !n.closest(".tt-bar")) scan(n); });
        });
      }).observe(document.body, { childList: true, subtree: true });
    }
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
