// =====================================================================
// Daylight - frontend
//
// This file is deliberately "thin": it draws what the API returns and
// sends what the user types. It does NOT filter, search, sort, total up,
// build calendar grids or decide reminders. That work lives in the
// FastAPI backend, so there is one source of truth for every number.
//
// If an endpoint fails, the page shows a yellow notice and falls back to
// a simpler behaviour where possible.
// =====================================================================

// Where the API lives. Served by the API itself (Docker, or SERVE_FRONTEND=1)
// the page uses its own origin. Opened from the separate dev server on :5500
// (or as a file) it talks to http://127.0.0.1:8000. To use another port, open:
//   http://127.0.0.1:5500/?api=http://127.0.0.1:8001
const API_BASE_URL =
    new URLSearchParams(location.search).get("api") ||
    (location.port === "5500" || location.protocol === "file:"
        ? "http://127.0.0.1:8000"
        : location.origin);
const $ = id => document.getElementById(id);

const state = {
    tasks: [],
    view: "today",
    plannerView: "list",
    weekOffset: 0,
    monthOffset: 0,
    selectedDate: "",
    status: "all",
    priority: "all",
    q: ""
};

let editingTaskId = null;
let editingTask = null;
let refreshToken = 0;


// ---------------------------------------------------------------------
// Small helpers (formatting only - no business rules)
// ---------------------------------------------------------------------
const pad = n => String(n).padStart(2, "0");

function localDateString(date = new Date()) {
    return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

function parseLocalDate(dateString) {
    const [year, month, day] = dateString.split("-").map(Number);
    return new Date(year, month - 1, day);
}

function addDays(dateString, days) {
    const date = parseLocalDate(dateString);
    date.setDate(date.getDate() + days);
    return localDateString(date);
}

function localDateTimeString(date = new Date()) {
    return `${localDateString(date)}T${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
}

function escapeHtml(value) {
    return String(value ?? "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#039;");
}

function formatTime(time) {
    const [hour, minute] = time.split(":").map(Number);
    const suffix = hour >= 12 ? "PM" : "AM";
    return `${hour % 12 || 12}:${pad(minute)} ${suffix}`;
}

function formatDuration(minutes) {
    const total = Math.round(minutes);
    return `${Math.floor(total / 60)}h ${pad(total % 60)}m`;
}

function formatShortDate(dateString) {
    return parseLocalDate(dateString).toLocaleDateString("en-IE", {
        day: "numeric",
        month: "short"
    });
}

function formatTaskDateHeading(dateString) {
    const taskDate = parseLocalDate(dateString);
    const today = parseLocalDate(localDateString());
    const diff = Math.round((taskDate - today) / 86400000);
    const label = taskDate.toLocaleDateString("en-IE", {
        weekday: "short", day: "numeric", month: "short"
    });

    if (diff === 1) return `Tomorrow · ${label}`;
    if (diff > 1 && diff < 7) return `In ${diff} days · ${label}`;
    if (diff === 7) return `Next week · ${label}`;

    return taskDate.toLocaleDateString("en-IE", {
        weekday: "long", day: "numeric", month: "long", year: "numeric"
    });
}

function groupByDate(tasks) {
    // Presentation only: the list is already sorted by the API.
    const groups = new Map();
    tasks.forEach(task => {
        if (!groups.has(task.task_date)) groups.set(task.task_date, []);
        groups.get(task.task_date).push(task);
    });
    return groups;
}


// ---------------------------------------------------------------------
// API helper
// ---------------------------------------------------------------------
const BROWSER_TIMEZONE = (() => {
    try { return Intl.DateTimeFormat().resolvedOptions().timeZone || ""; }
    catch (_) { return ""; }
})();

async function api(path, { method = "GET", body } = {}) {
    try {
        const response = await fetch(API_BASE_URL + path, {
            method,
            // The browser's own time zone, so the server's "today" is yours.
            headers: {
                "X-Timezone": BROWSER_TIMEZONE,
                ...(body ? { "Content-Type": "application/json" } : {})
            },
            body: body ? JSON.stringify(body) : undefined
        });

        let data = null;
        try { data = await response.json(); } catch (_) { /* not JSON */ }

        return { ok: response.ok, status: response.status, data };
    } catch (error) {
        return { ok: false, status: 0, data: null, networkError: true };
    }
}

function errorMessage(result, fallback = "Something went wrong") {
    if (result.networkError) {
        return "Cannot reach the backend. Is uvicorn running on port 8000?";
    }

    const detail = result.data?.detail;

    if (Array.isArray(detail)) return detail.map(item => item.msg).join(", ");
    if (typeof detail === "string") return detail;
    if (detail?.message) return detail.message;

    return `${fallback} (HTTP ${result.status})`;
}

function query(params) {
    const search = new URLSearchParams();

    Object.entries(params).forEach(([key, value]) => {
        if (value !== null && value !== undefined && value !== "") {
            search.set(key, value);
        }
    });

    const text = search.toString();
    return text ? `?${text}` : "";
}

function errorBanner(title, result, extra = "") {
    return `
        <div class="notice-banner">
            <strong>⚠️ ${escapeHtml(title)}</strong>
            <p>${escapeHtml(errorMessage(result))}</p>
            ${extra ? `<p>${extra}</p>` : ""}
        </div>
    `;
}

function store(key, value) {
    try {
        if (value === undefined) return localStorage.getItem(key);
        if (value === null) localStorage.removeItem(key);
        else localStorage.setItem(key, value);
    } catch (_) { /* storage unavailable */ }
    return null;
}

function toast(message) {
    const element = document.createElement("div");
    element.className = "toast";
    element.textContent = message;
    $("toast-container").appendChild(element);
    setTimeout(() => element.remove(), 8000);
}


// ---------------------------------------------------------------------
// Loading data for the current view
// ---------------------------------------------------------------------
async function refresh() {
    if (state.view === "notes") return;

    const token = ++refreshToken;
    const today = localDateString();
    const banners = [];

    let range = { from: null, to: null };
    let calendar = null;

    // 1) Work out which dates the current view covers.
    //    Weekly / monthly ranges come from the backend.
    if (state.view === "today") {
        range = { from: today, to: today };
    } else if (state.view === "upcoming") {
        range = { from: addDays(today, 1), to: null };
    } else if (state.view === "weekly") {
        const result = await api(
            "/calendar/week" + query({ date: addDays(today, state.weekOffset * 7) })
        );

        if (token !== refreshToken) return;

        if (!result.ok || !Array.isArray(result.data?.days)) {
            return showViewProblem(
                errorBanner("GET /calendar/week failed", result)
            );
        }

        calendar = result.data;
        range = { from: calendar.start_date, to: calendar.end_date };
    } else if (state.view === "monthly") {
        const target = new Date(
            new Date().getFullYear(),
            new Date().getMonth() + state.monthOffset,
            1
        );

        const result = await api("/calendar/month" + query({
            year: target.getFullYear(),
            month: target.getMonth() + 1
        }));

        if (token !== refreshToken) return;

        if (!result.ok || !Array.isArray(result.data?.days)) {
            return showViewProblem(
                errorBanner("GET /calendar/month failed", result)
            );
        }

        calendar = result.data;
        range = { from: calendar.month_start, to: calendar.month_end };
    }

    if (state.selectedDate) {
        range = { from: state.selectedDate, to: state.selectedDate };
    }

    // 2) The task list. Falls back to "all tasks" if search fails.
    const searchResult = await api("/tasks/search" + query({
        date_from: range.from,
        date_to: range.to,
        status: state.status === "all" ? null : state.status,
        priority: state.priority === "all" ? null : state.priority,
        q: state.q,
        limit: 500
    }));

    let tasks;

    if (searchResult.ok && Array.isArray(searchResult.data)) {
        tasks = searchResult.data;
    } else {
        const everything = await api("/tasks/");
        tasks = everything.ok ? everything.data : [];

        banners.push(errorBanner("GET /tasks/search failed",
            searchResult,
            "Showing <strong>every</strong> task, unfiltered, so the app stays usable."
        ));
    }

    // 3) Summary numbers
    const statsResult = await api("/tasks/stats" + query({
        date_from: range.from,
        date_to: range.to
    }));

    if (token !== refreshToken) return;

    state.tasks = tasks;

    const statsOk = statsResult.ok && typeof statsResult.data?.total_tasks === "number";
    $("stats-banner").innerHTML = statsOk
        ? ""
        : errorBanner("GET /tasks/stats failed", statsResult);

    $("list-banner").innerHTML = banners.join("");

    renderChrome(calendar);
    renderSummary(statsOk ? statsResult.data : null);
    renderBody(calendar);
}

function showViewProblem(bannerHtml) {
    state.tasks = [];
    $("list-banner").innerHTML = bannerHtml;
    $("task-list").innerHTML = "";
    $("stats-banner").innerHTML = "";
    renderChrome(null);
    renderSummary(null);
}


// ---------------------------------------------------------------------
// Rendering
// ---------------------------------------------------------------------
function renderChrome(calendar) {
    const headings = {
        today: ["Today’s plan", "Keep your day intentional and balanced."],
        upcoming: ["Upcoming tasks", "See what’s coming up and plan ahead."],
        all: ["All tasks", "Your complete task schedule."],
        weekly: ["Weekly overview", "Plan and track your week at a glance."],
        monthly: ["Monthly overview", "See your schedule and plan the month ahead."]
    };

    const [title, subtitle] = headings[state.view] || headings.today;
    $("planner-title").textContent = title;
    $("planner-subtitle").textContent = subtitle;

    const isWeekly = state.view === "weekly";
    const isMonthly = state.view === "monthly";

    $("week-navigation").hidden = !isWeekly;
    $("month-navigation").hidden = !isMonthly;
    $("date-filter-wrapper").hidden = state.view !== "all";

    if (isWeekly && calendar) {
        $("week-range").textContent =
            `${formatShortDate(calendar.start_date)} – ` +
            parseLocalDate(calendar.end_date).toLocaleDateString("en-IE", {
                day: "numeric", month: "short", year: "numeric"
            });
    }

    if (isMonthly && calendar) {
        $("month-range").textContent = new Date(calendar.year, calendar.month - 1, 1)
            .toLocaleDateString("en-IE", { month: "long", year: "numeric" });
    }

    $("clear-filters").hidden =
        state.selectedDate === "" &&
        state.status === "all" &&
        state.priority === "all";
}

function renderSummary(stats) {
    const labels = {
        today: ["Daily progress", "Planned focus", "Time set aside for today"],
        upcoming: ["Upcoming progress", "Planned focus", "Time scheduled for upcoming tasks"],
        all: ["Overall progress", "Total planned time", "Time scheduled across all tasks"],
        weekly: ["Weekly progress", "Weekly focus", "Time scheduled this week"],
        monthly: ["Monthly progress", "Monthly focus", "Time scheduled this month"]
    };

    const [progressLabel, focusLabel, focusNote] = labels[state.view] || labels.today;
    const cardLabels = document.querySelectorAll(".overview-card .card-label");

    cardLabels[0].textContent = progressLabel;
    cardLabels[1].textContent = focusLabel;
    cardLabels[2].textContent = "Tasks remaining";
    document.querySelectorAll(".overview-card .card-footnote")[0].textContent = focusNote;

    const percentage = stats ? Math.round(stats.completion_percentage) : 0;

    $("total-count").textContent = stats ? stats.total_tasks : "–";
    $("completed-count").textContent = stats ? stats.completed_tasks : "–";
    $("remaining-count").textContent = stats ? stats.remaining_tasks : "–";
    $("progress-percent").textContent = stats ? `${percentage}%` : "–";
    $("planned-time").textContent = stats ? formatDuration(stats.planned_minutes) : "–";

    const count = stats ? stats.total_tasks : state.tasks.length;
    $("task-count").textContent = `${count} ${count === 1 ? "task" : "tasks"}`;

    const circumference = 2 * Math.PI * 31;
    const ring = $("progress-ring");
    ring.style.strokeDasharray = circumference;
    ring.style.strokeDashoffset = circumference - (percentage / 100) * circumference;
}

function renderBody(calendar) {
    const list = $("task-list");

    if (state.view === "monthly" && calendar) {
        list.innerHTML = renderMonthGrid(calendar);
        return;
    }

    const header = state.view === "weekly" && calendar ? renderWeekCards(calendar) : "";

    if (state.plannerView === "timeline") {
        list.innerHTML = header + renderTimeline(state.tasks);
        return;
    }

    if (state.view === "upcoming" && state.tasks.length) {
        list.innerHTML = [...groupByDate(state.tasks)].map(([date, tasks]) => `
            <section class="task-date-group">
                <h3 class="task-date-heading">${escapeHtml(formatTaskDateHeading(date))}</h3>
                <div class="task-date-group-list">
                    ${tasks.map(renderTaskRow).join("")}
                </div>
            </section>
        `).join("");
        return;
    }

    list.innerHTML = header + (state.tasks.length
        ? state.tasks.map(renderTaskRow).join("")
        : `<div class="empty-state"><p>No tasks to show for this view.</p></div>`);
}

function renderWeekCards(calendar) {
    const today = localDateString();

    return `
        <div class="weekly-overview">
            ${calendar.days.map(day => {
                const date = parseLocalDate(day.date);
                return `
                    <button type="button"
                        class="weekly-day-card ${day.date === today ? "today" : ""}"
                        data-day-date="${escapeHtml(day.date)}">
                        <span class="weekly-day-name">
                            ${date.toLocaleDateString("en-IE", { weekday: "short" })}
                        </span>
                        <strong>${escapeHtml(formatShortDate(day.date))}</strong>
                        <span>${day.task_count} tasks</span>
                        <span>${formatDuration(day.planned_minutes)} planned</span>
                    </button>
                `;
            }).join("")}
        </div>
    `;
}

function renderMonthGrid(calendar) {
    const today = localDateString();
    const weekdays = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

    return `
        <div class="monthly-calendar">
            <div class="monthly-weekdays">
                ${weekdays.map(name => `<span>${name}</span>`).join("")}
            </div>
            <div class="monthly-grid">
                ${calendar.days.map(day => `
                    <button type="button"
                        class="monthly-day ${day.in_current_month ? "" : "outside-month"} ${day.date === today ? "today" : ""}"
                        data-day-date="${escapeHtml(day.date)}">
                        <span class="monthly-day-number">${Number(day.date.slice(-2))}</span>
                        <span class="monthly-task-count">
                            ${day.task_count ? `${day.task_count} ${day.task_count === 1 ? "task" : "tasks"}` : ""}
                        </span>
                        <span class="monthly-task-list">
                            ${day.tasks.map(task => `
                                <span class="monthly-task ${escapeHtml(task.status)}">
                                    ${escapeHtml(formatTime(task.start_time))} ${escapeHtml(task.name)}
                                </span>
                            `).join("")}
                            ${day.more_count > 0
                                ? `<span class="monthly-more">+${day.more_count} more</span>`
                                : ""}
                        </span>
                    </button>
                `).join("")}
            </div>
        </div>
    `;
}

function renderTimeline(tasks) {
    if (!tasks.length) {
        return `<div class="empty-state"><p>No tasks to show for this view.</p></div>`;
    }

    return `
        <div class="timeline">
            ${[...groupByDate(tasks)].map(([date, dayTasks]) => `
                <section class="timeline-date-group">
                    <h3 class="timeline-date-heading">${escapeHtml(formatTaskDateHeading(date))}</h3>
                    <div class="timeline-day-items">
                        ${dayTasks.map(task => `
                            <div class="timeline-item ${escapeHtml(task.status)}">
                                <div class="timeline-time">
                                    <span>${formatTime(task.start_time)}</span>
                                    <span>${formatTime(task.end_time)}</span>
                                </div>
                                <div class="timeline-line">
                                    <span class="timeline-dot ${escapeHtml(task.status)}"></span>
                                </div>
                                <div class="timeline-card ${escapeHtml(task.status)}">
                                    <div class="timeline-card-header">
                                        <strong class="timeline-task-name">${escapeHtml(task.name)}</strong>
                                        <span class="task-status ${escapeHtml(task.status)}">
                                            ${escapeHtml(task.status.replace("_", " "))}
                                        </span>
                                    </div>
                                    <div class="timeline-card-meta">
                                        <span>${formatDuration(task.planned_duration_minutes)} planned</span>
                                    </div>
                                </div>
                            </div>
                        `).join("")}
                    </div>
                </section>
            `).join("")}
        </div>
    `;
}

function renderTaskRow(task) {
    const priority = task.priority || "medium";
    const diff = task.time_difference_minutes;

    const tracking =
        task.status === "completed" && task.actual_duration_minutes != null
            ? `<div class="task-meta task-time-tracking">
                   <span>Actual: ${formatDuration(task.actual_duration_minutes)}</span>
                   <span>·</span>
                   <span>${
                       diff > 0 ? `${formatDuration(diff)} under`
                       : diff < 0 ? `${formatDuration(Math.abs(diff))} over`
                       : "On time"
                   }</span>
               </div>`
            : "";

    const mainButton =
        task.status === "pending"
            ? `<button class="task-action-button" data-action="start" data-task-id="${Number(task.id)}">Start</button>`
            : task.status === "in_progress"
                ? `<button class="task-action-button" data-action="finish" data-task-id="${Number(task.id)}">Finish</button>`
                : "";

    const secondButton =
        task.status === "completed"
            ? `<button class="task-action-button" data-action="details" data-task-id="${Number(task.id)}">Details</button>`
            : `<button class="task-action-button" data-action="edit" data-task-id="${Number(task.id)}">Edit</button>`;

    return `
        <div class="task-row ${task.status === "completed" ? "completed" : ""}">
            <div class="task-time">
                ${formatTime(task.start_time)}<br>
                <span style="color:#c0c3bb">${formatTime(task.end_time)}</span>
            </div>

            <button class="task-check" data-task-id="${Number(task.id)}" aria-label="Task"></button>

            <div>
                <p class="task-name">${escapeHtml(task.name)}</p>
                ${task.notes ? `<p class="task-notes-preview">${escapeHtml(task.notes)}</p>` : ""}
                <span class="priority-badge priority-${escapeHtml(priority)}">
                    ${escapeHtml(priority.charAt(0).toUpperCase() + priority.slice(1))} priority
                </span>
                <div class="task-meta">
                    <span>${formatDuration(task.planned_duration_minutes)} planned</span>
                    ${task.recurrence_id ? `<span>·</span><span>↻ repeats</span>` : ""}
                </div>
                ${tracking}
            </div>

            <div class="task-actions">
                <span class="task-status ${escapeHtml(task.status)}">
                    ${escapeHtml(task.status.replace("_", " "))}
                </span>
                ${mainButton}
                ${secondButton}
                ${task.recurrence_id && task.status === "pending"
                    ? `<button class="task-action-button delete-button" data-action="cancel-series" data-task-id="${Number(task.id)}">Cancel series</button>`
                    : ""}
                <button class="task-action-button delete-button" data-action="delete" data-task-id="${Number(task.id)}">Delete</button>
            </div>
        </div>
    `;
}


// ---------------------------------------------------------------------
// Navigation / pages
// ---------------------------------------------------------------------
function setView(view, { keepDate = false } = {}) {
    state.view = view;

    document.querySelectorAll(".nav-item").forEach(item => {
        item.classList.toggle("active", item.dataset.view === view);
    });

    if (!keepDate) {
        state.selectedDate = "";
        $("filter-date").value = "";
    }

    const isNotes = view === "notes";
    const isToday = view === "today";
    const isPlanner = !isNotes;

    const show = (id, visible, display = "") => {
        const element = $(id);
        if (element) element.style.display = visible ? display : "none";
    };

    show("dashboard-heading", isPlanner);
    show("overview-grid", isPlanner);
    show("stats-banner", isPlanner);
    show("planner-section", isPlanner);
    show("personal-panels", isToday);
    show("quote-card", isToday);
    show("workspace-notes-page", isNotes, "block");

    $("breadcrumb-view").textContent =
        document.querySelector(`.nav-item[data-view="${view}"]`)?.textContent.trim() || "";

    if (isNotes) loadNotes();
    else refresh();
}

document.querySelectorAll(".nav-item[data-view]").forEach(item => {
    item.addEventListener("click", event => {
        event.preventDefault();
        setView(item.dataset.view);
        loadDailyPlan();
    });
});

document.querySelectorAll("[data-planner-view]").forEach(button => {
    button.addEventListener("click", () => {
        state.plannerView = button.dataset.plannerView;

        document.querySelectorAll("[data-planner-view]").forEach(other => {
            other.classList.toggle("active", other === button);
        });

        refresh();
    });
});

function changeOffset(key, delta) {
    state[key] += delta;
    state.selectedDate = "";
    $("filter-date").value = "";
    refresh();
}

$("previous-week").addEventListener("click", () => changeOffset("weekOffset", -1));
$("next-week").addEventListener("click", () => changeOffset("weekOffset", 1));
$("previous-month").addEventListener("click", () => changeOffset("monthOffset", -1));
$("next-month").addEventListener("click", () => changeOffset("monthOffset", 1));

// Clicking a day in the week / month view jumps to that day in "All tasks".
$("task-list").addEventListener("click", event => {
    const card = event.target.closest("[data-day-date]");
    if (!card) return;

    state.selectedDate = card.dataset.dayDate;
    $("filter-date").value = state.selectedDate;
    setView("all", { keepDate: true });
    loadDailyPlan();
});


// ---------------------------------------------------------------------
// Filters (they only change `state`; the backend does the filtering)
// ---------------------------------------------------------------------
let searchTimer = null;

$("task-search").addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
        state.q = $("task-search").value.trim();
        refresh();
    }, 250);
});

$("filter-date").addEventListener("change", event => {
    state.selectedDate = event.target.value;
    refresh();
    loadDailyPlan();
});

$("filter-status").addEventListener("change", event => {
    state.status = event.target.value;
    refresh();
});

$("priority-filter").addEventListener("change", event => {
    state.priority = event.target.value;
    refresh();
});

$("clear-filters").addEventListener("click", () => {
    state.selectedDate = "";
    state.status = "all";
    state.priority = "all";
    $("filter-date").value = "";
    $("filter-status").value = "all";
    $("priority-filter").value = "all";
    refresh();
    loadDailyPlan();
});


// ---------------------------------------------------------------------
// Theme + notification permission
// ---------------------------------------------------------------------
function applyTheme(theme) {
    document.body.classList.toggle("dark-theme", theme === "dark");
    $("theme-icon").textContent = theme === "dark" ? "☀" : "☾";
    store("daylight-theme", theme);
}

applyTheme(store("daylight-theme") || "light");

$("theme-toggle").addEventListener("click", () => {
    applyTheme(document.body.classList.contains("dark-theme") ? "light" : "dark");
});

if ("Notification" in window) {
    $("notifications-button").addEventListener("click", async () => {
        if (Notification.permission === "granted") {
            toast("Browser notifications are already enabled.");
        } else if (Notification.permission === "denied") {
            toast("Notifications are blocked in your browser settings.");
        } else {
            const permission = await Notification.requestPermission();
            toast(permission === "granted"
                ? "Notifications enabled."
                : "Notification permission was not granted.");
        }
    });
}

function setTodayDate() {
    $("today-date").textContent = new Date().toLocaleDateString("en-IE", {
        weekday: "long", day: "numeric", month: "long", year: "numeric"
    }).toUpperCase();
}


// ---------------------------------------------------------------------
// Task modal + form
// ---------------------------------------------------------------------
const taskModal = $("task-modal");
const taskForm = $("task-form");
const formError = $("form-error");

function openModal(modal) {
    modal.classList.remove("hidden");
    modal.classList.add("active");
}

function closeModal(modal) {
    modal.classList.remove("active");
    modal.classList.add("hidden");
}

function openTaskModal(task = null) {
    editingTaskId = task ? task.id : null;
    editingTask = task;
    resetRecurrenceSettings();

    $("series-apply").checked = false;
    $("series-apply-group").hidden =
        !(task && task.recurrence_id && task.status === "pending");

    $("recurrence-section").hidden = Boolean(task);
    $("modal-title").textContent = task ? "Edit Task" : "Add a New Task";
    taskForm.querySelector('button[type="submit"]').textContent =
        task ? "Save Changes" : "Add Task";

    $("task-name").value = task ? task.name : "";
    $("task-priority").value = task?.priority || "medium";
    $("task-notes").value = task?.notes || "";
    $("task-reminder").value =
        task?.reminder_minutes != null ? String(task.reminder_minutes) : "none";

    if (task) {
        $("task-date").value = task.task_date;
        $("task-start").value = task.start_time.slice(0, 5);
        $("task-end").value = task.end_time.slice(0, 5);
    } else {
        // Convenience defaults: today, next half hour, one hour long.
        const now = new Date();
        const start = (Math.ceil((now.getHours() * 60 + now.getMinutes()) / 30) * 30) % 1440;
        const end = (start + 60) % 1440;
        const clock = minutes => `${pad(Math.floor(minutes / 60))}:${pad(minutes % 60)}`;

        $("task-date").value = localDateString();
        $("task-start").value = clock(start);
        $("task-end").value = clock(end);
    }

    openModal(taskModal);
    scheduleRecurrencePreview();
}

function closeTaskModal() {
    closeModal(taskModal);
    taskForm.reset();
    formError.textContent = "";
    editingTaskId = null;
    editingTask = null;
}

$("add-task-button").addEventListener("click", () => openTaskModal());
$("add-task-inline").addEventListener("click", () => openTaskModal());
$("close-modal").addEventListener("click", closeTaskModal);
$("cancel-modal").addEventListener("click", closeTaskModal);
taskModal.addEventListener("click", event => {
    if (event.target === taskModal) closeTaskModal();
});


// ---- Recurrence controls (UI only; the backend generates the dates) -----
const recurrenceFrequency = $("recurrence-frequency");
const recurrenceEndType = $("recurrence-end-type");
const recurrenceEndDate = $("recurrence-end-date");
const recurrenceCount = $("recurrence-count");
const recurrencePreview = $("recurrence-preview");

function getSelectedRecurrenceDays() {
    return Array.from(document.querySelectorAll(".weekday-picker input:checked"))
        .map(input => Number(input.value));
}

function updateRecurrenceVisibility() {
    const frequency = recurrenceFrequency.value;
    const isRecurring = frequency !== "none";
    const endType = recurrenceEndType.value;

    $("recurrence-custom-options").hidden = frequency !== "custom";
    $("recurrence-end-options").hidden = !isRecurring;
    $("recurrence-end-date-group").hidden = endType !== "date";
    $("recurrence-count-group").hidden = endType !== "count";

    scheduleRecurrencePreview();
}

function resetRecurrenceSettings() {
    recurrenceFrequency.value = "none";
    recurrenceEndType.value = "date";
    recurrenceEndDate.value = "";
    recurrenceCount.value = "5";
    document.querySelectorAll(".weekday-picker input").forEach(input => {
        input.checked = false;
    });
    updateRecurrenceVisibility();
}

function buildRecurrenceData() {
    const frequency = recurrenceFrequency.value;
    const endType = recurrenceEndType.value;

    return {
        recurrence_frequency: frequency,
        recurrence_interval: 1,
        recurrence_days: frequency === "custom" ? getSelectedRecurrenceDays() : null,
        recurrence_end_date: endType === "date" ? (recurrenceEndDate.value || null) : null,
        recurrence_count: endType === "count" ? Number(recurrenceCount.value) || null : null
    };
}

function buildTaskData() {
    const reminder = $("task-reminder").value;

    return {
        name: $("task-name").value.trim(),
        task_date: $("task-date").value,
        start_time: `${$("task-start").value}:00`,
        end_time: `${$("task-end").value}:00`,
        priority: $("task-priority").value,
        notes: $("task-notes").value.trim(),
        reminder_minutes: reminder === "none" ? null : Number(reminder)
    };
}

// Ask the backend what the series would look like.
let previewTimer = null;
let previewToken = 0;

function scheduleRecurrencePreview() {
    clearTimeout(previewTimer);
    previewTimer = setTimeout(updateRecurrencePreview, 300);
}

async function updateRecurrencePreview() {
    if (recurrenceFrequency.value === "none") {
        recurrencePreview.hidden = true;
        return;
    }

    const token = ++previewToken;
    const data = buildRecurrenceData();
    const incomplete =
        !$("task-date").value ||
        (data.recurrence_frequency === "custom" && !data.recurrence_days.length) ||
        (recurrenceEndType.value === "date" && !data.recurrence_end_date) ||
        (recurrenceEndType.value === "count" && !data.recurrence_count);

    recurrencePreview.hidden = false;

    if (incomplete) {
        recurrencePreview.textContent = "Choose the repeat options to see a preview.";
        return;
    }

    const result = await api("/tasks/recurring/preview", {
        method: "POST",
        body: { ...buildTaskData(), ...data }
    });

    if (token !== previewToken) return;

    if (result.ok && Array.isArray(result.data?.occurrences)) {
        const { total, conflict_count, occurrences } = result.data;
        const shown = occurrences.slice(0, 8);

        recurrencePreview.innerHTML = `
            <strong>${total} occurrence${total === 1 ? "" : "s"}</strong>
            ${conflict_count ? ` · <span class="has-conflict">${conflict_count} conflict${conflict_count === 1 ? "" : "s"}</span>` : ""}
            <ul>
                ${shown.map(item => `
                    <li class="${item.has_conflict ? "has-conflict" : ""}">
                        ${escapeHtml(formatTaskDateHeading(item.date))}
                        ${item.has_conflict
                            ? ` – clashes with ${escapeHtml(item.conflicts.map(c => c.task_name).join(", "))}`
                            : ""}
                    </li>
                `).join("")}
                ${occurrences.length > shown.length ? `<li>… and ${occurrences.length - shown.length} more</li>` : ""}
            </ul>
        `;
    } else if (result.status >= 400 && result.status < 500) {
        recurrencePreview.textContent = errorMessage(result);
    } else {
        recurrencePreview.textContent =
            `⚠️ Preview failed: ${errorMessage(result)}`;
    }
}

recurrenceFrequency.addEventListener("change", updateRecurrenceVisibility);
recurrenceEndType.addEventListener("change", updateRecurrenceVisibility);
[recurrenceEndDate, recurrenceCount, $("task-date"), $("task-start"), $("task-end")]
    .forEach(input => input.addEventListener("change", scheduleRecurrencePreview));
recurrenceCount.addEventListener("input", scheduleRecurrencePreview);
document.querySelectorAll(".weekday-picker input").forEach(input => {
    input.addEventListener("change", scheduleRecurrencePreview);
});


// ---- Conflict modal (ordinary tasks) --------------------------------------
function showConflictModal(conflicts) {
    return new Promise(resolve => {
        const modal = $("conflict-modal");
        const list = $("conflict-list");

        list.innerHTML = "";
        conflicts.forEach(conflict => {
            const item = document.createElement("div");
            item.className = "conflict-item";

            const name = document.createElement("p");
            name.className = "conflict-item-name";
            name.textContent = conflict.task_name;

            const time = document.createElement("p");
            time.className = "conflict-item-time";
            time.textContent =
                `${conflict.task_date} · ${formatTime(conflict.start_time)} – ${formatTime(conflict.end_time)}`;

            item.append(name, time);
            list.appendChild(item);
        });

        openModal(modal);

        const finish = choice => {
            closeModal(modal);
            $("conflict-cancel").removeEventListener("click", onCancel);
            $("conflict-continue").removeEventListener("click", onContinue);
            modal.removeEventListener("click", onBackdrop);
            resolve(choice);
        };
        const onCancel = () => finish(false);
        const onContinue = () => finish(true);
        const onBackdrop = event => { if (event.target === modal) finish(false); };

        $("conflict-cancel").addEventListener("click", onCancel);
        $("conflict-continue").addEventListener("click", onContinue);
        modal.addEventListener("click", onBackdrop);
    });
}

function recurringConflictPrompt(detail) {
    const lines = Object.entries(detail.conflicts_by_date || {}).map(([date, conflicts]) =>
        `${formatTaskDateHeading(date)}\n` +
        conflicts.map(c => `• ${c.task_name} (${c.start_time.slice(0, 5)}–${c.end_time.slice(0, 5)})`).join("\n")
    ).join("\n\n");

    return prompt(
        `Some dates in your recurring schedule have conflicts:\n\n${lines}\n\n` +
        `${(detail.available_dates || []).length} occurrence(s) have no conflicts.\n\n` +
        `1 - Schedule ALL occurrences anyway\n2 - Skip conflicting dates\n3 - Cancel`
    );
}

taskForm.addEventListener("submit", async event => {
    event.preventDefault();
    formError.textContent = "";

    // No validation here on purpose: the backend is the authority and its
    // error messages are shown below.
    const isRecurring = recurrenceFrequency.value !== "none";
    const isEditing = editingTaskId !== null;
    const taskData = buildTaskData();
    const recurrenceData = isRecurring ? buildRecurrenceData() : {};

    // Edit "this and the following" tasks of a repeating series.
    if (isEditing && !isRecurring && $("series-apply").checked && editingTask?.recurrence_id) {
        const { name, start_time, end_time, priority, notes, reminder_minutes } = taskData;
        const path = `/tasks/series/${encodeURIComponent(editingTask.recurrence_id)}` +
            query({ from_date: editingTask.task_date });
        const changes = { name, start_time, end_time, priority, notes, reminder_minutes };

        let outcome = await api(path, { method: "PATCH", body: changes });

        if (outcome.status === 409 &&
            outcome.data?.detail?.message === "Series update has schedule conflicts") {
            const dates = (outcome.data.detail.conflict_dates || [])
                .map(item => formatTaskDateHeading(item.task_date)).join("\n");

            if (!confirm(`These dates clash with other tasks:\n\n${dates}\n\nChange the series anyway?`)) {
                formError.textContent = "Cancelled. Nothing was changed.";
                return;
            }

            outcome = await api(path, {
                method: "PATCH",
                body: { ...changes, allow_overlap: true }
            });
        }

        if (!outcome.ok) {
            formError.textContent = errorMessage(outcome, "Could not update the series");
            return;
        }

        closeTaskModal();
        await refresh();
        toast(`${outcome.data.length} task(s) in the series updated.`);
        return;
    }

    const url = isRecurring
        ? "/tasks/recurring"
        : isEditing ? `/tasks/${editingTaskId}` : "/tasks/";
    const method = isEditing ? "PUT" : "POST";

    const send = (path, body, overrideMethod = method) =>
        api(path, { method: overrideMethod, body });

    let result = await send(
        url,
        isRecurring
            ? { ...taskData, ...recurrenceData, skip_conflicts: false }
            : isEditing ? taskData : { ...taskData, allow_overlap: false }
    );

    // Recurring series with conflicts -> ask what to do, then retry.
    if (isRecurring && result.status === 409 &&
        result.data?.detail?.message === "Recurring task has schedule conflicts") {
        const choice = recurringConflictPrompt(result.data.detail);

        if (choice !== "1" && choice !== "2") {
            formError.textContent = "Cancelled. No tasks were created.";
            return;
        }

        result = await send(url, {
            ...taskData,
            ...recurrenceData,
            skip_conflicts: choice === "2",
            allow_overlap: choice === "1"
        }, "POST");
    }

    // Single task with conflicts -> modal, then retry.
    if (!isRecurring && result.status === 409 &&
        result.data?.detail?.message === "Schedule conflict") {
        const proceed = await showConflictModal(result.data.detail.conflicts || []);

        if (!proceed) {
            formError.textContent = "Please choose another time to avoid the conflict.";
            return;
        }

        result = await send(
            isEditing ? `/tasks/${editingTaskId}?allow_overlap=true` : "/tasks/",
            isEditing ? taskData : { ...taskData, allow_overlap: true }
        );
    }

    if (!result.ok) {
        formError.textContent = errorMessage(result, "Could not save task");
        return;
    }

    closeTaskModal();
    resetRecurrenceSettings();
    await refresh();

    toast(isRecurring
        ? `${result.data.length} recurring task(s) created.`
        : isEditing ? "Task updated." : "Task created.");
});


// ---------------------------------------------------------------------
// Task row actions: start / finish / edit / delete / details
// ---------------------------------------------------------------------
$("task-list").addEventListener("click", async event => {
    const button = event.target.closest(".task-action-button");
    if (!button) return;

    const { action, taskId } = button.dataset;
    const task = state.tasks.find(item => String(item.id) === String(taskId));

    if (action === "edit") {
        if (task) openTaskModal(task);
        return;
    }

    if (action === "details") {
        if (task) openDetailsModal(task);
        return;
    }

    if (action === "cancel-series") {
        if (!task?.recurrence_id) return;
        if (!confirm(
            `Cancel "${task.name}" on ${task.task_date} and every pending repeat after it?\n\n` +
            `Earlier and completed tasks are kept.`
        )) return;

        button.disabled = true;
        const result = await api(
            `/tasks/series/${encodeURIComponent(task.recurrence_id)}/cancel` +
                query({ from_date: task.task_date }),
            { method: "POST" }
        );

        if (!result.ok) {
            toast(errorMessage(result, "Could not cancel the series"));
            button.disabled = false;
            return;
        }

        await refresh();
        toast(`${result.data.cancelled_count} task(s) cancelled.`);
        return;
    }

    if (action === "delete") {
        if (!confirm(`Delete "${task?.name || "this task"}"?`)) return;

        button.disabled = true;
        const result = await api(`/tasks/${taskId}`, { method: "DELETE" });

        if (!result.ok) {
            toast(errorMessage(result, "Could not delete task"));
            button.disabled = false;
            return;
        }

        refresh();
        return;
    }

    if (action === "start" || action === "finish") {
        button.disabled = true;
        const result = await api(`/tasks/${taskId}/${action}`, { method: "PATCH" });

        if (!result.ok) {
            toast(errorMessage(result, "Could not update task"));
            button.disabled = false;
            return;
        }

        refresh();
    }
});

function openDetailsModal(task) {
    const diff = task.time_difference_minutes;

    $("details-title").textContent = task.name;
    $("details-status").textContent = task.status.replace("_", " ");
    $("details-planned").textContent = formatDuration(task.planned_duration_minutes);
    $("details-actual").textContent =
        task.actual_duration_minutes != null ? formatDuration(task.actual_duration_minutes) : "Not available";
    $("details-difference").textContent =
        diff == null ? "Not available"
        : diff > 0 ? `${formatDuration(diff)} under planned time`
        : diff < 0 ? `${formatDuration(Math.abs(diff))} over planned time`
        : "On time";
    $("details-notes").textContent = task.notes || "";
    $("details-notes-row").hidden = !task.notes;

    openModal($("details-modal"));
}

const closeDetailsModal = () => closeModal($("details-modal"));
$("close-details-modal").addEventListener("click", closeDetailsModal);
$("close-details-button").addEventListener("click", closeDetailsModal);
$("details-modal").addEventListener("click", event => {
    if (event.target.id === "details-modal") closeDetailsModal();
});


// ---------------------------------------------------------------------
// Today's plan (daily note, autosaved)
// ---------------------------------------------------------------------
const dailyPlanInput = $("daily-plan-content");
const dailyPlanStatus = $("daily-plan-status");
let dailyPlanSaveTimer = null;

const getDailyPlanDate = () => state.selectedDate || localDateString();

async function loadDailyPlan() {
    dailyPlanStatus.textContent = "Loading plan...";
    const result = await api(`/daily-plan/${getDailyPlanDate()}`);

    if (!result.ok) {
        dailyPlanStatus.textContent = "Could not load plan.";
        return;
    }

    dailyPlanInput.value = result.data.content || "";
    dailyPlanStatus.textContent = "Your plan is saved by date.";
}

async function saveDailyPlan() {
    dailyPlanStatus.textContent = "Saving...";
    const result = await api("/daily-plan", {
        method: "PUT",
        body: { plan_date: getDailyPlanDate(), content: dailyPlanInput.value }
    });

    dailyPlanStatus.textContent = result.ok ? "Saved" : "Could not save. Check connection.";
}

dailyPlanInput.addEventListener("input", () => {
    dailyPlanStatus.textContent = "Unsaved changes...";
    clearTimeout(dailyPlanSaveTimer);
    dailyPlanSaveTimer = setTimeout(saveDailyPlan, 700);
});

$("clear-daily-plan").addEventListener("click", () => {
    dailyPlanInput.value = "";
    clearTimeout(dailyPlanSaveTimer);
    saveDailyPlan();
});


// ---------------------------------------------------------------------
// Personal notes (search is done by the backend)
// ---------------------------------------------------------------------
const noteModal = $("personal-note-modal");
const noteForm = $("personal-note-form");
let editingNoteId = null;

async function fetchNotes({ q = "", limit = null } = {}) {
    const result = await api("/personal-notes/search" + query({ q, limit }));

    if (result.ok && Array.isArray(result.data)) {
        return { notes: result.data, banner: "" };
    }

    // Fallback so the page still works if search fails.
    const all = await api("/personal-notes");

    return {
        notes: all.ok ? all.data : null,
        banner: errorBanner("GET /personal-notes/search failed", result,
            "Showing all notes, ignoring your search and limit.")
    };
}

async function loadNotes() {
    const [preview, page] = await Promise.all([
        fetchNotes({ limit: 3 }),
        fetchNotes({ q: $("workspace-notes-search").value.trim() })
    ]);

    renderNotes($("personal-notes-list"), preview, true);
    renderNotes($("workspace-notes-list"), page, false);
}

function renderNotes(container, { notes, banner }, isPreview) {
    container.innerHTML = banner;

    if (!notes) {
        container.insertAdjacentHTML("beforeend",
            '<p class="notes-empty-state">Could not load notes. Check the backend connection.</p>');
        return;
    }

    if (!notes.length) {
        container.insertAdjacentHTML("beforeend", `<p class="notes-empty-state">${
            isPreview ? "Your notes will appear here." : "No notes found. Create a note or try another search."
        }</p>`);
        return;
    }

    notes.forEach(note => {
        const card = document.createElement("article");
        card.className = "personal-note-card";

        const title = document.createElement("h3");
        title.textContent = `${note.is_pinned ? "📌 " : ""}${note.title || "Untitled note"}`;

        const content = document.createElement("p");
        content.textContent = note.content || "";

        const actions = document.createElement("div");
        actions.className = "personal-note-actions";

        const makeButton = (label, className, onClick) => {
            const button = document.createElement("button");
            button.type = "button";
            button.className = className;
            button.textContent = label;
            button.addEventListener("click", onClick);
            return button;
        };

        actions.append(
            makeButton("Edit", "secondary-button", () => openNoteModal(note)),
            makeButton(note.is_pinned ? "Unpin" : "Pin", "secondary-button", () =>
                saveNote(note.id, { title: note.title, content: note.content, is_pinned: !note.is_pinned })),
            makeButton("Delete", "danger-button", () => deleteNote(note.id))
        );

        card.append(title, content, actions);
        container.appendChild(card);
    });
}

function openNoteModal(note = null) {
    editingNoteId = note ? note.id : null;
    $("personal-note-modal-title").textContent = note ? "Edit note" : "New note";
    $("personal-note-title").value = note?.title || "";
    $("personal-note-content").value = note?.content || "";
    $("personal-note-pinned").checked = Boolean(note?.is_pinned);
    $("personal-note-error").textContent = "";
    openModal(noteModal);
    $("personal-note-title").focus();
}

function closeNoteModal() {
    closeModal(noteModal);
    noteForm.reset();
    editingNoteId = null;
    $("personal-note-error").textContent = "";
}

async function saveNote(id, data) {
    const result = await api(
        id ? `/personal-notes/${id}` : "/personal-notes",
        { method: id ? "PUT" : "POST", body: data }
    );

    if (!result.ok) {
        $("personal-note-error").textContent = errorMessage(result, "Could not save note");
        toast(errorMessage(result, "Could not save note"));
        return false;
    }

    await loadNotes();
    return true;
}

async function deleteNote(id) {
    if (!confirm("Delete this note? This cannot be undone.")) return;

    const result = await api(`/personal-notes/${id}`, { method: "DELETE" });

    if (!result.ok) {
        toast(errorMessage(result, "Could not delete note"));
        return;
    }

    loadNotes();
}

noteForm.addEventListener("submit", async event => {
    event.preventDefault();

    const saved = await saveNote(editingNoteId, {
        title: $("personal-note-title").value.trim(),
        content: $("personal-note-content").value.trim(),
        is_pinned: $("personal-note-pinned").checked
    });

    if (saved) closeNoteModal();
});

let notesSearchTimer = null;
$("workspace-notes-search").addEventListener("input", () => {
    clearTimeout(notesSearchTimer);
    notesSearchTimer = setTimeout(loadNotes, 250);
});

$("add-personal-note").addEventListener("click", () => openNoteModal());
$("workspace-add-note").addEventListener("click", () => openNoteModal());
$("close-personal-note-modal").addEventListener("click", closeNoteModal);
$("cancel-personal-note").addEventListener("click", closeNoteModal);
noteModal.addEventListener("click", event => {
    if (event.target === noteModal) closeNoteModal();
});


// ---------------------------------------------------------------------
// Reminders: the BACKEND decides what is due and remembers what it sent.
// The browser only reports its local clock, then shows what comes back.
// ---------------------------------------------------------------------
const REMINDER_POLL_MS = 10000;

async function pollReminders() {
    const now = localDateTimeString();
    const result = await api("/reminders/poll" + query({ now }), { method: "POST" });

    if (!result.ok || !Array.isArray(result.data)) return;

    result.data.forEach(reminder => {
        toast(`⏰ ${reminder.message}`);

        if ("Notification" in window && Notification.permission === "granted") {
            new Notification("Upcoming task – Daylight", { body: reminder.message });
        }
    });
}

setInterval(pollReminders, REMINDER_POLL_MS);
pollReminders();


// ---------------------------------------------------------------------
// Start-up
// ---------------------------------------------------------------------
setTodayDate();
loadDailyPlan();
loadNotes();
setView("today");
