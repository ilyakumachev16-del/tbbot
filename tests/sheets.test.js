// Test the actual script with an in-memory Google Apps Script adapter.
const vm = require('node:vm');
const crypto = require('node:crypto');
const fs = require('node:fs');
const assert = require('node:assert/strict');
const key = 'x'.repeat(64);
const rows = [['header']];
const sheet = {
  getLastRow: () => rows.length,
  getRange(r,c,n,m) {
    return {
      getValues: () => Array.from({length:n}, (_,i) => (rows[r-1+i] || ['','']).slice(c-1,c-1+m)),
      setValues: values => values.forEach((value,i)=>{rows[r-1+i]=value;})
    };
  }
};
const context = {
  Utilities: {Charset:{UTF_8:'utf8'}, base64Encode:b=>b.toString('base64'),
    computeHmacSha256Signature:(s,k)=>crypto.createHmac('sha256',k).update(s).digest()},
  PropertiesService:{getScriptProperties:()=>({getProperty:k=>k==='key'?key:'test'})},
  LockService:{getScriptLock:()=>({waitLock(){},releaseLock(){}})},
  SpreadsheetApp:{openById:()=>({getSheetByName:()=>sheet}),flush(){}},
  ContentService:{MimeType:{JSON:'json'},createTextOutput:t=>({setMimeType:()=>JSON.parse(t)})}
};
vm.runInNewContext(fs.readFileSync('Sheets.gs','utf8'),context);
function call(op, options={}, token=key) {
  const body=JSON.stringify({time:Math.floor(Date.now()/1000),op,...options});
  const signature=crypto.createHmac('sha256',token).update(body).digest('base64');
  return context.doPost({postData:{contents:JSON.stringify({body,signature})}});
}
assert.equal(call('read',{},'wrong').error,'auth');
assert.equal(call('read',{time:0}).error,'expired');
assert.equal(call('read').version,0);
const state={menu:'🍝паста'.repeat(8500)};
assert.equal(call('write',{version:0,state}).version,1);
assert.deepEqual(call('read').state,state);
assert.equal(call('write',{version:0,state}).error,'conflict');
assert.equal(call('write',{version:1,state:{}}).version,2);
assert.deepEqual(call('read').state,{});
console.log('Sheets adapter OK');
