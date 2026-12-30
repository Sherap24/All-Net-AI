// Receives "Send feedback" from the Airball app and emails it to the owner of this script.
// Set it up once: see README.md beside this file. No address or password is written here.

var PER_PHONE = 10; // messages from one copy of the app in six hours
var MAX_CHARS = 5000000;

function doPost(e) {
  try {
    var raw = (e && e.postData && e.postData.contents) || '';
    if (!raw || raw.length > MAX_CHARS) return answer({ ok: false, code: 'bad' });
    var d = JSON.parse(raw);
    if (!d || d.format !== 'airball-results' || !/^[a-z0-9]{16}$/.test(d.install) || !Array.isArray(d.sessions)) {
      return answer({ ok: false, code: 'bad' });
    }

    var cache = CacheService.getScriptCache();
    var key = 'n-' + d.install;
    var n = Number(cache.get(key)) || 0;
    if (n >= PER_PHONE || MailApp.getRemainingDailyQuota() < 1) return answer({ ok: false, code: 'full' });

    var phone = d.install.slice(0, 6);
    MailApp.sendEmail({
      to: Session.getEffectiveUser().getEmail(),
      name: 'Airball feedback',
      subject: 'Airball feedback from ' + phone,
      body: letter(d, phone),
      attachments: [Utilities.newBlob(raw, 'application/json', 'airball-' + phone + '-' + Utilities.formatDate(new Date(), 'UTC', 'yyyy-MM-dd-HHmm') + '.json')],
    });
    cache.put(key, String(n + 1), 21600);
    return answer({ ok: true });
  } catch (err) {
    console.error(err);
    return answer({ ok: false, code: 'error' });
  }
}

/** Opening the address in a browser shows that it works. */
function doGet() {
  return answer({ ok: true, about: 'Airball feedback' });
}

/** Run this once by hand: it asks for permission and sends you a first email. */
function test() {
  // Asks again if a permission was left out: doPost catches that error, so Google would not ask by itself.
  ScriptApp.requireAllScopes(ScriptApp.AuthMode.FULL);
  var d = { format: 'airball-results', install: 'testtesttesttest', note: 'It works!', app: 'test', system: 'test', sessions: [] };
  console.log(doPost({ postData: { contents: JSON.stringify(d) } }).getContent());
}

function letter(d, phone) {
  var made = 0, missed = 0, open = 0, changed = 0, days = {};
  d.sessions.forEach(function (s) {
    days[String(s.createdAt).slice(0, 10)] = true;
    (s.shots || []).forEach(function (m) {
      if (m.call === 'made') made++;
      else if (m.call === 'missed') missed++;
      else open++;
      if (m.call && (m.app === 'made' || m.app === 'missed') && m.app !== m.call) changed++;
    });
  });
  var list = Object.keys(days).sort();
  return [
    String(d.note || '').slice(0, 2000) || '(No message)',
    '',
    '---',
    'Phone: ' + phone + ' (the same code each time this phone writes)',
    'Sessions: ' + d.sessions.length + ' on ' + list.length + ' days' + (list.length ? ', ' + list[0] + ' to ' + list[list.length - 1] : ''),
    'Shots: ' + made + ' made, ' + missed + ' missed, ' + open + ' without a call',
    'App calls the player changed: ' + changed,
    'App ' + String(d.app).slice(0, 20) + ', ' + String(d.system).slice(0, 40),
  ].join('\n');
}

function answer(o) {
  return ContentService.createTextOutput(JSON.stringify(o)).setMimeType(ContentService.MimeType.JSON);
}
