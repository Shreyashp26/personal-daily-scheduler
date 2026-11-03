let tasks = [];
let currentView = "today";
let selectedDate = "";
let selectedStatus = "all";
let plannerView = "list";
let weekOffset = 0;
let monthOffset = 0;
let searchQuery = "";

function formatTime(time) {
    const [hour, minute] = time.split(":").map(Number);
    const suffix = hour >= 12 ? "PM" : "AM";
    const displayHour = hour % 12 || 12;
    return `${displayHour}:${String(minute).padStart(2, "0")} ${suffix}`;
}

function getDurationMinutes(start, end) {
    const [startHour, startMinute] = start.split(":").map(Number);
    const [endHour, endMinute] = end.split(":").map(Number);

    return (endHour * 60 + endMinute) - (startHour * 60 + startMinute);
}

function formatDuration(minutes) {
    const hours = Math.floor(minutes / 60);
    const remainingMinutes = minutes % 60;
    return `${hours}h ${String(remainingMinutes).padStart(2, "0")}m`;
}


function getWeekDates(offset = weekOffset) {
    const today = new Date();
    today.setHours(0, 0, 0, 0);

    const dayOfWeek = today.getDay();
    const mondayOffset = dayOfWeek === 0 ? -6 : 1 - dayOfWeek;

    const monday = new Date(today);
    monday.setDate(today.getDate() + mondayOffset + offset * 7);

    const dates = [];

    for (let i = 0; i < 7; i++) {
        const date = new Date(monday);
        date.setDate(monday.getDate() + i);
        dates.push(getLocalDateString(date));
    }

    return dates;
}

function formatWeekRange(dates) {
    const first = new Date(`${dates[0]}T00:00:00`);
    const last = new Date(`${dates[6]}T00:00:00`);

    const firstLabel = first.toLocaleDateString("en-IE", {
        day: "numeric",
        month: "short"
    });

    const lastLabel = last.toLocaleDateString("en-IE", {
        day: "numeric",
        month: "short",
        year: "numeric"
    });

    return `${firstLabel} – ${lastLabel}`;
}

function renderWeeklyOverview(weekDates) {
    const todayString = getLocalDateString();

    return `
        <div class="weekly-overview">
            ${weekDates.map(dateString => {
                const [year, month, day] = dateString.split("-").map(Number);
                const date = new Date(year, month - 1, day);

                const dayTasks = tasks
                    .filter(task => task.task_date === dateString)
                    .sort((a, b) => a.start.localeCompare(b.start));

                const plannedMinutes = dayTasks.reduce(
                    (total, task) =>
                        total + getDurationMinutes(task.start, task.end),
                    0
                );

                const dayName = date.toLocaleDateString("en-IE", {
                    weekday: "short"
                });

                const dateLabel = date.toLocaleDateString("en-IE", {
                    day: "numeric",
                    month: "short"
                });

                return `
                    <button
                        type="button"
                        class="weekly-day-card ${dateString === todayString ? "today" : ""}"
                        data-week-date="${dateString}">
                        <span class="weekly-day-name">${dayName}</span>
                        <strong>${dateLabel}</strong>
                        <span>${dayTasks.length} tasks</span>
                        <span>${formatDuration(plannedMinutes)} planned</span>
                    </button>
                `;
            }).join("")}
        </div>
    `;
}

function updateMonthNavigation() {
    const navigation = document.getElementById("month-navigation");
    const rangeLabel = document.getElementById("month-range");

    const isMonthly = currentView === "monthly";
    navigation.hidden = !isMonthly;

    if (isMonthly) {
        rangeLabel.textContent = getMonthDates().monthName;
    }
}

function getMonthDates(offset = monthOffset) {
    const today = new Date();

    const firstDay = new Date(
        today.getFullYear(),
        today.getMonth() + offset,
        1
    );

    const lastDay = new Date(
        firstDay.getFullYear(),
        firstDay.getMonth() + 1,
        0
    );

    return {
        year: firstDay.getFullYear(),
        month: firstDay.getMonth(),
        firstDate: getLocalDateString(firstDay),
        lastDate: getLocalDateString(lastDay),
        monthName: firstDay.toLocaleDateString("en-IE", {
            month: "long",
            year: "numeric"
        })
    };
}

function getMonthGridDates() {
    const { year, month } = getMonthDates();

    const firstDay = new Date(year, month, 1);
    const mondayOffset = firstDay.getDay() === 0
        ? 6
        : firstDay.getDay() - 1;

    const gridStart = new Date(year, month, 1 - mondayOffset);

    return Array.from({ length: 42 }, (_, index) => {
        const date = new Date(gridStart);
        date.setDate(gridStart.getDate() + index);
        return getLocalDateString(date);
    });
}

function renderMonthlyOverview() {
    const monthInfo = getMonthDates();
    const gridDates = getMonthGridDates();
    const todayString = getLocalDateString();

    const weekdays = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

    return `
        <div class="monthly-calendar">
            <div class="monthly-weekdays">
                ${weekdays.map(day => `<span>${day}</span>`).join("")}
            </div>

            <div class="monthly-grid">
                ${gridDates.map(dateString => {
                    const dayTasks = tasks
                        .filter(task => task.task_date === dateString)
                        .sort((a, b) => a.start.localeCompare(b.start));

                    const dayNumber = Number(dateString.slice(-2));
                    const isCurrentMonth =
                        dateString.startsWith(
                            `${monthInfo.year}-${String(monthInfo.month + 1).padStart(2, "0")}`
                        );

                    const visibleTasks = dayTasks.slice(0, 3);

                    return `
                        <button
                            type="button"
                            class="monthly-day ${isCurrentMonth ? "" : "outside-month"} ${dateString === todayString ? "today" : ""}"
                            data-month-date="${dateString}">
                            <span class="monthly-day-number">${dayNumber}</span>

                            <span class="monthly-task-count">
                                ${dayTasks.length ? `${dayTasks.length} ${dayTasks.length === 1 ? "task" : "tasks"}` : ""}
                            </span>

                            <span class="monthly-task-list">
                                ${visibleTasks.map(task => `
                                    <span class="monthly-task ${task.status}">
                                        ${formatTime(task.start)} ${task.name}
                                    </span>
                                `).join("")}

                                ${dayTasks.length > 3
                                    ? `<span class="monthly-more">+${dayTasks.length - 3} more</span>`
                                    : ""}
                            </span>
                        </button>
                    `;
                }).join("")}
            </div>
        </div>
    `;
}

function getFilteredTasks() {
    const todayString = getLocalDateString();
    const weekDates = getWeekDates();
    const mondayString = weekDates[0];
    const sundayString = weekDates[6];

    return tasks
        .filter(task => {
            let matchesView = true;

            if (currentView === "today") {
                matchesView = task.task_date === todayString;
            } else if (currentView === "upcoming") {
                matchesView = task.task_date > todayString;
            } else if (currentView === "weekly") {
                matchesView =
                    task.task_date >= mondayString &&
                    task.task_date <= sundayString;
            } else if (currentView === "monthly") {
                const monthInfo = getMonthDates();

                matchesView =
                    task.task_date >= monthInfo.firstDate &&
                    task.task_date <= monthInfo.lastDate;
            }

            const matchesDate =
                !selectedDate || task.task_date === selectedDate;

            const matchesStatus =
                selectedStatus === "all" ||
                task.status === selectedStatus;

            // Search by task name
            const matchesSearch =
                !searchQuery ||
                task.name.toLowerCase().includes(searchQuery);

            return matchesView &&
                matchesDate &&
                matchesStatus &&
                matchesSearch;
        })
        .sort((a, b) => {
            if (a.task_date !== b.task_date) {
                return a.task_date.localeCompare(b.task_date);
            }
            return a.start.localeCompare(b.start);
        });
}

function renderTimeline(tasksToRender) {
    if (tasksToRender.length === 0) {
        return `
            <div class="empty-state">
                <p>No tasks to show for this view.</p>
            </div>
        `;
    }

    const groupedTasks = {};

    tasksToRender.forEach(task => {
        if (!groupedTasks[task.task_date]) {
            groupedTasks[task.task_date] = [];
        }

        groupedTasks[task.task_date].push(task);
    });

    const sortedDates = Object.keys(groupedTasks).sort((a, b) =>
        a.localeCompare(b)
    );

    return `
        <div class="timeline">
            ${sortedDates.map(dateString => {
                const dayTasks = groupedTasks[dateString].sort((a, b) =>
                    a.start.localeCompare(b.start)
                );

                return `
                    <section class="timeline-date-group">
                        <h3 class="timeline-date-heading">
                            ${formatTaskDateHeading(dateString)}
                        </h3>

                        <div class="timeline-day-items">
                            ${dayTasks.map(task => `
                                <div class="timeline-item ${task.status}">
                                    <div class="timeline-time">
                                        <span>${formatTime(task.start)}</span>
                                        <span>${formatTime(task.end)}</span>
                                    </div>

                                    <div class="timeline-line">
                                        <span class="timeline-dot ${task.status}"></span>
                                    </div>

                                    <div class="timeline-card ${task.status}">
                                        <div class="timeline-card-header">
                                            <strong class="timeline-task-name">
                                                ${task.name}
                                            </strong>

                                            <span class="task-status ${task.status}">
                                                ${task.status.replace("_", " ")}
                                            </span>
                                        </div>

                                        <div class="timeline-card-meta">
                                            <span>${task.category}</span>
                                            <span>·</span>
                                            <span>
                                                ${formatDuration(
                                                    getDurationMinutes(task.start, task.end)
                                                )} planned
                                            </span>
                                        </div>
                                    </div>
                                </div>
                            `).join("")}
                        </div>
                    </section>
                `;
            }).join("")}
        </div>
    `;
}

function getLocalDateString(date = new Date()) {
    const year = date.getFullYear();
    const month = String(date.getMonth() + 1).padStart(2, "0");
    const day = String(date.getDate()).padStart(2, "0");

    return `${year}-${month}-${day}`;
}

function formatTaskDateHeading(dateString) {
    // Parse as a local date to avoid timezone shifting
    const [year, month, day] = dateString.split("-").map(Number);
    const taskDate = new Date(year, month - 1, day);

    const today = new Date();
    today.setHours(0, 0, 0, 0);

    const tomorrow = new Date(today);
    tomorrow.setDate(today.getDate() + 1);

    const taskDay = new Date(taskDate);
    taskDay.setHours(0, 0, 0, 0);

    const dateLabel = taskDate.toLocaleDateString("en-IE", {
        weekday: "short",
        day: "numeric",
        month: "short"
    });

    if (taskDay.getTime() === tomorrow.getTime()) {
        return `Tomorrow · ${dateLabel}`;
    }

    const daysDifference = Math.round(
        (taskDay.getTime() - today.getTime()) / (1000 * 60 * 60 * 24)
    );

    if (daysDifference > 1 && daysDifference < 7) {
        return `In ${daysDifference} days · ${dateLabel}`;
    }

    if (daysDifference === 7) {
        return `Next week · ${dateLabel}`;
    }

    return taskDate.toLocaleDateString("en-IE", {
        weekday: "long",
        day: "numeric",
        month: "long",
        year: "numeric"
    });
}

function renderTaskRow(task) {
    return `
        <div class="task-row ${task.status === "completed" ? "completed" : ""}">
            <div class="task-time">
                ${formatTime(task.start)}<br>
                <span style="color:#c0c3bb">${formatTime(task.end)}</span>
            </div>

            <button
                class="task-check"
                data-task-id="${task.id}"
                aria-label="Mark task completed">
            </button>

            <div>
                <p class="task-name">${task.name}</p>

                <div class="task-meta">
                    <span class="task-tag ${task.tag}">${task.category}</span>
                    <span>·</span>
                    <span>
                        ${formatDuration(getDurationMinutes(task.start, task.end))} planned
                    </span>
                </div>

                ${
                    task.status === "completed" &&
                    task.actual_duration_minutes != null &&
                    task.planned_duration_minutes != null
                        ? `<div class="task-meta task-time-tracking">
                            <span>
                                Actual: ${formatDuration(task.actual_duration_minutes)}
                            </span>
                            <span>·</span>
                            <span>
                                ${
                                    task.time_difference_minutes > 0
                                        ? `${formatDuration(task.time_difference_minutes)} under`
                                        : task.time_difference_minutes < 0
                                            ? `${formatDuration(Math.abs(task.time_difference_minutes))} over`
                                            : "On time"
                                }
                            </span>
                        </div>`
                        : ""
                }
            </div>

            <div class="task-actions">
                <span class="task-status ${task.status}">
                    ${task.status.replace("_", " ")}
                </span>

                ${
                    task.status === "pending"
                        ? `<button
                            class="task-action-button"
                            data-action="start"
                            data-task-id="${task.id}">
                            Start
                        </button>`
                        : task.status === "in_progress"
                            ? `<button
                                class="task-action-button"
                                data-action="finish"
                                data-task-id="${task.id}">
                                Finish
                            </button>`
                            : ""
                }

                ${
                    task.status !== "completed"
                        ? `<button
                            class="task-action-button"
                            data-action="edit"
                            data-task-id="${task.id}">
                            Edit
                        </button>`
                        : ""
                }

                ${
                    task.status === "completed"
                        ? `<button
                            class="task-action-button"
                            data-action="details"
                            data-task-id="${task.id}">
                            Details
                        </button>`
                        : ""
                }

                <button
                    class="task-action-button delete-button"
                    data-action="delete"
                    data-task-id="${task.id}">
                    Delete
                </button>
            </div>
        </div>
    `;
}

function updateWeeklyNavigation() {
    const navigation = document.getElementById("week-navigation");
    const rangeLabel = document.getElementById("week-range");

    const isWeekly = currentView === "weekly";
    navigation.hidden = !isWeekly;

    if (isWeekly) {
        rangeLabel.textContent = formatWeekRange(getWeekDates());
    }
}

function updatePlannerHeading() {
    const title = document.getElementById("planner-title");
    const subtitle = document.getElementById("planner-subtitle");

    const headings = {
        today: {
            title: "Today’s plan",
            subtitle: "Keep your day intentional and balanced."
        },
        upcoming: {
            title: "Upcoming tasks",
            subtitle: "See what’s coming up and plan ahead."
        },
        all: {
            title: "All tasks",
            subtitle: "Your complete task schedule."
        },
        weekly: {
            title: "Weekly overview",
            subtitle: "Plan and track your week at a glance."
        },
        monthly: {
            title: "Monthly overview",
            subtitle: "See your schedule and plan the month ahead."
        }
    };

    const heading = headings[currentView] || headings.today;

    title.textContent = heading.title;
    subtitle.textContent = heading.subtitle;
}

function updateFilterVisibility() {
    const dateWrapper = document.getElementById("date-filter-wrapper");
    const clearButton = document.getElementById("clear-filters");

    // Date filtering is useful in All tasks only.
    // Weekly day-card selection can still apply a hidden date filter.
    const showDateFilter = currentView === "all";

    dateWrapper.hidden = !showDateFilter;

    const hasActiveFilter =
        selectedDate !== "" || selectedStatus !== "all";

    clearButton.hidden = !hasActiveFilter;
}

function renderTasks() {
    const taskList = document.getElementById("task-list");
    updateWeeklyNavigation();
    updatePlannerHeading();
    updateFilterVisibility();
    updateMonthNavigation();
    const filteredTasks = getFilteredTasks();

    // TIMELINE VIEW
    if (plannerView === "timeline") {
        const sortedTasks = [...filteredTasks].sort((a, b) => {
            if (a.task_date !== b.task_date) {
                return a.task_date.localeCompare(b.task_date);
            }

            return a.start.localeCompare(b.start);
        });

        const weeklyHeader = currentView === "weekly"
            ? renderWeeklyOverview(getWeekDates())
            : "";

        taskList.innerHTML = weeklyHeader + renderTimeline(sortedTasks);
        updateSummary();
        return;
    }

    // MONTHLY VIEW
    if (currentView === "monthly") {
        taskList.innerHTML = renderMonthlyOverview();
        updateSummary();
        return;
    }

    // UPCOMING VIEW: group tasks by date
    if (currentView === "upcoming" && filteredTasks.length > 0) {
        const groupedTasks = {};

        filteredTasks.forEach(task => {
            if (!groupedTasks[task.task_date]) {
                groupedTasks[task.task_date] = [];
            }

            groupedTasks[task.task_date].push(task);
        });

        taskList.innerHTML = Object.keys(groupedTasks)
            .sort((a, b) => a.localeCompare(b))
            .map(dateString => `
                <section class="task-date-group">
                    <h3 class="task-date-heading">
                        ${formatTaskDateHeading(dateString)}
                    </h3>

                    <div class="task-date-group-list">
                        ${groupedTasks[dateString]
                            .sort((a, b) => a.start.localeCompare(b.start))
                            .map(task => renderTaskRow(task))
                            .join("")}
                    </div>
                </section>
            `)
            .join("");

        updateSummary();
        return;
    }

    // OTHER LIST VIEWS
    const weeklyHeader = currentView === "weekly"
        ? renderWeeklyOverview(getWeekDates())
        : "";

    taskList.innerHTML = weeklyHeader + filteredTasks
        .map(task => renderTaskRow(task))
        .join("");

    updateSummary();
}


// Task creation modal and API connection
const API_BASE_URL = "http://127.0.0.1:8000";
let editingTaskId = null;


function updateSummary() {
    const todayString = getLocalDateString();
    const weekDates = getWeekDates();

    // Select tasks based on the current sidebar view
    let summaryTasks = [];

    if (currentView === "today") {
        summaryTasks = tasks.filter(task => task.task_date === todayString);
    } else if (currentView === "upcoming") {
        summaryTasks = tasks.filter(task => task.task_date > todayString);
    } else if (currentView === "weekly") {
        summaryTasks = tasks.filter(
            task =>
                task.task_date >= weekDates[0] &&
                task.task_date <= weekDates[6]
        );
    } else {
        // All tasks
        summaryTasks = [...tasks];
    }

    const total = summaryTasks.length;

    const completed = summaryTasks.filter(
        task => task.status === "completed"
    ).length;

    const remaining = summaryTasks.filter(
        task => task.status !== "completed"
    ).length;

    const plannedMinutes = summaryTasks.reduce(
        (totalMinutes, task) =>
            totalMinutes + getDurationMinutes(task.start, task.end),
        0
    );

    const percentage =
        total === 0 ? 0 : Math.round((completed / total) * 100);

    // Update summary values
    document.getElementById("total-count").textContent = total;
    document.getElementById("completed-count").textContent = completed;
    document.getElementById("remaining-count").textContent = remaining;
    document.getElementById("progress-percent").textContent = `${percentage}%`;
    document.getElementById("planned-time").textContent =
        formatDuration(plannedMinutes);

    document.getElementById("task-count").textContent =
        `${total} ${total === 1 ? "task" : "tasks"}`;

    // Update progress ring
    const circumference = 2 * Math.PI * 31;
    const offset = circumference - (percentage / 100) * circumference;

    const progressRing = document.getElementById("progress-ring");
    progressRing.style.strokeDasharray = circumference;
    progressRing.style.strokeDashoffset = offset;

    // Update labels based on selected view
    const labels = {
        today: {
            progress: "Daily progress",
            focus: "Planned focus",
            focusNote: "Time set aside for today",
            remaining: "Tasks remaining"
        },
        upcoming: {
            progress: "Upcoming progress",
            focus: "Planned focus",
            focusNote: "Time scheduled for upcoming tasks",
            remaining: "Tasks remaining"
        },
        all: {
            progress: "Overall progress",
            focus: "Total planned time",
            focusNote: "Time scheduled across all tasks",
            remaining: "Tasks remaining"
        },
        weekly: {
            progress: "Weekly progress",
            focus: "Weekly focus",
            focusNote: "Time scheduled this week",
            remaining: "Tasks remaining"
        }
    };

    const currentLabels = labels[currentView] || labels.today;

    document.querySelector(".progress-card .card-label").textContent =
        currentLabels.progress;

    document.querySelectorAll(".overview-card .card-label")[1].textContent =
        currentLabels.focus;

    document.querySelectorAll(".overview-card .card-label")[2].textContent =
        currentLabels.remaining;

    document.querySelectorAll(".overview-card .card-footnote")[0].textContent =
        currentLabels.focusNote;
}

function setTodayDate() {
    const today = new Date();
    const formattedDate = today.toLocaleDateString("en-IE", {
        weekday: "long",
        day: "numeric",
        month: "long",
        year: "numeric"
    });

    document.getElementById("today-date").textContent = formattedDate.toUpperCase();
}





// Light / dark theme toggle
const themeToggle = document.getElementById("theme-toggle");
const themeIcon = document.getElementById("theme-icon");

function applyTheme(theme) {
    document.body.classList.toggle("dark-theme", theme === "dark");
    themeIcon.textContent = theme === "dark" ? "☀" : "☾";
    localStorage.setItem("daylight-theme", theme);
}

const savedTheme = localStorage.getItem("daylight-theme") || "light";
applyTheme(savedTheme);

themeToggle.addEventListener("click", () => {
    const nextTheme = document.body.classList.contains("dark-theme")
        ? "light"
        : "dark";

    applyTheme(nextTheme);
});


const taskModal = document.getElementById("task-modal");
const taskForm = document.getElementById("task-form");
const taskNameInput = document.getElementById("task-name");
const taskDateInput = document.getElementById("task-date");
const taskStartInput = document.getElementById("task-start");
const taskEndInput = document.getElementById("task-end");
const formError = document.getElementById("form-error");

function openTaskModal(task = null) {
    const modal = document.getElementById("task-modal");
    const form = document.getElementById("task-form");
    const title = document.getElementById("modal-title");
    const submitButton = form.querySelector('button[type="submit"]');

    editingTaskId = task ? task.id : null;

    title.textContent = task ? "Edit Task" : "Add a New Task";
    submitButton.textContent = task ? "Save Changes" : "Add Task";

    document.getElementById("task-name").value = task ? task.name : "";
    document.getElementById("task-date").value = task ? task.task_date : "";
    document.getElementById("task-start").value = task ? task.start : "";
    document.getElementById("task-end").value = task ? task.end : "";
    document.getElementById("task-priority").value = task?.priority || "medium";

    modal.classList.remove("hidden");
    modal.classList.add("active");
}

const taskSearchInput = document.getElementById("task-search");

taskSearchInput.addEventListener("input", () => {
    searchQuery = taskSearchInput.value.trim().toLowerCase();
    renderTasks();
});


document.getElementById("add-task-button").addEventListener("click", () => {
    openTaskModal();
});

document.getElementById("add-task-inline").addEventListener("click", () => {
    openTaskModal();
});

document.getElementById("close-modal").addEventListener("click", closeTaskModal);
document.getElementById("cancel-modal").addEventListener("click", closeTaskModal);

document.getElementById("filter-date").addEventListener("change", event => {
    selectedDate = event.target.value;
    renderTasks();
});

document.getElementById("filter-status").addEventListener("change", event => {
    selectedStatus = event.target.value;
    renderTasks();
});

document.getElementById("clear-filters").addEventListener("click", () => {
    selectedDate = "";
    selectedStatus = "all";

    document.getElementById("filter-date").value = "";
    document.getElementById("filter-status").value = "all";

    renderTasks();
});

document.querySelectorAll(".nav-item[data-view]").forEach(item => {
    item.addEventListener("click", event => {
        event.preventDefault();

        currentView = item.dataset.view;

        document.querySelectorAll(".nav-item").forEach(navItem => {
            navItem.classList.remove("active");
        });

        item.classList.add("active");

        // Clear the date filter when changing sidebar views
        selectedDate = "";
        document.getElementById("filter-date").value = "";

        renderTasks();
    });
});


document.querySelectorAll("[data-planner-view]").forEach(button => {
    button.addEventListener("click", () => {
        plannerView = button.dataset.plannerView;

        document.querySelectorAll("[data-planner-view]").forEach(viewButton => {
            viewButton.classList.toggle(
                "active",
                viewButton.dataset.plannerView === plannerView
            );
        });

        renderTasks();
    });
});

document.getElementById("previous-week").addEventListener("click", () => {
    weekOffset--;
    selectedDate = "";
    document.getElementById("filter-date").value = "";
    renderTasks();
});

document.getElementById("next-week").addEventListener("click", () => {
    weekOffset++;
    selectedDate = "";
    document.getElementById("filter-date").value = "";
    renderTasks();
});


document.getElementById("task-list").addEventListener("click", event => {
    const dayCard = event.target.closest("[data-month-date]");

    if (!dayCard) return;

    selectedDate = dayCard.dataset.monthDate;
    document.getElementById("filter-date").value = selectedDate;

    // Switch to All tasks so the selected date is visible in the list
    currentView = "all";

    document.querySelectorAll(".nav-item").forEach(navItem => {
        navItem.classList.toggle(
            "active",
            navItem.dataset.view === "all"
        );
    });

    renderTasks();
});

document.getElementById("previous-month").addEventListener("click", () => {
    monthOffset--;
    selectedDate = "";
    document.getElementById("filter-date").value = "";
    renderTasks();
});

document.getElementById("next-month").addEventListener("click", () => {
    monthOffset++;
    selectedDate = "";
    document.getElementById("filter-date").value = "";
    renderTasks();
});

// Details modal listeners
document.getElementById("close-details-modal").addEventListener("click", closeDetailsModal);

document.getElementById("close-details-button").addEventListener("click", closeDetailsModal);

document.getElementById("details-modal").addEventListener("click", event => {
    if (event.target.id === "details-modal") {
        closeDetailsModal();
    }
});

taskModal.addEventListener("click", event => {
    if (event.target === taskModal) {
        closeTaskModal();
    }
});

taskForm.addEventListener("submit", async event => {
    event.preventDefault();
    formError.textContent = "";

    const taskData = {
        name: taskNameInput.value.trim(),
        task_date: taskDateInput.value,
        start_time: `${taskStartInput.value}:00`,
        end_time: `${taskEndInput.value}:00`,
        priority: document.getElementById("task-priority").value
    };

    if (taskData.end_time <= taskData.start_time) {
        formError.textContent = "End time must be later than start time.";
        return;
    }

    const isEditing = editingTaskId !== null;

    const url = isEditing
        ? `${API_BASE_URL}/tasks/${editingTaskId}`
        : `${API_BASE_URL}/tasks/`;

    const method = isEditing ? "PUT" : "POST";

    try {
        const response = await fetch(url, {
            method,
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify(taskData)
        });

        const result = await response.json();

        if (!response.ok) {
            const message = Array.isArray(result.detail)
                ? result.detail.map(item => item.msg).join(", ")
                : result.detail || "Could not save task.";

            throw new Error(message);
        }

        closeTaskModal();
        await loadTasks();

        alert(isEditing
            ? "Task updated successfully!"
            : "Task created successfully!"
        );

    } catch (error) {
        formError.textContent =
            error.message || "Could not connect to the server.";
    }
});

async function loadTasks() {
    try {
        const response = await fetch(`${API_BASE_URL}/tasks/`);

        if (!response.ok) {
            throw new Error("Could not load tasks.");
        }

        const data = await response.json();

        tasks = data.map(task => ({
            id: task.id,
            name: task.name,
            start: task.start_time.slice(0, 5),
            end: task.end_time.slice(0, 5),
            task_date: task.task_date,
            category: "Personal",
            tag: "",
            status: task.status,
            priority: task.priority || "medium",

            // Time tracking fields from the backend
            actual_started_at: task.actual_started_at,
            actual_finished_at: task.actual_finished_at,
            actual_duration_minutes: task.actual_duration_minutes,
            planned_duration_minutes: task.planned_duration_minutes,
            time_difference_minutes: task.time_difference_minutes
        }));

        renderTasks();
    } catch (error) {
        console.error(error);
        document.getElementById("task-list").innerHTML = `
            <p style="padding:20px;color:#c66">
                Unable to load tasks. Check that the backend is running.
            </p>
        `;
    }
}
document.getElementById("task-list").addEventListener("click", async event => {
    const actionButton = event.target.closest(".task-action-button");
    if (!actionButton) return;

    const taskId = actionButton.dataset.taskId;
    const action = actionButton.dataset.action;
    const task = tasks.find(item => String(item.id) === String(taskId));

    if (action === "edit") {
    if (!task) return;

    if (task.status === "completed") {
        alert("Completed tasks cannot be edited.");
        return;
    }

    openTaskModal(task);
    return;
    }

    if (action === "details") {
        if (task && task.status === "completed") {
            openDetailsModal(task);
        }
        return;
    }

    if (action === "delete") {
        if (!confirm(`Delete "${task?.name || "this task"}"?`)) return;

        actionButton.disabled = true;

        try {
            const response = await fetch(`${API_BASE_URL}/tasks/${taskId}`, {
                method: "DELETE"
            });

            if (!response.ok) {
                const result = await response.json();
                throw new Error(result.detail || "Could not delete task.");
            }

            await loadTasks();
        } catch (error) {
            alert(error.message || "Could not delete task.");
            actionButton.disabled = false;
        }

        return;
    }

    if (action === "start" || action === "finish") {
        actionButton.disabled = true;

        try {
            const response = await fetch(`${API_BASE_URL}/tasks/${taskId}/${action}`, {
                method: "PATCH"
            });

            const result = await response.json();

            if (!response.ok) {
                const message = Array.isArray(result.detail)
                    ? result.detail.map(item => item.msg).join(", ")
                    : result.detail || "Could not update task.";

                throw new Error(message);
            }

            await loadTasks();
        } catch (error) {
            alert(error.message || "Could not update task.");
            actionButton.disabled = false;
        }
    }
});

function openDetailsModal(task) {
    document.getElementById("details-title").textContent = task.name;
    document.getElementById("details-status").textContent =
        task.status.replace("_", " ");

    const plannedMinutes =
        task.planned_duration_minutes ??
        getDurationMinutes(task.start, task.end);

    const actualMinutes = task.actual_duration_minutes;
    const differenceMinutes = task.time_difference_minutes;

    document.getElementById("details-planned").textContent =
        formatDuration(plannedMinutes);

    document.getElementById("details-actual").textContent =
        actualMinutes != null
            ? formatDuration(actualMinutes)
            : "Not available";

    let differenceText = "Not available";

    if (differenceMinutes != null) {
        if (differenceMinutes > 0) {
            differenceText = `${formatDuration(differenceMinutes)} under planned time`;
        } else if (differenceMinutes < 0) {
            differenceText = `${formatDuration(Math.abs(differenceMinutes))} over planned time`;
        } else {
            differenceText = "On time";
        }
    }

    document.getElementById("details-difference").textContent =
        differenceText;

    const modal = document.getElementById("details-modal");
    modal.classList.remove("hidden");
    modal.classList.add("active");
}

function closeDetailsModal() {
    const modal = document.getElementById("details-modal");
    modal.classList.remove("active");
    modal.classList.add("hidden");
}

function closeTaskModal() {
    taskModal.classList.remove("active");
    taskModal.classList.add("hidden");
    taskForm.reset();
    formError.textContent = "";
    editingTaskId = null;
}

setTodayDate();
loadTasks();
