const state = {
  meta: null,
  users: [],
  bugs: [],
  metrics: null,
  activeUserId: null,
  viewMode: "kanban",
  selectedBugId: null,
};

const el = (id) => document.getElementById(id);

function showToast(message, isError = false) {
  const toast = el("toast");
  toast.textContent = message;
  toast.classList.remove("hidden", "error");
  if (isError) toast.classList.add("error");
  clearTimeout(window.__toastTimer);
  window.__toastTimer = setTimeout(() => toast.classList.add("hidden"), 4200);
}

function getActiveUser() {
  return state.users.find((u) => u.id === state.activeUserId) || null;
}

async function apiFetch(url, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (state.activeUserId) {
    headers["X-User-Id"] = state.activeUserId;
  }
  const response = await fetch(url, { ...options, headers });
  const text = await response.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = { detail: text };
  }
  if (!response.ok) {
    const detail =
      typeof data?.detail === "string"
        ? data.detail
        : Array.isArray(data?.detail)
          ? data.detail.map((d) => `${d.loc?.slice(-1)[0]}: ${d.msg}`).join("; ")
          : `Request failed (${response.status})`;
    throw new Error(detail);
  }
  return data;
}

function escapeHtml(value) {
  const str = String(value ?? "");
  return str
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function formatSlaLabel(bug) {
  if (bug.status === "Verified Closed") {
    return bug.is_sla_breached ? "Closed Late" : "Closed in SLA";
  }
  if (bug.is_sla_breached) {
    return `Breached (${Math.abs(bug.sla_hours_delta).toFixed(1)}h over)`;
  }
  return `${bug.sla_hours_delta.toFixed(1)}h left`;
}

function populateSelect(selectEl, items, includeBlankLabel = null) {
  selectEl.innerHTML = "";
  if (includeBlankLabel !== null) {
    const opt = document.createElement("option");
    opt.value = "";
    opt.textContent = includeBlankLabel;
    selectEl.appendChild(opt);
  }
  items.forEach((item) => {
    const opt = document.createElement("option");
    if (typeof item === "string") {
      opt.value = item;
      opt.textContent = item;
    } else {
      opt.value = item.value;
      opt.textContent = item.label;
    }
    selectEl.appendChild(opt);
  });
}

function updateActorBadge() {
  const actor = getActiveUser();
  const badge = el("actorRoleBadge");
  if (!actor) {
    badge.textContent = "No Identity";
    badge.className = "role-badge";
    return;
  }
  badge.textContent = actor.role.replace("_", " ");
  badge.className = `role-badge role-${actor.role}`;
}

async function loadMetaAndUsers() {
  const [meta, users] = await Promise.all([apiFetch("/api/meta"), apiFetch("/api/users")]);
  state.meta = meta;
  state.users = users;

  // Populate actor selector (default to QA Lead for immediate triage visibility)
  const actorOptions = users.map((u) => ({
    value: u.id,
    label: `${u.display_name} [${u.role}]`,
  }));
  populateSelect(el("actorSelect"), actorOptions);
  const defaultActor = users.find((u) => u.role === "qa_lead") || users[0];
  if (defaultActor) {
    state.activeUserId = defaultActor.id;
    el("actorSelect").value = defaultActor.id;
  }
  updateActorBadge();

  // Filters & form selects
  populateSelect(el("filterSeverity"), meta.severities, "All Severities");
  populateSelect(el("filterStatus"), meta.statuses, "All Statuses");
  populateSelect(el("filterModule"), meta.modules, "All Modules");

  populateSelect(el("bugModule"), meta.modules);
  populateSelect(el("bugSeverity"), meta.severities);
  populateSelect(el("bugPriority"), meta.priorities);
  populateSelect(el("triageSeverity"), meta.severities);
  populateSelect(el("triagePriority"), meta.priorities);

  const assignables = users
    .filter((u) => u.role === "developer" || u.role === "qa_lead")
    .map((u) => ({ value: u.id, label: `${u.display_name} (${u.role})` }));
  populateSelect(el("triageAssignee"), assignables, "Auto-route by module");
  populateSelect(el("reassignSelect"), assignables, "Select developer / QA Lead");

  // SLA policy guide
  const slaList = el("slaGuideList");
  slaList.innerHTML = Object.entries(meta.sla_hours_by_severity)
    .map(([sev, hrs]) => `<li><strong>${escapeHtml(sev)}</strong>: ${hrs} hours SLA</li>`)
    .join("");
}

function getFilterQueryString() {
  const params = new URLSearchParams();
  const search = el("filterSearch").value.trim();
  const severity = el("filterSeverity").value;
  const statusVal = el("filterStatus").value;
  const moduleVal = el("filterModule").value;
  const breachedOnly = el("filterBreachedOnly").checked;

  if (search) params.set("search", search);
  if (severity) params.set("severity", severity);
  if (statusVal) params.set("status", statusVal);
  if (moduleVal) params.set("module", moduleVal);
  if (breachedOnly) params.set("sla_breached", "true");
  const qs = params.toString();
  return qs ? `?${qs}` : "";
}

async function refreshBugsAndMetrics() {
  const [bugs, metrics] = await Promise.all([
    apiFetch(`/api/bugs${getFilterQueryString()}`),
    apiFetch("/api/metrics"),
  ]);
  state.bugs = bugs;
  state.metrics = metrics;

  el("kpiQuickTotal").textContent = metrics.total_bugs;
  el("kpiQuickActive").textContent = metrics.active_bugs;
  el("kpiQuickBreached").textContent = metrics.sla_breached_count;

  renderBoard();
  renderMetrics();
}

function renderBoard() {
  renderKanban();
  renderTable();
  if (state.viewMode === "kanban") {
    el("kanbanBoard").classList.remove("hidden");
    el("tableBoard").classList.add("hidden");
  } else {
    el("kanbanBoard").classList.add("hidden");
    el("tableBoard").classList.remove("hidden");
  }
}

function renderKanban() {
  const container = el("kanbanBoard");
  const statuses = state.meta?.statuses || [];
  container.innerHTML = statuses
    .map((statusName) => {
      const colBugs = state.bugs.filter((b) => b.status === statusName);
      const cardsHtml =
        colBugs.length === 0
          ? `<p class="muted small" style="padding: 8px;">No defects</p>`
          : colBugs
              .map(
                (b) => `
          <article class="bug-card" data-bug-id="${b.id}">
            <div class="bug-card-top">
              <span class="bug-key">${escapeHtml(b.bug_key)}</span>
              <span class="severity-badge sev-${escapeHtml(b.severity)}">${escapeHtml(b.severity)}</span>
            </div>
            <h4 class="bug-card-title">${escapeHtml(b.title)}</h4>
            <div class="bug-card-meta">
              <span class="module-chip">${escapeHtml(b.module)}</span>
              <span>${escapeHtml(b.priority)}</span>
              <span class="sla-badge ${b.is_sla_breached ? "sla-breached" : "sla-ok"}">${escapeHtml(formatSlaLabel(b))}</span>
            </div>
            <div class="bug-card-meta" style="margin-top:6px;">
              <span>Owner: ${escapeHtml(b.assignee_name || "Unassigned")}</span>
            </div>
          </article>
        `
              )
              .join("");

      return `
        <div class="kanban-col">
          <div class="kanban-col-header">
            <span>${escapeHtml(statusName)}</span>
            <span class="col-count">${colBugs.length}</span>
          </div>
          <div class="kanban-cards">${cardsHtml}</div>
        </div>
      `;
    })
    .join("");

  container.querySelectorAll(".bug-card").forEach((card) => {
    card.addEventListener("click", () => openBugModal(Number(card.dataset.bugId)));
  });
}

function renderTable() {
  const tbody = el("bugTableBody");
  if (state.bugs.length === 0) {
    tbody.innerHTML = `<tr><td colspan="8" class="muted">No defects match the active filters.</td></tr>`;
    return;
  }
  tbody.innerHTML = state.bugs
    .map(
      (b) => `
      <tr>
        <td><strong class="bug-key">${escapeHtml(b.bug_key)}</strong></td>
        <td>
          <div>${escapeHtml(b.title)}</div>
          <small class="muted">${escapeHtml(b.module)}</small>
        </td>
        <td><span class="severity-badge sev-${escapeHtml(b.severity)}">${escapeHtml(b.severity)}</span></td>
        <td>${escapeHtml(b.priority)}</td>
        <td><span class="status-badge">${escapeHtml(b.status)}</span></td>
        <td>${escapeHtml(b.assignee_name || "Unassigned")}</td>
        <td><span class="sla-badge ${b.is_sla_breached ? "sla-breached" : "sla-ok"}">${escapeHtml(formatSlaLabel(b))}</span></td>
        <td><button class="btn btn-secondary open-bug-btn" data-bug-id="${b.id}">Inspect</button></td>
      </tr>
    `
    )
    .join("");

  tbody.querySelectorAll(".open-bug-btn").forEach((btn) => {
    btn.addEventListener("click", () => openBugModal(Number(btn.dataset.bugId)));
  });
}

function renderBarChart(containerId, countsObj, colorMap = {}) {
  const container = el(containerId);
  const entries = Object.entries(countsObj || {});
  const maxVal = Math.max(1, ...entries.map(([, v]) => v));
  container.innerHTML = entries
    .map(([label, val]) => {
      const pct = Math.round((val / maxVal) * 100);
      const color = colorMap[label] || "#6366f1";
      return `
        <div class="bar-row">
          <span>${escapeHtml(label)}</span>
          <div class="bar-track"><div class="bar-fill" style="width:${pct}%; background:${color};"></div></div>
          <strong>${val}</strong>
        </div>
      `;
    })
    .join("");
}

function renderMetrics() {
  const m = state.metrics;
  if (!m) return;

  const kpis = [
    { label: "Total Defects", value: m.total_bugs },
    { label: "Active Queue", value: m.active_bugs },
    { label: "Verified Closed", value: m.closed_bugs },
    { label: "SLA Compliance", value: `${m.sla_compliance_rate_pct}%` },
    { label: "SLA Breaches", value: m.sla_breached_count },
    { label: "Reopen Rate", value: `${m.reopen_rate_pct}%` },
    {
      label: "Avg Time to Triage",
      value: m.avg_time_to_triage_hours !== null ? `${m.avg_time_to_triage_hours}h` : "N/A",
    },
    {
      label: "Avg Time to Resolve",
      value: m.avg_time_to_resolve_hours !== null ? `${m.avg_time_to_resolve_hours}h` : "N/A",
    },
  ];

  el("metricsKpiGrid").innerHTML = kpis
    .map(
      (k) => `
      <div class="kpi-card">
        <div class="kpi-card-label">${escapeHtml(k.label)}</div>
        <div class="kpi-card-value">${escapeHtml(k.value)}</div>
      </div>
    `
    )
    .join("");

  renderBarChart("severityChart", m.by_severity, {
    Critical: "#ef4444",
    High: "#f59e0b",
    Medium: "#38bdf8",
    Low: "#94a3b8",
  });
  renderBarChart("statusChart", m.by_status, {
    Open: "#f59e0b",
    Triaged: "#38bdf8",
    "In Progress": "#6366f1",
    "Ready for QA": "#a855f7",
    "Verified Closed": "#10b981",
    Reopened: "#ef4444",
  });

  el("densityTableBody").innerHTML = m.module_defect_density
    .map(
      (row) => `
      <tr>
        <td><strong>${escapeHtml(row.module)}</strong></td>
        <td>${row.kloc.toFixed(1)}</td>
        <td>${row.total_bugs}</td>
        <td>${row.active_bugs}</td>
        <td>${row.critical_bugs}</td>
        <td>${row.weighted_defect_score}</td>
        <td><strong>${row.defect_density_per_kloc.toFixed(3)}</strong></td>
        <td>${row.sla_breached_count}</td>
      </tr>
    `
    )
    .join("");
}

async function openBugModal(bugId) {
  try {
    state.selectedBugId = bugId;
    const bug = await apiFetch(`/api/bugs/${bugId}`);
    renderBugModal(bug);
    el("bugModal").classList.remove("hidden");
  } catch (err) {
    showToast(err.message, true);
  }
}

function renderBugModal(bug) {
  const actor = getActiveUser();
  el("modalBugKey").textContent = bug.bug_key;
  el("modalTitle").textContent = bug.title;
  el("modalStatusBadge").textContent = bug.status;

  const sevBadge = el("modalSeverityBadge");
  sevBadge.textContent = bug.severity;
  sevBadge.className = `severity-badge sev-${bug.severity}`;

  const slaBadge = el("modalSlaBadge");
  slaBadge.textContent = formatSlaLabel(bug);
  slaBadge.className = `sla-badge ${bug.is_sla_breached ? "sla-breached" : "sla-ok"}`;

  el("modalModule").textContent = bug.module;
  el("modalPriority").textContent = bug.priority;
  el("modalReporter").textContent = bug.reporter_name;
  el("modalAssignee").textContent = bug.assignee_name || "Unassigned";
  el("modalEnvironment").textContent = bug.environment || "Not specified";
  el("modalReopenCount").textContent = String(bug.reopen_count);
  el("modalSteps").textContent = bug.steps_to_reproduce;
  el("modalExpected").textContent = bug.expected_result;
  el("modalActual").textContent = bug.actual_result;
  el("modalActorRole").textContent = actor ? actor.role : "none";

  // Screenshot metadata
  const shotBox = el("modalScreenshotBox");
  if (bug.screenshot_metadata) {
    const s = bug.screenshot_metadata;
    shotBox.classList.remove("hidden");
    el("modalScreenshotContent").innerHTML = `
      <div><strong>${escapeHtml(s.filename)}</strong> (${escapeHtml(s.mime_type)}, ${s.size_kb} KB)</div>
      <div class="muted small">Dimensions: ${s.width || "?"}x${s.height || "?"} &mdash; ${escapeHtml(s.caption || "No caption")}</div>
    `;
  } else {
    shotBox.classList.add("hidden");
  }

  // Comments
  el("modalCommentCount").textContent = String(bug.comments.length);
  el("modalCommentsList").innerHTML =
    bug.comments.length === 0
      ? `<p class="muted small">No comments yet.</p>`
      : bug.comments
          .map(
            (c) => `
          <div class="comment-item">
            <div><strong>${escapeHtml(c.author_name)}</strong> <small class="muted">(${escapeHtml(c.author_role)})</small></div>
            <div>${escapeHtml(c.body)}</div>
          </div>
        `
          )
          .join("");

  // Workflow Transition Buttons
  const btnWrap = el("transitionButtons");
  const allTargets = state.meta?.allowed_transitions?.[bug.status] || [];
  if (allTargets.length === 0) {
    btnWrap.innerHTML = `<p class="muted small">No outgoing transitions.</p>`;
  } else {
    btnWrap.innerHTML = allTargets
      .map((target) => {
        const allowedForActor = bug.allowed_next_statuses.includes(target);
        const styleClass =
          target === "Verified Closed"
            ? "btn-success"
            : target === "Reopened"
              ? "btn-danger"
              : "btn-primary";
        const hint = allowedForActor ? "" : " (Locked for role)";
        return `<button type="button" class="btn ${styleClass} transition-action-btn" data-target="${escapeHtml(target)}" title="${allowedForActor ? "Execute guarded transition" : "Attempting will trigger 403 RBAC guard"}">${escapeHtml(target)}${hint}</button>`;
      })
      .join("");

    btnWrap.querySelectorAll(".transition-action-btn").forEach((btn) => {
      btn.addEventListener("click", () => handleTransition(bug.id, btn.dataset.target));
    });
  }

  // QA Lead Triage panel visibility
  const triagePanel = el("triagePanel");
  if (actor?.role === "qa_lead" && (bug.status === "Open" || bug.status === "Reopened")) {
    triagePanel.classList.remove("hidden");
    el("triageSeverity").value = bug.severity;
    el("triagePriority").value = bug.priority;
    el("triageAssignee").value = bug.assignee_id || "";
  } else {
    triagePanel.classList.add("hidden");
  }

  // Audit logs
  el("modalAuditList").innerHTML = bug.audit_logs
    .map(
      (log) => `
      <li class="audit-item">
        <strong>${escapeHtml(log.action)}</strong>
        ${log.from_state || log.to_state ? `(${escapeHtml(log.from_state || "New")} &rarr; ${escapeHtml(log.to_state)})` : ""}
        <div>${escapeHtml(log.note || "")}</div>
        <span class="audit-time">${escapeHtml(log.actor_name)} &bull; ${new Date(log.created_at).toLocaleString()}</span>
      </li>
    `
    )
    .join("");
}

async function handleTransition(bugId, targetStatus) {
  try {
    const note = el("transitionNote").value.trim() || null;
    const updated = await apiFetch(`/api/bugs/${bugId}/transition`, {
      method: "POST",
      body: JSON.stringify({ target_status: targetStatus, note }),
    });
    el("transitionNote").value = "";
    renderBugModal(updated);
    await refreshBugsAndMetrics();
    showToast(`Transitioned ${updated.bug_key} to ${updated.status}.`);
  } catch (err) {
    showToast(err.message, true);
  }
}

async function handleTriage() {
  if (!state.selectedBugId) return;
  try {
    const assigneeId = el("triageAssignee").value || null;
    const updated = await apiFetch(`/api/bugs/${state.selectedBugId}/triage`, {
      method: "POST",
      body: JSON.stringify({
        severity: el("triageSeverity").value,
        priority: el("triagePriority").value,
        assignee_id: assigneeId,
        auto_route: assigneeId === null,
        note: el("transitionNote").value.trim() || null,
      }),
    });
    el("transitionNote").value = "";
    renderBugModal(updated);
    await refreshBugsAndMetrics();
    showToast(`Triaged ${updated.bug_key} and routed to ${updated.assignee_name || "queue"}.`);
  } catch (err) {
    showToast(err.message, true);
  }
}

async function handleAssign(autoRoute) {
  if (!state.selectedBugId) return;
  try {
    const assigneeId = el("reassignSelect").value || null;
    const updated = await apiFetch(`/api/bugs/${state.selectedBugId}/assign`, {
      method: "POST",
      body: JSON.stringify({
        assignee_id: autoRoute ? null : assigneeId,
        auto_route: autoRoute,
      }),
    });
    renderBugModal(updated);
    await refreshBugsAndMetrics();
    showToast(`Assigned ${updated.bug_key} to ${updated.assignee_name}.`);
  } catch (err) {
    showToast(err.message, true);
  }
}

async function handleCommentSubmit(e) {
  e.preventDefault();
  if (!state.selectedBugId) return;
  try {
    await apiFetch(`/api/bugs/${state.selectedBugId}/comments`, {
      method: "POST",
      body: JSON.stringify({ body: el("commentInput").value }),
    });
    el("commentInput").value = "";
    const detail = await apiFetch(`/api/bugs/${state.selectedBugId}`);
    renderBugModal(detail);
    showToast("Comment posted.");
  } catch (err) {
    showToast(err.message, true);
  }
}

async function handleSubmitBug(e) {
  e.preventDefault();
  try {
    const filename = el("shotFilename").value.trim();
    const sizeKb = el("shotSizeKb").value;
    let screenshotMetadata = null;
    if (filename) {
      screenshotMetadata = {
        filename,
        mime_type: el("shotMime").value,
        size_kb: Number(sizeKb || 180),
        width: el("shotWidth").value ? Number(el("shotWidth").value) : null,
        height: el("shotHeight").value ? Number(el("shotHeight").value) : null,
        caption: el("shotCaption").value.trim() || null,
      };
    }

    const created = await apiFetch("/api/bugs", {
      method: "POST",
      body: JSON.stringify({
        title: el("bugTitle").value,
        module: el("bugModule").value,
        severity: el("bugSeverity").value,
        priority: el("bugPriority").value,
        environment: el("bugEnvironment").value.trim() || null,
        steps_to_reproduce: el("bugSteps").value,
        expected_result: el("bugExpected").value,
        actual_result: el("bugActual").value,
        screenshot_metadata: screenshotMetadata,
      }),
    });

    el("submitBugForm").reset();
    await refreshBugsAndMetrics();
    switchTab("board");
    showToast(`Submitted ${created.bug_key} (${created.severity}) into Open queue.`);
  } catch (err) {
    showToast(err.message, true);
  }
}

function fillSampleDefect() {
  el("bugTitle").value = "Official transcript PDF fails with HTTP 500 for alumni accounts";
  el("bugModule").value = "Gradebook & Exams";
  el("bugSeverity").value = "High";
  el("bugPriority").value = "P1";
  el("bugEnvironment").value = "Chrome 131 / Windows 11";
  el("bugSteps").value =
    "1. Log in as an alumni student account.\n2. Open Academic Records -> Transcripts.\n3. Click 'Download Official PDF'.";
  el("bugExpected").value = "Signed PDF transcript downloads within 3 seconds.";
  el("bugActual").value = "API returns HTTP 500 NullPointerException on missing active_semester.";
  el("shotFilename").value = "transcript_500_trace.png";
  el("shotMime").value = "image/png";
  el("shotSizeKb").value = "245";
  el("shotWidth").value = "1440";
  el("shotHeight").value = "900";
  el("shotCaption").value = "Network console showing 500 response payload";
}

function switchTab(tabName) {
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === tabName);
  });
  document.querySelectorAll(".tab-panel").forEach((panel) => {
    panel.classList.toggle("active", panel.id === `tab-${tabName}`);
  });
}

function bindEvents() {
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  el("actorSelect").addEventListener("change", async (e) => {
    state.activeUserId = e.target.value;
    updateActorBadge();
    await refreshBugsAndMetrics();
    if (state.selectedBugId && !el("bugModal").classList.contains("hidden")) {
      await openBugModal(state.selectedBugId);
    }
    showToast(`Switched active identity to ${getActiveUser()?.display_name}.`);
  });

  ["filterSearch", "filterSeverity", "filterStatus", "filterModule", "filterBreachedOnly"].forEach(
    (id) => {
      el(id).addEventListener("input", refreshBugsAndMetrics);
      el(id).addEventListener("change", refreshBugsAndMetrics);
    }
  );

  el("resetFiltersBtn").addEventListener("click", () => {
    el("filterSearch").value = "";
    el("filterSeverity").value = "";
    el("filterStatus").value = "";
    el("filterModule").value = "";
    el("filterBreachedOnly").checked = false;
    refreshBugsAndMetrics();
  });

  el("viewKanbanBtn").addEventListener("click", () => {
    state.viewMode = "kanban";
    el("viewKanbanBtn").classList.add("active");
    el("viewTableBtn").classList.remove("active");
    renderBoard();
  });

  el("viewTableBtn").addEventListener("click", () => {
    state.viewMode = "table";
    el("viewTableBtn").classList.add("active");
    el("viewKanbanBtn").classList.remove("active");
    renderBoard();
  });

  el("submitBugForm").addEventListener("submit", handleSubmitBug);
  el("fillSampleBugBtn").addEventListener("click", fillSampleDefect);
  el("refreshMetricsBtn").addEventListener("click", refreshBugsAndMetrics);

  el("closeModalBtn").addEventListener("click", () => el("bugModal").classList.add("hidden"));
  el("bugModal").addEventListener("click", (e) => {
    if (e.target === el("bugModal")) el("bugModal").classList.add("hidden");
  });

  el("submitTriageBtn").addEventListener("click", handleTriage);
  el("manualAssignBtn").addEventListener("click", () => handleAssign(false));
  el("autoRouteBtn").addEventListener("click", () => handleAssign(true));
  el("commentForm").addEventListener("submit", handleCommentSubmit);
}

async function init() {
  bindEvents();
  await loadMetaAndUsers();
  await refreshBugsAndMetrics();
}

init().catch((err) => showToast(`Initialization error: ${err.message}`, true));
