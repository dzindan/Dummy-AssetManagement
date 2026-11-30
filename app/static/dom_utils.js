// Shared by every page that builds HTML strings from server/user-supplied
// text client-side (trend_chart.js, network_check.js) - a single DOM-based
// implementation instead of each file rolling its own regex-based escaper,
// so a fix to one (e.g. an attribute-context gap) reaches every call site.
function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str ?? "";
  // innerHTML escapes & < > only: quotes too (2026-11-29), or a value put in an attribute
  // (trend_chart.js's aria-label="...", which holds a device / branch name from an imported report)
  // could end the attribute and add one of its own, e.g. onmouseover.
  return div.innerHTML.replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}
