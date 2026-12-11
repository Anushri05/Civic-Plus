
// ==================================================
// CIVIC PLUS - COMPLETE JAVASCRIPT
// ==================================================

let authMode = "login";
let currentUser = null;
let predictedCategory = null;
let toastTimer = null;

const $ = (id) => document.getElementById(id);


// ==================================================
// CATEGORY CONFIGURATION
// ==================================================

const categoryOrder = [
    "Pothole",
    "Garbage",
    "Drainage",
    "Streetlight",
    "Water Supply",
    "Road Damage",
    "Other"
];

const categoryIcons = {
    "Pothole": "🕳️",
    "Garbage": "🗑️",
    "Drainage": "💧",
    "Streetlight": "💡",
    "Water Supply": "🚰",
    "Road Damage": "🚧",
    "Other": "📌"
};


// ==================================================
// API HELPER
// ==================================================

async function api(url, options = {}) {
    const response = await fetch(url, {
        credentials: "same-origin",
        ...options
    });

    const data = await response.json().catch(() => ({}));

    if (!response.ok) {
        throw new Error(data.error || "Something went wrong.");
    }

    return data;
}


// ==================================================
// MESSAGE AND TOAST
// ==================================================

function showMessage(element, message, isError = false) {
    element.textContent = message;
    element.classList.toggle("error", isError);
}

function showToast(message) {
    const toast = $("toast");

    toast.textContent = message;
    toast.classList.remove("hidden");

    clearTimeout(toastTimer);

    toastTimer = setTimeout(() => {
        toast.classList.add("hidden");
    }, 3500);
}


// ==================================================
// HTML ESCAPING
// ==================================================

function escapeHTML(value) {
    return String(value ?? "").replace(/[&<>"']/g, char => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;"
    })[char]);
}


// ==================================================
// MODALS
// ==================================================

function openAuth() {
    if (currentUser) {
        $("dashboard").scrollIntoView({ behavior: "smooth" });
        return;
    }

    $("authModal").classList.remove("hidden");
    setAuthMode("login");
}

function openReport() {
    if (!currentUser) {
        openAuth();

        showMessage(
            $("authMessage"),
            "Please log in or create an account to submit a report."
        );

        return;
    }

    const reportForm = $("reportForm");
    const reportModal = $("reportModal");

    if (!reportForm || !reportModal) {
        console.error("Report form or report modal not found.");
        alert("Unable to open the report form. Please refresh the page.");
        return;
    }

    reportForm.reset();

    $("latitude").value = "";
    $("longitude").value = "";
    $("locationMode").value = "";

    $("gpsStatus").textContent = "Location not added";

    predictedCategory = null;

    $("aiCategory").textContent =
        "Enter your issue details to get an AI prediction.";

    $("useAI").disabled = true;
    $("classifyButton").disabled = false;

    selectLocationMode("gps");

    showMessage($("reportMessage"), "");

    reportModal.classList.remove("hidden");
}

function closeModal(id) {
    $(id).classList.add("hidden");
}


// ==================================================
// LOGIN AND REGISTRATION
// ==================================================

function setAuthMode(mode) {
    authMode = mode;

    const registering = mode === "register";

    $("authTitle").textContent = registering
        ? "Create your account"
        : "Welcome to Civic Plus";

    $("authSubtitle").textContent = registering
        ? "Join your community and make a difference."
        : "Login to your citizen account.";

    $("nameField").classList.toggle("hidden", !registering);

    $("authName").required = registering;

    $("authSubmit").textContent = registering
        ? "Create account"
        : "Login";

    $("authSwitch").innerHTML = registering
        ? 'Already registered? <button type="button" onclick="toggleAuthMode()">Login</button>'
        : 'New citizen? <button type="button" onclick="toggleAuthMode()">Create account</button>';

    showMessage($("authMessage"), "");
}

function toggleAuthMode() {
    setAuthMode(
        authMode === "login" ? "register" : "login"
    );
}

$("authForm").addEventListener("submit", async event => {
    event.preventDefault();

    const payload = {
        name: $("authName").value.trim(),
        email: $("authEmail").value.trim(),
        password: $("authPassword").value
    };

    try {
        const endpoint = authMode === "register"
            ? "/api/register"
            : "/api/login";

        const result = await api(endpoint, {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify(payload)
        });

        closeModal("authModal");
        $("authForm").reset();

        showToast(result.message);

        await loadUser();

    } catch (error) {
        showMessage($("authMessage"), error.message, true);
    }
});


// ==================================================
// LOGOUT
// ==================================================

async function logout() {
    try {
        await api("/api/logout", {
            method: "POST"
        });

        currentUser = null;

        await loadUser();

        showToast("You have been logged out.");

    } catch (error) {
        showToast(error.message);
    }
}


// ==================================================
// LOAD CURRENT USER
// ==================================================

async function loadUser() {
    try {
        const data = await api("/api/me");

        currentUser = data.user;

        $("navLogin").classList.toggle(
            "hidden",
            !!currentUser
        );

        $("navUser").classList.toggle(
    "hidden",
    !currentUser
);

if (currentUser) {
    $("userInitial").textContent =
        currentUser.name.trim().charAt(0).toUpperCase();

    $("profileName").textContent = currentUser.name;
    $("profileEmail").textContent = currentUser.email;
    $("profileRole").textContent =
        currentUser.role === "admin" ? "Administrator" : "Citizen";
}

        $("signedOutPanel").classList.toggle(
            "hidden",
            !!currentUser
        );

        $("citizenPanel").classList.add("hidden");
        $("adminPanel").classList.add("hidden");

        if (!currentUser) {
            return;
        }

        if (currentUser.role === "admin") {
            $("adminPanel").classList.remove("hidden");
        } else {
            $("citizenPanel").classList.remove("hidden");
            $("welcomeName").textContent = currentUser.name;
        }

        await loadReports();

    } catch (error) {
        console.error("User loading error:", error);
    }
}


// ==================================================
// LOAD REPORTS
// ==================================================

async function loadReports() {
    try {
        const data = await api("/api/reports");

        if (currentUser.role === "admin") {
            renderAdminReports(data.reports);
        } else {
            $("trustScore").textContent =
                `${data.trust_score}/100`;

            $("trustFill").style.width =
                `${data.trust_score}%`;

            renderCitizenReports(data.reports);
        }

    } catch (error) {
        showToast(error.message);
    }
}


// ==================================================
// GROUP REPORTS BY CATEGORY
// ==================================================

function groupReportsByCategory(reports) {
    const groups = {};

    categoryOrder.forEach(category => {
        groups[category] = [];
    });

    reports.forEach(report => {
        const category = categoryOrder.includes(report.category)
            ? report.category
            : "Other";

        groups[category].push(report);
    });

    return groups;
}


// ==================================================
// REPORT CARD HTML
// ==================================================

function reportMarkup(report, showCitizen = false) {
    const image = report.image
        ? `
            <img
                class="report-image"
                src="${encodeURI(report.image)}"
                alt="Issue photo"
            >
        `
        : "";

    const duplicate = report.duplicate_of
    ? `<span class="duplicate-label">
         DUPLICATE — Linked to Complaint #${report.duplicate_of}
       </span>`
    : "";

    const citizen = showCitizen && report.citizen_name
        ? `<p>Reported by: ${escapeHTML(report.citizen_name)}</p>`
        : "";

    let location = "";

    if (report.manual_location) {
        location = `
            <p>📍 ${escapeHTML(report.manual_location)}</p>
        `;
    } else if (
        report.latitude !== null &&
        report.latitude !== undefined &&
        report.longitude !== null &&
        report.longitude !== undefined
    ) {
        location = `
            <p>📍 GPS: ${escapeHTML(report.latitude)}, ${escapeHTML(report.longitude)}</p>
        `;
    }

    return `
        <h4>
            #${report.id} — ${escapeHTML(report.title)}
        </h4>

        <p>${escapeHTML(report.description)}</p>

        ${citizen}
        ${location}
        ${image}
        ${duplicate}

        <div class="report-meta">
            <span>${escapeHTML(report.category)}</span>

            <span class="status">
                ${escapeHTML(report.status)}
            </span>

            <span>${escapeHTML(report.created_at)}</span>
        </div>
    `;
}


// ==================================================
// CATEGORY ACCORDION
// ==================================================

function renderCategoryGroups(reports, isAdmin = false) {
    const groups = groupReportsByCategory(reports);

    return categoryOrder.map(category => {
        const items = groups[category];
        const categoryId = category.replace(/\s+/g, "-");

        return `
            <section class="category-section">

                <button
                    class="category-heading"
                    type="button"
                    aria-expanded="false"
                    aria-controls="category-${categoryId}"
                    data-category="${escapeHTML(category)}"
                >

                    <div class="category-title">

                        <span class="category-icon">
                            ${categoryIcons[category]}
                        </span>

                        <h3>${escapeHTML(category)}</h3>

                        <span class="category-count">
                            ${items.length}
                        </span>

                    </div>

                    <span class="category-arrow">⌄</span>

                </button>

                <div
                    class="category-content hidden"
                    id="category-${categoryId}"
                >

                    ${
                        items.length > 0

                        ? items.map(report => `
                            <article class="report-card">

                                ${reportMarkup(report, isAdmin)}

                                ${
                                    isAdmin
                                    ? `
                                        <div class="admin-controls">

    <select id="status-${report.id}">
        ${[
            "Submitted",
            "Verified",
            "Assigned",
            "In Progress",
            "Resolved",
            "Rejected"
        ].map(status => `
            <option
                value="${status}"
                ${status === report.status ? "selected" : ""}
            >
                ${status}
            </option>
        `).join("")}
    </select>

    <button
        class="btn btn-primary"
        onclick="updateStatus(${report.id})"
    >
        Update status
    </button>

    <button
        class="btn btn-outline"
        onclick="deleteReport(${report.id})"
    >
        Delete report
    </button>

</div>
                                    `
                                    : ""
                                }

                            </article>
                        `).join("")

                        : `
                            <p class="empty-category">
                                No reports in this category yet.
                            </p>
                        `
                    }

                </div>

            </section>
        `;
    }).join("");
}


// ==================================================
// EXPAND OR COLLAPSE CATEGORY
// ==================================================

function toggleCategory(category) {
    const categoryId =
        "category-" + category.replace(/\s+/g, "-");

    const content = $(categoryId);

    if (!content) {
        return;
    }

    const button = content.previousElementSibling;

    const isOpening = content.classList.contains("hidden");

    content.classList.toggle("hidden", !isOpening);

    button.setAttribute(
        "aria-expanded",
        String(isOpening)
    );

    button.classList.toggle(
        "active",
        isOpening
    );
}

// CATEGORY CLICK EVENT HANDLER

document.addEventListener("click", function(event) {

    const heading = event.target.closest(".category-heading");

    if (!heading) {
        return;
    }

    const category = heading.dataset.category;

    if (category) {
        toggleCategory(category);
    }

});


// ==================================================
// CITIZEN REPORTS
// ==================================================

function renderCitizenReports(reports) {
    const container = $("citizenReports");

    if (!reports.length) {
        container.innerHTML = `
            <div class="report-card">
                <p>You have not submitted any reports yet.</p>
            </div>
        `;

        return;
    }

    container.innerHTML =
        renderCategoryGroups(reports, false);
}


// ==================================================
// ADMIN REPORTS
// ==================================================

function renderAdminReports(reports) {
    const container = $("adminReports");

    if (!reports.length) {
        container.innerHTML = `
            <div class="report-card">
                <p>No civic complaints have been submitted yet.</p>
            </div>
        `;

        return;
    }

    container.innerHTML =
        renderCategoryGroups(reports, true);
}


// ==================================================
// ADMIN UPDATE STATUS
// ==================================================

async function updateStatus(reportId) {
    const status = $(`status-${reportId}`).value;

    try {
        const result = await api(
            `/api/admin/reports/${reportId}`,
            {
                method: "PATCH",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify({ status })
            }
        );

        showToast(result.message);

        await loadReports();
        await loadStats();

    } catch (error) {
        showToast(error.message);
    }
}
// ==================================================
// ADMIN DELETE REPORT
// ==================================================

async function deleteReport(reportId) {
    const confirmed = confirm(
        `Are you sure you want to permanently delete report #${reportId}?`
    );

    if (!confirmed) {
        return;
    }

    try {
        const result = await api(
            `/api/admin/reports/${reportId}`,
            {
                method: "DELETE"
            }
        );

        showToast(result.message);

        await loadReports();
        await loadStats();

    } catch (error) {
        showToast(error.message);
    }
}


// ==================================================
// AI CLASSIFICATION
// ==================================================

async function classifyIssue() {
    const title = $("issueTitle").value.trim();

    const description =
        $("issueDescription").value.trim();

    if ((title + description).trim().length < 5) {
        showToast("Please enter more details before classification.");
        return;
    }

    $("aiCategory").textContent =
        "AI is analysing your complaint...";

    $("useAI").disabled = true;
    $("classifyButton").disabled = true;

    predictedCategory = null;

    try {
        const result = await api(
            "/api/classify",
            {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify({
                    title,
                    description
                })
            }
        );

        predictedCategory = result.category;

        $("aiCategory").textContent =
            "Predicted category: " + result.category;

        $("useAI").disabled = false;

    } catch (error) {
        $("aiCategory").textContent = error.message;
    } finally {
        $("classifyButton").disabled = false;
    }
}


// ==================================================
// USE AI CATEGORY
// ==================================================

function useAICategory() {
    if (!predictedCategory) {
        return;
    }

    $("issueCategory").value = predictedCategory;

    showToast("AI category selected: " + predictedCategory);
}


// ==================================================
// LOCATION MODE SELECTION
// ==================================================

function selectLocationMode(mode) {
    $("locationMode").value = mode;

    $("gpsLocationBox").classList.toggle(
        "hidden",
        mode !== "gps"
    );

    $("manualLocationBox").classList.toggle(
        "hidden",
        mode !== "manual"
    );

    $("gpsOption").classList.toggle(
        "btn-primary",
        mode === "gps"
    );

    $("gpsOption").classList.toggle(
        "btn-outline",
        mode !== "gps"
    );

    $("manualOption").classList.toggle(
        "btn-primary",
        mode === "manual"
    );

    $("manualOption").classList.toggle(
        "btn-outline",
        mode !== "manual"
    );

    // Clear the previously selected location.
    $("latitude").value = "";
    $("longitude").value = "";
    $("manualLocation").value = "";

    $("gpsStatus").textContent = "Location not added";
}


// ==================================================
// GET GPS LOCATION
// ==================================================

function getGPS() {
    if (!navigator.geolocation) {
        $("gpsStatus").textContent =
            "GPS is not supported by this browser.";

        return;
    }

    $("gpsStatus").textContent =
        "Finding your location...";

    navigator.geolocation.getCurrentPosition(
        position => {
            const latitude = position.coords.latitude;
            const longitude = position.coords.longitude;

            $("latitude").value = latitude;
            $("longitude").value = longitude;

            $("gpsStatus").textContent =
                `Location captured: ${latitude.toFixed(5)}, ${longitude.toFixed(5)}`;

            showToast("GPS location captured successfully!");
        },

        error => {
            $("gpsStatus").textContent =
                "Unable to get GPS. You can enter the location manually.";

            showToast(error.message);
        },

        {
            enableHighAccuracy: true,
            timeout: 15000
        }
    );
}


// ==================================================
// SUBMIT REPORT
// ==================================================

$("reportForm").addEventListener("submit", async event => {
    event.preventDefault();

    const locationMode = $("locationMode").value;

    if (locationMode === "manual") {
        if (!$("manualLocation").value.trim()) {
            showMessage(
                $("reportMessage"),
                "Please enter the issue location.",
                true
            );

            return;
        }

    } else if (locationMode === "gps") {
        if (!$("latitude").value || !$("longitude").value) {
            showMessage(
                $("reportMessage"),
                "Please capture your GPS location.",
                true
            );

            return;
        }

    } else {
        showMessage(
            $("reportMessage"),
            "Please select a location method.",
            true
        );

        return;
    }

    const formData = new FormData($("reportForm"));

    try {
        const result = await api(
            "/api/reports",
            {
                method: "POST",
                body: formData
            }
        );

        closeModal("reportModal");

        $("reportForm").reset();

        predictedCategory = null;

        showToast(result.message);

        await loadReports();
        await loadStats();

        $("dashboard").scrollIntoView({
            behavior: "smooth"
        });

    } catch (error) {
        showMessage(
            $("reportMessage"),
            error.message,
            true
        );
    }
});


// ==================================================
// DASHBOARD STATISTICS
// ==================================================

async function loadStats() {
    try {
        const data = await api("/api/stats");

        $("totalCount").textContent = data.total;
        $("resolvedCount").textContent = data.resolved;
        $("progressCount").textContent = data.progress;

    } catch (error) {
        console.error("Statistics loading error:", error);
    }
}


// ==================================================
// CLOSE MODALS ON BACKGROUND CLICK
// ==================================================

document.querySelectorAll(".modal").forEach(modal => {
    modal.addEventListener("click", event => {
        if (event.target === modal) {
            modal.classList.add("hidden");
        }
    });
});


// ==================================================
// START APPLICATION
// ==================================================

async function startApp() {
    await loadStats();
    await loadUser();
}
// USER PROFILE DROPDOWN

$("userInitial").addEventListener("click", function(event) {
    event.stopPropagation();

    $("userDropdown").classList.toggle("hidden");
});

document.addEventListener("click", function(event) {
    if (!event.target.closest("#navUser")) {
        $("userDropdown").classList.add("hidden");
    }
});
startApp();
