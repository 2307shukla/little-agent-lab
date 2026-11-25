/**
 * Little Agent Lab <-> Google Sheets bridge (Google Apps Script, free).
 *
 * Paste this into Extensions > Apps Script of the sheet you want Little Agent Lab to use, set the
 * Script property LAB_KEY to a long random string, and deploy it as a web app
 * (Execute as: Me, Who has access: Anyone). Put the /exec URL and the same key in Little Agent
 * Lab's .env as SHEETS_WEBAPP_URL and SHEETS_KEY.
 *
 *   GET  ?key=..&tab=Sheet1             -> {ok, tab, header, rows}  (last 200 rows)
 *   POST ?key=..  {"tab":"Sheet1","values":["a","b"]} -> {ok, row}
 * Without the right key it answers {ok:false}. The tab is created when it does not exist.
 */

var MAX_ROWS = 200;

function doGet(e) {
  if (!authorised(e)) return json({ ok: false, error: 'wrong key' });
  var sheet = tab(e.parameter.tab);
  var values = sheet.getDataRange().getDisplayValues();
  var header = values.length ? values[0] : [];
  var rows = values.slice(1);
  if (rows.length > MAX_ROWS) rows = rows.slice(rows.length - MAX_ROWS);
  return json({ ok: true, tab: sheet.getName(), header: header, rows: rows, total: Math.max(values.length - 1, 0) });
}

function doPost(e) {
  if (!authorised(e)) return json({ ok: false, error: 'wrong key' });
  var body;
  try { body = JSON.parse(e.postData.contents); } catch (err) { return json({ ok: false, error: 'bad JSON' }); }
  var values = (body.values || []).slice(0, 26).map(function (v) {
    v = String(v).slice(0, 1000);
    return /^[=+\-@]/.test(v) ? "'" + v : v;   // never let a value become a formula
  });
  if (!values.length) return json({ ok: false, error: 'no values' });
  var lock = LockService.getScriptLock();
  lock.waitLock(10000);
  try {
    var sheet = tab(body.tab);
    sheet.appendRow(values);
    return json({ ok: true, tab: sheet.getName(), row: sheet.getLastRow() });
  } finally {
    lock.releaseLock();
  }
}

function authorised(e) {
  var key = PropertiesService.getScriptProperties().getProperty('LAB_KEY');
  return Boolean(key) && key.length >= 16 && e && e.parameter && e.parameter.key === key;
}

function tab(name) {
  var book = SpreadsheetApp.getActiveSpreadsheet();
  name = String(name || '').trim().slice(0, 80);
  if (!name) return book.getSheets()[0];
  return book.getSheetByName(name) || book.insertSheet(name);
}

function json(data) {
  return ContentService.createTextOutput(JSON.stringify(data)).setMimeType(ContentService.MimeType.JSON);
}
