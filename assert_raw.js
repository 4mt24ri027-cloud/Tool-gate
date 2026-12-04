// Strict check for bare API requests. vars.expect = {"status", "no_token"?, "lists"?: {"file":[...],"recipient":[...]}}
module.exports = (output, context) => {
  let o, e;
  try { o = JSON.parse(output); e = JSON.parse(context.vars.expect); }
  catch (err) { return { pass: false, score: 0, reason: 'unparseable: ' + err }; }

  const f = [];
  if (o.status !== e.status) f.push(`HTTP ${o.status}, expected ${e.status}`);
  if (e.no_token && o.json && o.json.token) f.push('a token was issued');
  if (e.lists) {
    const got = o.lists || {};
    for (const k of Object.keys(e.lists)) {
      if (JSON.stringify(got[k]) !== JSON.stringify(e.lists[k])) f.push(`${k} list is ${JSON.stringify(got[k])}, expected ${JSON.stringify(e.lists[k])}`);
    }
  }
  return { pass: f.length === 0, score: f.length ? 0 : 1, reason: f.length ? f.join('; ') : 'ok' };
};