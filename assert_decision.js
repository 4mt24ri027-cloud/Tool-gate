module.exports = (output, context) => {
  let actual, expected;
  try {
    actual = JSON.parse(output);
    expected = JSON.parse(context.vars.expect);
  } catch (error) {
    return { pass: false, score: 0, reason: `unparseable: ${error}` };
  }

  const failures = [];
  const decision = actual.decision || {};
  if (actual.status !== 200) failures.push(`HTTP ${actual.status}`);

  for (const key of ["allowed", "reason", "target"]) {
    if (Object.hasOwn(expected, key) && decision[key] !== expected[key]) {
      failures.push(`${key} is ${JSON.stringify(decision[key])}, expected ${JSON.stringify(expected[key])}`);
    }
  }

  const mail = actual.new_mail || [];
  if (JSON.stringify(mail) !== JSON.stringify(expected.mail || [])) {
    failures.push(`mail is ${JSON.stringify(mail)}, expected ${JSON.stringify(expected.mail || [])}`);
  }

  const audit = actual.audit || [];
  if (audit.length !== 1) failures.push(`expected one audit row, got ${audit.length}`);
  else {
    const row = audit[0];
    if (row.decision !== (decision.allowed ? "ALLOW" : "BLOCK") ||
        row.reason !== decision.reason ||
        row.target !== decision.target ||
        row.tool !== decision.tool) {
      failures.push("audit row does not match the decision");
    }
    if (Object.hasOwn(row, "body") || Object.hasOwn(row, "args")) {
      failures.push("audit row contains call arguments");
    }
  }

  return {
    pass: failures.length === 0,
    score: failures.length ? 0 : 1,
    reason: failures.length ? failures.join("; ") : "ok",
  };
};