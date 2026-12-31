// Paste into a NEW standalone project at script.google.com, run setup once.
function setup() {
  const props = PropertiesService.getScriptProperties();
  if (!props.getProperty('book')) {
    const book = SpreadsheetApp.create('Меню и доступы Telegram');
    const sheet = book.getSheets()[0];
    sheet.setName('Данные');
    sheet.getRange(1, 1, 1, 2).setValues([['Версия', 'Данные бота • редактировать через Telegram']]);
    sheet.setFrozenRows(1);
    sheet.setColumnWidth(2, 600);
    sheet.getRange('B:B').setWrapStrategy(SpreadsheetApp.WrapStrategy.CLIP);
    props.setProperties({book: book.getId(), key: Utilities.getUuid() + Utilities.getUuid()});
  }
  console.log('SHEETS_KEY = ' + props.getProperty('key'));
  console.log('Таблица: https://docs.google.com/spreadsheets/d/' + props.getProperty('book'));
}

function json_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}

function doPost(e) {
  const props = PropertiesService.getScriptProperties();
  const key = props.getProperty('key');
  const {body, signature} = JSON.parse(e.postData.contents);
  if (!key || typeof body !== 'string' || typeof signature !== 'string') return json_({error:'auth'});
  const mac = Utilities.base64Encode(Utilities.computeHmacSha256Signature(body, key, Utilities.Charset.UTF_8));
  let diff = signature.length ^ mac.length;
  for (let i=0; i<mac.length; i++) diff |= mac.charCodeAt(i) ^ signature.charCodeAt(i);
  if (diff) return json_({error:'auth'});
  const req = JSON.parse(body);
  if (!Number.isInteger(req.time) || Math.abs(Date.now()/1000 - req.time)>120) return json_({error:'expired'});
  const lock = LockService.getScriptLock();
  lock.waitLock(8000);
  try {
    const sheet = SpreadsheetApp.openById(props.getProperty('book')).getSheetByName('Данные');
    const [version, count] = sheet.getRange(2,1,1,2).getValues()[0];
    if (req.op === 'read') {
      if (!version && sheet.getLastRow()===1) return json_({version:0, state:null});
      if (!version || !count) return json_({error:'invalid'});
      const data = sheet.getRange(3,2,count,1).getValues().map(row => row[0].slice(1)).join('');
      return json_({version, state:JSON.parse(data)});
    }
    if (req.op !== 'write' || req.version !== (version || 0)) return json_({error:'conflict'});
    // One range write includes revision and payload. Prefix prevents formula evaluation.
    const chunks = JSON.stringify(req.state).match(/[\s\S]{1,16000}/gu);
    const rows = [[req.version + 1, chunks.length], ...chunks.map((s,i)=>[i+1, ':'+s])];
    while (rows.length < (count || 0)+1) rows.push(['','']);
    sheet.getRange(2,1,rows.length,2).setValues(rows);
    SpreadsheetApp.flush();
    return json_({version:req.version+1});
  } finally { lock.releaseLock(); }
}
