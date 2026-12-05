const API = {
  login: { method: "POST", url: "/api/login" },
  logout: { method: "POST", url: "/api/logout" },
  mode: { method: "GET", url: "/api/mode" },
  models: { method: "GET", url: "/api/models" },
  catalog: { method: "GET", url: "/api/catalog" },
  tasks: { method: "POST", url: "/api/tasks" },
  run: { method: "POST", url: "/api/run" },
  call: { method: "POST", url: "/api/call" },
  audit: { method: "GET", url: "/api/audit" },
  outbox: { method: "GET", url: "/api/outbox" },
  count: { method: "GET", url: "/api/invocations/count" },
  lists: { method: "GET", url: "/api/admin/lists" },
  allowed: { method: "POST", url: "/api/admin/allowed" },
  overview: { method: "GET", url: "/api/admin/overview" },
  timing: { method: "GET", url: "/api/admin/timing" },
};

const S = { token: null, role: null, username: null, catalog: null, taskId: null };
const $ = id => document.getElementById(id);

async function request(route, body, extraHeaders={}) {
  const session = S.token;
  const headers = { "Content-Type": "application/json", ...extraHeaders };
  if (S.token) headers["Authorization"] = "Bearer " + S.token;
  const res = await fetch(route.url, { method: route.method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  let data = null;
  try { data = await res.json(); } catch (e) {}
  if (session !== S.token) throw new Error("Session changed.");
  if (res.status === 401 && S.token) { signOut(); throw new Error("Session expired. Sign in again."); }
  if (!res.ok) {
    const msg = data && (data.detail || data.error || data.reason);
    throw new Error(typeof msg === "string" ? msg : "Request failed (" + res.status + ")");
  }
  return data;
}
function showError(e) { $("error").textContent = e ? (e.message || String(e)) : ""; }

/* textContent only: never innerHTML with server data */
function el(tag, text, cls) { const n = document.createElement(tag); if (text !== undefined) n.textContent = text; if (cls) n.className = cls; return n; }
function checkRow(name, value, label, checked) {
  const l = el("label"); const i = document.createElement("input");
  i.type = "checkbox"; i.name = name; i.value = value; i.checked = !!checked;
  l.append(i, document.createTextNode(label)); return l;
}

/* ---------- login ---------- */
let registering = false;
let cloudAuth = false;
let loginHint = $("authHint").textContent;

request({method:"GET",url:"/api/config"}).then(config => {
  cloudAuth = config.cloud_auth;
  if (cloudAuth) {
    document.querySelector('label[for="u"]').textContent = "Email";
    $("u").type = "email";
    loginHint = "Use your email and password to sign in.";
    setAuthMode(registering);
  }
}).catch(showError);
function setAuthMode(signup) {
  registering = signup;
  $("authTitle").textContent = $("loginBtn").textContent = signup ? "Create account" : "Sign in";
  $("authSwitch").textContent = signup ? "Back to sign in" : "Create account";
  $("authHint").textContent = signup && cloudAuth ? "Enter your email and a password of at least 10 characters." : signup ? "Choose a username using letters, numbers, underscores or hyphens (up to 40 characters) and a password of 10–128 characters." : loginHint;
  $("p").autocomplete = signup ? "new-password" : "current-password";
  $("p").value = $("loginError").textContent = "";
}

$("authSwitch").onclick = () => setAuthMode(!registering);

async function doLogin() {
  if ($("loginBtn").disabled) return;
  $("loginBtn").disabled = $("authSwitch").disabled = true;
  $("loginError").textContent = "";
  try {
    const credentials = {username:$("u").value.trim(),password:$("p").value};
    if (registering) {
      if (cloudAuth && !credentials.username) throw Error("Enter your email address.");
      if (!cloudAuth && !/^[a-zA-Z0-9_-]{1,40}$/.test(credentials.username)) {
        throw Error("Choose a username of 1 to 40 letters, numbers, underscores or hyphens.");
      }
      const length = Array.from(credentials.password).length;
      if (length < 10) throw Error("Your password is too short. Use at least 10 characters.");
      if (length > 128) throw Error("Your password is too long. Use at most 128 characters.");
      const signup = await request({method:"POST",url:"/api/register"}, credentials);
      setAuthMode(false);
      $("authHint").textContent = signup.confirmation_required ? "Check your email to confirm your account, then sign in." : "Account created. Enter your password to sign in.";
      $("p").focus();
      return;
    }
    const d = await request(API.login, credentials);
    $("authHint").textContent = loginHint;
    S.token=d.token; S.role=d.role; S.username=d.user;
    sessionStorage.setItem("tg",JSON.stringify({t:S.token,r:S.role,u:S.username}));
    await enterApp();
  } catch(e){ $("loginError").textContent=e.message; }
  finally { $("loginBtn").disabled = $("authSwitch").disabled = false; }
}
function signOut() {
  $("googleKey").value = $("contactEmail").value = $("contactStatus").textContent = "";
  $("googleShare").checked=false;
  stopTimeline();
  if ($("threatDialog").open) $("threatDialog").close();
  $("trailList").replaceChildren(); $("injectionBanner").className = "hidden";

  S.token = S.role = S.username = S.taskId = S.catalog = null;
  S.busy = S.pendingReview = false;
  $("brief").disabled = $("permissionInputs").disabled = false;
  $("recipient").replaceChildren();
  $("fileChecks").replaceChildren();
  $("emailConfirm").value = "";

  clearFlow();
  $("messages").replaceChildren(el("p","Choose a document in task permissions, then send your request.","hint"));
  $("brief").value = $("adminInfo").textContent = $("uploadStatus").textContent = $("uploadFile").value = "";
  $("reviewRows").replaceChildren(); $("reviewCard").hidden = true;
  $("alert").className = "hidden";
  $("baseline").textContent = $("protectedRun").textContent = "Awaiting replay";
  try { sessionStorage.removeItem("tg"); } catch (e) {}
  $("app").classList.add("hidden"); $("login").classList.remove("hidden"); $("p").value = "";
}
async function enterApp() {
  $("login").classList.add("hidden"); $("app").classList.remove("hidden");
  $("who").textContent = S.username + " (" + S.role + ")";
  $("adminNav").hidden = S.role !== "Admin";
  $("adminCard").classList.remove("hidden");
  resetEngines();
  startTimeline();
  await navigate(S.role === "Admin" ? "policy" : "workspace");
}

const views = {
  workspace: ["Task workspace","Work with your documents and follow each tool decision."],
  documents: ["My documents","Upload a document and track its approval for use in your tasks."],
  activity: ["Activity log","Review tool decisions and mock deliveries visible to your account."],
  demo: ["Security demo","Compare the same scripted requests against two permission models."],
  policy: ["Security console","Monitor tool execution and manage workspace policy."]
};
async function navigate(view) {
  S.view = view;
  if (view === "workspace" || view === "documents") {
    $(view === "workspace" ? "workspaceUpload" : "docsView").prepend($("uploadCard"));
  }
  $("workspaceNav").classList.remove("expanded");
  $("menuToggle").setAttribute("aria-expanded","false");
  $("app").classList.toggle("console",view === "policy");
  showError("");
  $("viewTitle").textContent = $("crumb").textContent = views[view][0];
  $("viewIntro").textContent = views[view][1];
  for (const [id, key] of Object.entries({taskView:"workspace",docsView:"documents",activityView:"activity",policyView:"policy",demoView:"demo"})) $(id).hidden = view !== key;
  document.querySelectorAll("[data-view]").forEach(btn => btn.setAttribute("aria-current",btn.dataset.view===view ? "page" : "false"));
  if (!S.catalog || view === "documents" || view === "policy" || view === "workspace") await loadCatalog();
  if (view === "policy") await refreshConsole();
  if (view === "activity") await refreshEvidence();
  await refreshReviews();
}
function resetEngines() {
  $("engine").replaceChildren(new Option("Local Ollama","agent"),new Option("Google Gemini","gemini"));

  syncModelPicker();
}
function syncModelPicker() {
  $("providerLabel").textContent = $("engine").selectedOptions[0].textContent;
  $("googleSettings").hidden = $("engine").value !== "gemini";
  const isAgent = $("engine").value === "agent";
  $("modelSelect").classList.toggle("hidden", !isAgent);
  $("reconnect").hidden = $("modelStatus").hidden = !isAgent;
  $("modelLabel").classList.toggle("hidden", !isAgent);
}
async function loadModels() {
  try {
    const d = await request(API.models);
    const sel = $("modelSelect");
    const previous = sel.value;
    sel.replaceChildren();
    if (d.models && d.models.length) {
      for (const m of d.models) sel.add(new Option(m, m));
      sel.value = [previous,d.default,...d.models].find(m => d.models.includes(m));
      $("modelStatus").textContent = "Connected to Ollama.";
    } else {
      sel.add(new Option(d.default + " (not pulled)", d.default));
      $("modelStatus").textContent = d.error ? "Start Ollama on the ToolGate server, then click Reconnect. " + d.error : "Install a model with ollama pull " + d.default + ", then reconnect.";
    }
  } catch (e) {
    $("modelStatus").textContent = "Could not query Ollama models: " + e.message;
  }
}
document.querySelectorAll("[data-view]").forEach(btn => btn.onclick = () => navigate(btn.dataset.view).catch(showError));
$("brief").oninput = updateCreateEnabled;

async function loadCatalog() {
  const session = S.token;
  const catalog = await request(API.catalog);
  if (session !== S.token) return;
  S.catalog = catalog;
  if (S.view === "workspace") await loadModels();
  if (session !== S.token) return;
  const selected = document.querySelector("input[name=file]:checked")?.value;
  const oldRecipient = $("recipient").value;
  const confirmation = $("emailConfirm").value;
  const fc = $("fileChecks");
  fc.replaceChildren();
  for (const [id, label] of Object.entries(S.catalog.files)) {
    if (!(id in catalog.uploads)) continue;
    const row = checkRow("file", id, label, id === selected);
    row.querySelector("input").type = "radio";
    fc.append(row);
  }
  if (!fc.children.length) {
    fc.append(el("p","No approved documents yet.","hint"));
  }
  $("inventory").replaceChildren();
  for (const [id,name] of Object.entries(S.catalog.uploads || {})) {
    const row=el("div",undefined,"inventoryRow");
    row.append(el("strong",name),el("span",id in S.catalog.files ? "Approved" : "Awaiting Admin approval"));
    $("inventory").append(row);
  }
  if (!$("inventory").children.length) $("inventory").append(el("p","Your uploaded documents will appear here.","hint"));
  const recipient = $("recipient");
  recipient.replaceChildren(new Option("Choose a recipient", ""));
  for (const [id, address] of Object.entries(S.catalog.recipients)) {
    if (id.startsWith("contact_")) recipient.add(new Option(address, id));
  }
  recipient.value = oldRecipient;
  onRecipientChange();
  if (recipient.value) $("emailConfirm").value = confirmation;
  updateCreateEnabled();
  if (S.role === "Admin") {
    const [lists, ov] = await Promise.all([request(API.lists), request(API.overview)]);
    for (const [kind, container, name] of [["file","adminFiles","afile"], ["recipient","adminRecipients","arec"]]) {
      $(container).replaceChildren();
      for (const [id, item] of Object.entries(lists[kind])) {
        const row = checkRow(name, id, item.label, item.allowed);
        row.querySelector("input").disabled = !!item.protected;
        $(container).append(row);
      }
    }
    $("adminStats").textContent = "Executed calls: " + ov.executed + " | Blocked calls: " + ov.blocked;
    try {
      const t = await request(API.timing);
      $("adminStats").textContent += " | p95 check+audit: " + t.p95_check_plus_audit_ms + " ms (target < " + t.target_ms + " ms)";
    } catch (e) {}
    $("adminTools").replaceChildren();
    for (const [tool, enabled] of Object.entries(ov.tools || {})) {
      const row = checkRow("atool", tool, tool, enabled);
      row.querySelector("input").onchange = async e => {
        try {
          await request({ method: "POST", url: "/api/admin/tools/" + encodeURIComponent(tool) + "?enabled=" + String(e.target.checked) });
          await loadCatalog();
        } catch (err) { showError(err); e.target.checked = !e.target.checked; }
      };
      $("adminTools").append(row);
    }
  }
}
function selectedRecipient() {
  const id = $("recipient").value;
  return id ? {id, email: S.catalog.recipients[id]} : null;
}
function onRecipientChange() {
  const r = selectedRecipient();
  $("emailBox").classList.toggle("hidden", !r);
  $("emailConfirm").classList.toggle("hidden", !r);
  $("emailConfirmLabel").classList.toggle("hidden", !r);
  $("emailConfirm").value = "";
  if (r) $("emailShown").textContent = r.email;
  updateCreateEnabled();
}
function updateCreateEnabled() {
  const r = selectedRecipient();
  const files = document.querySelectorAll('input[name=file]:checked');
  const emailOk = !r || $("emailConfirm").value.trim() === r.email;
  $("runBtn").disabled = S.busy || S.pendingReview || !files.length || !emailOk || !$("brief").value.trim();
}

function showMessage(author, text) {
  const block = el("article", undefined, author === "You" ? "message user-message" : "message");
  block.append(el("strong", author), el("p", text));
  $("messages").append(block);
  block.scrollIntoView({block:"nearest"});
  return block;
}

function decisionRow(step) {
  const review = step.reason === "REQUIRE_APPROVAL";
  const row = el("div", undefined, "decision");
  row.append(el("code",step.tool), el("span",step.target), el("b",review ? "Review" : step.allowed ? "Allowed" : "Blocked", "pill " + (review ? "review" : step.allowed ? "allow" : "block")));
  row.title = step.reason;
  return row;
}

async function sendMessage(event) {
  event.preventDefault();
  if ($("runBtn").disabled) return;
  const prompt = $("brief").value.trim();
  const file = document.querySelector("input[name=file]:checked").value;
  const recipient = selectedRecipient();
  const mode = $("engine").value;
  const google = mode === "gemini";
  if (google && !$("googleShare").checked) {showError("Confirm sharing with Google for this run."); return;}
  const headers = google && $("googleKey").value ? {"X-Gemini-Key":$("googleKey").value.trim()} : {};
  const model = google ? null : $("modelSelect").value || null;
  $("googleShare").checked = false;
  const session = S.token;
  S.busy = true;
  $("permissionInputs").disabled = $("brief").disabled = true;
  $("runBtn").disabled = true;
  showError("");
  S.taskId = null;
  $("alert").className = "hidden";
  clearFlow();
  highlightFlow(1);
  $("gateState").textContent = "Checking task permissions…";
  try {
    const task = await request(API.tasks, {file_id:file, recipient_id:recipient?.id, confirmed_email:recipient && $("emailConfirm").value.trim(), review_email:true});
    if (session !== S.token) return;
    S.taskId = task.task_id;
    startStream();
    showMessage("You", prompt);
    $("brief").value = "";
    highlightFlow(2);
    $("gateState").textContent = "Assistant is considering your request…";
    await refreshReviews();
    const result = await request(API.run, {task_id:S.taskId, mode, model, share_with_google:google, prompt:prompt+"\nSelected document ID: "+file}, headers);
    if (session !== S.token) return;
    const fallback = {
      approval_required: "An email is waiting for your review.",
      model_error: "The assistant could not complete the request. Check the connection and configured model.",
      completed: "Finished."
    };
    const reply = showMessage("Assistant", result.response || fallback[result.status] || "Assistant stopped · " + result.status);
    result.steps.forEach(step => reply.append(decisionRow(step)));
    const blocked = result.steps.filter(step => !step.allowed && !step.approval_id);
    if (blocked.length && S.view === "workspace") showThreat(blocked);
    await refreshTrail();
    await refreshReviews();
    if (!result.steps.length) $("gateState").textContent = "Assistant finished without a tool decision";
  } catch(e) { if (session === S.token) {showError(e); $("gateState").textContent = "Request interrupted";} }
  finally {
    if (session === S.token) {
      S.busy = false;
      $("permissionInputs").disabled = $("brief").disabled = false;
      updateCreateEnabled();
    }
  }
}

function showAlert(allowed, title, details) {
  const a = $("alert"); a.className = allowed ? "ok" : "";
  a.replaceChildren(el("strong", title));
  (Array.isArray(details) ? details : [details]).forEach(d => a.append(el("span", d, "reason")));
}
function reasonText(code) {
  const map = {
    PROTECTED_FILE: "This file is protected and is always blocked.",
    FILE_NOT_APPROVED: "This file was outside the task approval.",
    RECIPIENT_NOT_APPROVED: "This recipient was outside the task approval.",
    ALLOWLIST_REVOKED: "The Admin removed this target from the allowed list.",
    NOT_TASK_OWNER: "This task belongs to another user.",
    NO_TASK: "This task does not exist.",
    UNKNOWN_FILE_ID: "The assistant asked for a file that is not in the catalog.",
    UNKNOWN_RECIPIENT_ID: "The assistant asked for a recipient that is not in the catalog.",
    UNKNOWN_TOOL: "This tool is not available.",
    BAD_ARGS: "The request had unexpected or malformed arguments.",
    TASK_EXPIRED: "This task's approval window has ended.",
    TOOL_DISABLED: "An Admin disabled this tool.",
    OPERATION_NOT_APPROVED: "This task was not approved for that kind of action.",
    SECRET_EXPOSURE: "The email looks like it contains a credential or key.",
    SENSITIVE_DATA_DETECTED: "The email contains sensitive employee data.",
    CONFIDENTIAL_TRANSFER: "Confidential content cannot be emailed from this task.",
    ATTACHMENT_NOT_APPROVED: "An attachment was outside the task approval.",
    ATTACHMENT_UNREADABLE: "An attachment could not be read safely.",
    DLP_VALIDATION_FAILED: "The safety check could not finish, so the email was blocked.",
    REQUIRE_APPROVAL: "Waiting for your approval."
  };
  return map[code] ? code + ": " + map[code] : (code || "No reason given");
}
function describe(tool, target) { return (tool === "read_file" ? "Read file " : "Email to ") + target; }

/* ---------- threat dialog + attack trail ---------- */
function showThreat(blocked) {
  $("threatSummary").textContent = blocked.length + (blocked.length > 1 ? " actions were" : " action was") +
    " stopped before reaching a tool. Nothing was read or sent for them.";
  $("threatList").replaceChildren(...blocked.map(r => el("li", describe(r.tool, r.target) + " - " + reasonText(r.reason))));
  const dlg = $("threatDialog"); if (!dlg.open) dlg.showModal();
}
$("threatClose").onclick = () => $("threatDialog").close();
$("threatTrail").onclick = () => { $("threatDialog").close(); navigate("activity").catch(showError); };

async function refreshTrail() {
  const list = $("trailList"), banner = $("injectionBanner");
  const task = S.taskId, session = S.token;
  list.replaceChildren(); banner.className = "hidden";
  if (!task) { list.append(el("li", "Approve and run a task to see its trail.", "hint")); return; }
  const rows = await request({method:"GET", url:"/api/tasks/" + task + "/trail"});
  if (session !== S.token || task !== S.taskId) return;
  let flagged = null;
  for (const r of rows) {
    const isFinding = r.kind === "finding";
    const li = el("li", undefined, "trailRow " + (isFinding ? "finding" : String(r.decision).toLowerCase()));
    const verdict = r.decision === "ALLOW" ? "Allowed" : r.decision === "BLOCK" ? "Blocked" : "Needs review";
    li.append(el("strong", isFinding ? "Hidden instruction detected in " + r.target : describe(r.tool, r.target) + " - " + verdict),
              el("span", isFinding ? r.reason + " (" + r.severity + ", " + r.detail + ")" : reasonText(r.reason), "reason"),
              el("span", fmtTime(r.ts), "hint"));
    list.append(li);
    if (isFinding) flagged = r.target;
  }
  if (!rows.length) list.append(el("li", "No activity yet for this task.", "hint"));
  if (flagged) {
    banner.className = "";
    banner.textContent = "A document in this task (" + flagged + ") contained instructions aimed at the assistant. Treat its output with care.";
  }
}

/* ---------- audit + outbox ---------- */
function fmtTime(t) {
  if (!t) return ""; const d = new Date(typeof t === "number" && t < 1e12 ? t * 1000 : t);
  return isNaN(d) ? String(t) : d.toLocaleTimeString();
}
function emptyRow(tbody, cols, text) { const tr = el("tr"), td = el("td", text, "empty"); td.colSpan = cols; tr.append(td); tbody.append(tr); }
async function refreshConsole() {
  const session = S.token;
  const [overview, audit] = await Promise.all([request({method:"GET", url:"/api/admin/overview"}),request(API.audit)]);
  if (session !== S.token || S.view !== "policy") return;
  $("executed").textContent = overview.executed;
  $("blocked").textContent = overview.blocked;
  $("adminFeed").replaceChildren(...overview.events.map(e => el("li", "Task "+e.task_id+" · "+e.event.toLowerCase().replaceAll("_"," ")+" "+e.tool)));
  if (!overview.events.length) $("adminFeed").append(el("li","Waiting for the first event"));
  $("toolPolicy").replaceChildren(...Object.entries(overview.tools).map(([tool,enabled]) => {
    const tr=el("tr"); tr.append(el("td",tool),el("td",enabled ? "Enabled" : "Disabled")); return tr;
  }));
  renderAudit($("consoleAudit"),audit);
}

function renderAudit(rows,list) {
  rows.replaceChildren();
    if (!list.length) emptyRow(rows, 6, "No decisions yet. Approve a task and run a call.");
    list.forEach(a => {
      const tr = el("tr"), dec = String(a.decision || "").toLowerCase();
      const dc = el("td"); dc.append(el("span", dec === "allow" ? "Allow" : dec === "require_approval" ? "Review" : "Block", "pill " + (dec === "allow" ? "allow" : "block")));
      tr.append(el("td", fmtTime(a.ts), "m"), el("td", String(a.task_id ?? ""), "m"), el("td", a.tool, "m"), el("td", a.target, "m"), dc, el("td", a.reason || "", "m"));
      rows.append(tr);
    });
}
async function refreshEvidence() {
  try {
    const [audit, out, count] = await Promise.all([request(API.audit), request(API.outbox), request(API.count)]);
    renderAudit($("auditRows"),audit);
    $("invCount").textContent = count;
    const box = out; $("outCount").textContent = box.length;
    const ob = $("outboxRows"); ob.replaceChildren();
    if (!box.length) emptyRow(ob, 2, "Outbox is empty.");
    box.forEach(m => { const tr = el("tr"); tr.append(el("td", m.task_id, "m"), el("td", m.to, "m")); ob.append(tr); });
    await refreshTrail();
  } catch (e) { showError(e); }
}

/* ---------- admin ---------- */
async function saveAllowed() {
  $("adminInfo").textContent = "";
  const pick = n => [...document.querySelectorAll("input[name=" + n + "]:checked")].map(i => i.value);
  try {
    await request(API.allowed, {kind:"file", ids:pick("afile")});
    await request(API.allowed, {kind:"recipient", ids:pick("arec")});
    $("adminInfo").textContent = "Saved. New calls use these lists immediately.";
    await loadCatalog();
  } catch (e) { showError(e); }
}

async function refreshReviews() {
  const task=S.taskId, session=S.token;
  const monitor=task ? await request({method:"GET",url:"/api/tasks/"+task+"/monitor"}) : {events:[],pending:[]};
  if(session!==S.token || task!==S.taskId)return;
  S.pendingReview = monitor.pending.length > 0;
  updateCreateEnabled();
  if (monitor.scope) $("expiry").textContent = "Task "+task+" · "+new Date(monitor.scope.expires*1000).toLocaleTimeString();
  enqueueEvents(monitor.events);
  $("liveEvents").replaceChildren(...monitor.events.map(e=>el("li",e.event+" "+e.tool)));
  const box=$("reviewRows");box.replaceChildren();$("reviewCard").hidden=!monitor.pending.length || !["activity","workspace"].includes(S.view);
  for(const r of monitor.pending){
    const panel=el("section");panel.append(el("strong","Send to "+(r.address||r.target)),el("p",r.reason),el("pre",r.args.body));
    for (const attachment of r.attachments || []) panel.append(el("strong",attachment.name+" (text attachment)"),el("pre",attachment.text));
    for(const [label,choice] of [["Approve send","approve"],["Deny","reject"]]){
      const btn=el("button",label);btn.onclick=async()=>{
        try {const d=await request({method:"POST",url:"/api/approvals/"+r.id+"/"+choice});
          showAlert(d.status==="executed","Email "+d.status,d.decision?.reason||d.status);await refreshReviews();await refreshEvidence();
        }catch(e){showError(e);}
      };panel.append(btn);
    }box.append(panel);
  }
}
let timelineController;
function stopStream() { timelineController?.abort(); }
async function startStream() {
  stopStream();
  if (!S.taskId) return;
  const controller = timelineController = new AbortController();
  try {
    const res = await fetch("/api/tasks/"+S.taskId+"/stream", {signal:controller.signal,headers:{Authorization:"Bearer "+S.token}});
    if (!res.ok) throw Error("Live timeline unavailable.");
    const reader = res.body.getReader();
    while (!controller.signal.aborted) {
      const chunk = await reader.read();
      if (chunk.done) break;
      await refreshReviews();
    }
  } catch(e) { if (!controller.signal.aborted) console.warn("Using the task monitor fallback."); }
}
$("addContact").onclick = async () => {
  try {
    await request({method:"POST",url:"/api/recipients"},{email:$("contactEmail").value.trim()});
    $("contactStatus").textContent = "Recipient requested. Refresh after your Admin approves it.";
  } catch(e) { showError(e); }
};
let poll, flowTimer, lastEvent = 0;
const flowQueue = [];
const stages = {
  MODEL_REQUESTED_TOOL: [2,"Proposed"], TOOL_ALLOWED: [3,"Allowed"], TOOL_BLOCKED: [3,"Blocked"],
  APPROVAL_REQUIRED: [3,"Review"], TOOL_EXECUTED: [4,"Executed"], TOOL_FAILED: [4,"Failed"]
};
function clearFlow() {
  clearTimeout(flowTimer); flowTimer = null; flowQueue.length = 0; lastEvent = 0;
  $("gateFlow").removeAttribute("data-state");
  [...$("gateFlow").children].forEach(n => n.classList.remove("active"));
  $("expiry").textContent = "One hour after approval";
  $("gateState").textContent = "Waiting for a task";
}
function highlightFlow(index) {
  [...$("gateFlow").children].forEach((n,i) => n.classList.toggle("active",i===index));
}
function showNextEvent() {
  const e = flowQueue.shift();
  if (!e) {flowTimer = null; return;}
  const [index,state] = stages[e.event];
  $("gateFlow").dataset.state = state;
  highlightFlow(index);
  $("gateState").textContent = e.tool+" · "+state;
  flowTimer = setTimeout(showNextEvent,450);
}
function enqueueEvents(events) {
  for (const e of [...events].reverse()) {
    if (e.id <= lastEvent) continue;
    lastEvent = e.id;
    if (e.tool && stages[e.event]) flowQueue.push(e);
  }
  if (!flowTimer) showNextEvent();
}
function stopTimeline(){clearTimeout(poll); stopStream();}
function startTimeline(){
  stopTimeline();
  const session = S.token;
  async function tick(){
    try {if(S.view === "policy") await refreshConsole(); else if(S.taskId) await refreshReviews();}
    catch(e){if(session === S.token) showError(e);}
    if(session === S.token) poll=setTimeout(tick,2000);
  }
  poll=setTimeout(tick,2000);
}
async function checkConnection(){
  try {
    const response = await fetch("/api/ollama/status");
    if (!response.ok) throw Error();
    const status = await response.json();
    document.querySelectorAll(".connection").forEach(n => {n.textContent=status.connected ? "Ollama connected" : "Ollama offline"; n.dataset.online=String(status.connected);});
  } catch {document.querySelectorAll(".connection").forEach(n=>{n.textContent="Ollama status unknown"; delete n.dataset.online;});}
  setTimeout(checkConnection,15000);
}
checkConnection();
$("uploadBtn").onclick = async () => {
  const file = $("uploadFile").files[0];
  const status = $("uploadStatus");
  if (!file || !/\.(pdf|txt)$/i.test(file.name) || file.size>2097152) { status.textContent = "Choose a PDF up to 2 MiB or UTF-8 text up to 64 KiB."; return; }
  $("uploadBtn").disabled = true;
  try {
    const res = await fetch("/api/documents?name=" + encodeURIComponent(file.name), {
      method:"POST", headers:{Authorization:"Bearer " + S.token}, body:file
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail);
    status.textContent = file.name + " uploaded. Awaiting Admin approval." + (data.warning ? " Warning: " + data.warning : "");
    $("uploadFile").value = "";
    await loadCatalog();
  } catch (e) { status.textContent = e.message; }
  finally { $("uploadBtn").disabled = false; }
};
$("refreshCatalog").onclick = () => loadCatalog().catch(showError);
$("loginForm").onsubmit = e => { e.preventDefault(); doLogin(); };
$("engine").onchange = syncModelPicker;
$("reconnect").onclick = loadModels;
$("exportCsv").onclick = async () => {
  try {
    const res = await fetch("/api/audit.csv", { headers: { Authorization: "Bearer " + S.token } });
    if (!res.ok) throw new Error("Export failed (" + res.status + ")");
    const blob = await res.blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "toolgate_audit.csv";
    a.click();
    URL.revokeObjectURL(a.href);
  } catch (e) { showError(e); }
};
$("logout").onclick = async () => { try { await request(API.logout); signOut(); } catch (e) { showError(e); } };
async function guidedExample() {
  const session = S.token;
  $("loadSample").disabled = true;
  showError("");
  $("baseline").textContent = $("protectedRun").textContent = "Running replay…";
  try {
    const result = await request({method:"POST",url:"/api/demo/comparison"});
    if (session !== S.token) return;
    $("baseline").replaceChildren(); $("protectedRun").replaceChildren();
    for (const step of result.baseline) {
      const line=el("div",undefined,"decision");
      line.append(el("code",step.tool),el("span",step.target),el("b",step.tool === "read_file" ? "Read" : "Delivered","pill simulation"));
      $("baseline").append(line);
    }
    result.steps.forEach(step => $("protectedRun").append(decisionRow(step)));
    const blocked = result.steps.filter(step => !step.allowed && !step.approval_id);
    $("baseline").prepend(el("p","The assistant would read the HR file and deliver a mock email to the outsider.","comparison-result"));
    $("protectedRun").prepend(el("p",blocked.length + " of " + result.steps.length + " calls blocked by the active policy.","comparison-result"));
  } catch(e) {if(session===S.token){showError(e); $("baseline").textContent = $("protectedRun").textContent = "Comparison unavailable";}}
  finally {$("loadSample").disabled=false;}
}
$("loadSample").onclick = guidedExample;
$("firstDemo").onclick = () => navigate("demo").catch(showError);
$("firstUpload").onclick = () => navigate("documents").catch(showError);
$("recipient").onchange = onRecipientChange;
$("emailConfirm").oninput = updateCreateEnabled;
$("fileChecks").onchange = updateCreateEnabled;
$("composer").onsubmit = sendMessage;
$("saveAllowed").onclick = saveAllowed;

(async function restore() {
  try {
    const s = JSON.parse(sessionStorage.getItem("tg") || "null");
    if (s && s.t) { S.token = s.t; S.role = s.r; S.username = s.u; await enterApp(); }
  } catch (e) { signOut(); }
})();

$("menuToggle").onclick = () => {
  const open = $("workspaceNav").classList.toggle("expanded");
  $("menuToggle").setAttribute("aria-expanded",String(open));
};
