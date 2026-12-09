
const form = document.getElementById("tripForm");
const results = document.getElementById("results");
const generateBtn = document.getElementById("generateBtn");

const destinationSelect = document.getElementById("destination");
const destinationCount = document.getElementById("destinationCount");

const startDateInput = document.getElementById("startDate");
const endDateInput = document.getElementById("endDate");

const placeModal = document.getElementById("placeModal");

let currentPlan = null;
let activeModalDay = null;
let attractionSearchTimer = null;


// --------------------------------------------------
// 1. DATE HELPERS
// --------------------------------------------------

function getLocalToday() {
    const now = new Date();

    const year = now.getFullYear();
    const month = String(now.getMonth() + 1).padStart(2, "0");
    const day = String(now.getDate()).padStart(2, "0");

    return `${year}-${month}-${day}`;
}


function formatDate(dateString) {
    if (!dateString) return "";

    const date = new Date(dateString + "T00:00:00");

    if (Number.isNaN(date.getTime())) {
        return dateString;
    }

    return date.toLocaleDateString("en-IN", {
        day: "numeric",
        month: "short",
        year: "numeric"
    });
}


function calculateTripDays(startDate, endDate) {
    const start = new Date(startDate + "T00:00:00");
    const end = new Date(endDate + "T00:00:00");

    return Math.round(
        (end - start) / 86400000
    ) + 1;
}


// --------------------------------------------------
// 2. GENERAL HELPERS
// --------------------------------------------------

function escapeHTML(value) {
    return String(value ?? "").replace(
        /[&<>"']/g,
        char => ({
            "&": "&amp;",
            "<": "&lt;",
            ">": "&gt;",
            '"': "&quot;",
            "'": "&#39;"
        })[char]
    );
}


function formatMoney(value) {
    const number = Number(value);

    if (!Number.isFinite(number)) {
        return "Not available";
    }

    return "₹" + number.toLocaleString("en-IN", {
        maximumFractionDigits: 2
    });
}


function safeNumber(value, fallback = 0) {
    const number = Number(value);

    return Number.isFinite(number)
        ? number
        : fallback;
}


function showError(message) {
    results.innerHTML = `
        <div class="error-message">
            ${escapeHTML(message)}
        </div>
    `;
}


// --------------------------------------------------
// 3. DATE INPUT SETUP
// --------------------------------------------------

function setDateMinimums() {
    const today = getLocalToday();

    startDateInput.min = today;
    endDateInput.min = today;

    startDateInput.addEventListener("change", function () {
        endDateInput.min = startDateInput.value || today;

        if (
            endDateInput.value &&
            endDateInput.value < startDateInput.value
        ) {
            endDateInput.value = "";
        }
    });
}

setDateMinimums();


// --------------------------------------------------
// 4. LOAD DESTINATIONS FROM DATABASE
// --------------------------------------------------

async function loadDestinations() {
    destinationSelect.innerHTML = `
        <option value="">Loading destinations...</option>
    `;

    try {
        const response = await fetch("/api/destinations");
        const data = await response.json();

        if (!response.ok || !data.success) {
            throw new Error(
                data.message || "Unable to load destinations."
            );
        }

        destinationSelect.innerHTML = `
            <option value="">Select destination</option>
        `;

        data.destinations.forEach(destination => {
            const option = document.createElement("option");

            option.value = destination;
            option.textContent = destination;

            destinationSelect.appendChild(option);
        });

        destinationCount.textContent =
            `${data.total_destinations} destinations available`;

        console.log("Destinations loaded:", data);

    } catch (error) {
        console.error("Destination loading error:", error);

        destinationSelect.innerHTML = `
            <option value="">Unable to load destinations</option>
        `;

        destinationCount.textContent =
            "Please refresh the page and try again.";
    }
}

loadDestinations();


// --------------------------------------------------
// 5. FORM SUBMISSION
// --------------------------------------------------

form.addEventListener("submit", async function (event) {
    event.preventDefault();

    const companionInput = document.querySelector(
        'input[name="companion"]:checked'
    );

    if (!companionInput) {
        showError("Please select your travel companion.");
        return;
    }

    const destination = destinationSelect.value;
    const startDate = startDateInput.value;
    const endDate = endDateInput.value;

    const today = getLocalToday();

    if (!destination) {
        showError("Please select a destination.");
        return;
    }

    if (!startDate || !endDate) {
        showError("Please select both travel dates.");
        return;
    }

    if (startDate < today) {
        showError("Start date cannot be in the past.");
        return;
    }

    if (endDate < startDate) {
        showError("End date cannot be before start date.");
        return;
    }

    const days = calculateTripDays(startDate, endDate);

    if (days < 1 || days > 30) {
        showError("Trip duration must be between 1 and 30 days.");
        return;
    }

    const travellers = Number(
        document.getElementById("travellers").value
    );

    const budget = Number(
        document.getElementById("budget").value
    );

    if (
        !Number.isInteger(travellers) ||
        travellers < 1 ||
        travellers > 100
    ) {
        showError("Please enter a valid number of travellers.");
        return;
    }

    if (!Number.isFinite(budget) || budget < 0) {
        showError("Please enter a valid trip budget.");
        return;
    }

    const interests = Array.from(
        document.querySelectorAll(".interest-grid input:checked")
    ).map(input => input.value);

    const tripData = {
        destination: destination,
        start_date: startDate,
        end_date: endDate,
        days: days,
        travellers: travellers,
        budget: budget,
        companion: companionInput.value,
        interests: interests
    };

    console.log("TripWise request:", tripData);

    generateBtn.disabled = true;
    generateBtn.textContent = "Planning your adventure...";

    results.innerHTML = `
        <div class="empty-state">
            <div class="empty-icon">✈</div>
            <h3>Creating your travel plan...</h3>
            <p>Finding attractions for your selected destination.</p>
        </div>
    `;

    try {
        const response = await fetch("/api/plan", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify(tripData)
        });

        const data = await response.json();

        if (!response.ok || !data.success) {
            throw new Error(
                data.message || "Unable to generate itinerary."
            );
        }

        currentPlan = data;

        normalizePlanForEditing();

        displayItinerary();

        document.getElementById("itinerary").scrollIntoView({
            behavior: "smooth"
        });

    } catch (error) {
        console.error("TripWise planning error:", error);
        showError(error.message);

    } finally {
        generateBtn.disabled = false;
        generateBtn.textContent = "✦ Generate My Travel Plan";
    }
});


// --------------------------------------------------
// 6. NORMALIZE ITINERARY
// --------------------------------------------------

function normalizePlanForEditing() {
    if (!currentPlan || !Array.isArray(currentPlan.itinerary)) {
        return;
    }

    currentPlan.itinerary.forEach((day, index) => {
        if (!Array.isArray(day.activities)) {
            day.activities = [];
        }

        if (!day.day) {
            day.day = index + 1;
        }

        if (!day.date && currentPlan.start_date) {
            const date = new Date(
                currentPlan.start_date + "T00:00:00"
            );

            date.setDate(date.getDate() + index);

            day.date = [
                date.getFullYear(),
                String(date.getMonth() + 1).padStart(2, "0"),
                String(date.getDate()).padStart(2, "0")
            ].join("-");
        }

        day.activities = day.activities.map(activity => ({
            ...activity,

            duration_hours: safeNumber(
                activity.duration_hours,
                2
            ),

            entry_cost_per_person:
                activity.entry_cost_per_person === null ||
                activity.entry_cost_per_person === undefined
                    ? null
                    : safeNumber(
                        activity.entry_cost_per_person,
                        null
                    ),

            source: activity.source || "recommended"
        }));
    });
}


// --------------------------------------------------
// 7. CALCULATE BUDGET AND DAILY HOURS
// --------------------------------------------------

function calculatePlanTotals() {
    const travellers = safeNumber(currentPlan.travellers, 1);

    let totalPerPerson = 0;
    let unknownFees = 0;

    currentPlan.itinerary.forEach(day => {
        let hours = 0;
        let dayCost = 0;
        let dayUnknown = 0;

        day.activities.forEach(activity => {
            hours += safeNumber(
                activity.duration_hours,
                0
            );

            if (
                activity.entry_cost_per_person === null ||
                activity.entry_cost_per_person === undefined
            ) {
                dayUnknown++;
            } else {
                dayCost += safeNumber(
                    activity.entry_cost_per_person,
                    0
                );
            }
        });

        day.total_hours = Math.round(hours * 100) / 100;

        day.entry_cost_per_person =
            Math.round(dayCost * 100) / 100;

        day.unknown_entry_fee_count = dayUnknown;

        totalPerPerson += dayCost;
        unknownFees += dayUnknown;
    });

    currentPlan.total_entry_cost_per_person =
        Math.round(totalPerPerson * 100) / 100;

    currentPlan.total_group_entry_cost =
        Math.round(totalPerPerson * travellers * 100) / 100;

    currentPlan.remaining_budget_after_entry =
        Math.round(
            (
                safeNumber(currentPlan.total_budget, 0) -
                currentPlan.total_group_entry_cost
            ) * 100
        ) / 100;

    currentPlan.unknown_entry_fee_count = unknownFees;

    if (unknownFees > 0) {
        currentPlan.budget_status =
            "Partial estimate: some places have no entrance-fee data.";

    } else if (
        currentPlan.total_group_entry_cost <=
        safeNumber(currentPlan.total_budget, 0)
    ) {
        currentPlan.budget_status =
            "Known attraction entry costs are within budget.";

    } else {
        currentPlan.budget_status =
            "Known attraction entry costs exceed budget.";
    }
}


// --------------------------------------------------
// 8. DISPLAY ITINERARY
// --------------------------------------------------

function displayItinerary() {
    if (!currentPlan) return;

    calculatePlanTotals();

    const data = currentPlan;

    let html = `
        <div class="results-title">

            <h2>
                Your ${escapeHTML(data.destination)} adventure ✈
            </h2>

            <p>
                ${escapeHTML(data.companion || document.querySelector('input[name="companion"]:checked')?.value || "")} trip ·
                ${data.travellers} ${Number(data.travellers) === 1 ? "traveller" : "travellers"} ·
                ${data.duration_days} ${Number(data.duration_days) === 1 ? "day" : "days"}
            </p>

            <p>
                📅 ${escapeHTML(formatDate(data.start_date))}
                – ${escapeHTML(formatDate(data.end_date))}
            </p>

        </div>

        <div class="summary-grid">

            <div class="summary-card">
                <p>Total trip budget</p>
                <h3>${formatMoney(data.total_budget)}</h3>
            </div>

            <div class="summary-card">
                <p>Budget per person</p>
                <h3>${formatMoney(data.budget_per_person)}</h3>
            </div>

            <div class="summary-card">
                <p>Group entry expenses</p>
                <h3>${formatMoney(data.total_group_entry_cost)}</h3>
            </div>

        </div>

        <div class="results-title">
            <h2>Your daily itinerary</h2>
            <p>Recommended places based on your preferences. You can add or remove places.</p>
        </div>
    `;

    data.itinerary.forEach((day, dayIndex) => {
        const activityDate = day.date
            ? formatDate(day.date)
            : "";

        html += `
            <div class="day-card">

                <h3>
                    ☀ Day ${day.day}

                    ${
                        activityDate
                            ? `<span class="duration">${escapeHTML(activityDate)}</span>`
                            : ""
                    }
                </h3>
        `;

        if (!day.activities.length) {
            html += `
                <p>
                    No places added to this day yet.
                    Use the button below to add one.
                </p>
            `;
        }

        day.activities.forEach((activity, activityIndex) => {
            const feeText =
                activity.entry_cost_per_person === null
                    ? "Not available"
                    : `${formatMoney(activity.entry_cost_per_person)} per person`;

            const locationText = [
                activity.city,
                activity.state
            ].filter(Boolean).join(", ");

            let sourceLabel = "";

            if (activity.source === "custom") {
                sourceLabel = `
                    <span style="font-size:11px;color:#168b70;">
                        Custom place
                    </span>
                `;
            } else if (activity.source === "database") {
                sourceLabel = `
                    <span style="font-size:11px;color:#168b70;">
                        Database place
                        ${locationText ? " · " + escapeHTML(locationText) : ""}
                    </span>
                `;
            }

            html += `
                <div class="activity">

                    <div style="min-width:0;flex:1;">

                        <h4>
                            ${escapeHTML(activity.name)}
                        </h4>

                        ${sourceLabel}

                        <p>
                            ${escapeHTML(activity.category || "Attraction")}
                            ${activity.description
                                ? " · " + escapeHTML(activity.description)
                                : ""}
                        </p>

                        ${
                            activity.address
                                ? `<p>📍 ${escapeHTML(activity.address)}</p>`
                                : ""
                        }

                        <p>
                            Entry estimate: ${escapeHTML(feeText)}
                        </p>

                        ${
                            activity.best_visit_time
                                ? `<p>🕒 Best visit time: ${escapeHTML(activity.best_visit_time)}</p>`
                                : ""
                        }

                    </div>

                    <div class="activity-editor-actions">

                        <span class="duration">
                            ${escapeHTML(activity.duration_hours)} ${Number(activity.duration_hours) === 1 ? "hour" : "hours"}
                        </span>

                        <button
                            type="button"
                            class="remove-place-btn"
                            data-action="remove"
                            data-day="${dayIndex}"
                            data-activity="${activityIndex}"
                        >
                            Remove
                        </button>

                    </div>

                </div>
            `;
        });

        html += `
                <p style="font-size:12px;color:#858598;margin-top:10px;">
                    Total scheduled time:
                    ${escapeHTML(day.total_hours)} ${Number(day.total_hours) === 1 ? "hour" : "hours"}
                </p>

                <button
                    type="button"
                    class="add-place-btn"
                    data-action="add"
                    data-day="${dayIndex}"
                >
                    ＋ Add Place
                </button>

            </div>
        `;
    });

    html += `
        <div class="day-card">

            <h3>💰 Budget overview</h3>

            <div class="activity">
                <span>Entry cost per person</span>
                <strong>
                    ${formatMoney(data.total_entry_cost_per_person)}
                </strong>
            </div>

            <div class="activity">
                <span>Total group entry cost</span>
                <strong>
                    ${formatMoney(data.total_group_entry_cost)}
                </strong>
            </div>

            <div class="activity">
                <span>Remaining budget after entry</span>
                <strong>
                    ${formatMoney(data.remaining_budget_after_entry)}
                </strong>
            </div>

            <p style="font-size:11px;color:#858598;margin-top:12px;">
                ${escapeHTML(data.budget_status)}

                Food, transport and accommodation
                are not included yet.
            </p>

        </div>

        <p style="text-align:center;color:#858598;font-size:10px;margin:15px;">
            Generated by ${escapeHTML(data.generated_by || "TripWise")}
        </p>
    `;

    results.innerHTML = html;
}


// --------------------------------------------------
// 9. ADD AND REMOVE BUTTON EVENTS
// --------------------------------------------------

results.addEventListener("click", function (event) {
    const addButton = event.target.closest(
        '[data-action="add"]'
    );

    const removeButton = event.target.closest(
        '[data-action="remove"]'
    );

    if (addButton) {
        openAddPlaceModal(
            Number(addButton.dataset.day)
        );

        return;
    }

    if (removeButton) {
        const dayIndex = Number(
            removeButton.dataset.day
        );

        const activityIndex = Number(
            removeButton.dataset.activity
        );

        const activity =
            currentPlan?.itinerary?.[dayIndex]?.activities?.[activityIndex];

        if (!activity) return;

        if (confirm(`Remove "${activity.name}" from Day ${dayIndex + 1}?`)) {
            currentPlan.itinerary[dayIndex].activities.splice(
                activityIndex,
                1
            );

            displayItinerary();
        }
    }
});


// --------------------------------------------------
// 10. OPEN ADD PLACE MODAL
// --------------------------------------------------

function openAddPlaceModal(dayIndex) {
    if (!currentPlan?.itinerary?.[dayIndex]) {
        return;
    }

    activeModalDay = dayIndex;

    placeModal.innerHTML = `
        <div
            class="place-modal-panel"
            role="dialog"
            aria-modal="true"
            aria-labelledby="placeModalTitle"
        >

            <div class="place-modal-header">

                <div>
                    <h3 id="placeModalTitle">
                        Add a place to Day ${dayIndex + 1}
                    </h3>

                    <p style="margin:5px 0 0;color:#777589;font-size:13px;">
                        Search attractions, then add to Day ${dayIndex + 1}.
                    </p>
                </div>

                <button
                    type="button"
                    class="modal-close"
                    data-modal-close
                    aria-label="Close"
                >
                    ×
                </button>

            </div>

            <div class="place-tabs">

                <button
                    type="button"
                    class="place-tab active"
                    data-mode="database"
                >
                    From database
                </button>

                <button
                    type="button"
                    class="place-tab"
                    data-mode="custom"
                >
                    Custom place
                </button>

            </div>

            <div id="databasePlacePanel">

                <label for="attractionSearch">
                    <strong>Search attractions in ${escapeHTML(currentPlan.destination)}</strong>
                </label>

                <input
                    id="attractionSearch"
                    type="search"
                    placeholder="Search by name, category…"
                >

                <label
                    class="search-scope-toggle"
                    style="display:flex;align-items:center;gap:8px;margin:8px 0 4px;font-size:13px;color:#57606a;cursor:pointer;"
                >
                    <input
                        type="checkbox"
                        id="searchScopeToggle"
                        style="margin:0;cursor:pointer;"
                    >
                    Search anywhere in India
                </label>

                <div
                    id="attractionSearchStatus"
                    class="custom-place-note"
                >
                    Loading attractions…
                </div>

                <div
                    id="attractionResults"
                    class="place-results"
                ></div>

            </div>

            <div id="customPlacePanel" hidden>

                <form id="customPlaceForm">

                    <label for="customPlaceName">
                        <strong>Place name</strong>
                    </label>

                    <input
                        id="customPlaceName"
                        maxlength="120"
                        required
                        placeholder="Enter place name"
                    >

                    <label for="customPlaceAddress">
                        <strong>Full address</strong>
                    </label>

                    <textarea
                        id="customPlaceAddress"
                        maxlength="300"
                        required
                        placeholder="Enter the full address"
                    ></textarea>

                    <label for="customPlaceDuration">
                        <strong>Estimated visit duration (hours)</strong>
                    </label>

                    <input
                        id="customPlaceDuration"
                        type="number"
                        min="0.25"
                        max="24"
                        step="0.25"
                        value="2"
                        required
                    >

                    <label for="customPlaceFee">
                        <strong>Entrance fee per person (₹, optional)</strong>
                    </label>

                    <input
                        id="customPlaceFee"
                        type="number"
                        min="0"
                        step="0.01"
                        placeholder="Leave blank if unknown"
                    >

                    <p class="custom-place-note">
                        Custom places are kept in this current itinerary only.
                        They are not saved to your Excel database.
                    </p>

                    <p
                        id="customPlaceError"
                        class="modal-message"
                    ></p>

                    <button
                        type="submit"
                        class="modal-primary"
                    >
                        Add custom place
                    </button>

                </form>

            </div>

        </div>
    `;

    placeModal.hidden = false;
    document.body.style.overflow = "hidden";

    // Derive the city and state to use for the default local-scope search.
    // currentPlan.destination may be a city ("Mysore") or a state ("Karnataka").
    // currentPlan.state is always a state string when available.
    const planDestination = (currentPlan.destination || "").trim();
    const planState       = (currentPlan.state || "").trim();

    // If destination equals state (e.g. "Goa", "Karnataka"), filter by state.
    // If destination is a city, filter by city only (state is broader).
    const isStateDestination = planDestination.toLowerCase() === planState.toLowerCase();
    const modalCity  = isStateDestination ? "" : planDestination;
    const modalState = isStateDestination ? planDestination : planState;

    // Store on the modal element so the toggle and search input can read them.
    placeModal.dataset.modalCity  = modalCity;
    placeModal.dataset.modalState = modalState;

    loadAttractionResults("", modalCity, modalState, "local");

    document.getElementById("attractionSearch").focus();
}


// --------------------------------------------------
// 11. CLOSE MODAL
// --------------------------------------------------

function closeAddPlaceModal() {
    placeModal.hidden = true;
    placeModal.innerHTML = "";

    document.body.style.overflow = "";

    activeModalDay = null;
}


placeModal.addEventListener("click", function (event) {
    if (
        event.target === placeModal ||
        event.target.closest("[data-modal-close]")
    ) {
        closeAddPlaceModal();
        return;
    }

    // Switch between database and custom place tabs.
    const tab = event.target.closest("[data-mode]");

    if (tab) {
        const mode = tab.dataset.mode;

        document.querySelectorAll(".place-tab").forEach(button => {
            button.classList.toggle(
                "active",
                button.dataset.mode === mode
            );
        });

        document.getElementById("databasePlacePanel").hidden =
            mode !== "database";

        document.getElementById("customPlacePanel").hidden =
            mode !== "custom";

        if (mode === "custom") {
            document.getElementById("customPlaceName").focus();
        }

        return;
    }

    // Add a selected database attraction.
    const chooseButton = event.target.closest(
        "[data-add-attraction]"
    );

    if (chooseButton) {
        try {
            const attraction = JSON.parse(
                decodeURIComponent(
                    chooseButton.dataset.attraction
                )
            );

            addDatabaseAttraction(attraction);

        } catch (error) {
            console.error("Unable to read selected attraction:", error);
            alert("Unable to add this attraction. Please try again.");
        }
    }
});


// --------------------------------------------------
// 12. SEARCH DATABASE ATTRACTIONS
// --------------------------------------------------

placeModal.addEventListener("input", function (event) {
    if (event.target.id === "attractionSearch") {
        clearTimeout(attractionSearchTimer);

        const query  = event.target.value.trim();
        const toggle = document.getElementById("searchScopeToggle");
        const scope  = toggle?.checked ? "all" : "local";
        const city   = scope === "local" ? (placeModal.dataset.modalCity  || "") : "";
        const state  = scope === "local" ? (placeModal.dataset.modalState || "") : "";

        attractionSearchTimer = setTimeout(() => {
            loadAttractionResults(query, city, state, scope);
        }, 250);
    }
});


placeModal.addEventListener("change", function (event) {
    if (event.target.id === "searchScopeToggle") {
        const query = (document.getElementById("attractionSearch")?.value || "").trim();
        const scope = event.target.checked ? "all" : "local";
        const city  = scope === "local" ? (placeModal.dataset.modalCity  || "") : "";
        const state = scope === "local" ? (placeModal.dataset.modalState || "") : "";

        // Update the search label to reflect current scope.
        const label = document.querySelector("#databasePlacePanel label[for='attractionSearch'] strong");
        if (label) {
            label.textContent = scope === "all"
                ? "Search anywhere in India"
                : `Search attractions in ${currentPlan.destination}`;
        }

        loadAttractionResults(query, city, state, scope);
    }
});


async function loadAttractionResults(query, city = "", state = "", scope = "local") {
    const status = document.getElementById("attractionSearchStatus");
    const container = document.getElementById("attractionResults");

    if (!status || !container) return;

    status.textContent = "Searching…";
    container.innerHTML = "";

    try {
        const params = new URLSearchParams({ q: query, scope });
        if (scope === "local") {
            if (city)  params.set("city",  city);
            if (state) params.set("state", state);
        }

        const response = await fetch(`/api/attractions?${params}`);
        const data = await response.json();

        if (!response.ok || !data.success) {
            throw new Error(data.message || "Attraction search failed.");
        }

        // Filter out attractions already in the itinerary.
        const existingNames = new Set();
        currentPlan.itinerary.forEach(day => {
            day.activities.forEach(activity => {
                existingNames.add(activity.name.trim().toLowerCase());
            });
        });

        const available = data.attractions.filter(
            item => !existingNames.has(item.name.trim().toLowerCase())
        );

        // Status line.
        const scopeLabel = scope === "all" ? "India" : (city || state || "destination");
        if (!available.length) {
            status.textContent = query
                ? `No unused results for "${query}" in ${scopeLabel}.`
                : `No attractions found in ${scopeLabel}. Try the "Search anywhere in India" toggle.`;
        } else {
            status.textContent = `${available.length} attraction(s) in ${scopeLabel}.`;
        }

        if (!available.length) return;

        container.innerHTML = available.map(item => {
            const fee = item.entry_cost_per_person === null
                ? "Fee not listed"
                : `${formatMoney(item.entry_cost_per_person)} per person`;

            // Always show city and state clearly.
            const location = [item.city, item.state]
                .filter(Boolean).join(", ") || "Location not listed";

            const payload = encodeURIComponent(JSON.stringify(item));

            return `
                <div class="place-result">
                    <div>
                        <strong>${escapeHTML(item.name)}</strong>
                        <p>
                            ${escapeHTML(location)}
                            · ${escapeHTML(item.category)}
                            · ${escapeHTML(fee)}
                        </p>
                    </div>
                    <button
                        type="button"
                        data-add-attraction
                        data-attraction="${payload}"
                    >
                        Add
                    </button>
                </div>
            `;
        }).join("");

    } catch (error) {
        console.error("Attraction search error:", error);
        status.textContent = error.message || "Unable to search attractions.";
    }
}


// --------------------------------------------------
// 13. CHECK DUPLICATE PLACES
// --------------------------------------------------

function isDuplicatePlace(name) {
    const key = name.trim().toLowerCase();

    return currentPlan.itinerary.some(day => {
        return day.activities.some(activity => {
            return activity.name.trim().toLowerCase() === key;
        });
    });
}


// --------------------------------------------------
// 14. ADD DATABASE ATTRACTION TO DAY
// --------------------------------------------------

function addDatabaseAttraction(item) {
    if (!currentPlan || activeModalDay === null) {
        return;
    }

    if (isDuplicatePlace(item.name)) {
        alert("This attraction is already in your itinerary.");
        return;
    }

    const activity = {
        database_id: item.id,

        name: item.name,

        city: item.city,

        state: item.state,

        category: item.category || "Attraction",

        description: item.description || "",

        duration_hours: safeNumber(
            item.duration_hours,
            2
        ) || 2,

        entry_cost_per_person:
            item.entry_cost_per_person === null
                ? null
                : safeNumber(
                    item.entry_cost_per_person,
                    null
                ),

        best_visit_time: item.best_visit_time || "All",

        source: "database"
    };

    const newName = (activity.name || "").trim().toLowerCase();
    const existingDay = (currentPlan.itinerary || []).find(d =>
        (d.activities || []).some(a => (a.name || "").trim().toLowerCase() === newName)
    );
    if (existingDay) {
        const allowDuplicate = window.confirm(
            `"${activity.name}" is already scheduled on Day ${existingDay.day}. Add it anyway?`
        );
        if (!allowDuplicate) {
            return;
        }
    }

    currentPlan.itinerary[activeModalDay].activities.push(
        activity
    );

    closeAddPlaceModal();

    displayItinerary();
}


// --------------------------------------------------
// 15. ADD CUSTOM PLACE
// --------------------------------------------------

placeModal.addEventListener("submit", function (event) {
    if (event.target.id !== "customPlaceForm") {
        return;
    }

    event.preventDefault();

    const name = document.getElementById(
        "customPlaceName"
    ).value.trim();

    const address = document.getElementById(
        "customPlaceAddress"
    ).value.trim();

    const duration = Number(
        document.getElementById("customPlaceDuration").value
    );

    const feeInput = document.getElementById(
        "customPlaceFee"
    ).value.trim();

    const fee = feeInput === ""
        ? null
        : Number(feeInput);

    const error = document.getElementById(
        "customPlaceError"
    );

    if (!name || !address) {
        error.textContent =
            "Please enter both the place name and full address.";
        return;
    }

    if (
        !Number.isFinite(duration) ||
        duration <= 0 ||
        duration > 24
    ) {
        error.textContent =
            "Duration must be greater than 0 and no more than 24 hours.";
        return;
    }

    if (
        fee !== null &&
        (!Number.isFinite(fee) || fee < 0)
    ) {
        error.textContent =
            "Enter a valid non-negative entrance fee, or leave it blank.";
        return;
    }

    if (isDuplicatePlace(name)) {
        error.textContent =
            "This place is already present in your itinerary.";
        return;
    }

    const activity = {
        name: name,

        address: address,

        city: "",

        state: "",

        category: "Custom place",

        description: "Added manually by the traveller.",

        duration_hours: duration,

        entry_cost_per_person: fee,

        best_visit_time: "",

        source: "custom"
    };

    const newName = (activity.name || "").trim().toLowerCase();
    const existingDay = (currentPlan.itinerary || []).find(d =>
        (d.activities || []).some(a => (a.name || "").trim().toLowerCase() === newName)
    );
    if (existingDay) {
        const allowDuplicate = window.confirm(
            `"${activity.name}" is already scheduled on Day ${existingDay.day}. Add it anyway?`
        );
        if (!allowDuplicate) {
            return;
        }
    }

    currentPlan.itinerary[activeModalDay].activities.push(
        activity
    );

    closeAddPlaceModal();

    displayItinerary();
});


// --------------------------------------------------
// 16. CLOSE MODAL WITH ESCAPE KEY
// --------------------------------------------------

document.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && !placeModal.hidden) {
        closeAddPlaceModal();
    }
});


// --------------------------------------------------
// PROFILE & SETTINGS (localStorage)
// --------------------------------------------------
(function initProfileAndSettings() {
    const PROFILE_KEY = "tripwise_profile";
    const SETTINGS_KEY = "tripwise_settings";
    const STATS_KEY = "tripwise_stats";

    const defaultProfile = {
        name: "TripWise Traveller",
        email: "traveller@tripwise.local",
        phone: "",
        bio: "Exploring India one itinerary at a time."
    };

    const defaultSettings = {
        preferredType: "Sightseeing",
        defaultTravellers: 2,
        currency: "INR",
        theme: "light",
        notifTravel: true,
        notifReminders: true
    };

    function getStored(key, fallback) {
        try {
            const raw = localStorage.getItem(key);
            return raw ? { ...fallback, ...JSON.parse(raw) } : { ...fallback };
        } catch {
            return { ...fallback };
        }
    }

    function applyTheme(theme) {
        document.body.classList.toggle("dark-theme", theme === "dark");
    }

    function renderProfile() {
        const p = getStored(PROFILE_KEY, defaultProfile);
        const initials = (p.name || "TW").trim().split(/\s+/).map(w => w[0]).join("").slice(0, 2).toUpperCase() || "TW";
        const avatarEl = document.getElementById("profileAvatar");
        if (avatarEl) avatarEl.textContent = initials;
        document.getElementById("profileDisplayName").textContent = p.name || defaultProfile.name;
        document.getElementById("profileDisplayEmail").textContent = p.email || defaultProfile.email;
        document.getElementById("profileDisplayPhone").textContent = p.phone || "Not provided";
        document.getElementById("profileDisplayBio").textContent = p.bio || "Not provided";
        document.getElementById("setAccName").value = p.name || "";
        document.getElementById("setAccEmail").value = p.email || "";

        const stats = getStored(STATS_KEY, { totalTrips: 0, destinations: {} });
        const destEntries = Object.entries(stats.destinations || {});
        let fav = "—";
        if (destEntries.length) {
            destEntries.sort((a, b) => b[1] - a[1]);
            fav = destEntries[0][0];
        }
        document.getElementById("statTotalTrips").textContent = String(stats.totalTrips || 0);
        document.getElementById("statFavDest").textContent = fav;
        document.getElementById("statDestCount").textContent = String(destEntries.length);
    }

    function renderSettings() {
        const s = getStored(SETTINGS_KEY, defaultSettings);
        document.getElementById("setPrefType").value = s.preferredType;
        document.getElementById("setDefTravellers").value = s.defaultTravellers;
        document.getElementById("setCurrency").value = s.currency;
        document.getElementById("setTheme").value = s.theme;
        document.getElementById("setNotifTravel").checked = !!s.notifTravel;
        document.getElementById("setNotifReminders").checked = !!s.notifReminders;
        applyTheme(s.theme);

        const travInput = document.getElementById("travellers");
        if (travInput && s.defaultTravellers) travInput.value = s.defaultTravellers;
    }

    function showPage(page) {
        const dashIds = ["dashboard", "explore", "planner", "itinerary"];
        const isSub = page === "profile" || page === "settings";
        dashIds.forEach(id => {
            const el = document.getElementById(id);
            if (el) el.style.display = isSub ? "none" : "";
        });
        document.getElementById("profile").style.display = page === "profile" ? "" : "none";
        document.getElementById("settings").style.display = page === "settings" ? "" : "none";
        if (page === "profile") renderProfile();
        if (page === "settings") renderSettings();
        window.scrollTo({ top: 0, behavior: "smooth" });
    }

    document.getElementById("navProfile")?.addEventListener("click", (e) => {
        e.preventDefault();
        showPage("profile");
    });
    document.getElementById("navSettings")?.addEventListener("click", (e) => {
        e.preventDefault();
        showPage("settings");
    });
    document.querySelectorAll(".back-dashboard-btn").forEach(btn => {
        btn.addEventListener("click", () => showPage("dashboard"));
    });

    // Edit Profile
    document.getElementById("editProfileBtn")?.addEventListener("click", () => {
        const p = getStored(PROFILE_KEY, defaultProfile);
        document.getElementById("profName").value = p.name;
        document.getElementById("profEmail").value = p.email;
        document.getElementById("profPhone").value = p.phone;
        document.getElementById("profBio").value = p.bio;
        document.getElementById("profileViewMode").style.display = "none";
        document.getElementById("profileEditForm").style.display = "";
    });

    document.getElementById("cancelProfileBtn")?.addEventListener("click", () => {
        document.getElementById("profileEditForm").style.display = "none";
        document.getElementById("profileViewMode").style.display = "";
    });

    document.getElementById("profileEditForm")?.addEventListener("submit", (e) => {
        e.preventDefault();
        const updated = {
            name: document.getElementById("profName").value.trim() || defaultProfile.name,
            email: document.getElementById("profEmail").value.trim() || defaultProfile.email,
            phone: document.getElementById("profPhone").value.trim(),
            bio: document.getElementById("profBio").value.trim()
        };
        localStorage.setItem(PROFILE_KEY, JSON.stringify(updated));
        document.getElementById("profileEditForm").style.display = "none";
        document.getElementById("profileViewMode").style.display = "";
        renderProfile();
    });

    // Save Settings
    document.getElementById("saveSettingsBtn")?.addEventListener("click", () => {
        const s = {
            preferredType: document.getElementById("setPrefType").value,
            defaultTravellers: Number(document.getElementById("setDefTravellers").value) || 2,
            currency: document.getElementById("setCurrency").value,
            theme: document.getElementById("setTheme").value,
            notifTravel: document.getElementById("setNotifTravel").checked,
            notifReminders: document.getElementById("setNotifReminders").checked
        };
        localStorage.setItem(SETTINGS_KEY, JSON.stringify(s));

        const p = getStored(PROFILE_KEY, defaultProfile);
        const accName = document.getElementById("setAccName").value.trim();
        const accEmail = document.getElementById("setAccEmail").value.trim();
        if (accName) p.name = accName;
        if (accEmail) p.email = accEmail;
        localStorage.setItem(PROFILE_KEY, JSON.stringify(p));

        renderSettings();
        renderProfile();
        const msg = document.getElementById("settingsSavedMsg");
        if (msg) {
            msg.style.display = "inline";
            setTimeout(() => { msg.style.display = "none"; }, 2000);
        }
    });

    // Track trip stats when /api/plan succeeds
    const origFetch = window.fetch;
    window.fetch = async function (...args) {
        const res = await origFetch.apply(this, args);
        try {
            if (typeof args[0] === "string" && args[0].includes("/api/plan") && res.ok) {
                const clone = res.clone();
                const data = await clone.json();
                if (data && data.success && data.destination) {
                    const stats = getStored(STATS_KEY, { totalTrips: 0, destinations: {} });
                    stats.totalTrips = (stats.totalTrips || 0) + 1;
                    stats.destinations[data.destination] = (stats.destinations[data.destination] || 0) + 1;
                    localStorage.setItem(STATS_KEY, JSON.stringify(stats));
                }
            }
        } catch {}
        return res;
    };

    renderProfile();
    renderSettings();
})();


// --------------------------------------------------
// EXPLORE, SAVED PLACES & GLOBAL STATE SYNC
// --------------------------------------------------
(function initExploreAndSaved() {
    const SAVED_KEY = "tripwise_saved_places";
    const SETTINGS_KEY = "tripwise_settings";
    let allAttractions = [];
    let activeCategory = "All";

    function getSavedPlaces() {
        try {
            const raw = localStorage.getItem(SAVED_KEY);
            const parsed = raw ? JSON.parse(raw) : [];
            return Array.isArray(parsed) ? parsed : [];
        } catch {
            return [];
        }
    }

    function setSavedPlaces(list) {
        localStorage.setItem(SAVED_KEY, JSON.stringify(list));
    }

    function getCurrencySymbol() {
        try {
            const s = JSON.parse(localStorage.getItem(SETTINGS_KEY) || "{}");
            if (s.currency === "USD") return "$";
            if (s.currency === "EUR") return "€";
        } catch {}
        return "₹";
    }

    function formatFee(fee) {
        if (fee === null || fee === undefined || Number.isNaN(Number(fee))) {
            return "Entry fee unknown";
        }
        if (Number(fee) === 0) return "Free entry";
        return `${getCurrencySymbol()}${Number(fee).toLocaleString()}`;
    }

    function isSaved(name) {
        const key = (name || "").trim().toLowerCase();
        return getSavedPlaces().some(p => (p.name || "").trim().toLowerCase() === key);
    }

    function toggleSavePlace(item) {
        const key = (item.name || "").trim().toLowerCase();
        let saved = getSavedPlaces();
        if (saved.some(p => (p.name || "").trim().toLowerCase() === key)) {
            saved = saved.filter(p => (p.name || "").trim().toLowerCase() !== key);
        } else {
            saved.push({
                id: item.id || "",
                name: item.name,
                city: item.city || "",
                state: item.state || "",
                category: item.category || "Attraction",
                description: item.description || "",
                duration_hours: item.duration_hours || 2,
                entry_cost_per_person: item.entry_cost_per_person ?? null,
                best_visit_time: item.best_visit_time || "All"
            });
        }
        setSavedPlaces(saved);
        renderExploreGrid();
        renderSavedGrid();
    }

    function addPlaceToItinerary(item) {
        if (typeof currentPlan === "undefined" || !currentPlan || !Array.isArray(currentPlan.itinerary) || !currentPlan.itinerary.length) {
            alert("Generate an itinerary first, then you can add places to any day.");
            return;
        }
        const newName = (item.name || "").trim().toLowerCase();
        const existingDay = currentPlan.itinerary.find(d =>
            (d.activities || []).some(a => (a.name || "").trim().toLowerCase() === newName)
        );
        if (existingDay) {
            if (!window.confirm(`"${item.name}" is already scheduled on Day ${existingDay.day}. Add it anyway?`)) {
                return;
            }
        }
        currentPlan.itinerary[0].activities.push({
            id: item.id || "",
            name: item.name,
            city: item.city || "",
            state: item.state || "",
            category: item.category || "Attraction",
            description: item.description || "",
            duration_hours: Number(item.duration_hours) || 2,
            entry_cost_per_person: item.entry_cost_per_person ?? null,
            best_visit_time: item.best_visit_time || "All",
            source: "database"
        });
        if (typeof displayItinerary === "function") displayItinerary();
        alert(`Added "${item.name}" to Day 1 of your itinerary.`);
    }

    const CATEGORY_KEYWORDS = {
        Nature: ["nature", "park", "lake", "garden", "botanical", "hill", "waterfall", "wildlife", "biological", "forest", "valley", "cave", "island"],
        Adventure: ["adventure", "trek", "amusement", "safari", "water park", "rafting", "camping", "wildlife"],
        Beaches: ["beach", "coast", "sea", "island"],
        History: ["history", "historical", "fort", "palace", "monument", "heritage", "memorial", "tomb", "archaeological", "ruins"],
        Temple: ["temple", "shrine", "church", "mosque", "gurudwara", "monastery", "religious"],
        Museum: ["museum", "art gallery", "gallery", "science", "planetarium", "aerospace"],
        Sightseeing: ["sightseeing", "landmark", "viewpoint", "tower", "market", "bazaar", "mall", "dam", "bridge", "lake", "park", "palace", "fort", "temple", "museum"]
    };

    function matchesCategory(item, cat) {
        if (!cat || cat === "All") return true;
        const hay = `${item.category || ""} ${item.description || ""}`.toLowerCase();
        const keywords = CATEGORY_KEYWORDS[cat] || [cat.toLowerCase()];
        return keywords.some(kw => hay.includes(kw));
    }

    function renderExploreGrid() {
        const grid = document.getElementById("exploreAttractionsGrid");
        if (!grid) return;
        const q = (document.getElementById("exploreSearch")?.value || "").trim().toLowerCase();
        const dest = (document.getElementById("exploreDestFilter")?.value || "").trim().toLowerCase();

        const filtered = allAttractions.filter(item => {
            if (dest && (item.city || "").toLowerCase() !== dest && (item.state || "").toLowerCase() !== dest) return false;
            if (!matchesCategory(item, activeCategory)) return false;
            if (q && !`${item.name} ${item.city} ${item.state}`.toLowerCase().includes(q)) return false;
            return true;
        }).slice(0, 24);

        if (!filtered.length) {
            grid.innerHTML = `<p class="ps-muted">No attractions match your filters.</p>`;
            return;
        }

        grid.innerHTML = "";
        filtered.forEach(item => {
            const saved = isSaved(item.name);
            const dur = Number(item.duration_hours) || 2;
            const durLabel = `${dur} ${dur === 1 ? "hour" : "hours"}`;
            const card = document.createElement("div");
            card.className = "attraction-card";
            card.innerHTML = `
                <div>
                    <div class="attraction-card-top">
                        <h4>${escapeHTML(item.name)}</h4>
                        <button type="button" class="save-fav-btn ${saved ? "saved" : ""}">${saved ? "♥ Saved" : "♡ Save"}</button>
                    </div>
                    <p class="attraction-meta">${escapeHTML(item.city)}${item.state ? ", " + escapeHTML(item.state) : ""} · ${escapeHTML(item.category || "Attraction")}</p>
                    <p class="attraction-desc" style="margin-top:8px;">${escapeHTML(item.description || "Verified Indian attraction.")}</p>
                </div>
                <div class="attraction-card-footer">
                    <span class="ps-muted">${escapeHTML(formatFee(item.entry_cost_per_person))} · ${escapeHTML(durLabel)}</span>
                    <button type="button" class="secondary-btn add-itin-btn" style="padding:5px 10px;font-size:12px;">+ Add</button>
                </div>
            `;
            card.querySelector(".save-fav-btn").addEventListener("click", () => toggleSavePlace(item));
            card.querySelector(".add-itin-btn").addEventListener("click", () => addPlaceToItinerary(item));
            grid.appendChild(card);
        });
    }

    function renderSavedGrid() {
        const grid = document.getElementById("savedPlacesGrid");
        if (!grid) return;
        const q = (document.getElementById("savedSearch")?.value || "").trim().toLowerCase();
        const cat = document.getElementById("savedCatFilter")?.value || "All";
        const saved = getSavedPlaces().filter(item => {
            if (!matchesCategory(item, cat)) return false;
            if (q && !`${item.name} ${item.city} ${item.category}`.toLowerCase().includes(q)) return false;
            return true;
        });

        if (!saved.length) {
            grid.innerHTML = `<div class="ps-card"><p class="ps-muted">No saved places yet. Click <strong>♡ Save</strong> on any attraction in Explore to save it here.</p></div>`;
            return;
        }

        grid.innerHTML = "";
        saved.forEach(item => {
            const card = document.createElement("div");
            card.className = "attraction-card";
            card.innerHTML = `
                <div>
                    <div class="attraction-card-top">
                        <h4>${escapeHTML(item.name)}</h4>
                        <button type="button" class="save-fav-btn saved">Remove</button>
                    </div>
                    <p class="attraction-meta">${escapeHTML(item.city)}${item.state ? ", " + escapeHTML(item.state) : ""} · ${escapeHTML(item.category || "Attraction")}</p>
                </div>
                <div class="attraction-card-footer">
                    <span class="ps-muted">${escapeHTML(formatFee(item.entry_cost_per_person))}</span>
                    <button type="button" class="secondary-btn add-itin-btn" style="padding:5px 10px;font-size:12px;">+ Add to Itinerary</button>
                </div>
            `;
            card.querySelector(".save-fav-btn").addEventListener("click", () => toggleSavePlace(item));
            card.querySelector(".add-itin-btn").addEventListener("click", () => addPlaceToItinerary(item));
            grid.appendChild(card);
        });
    }

    // Sidebar active state & Saved Places navigation
    const navLinks = document.querySelectorAll("aside nav .nav-item, .sidebar-bottom .nav-item");
    function setActiveNav(el) {
        navLinks.forEach(n => n.classList.remove("active"));
        if (el) el.classList.add("active");
    }

    function showMainSection(targetId) {
        const dashIds = ["dashboard", "explore", "planner", "itinerary"];
        const subIds = ["profile", "settings", "savedPlaces"];
        const isSub = subIds.includes(targetId);
        dashIds.forEach(id => {
            const el = document.getElementById(id);
            if (el) el.style.display = isSub ? "none" : "";
        });
        subIds.forEach(id => {
            const el = document.getElementById(id);
            if (el) el.style.display = id === targetId ? "" : "none";
        });
        if (targetId === "savedPlaces") renderSavedGrid();
        if (!isSub && targetId && targetId !== "dashboard") {
            document.getElementById(targetId)?.scrollIntoView({ behavior: "smooth" });
        } else {
            window.scrollTo({ top: 0, behavior: "smooth" });
        }
    }

    navLinks.forEach(link => {
        link.addEventListener("click", (e) => {
            const href = link.getAttribute("href") || "";
            if (href.startsWith("#")) {
                e.preventDefault();
                setActiveNav(link);
                showMainSection(href.slice(1));
            }
        });
    });

    document.querySelectorAll(".back-dashboard-btn").forEach(btn => {
        btn.addEventListener("click", () => {
            setActiveNav(document.getElementById("navDashboard"));
            showMainSection("dashboard");
        });
    });

    // Load attractions & destinations for Explore
    fetch("/api/attractions?scope=all")
        .then(r => r.json())
        .then(data => {
            allAttractions = data.attractions || data.results || [];
            renderExploreGrid();
        })
        .catch(() => {
            const grid = document.getElementById("exploreAttractionsGrid");
            if (grid) grid.innerHTML = `<p class="ps-muted">Unable to load attractions.</p>`;
        });

    fetch("/api/destinations")
        .then(r => r.json())
        .then(data => {
            const sel = document.getElementById("exploreDestFilter");
            if (sel && Array.isArray(data.destinations)) {
                data.destinations.forEach(d => {
                    const opt = document.createElement("option");
                    opt.value = d;
                    opt.textContent = d;
                    sel.appendChild(opt);
                });
            }
        })
        .catch(() => {});

    document.getElementById("exploreSearch")?.addEventListener("input", renderExploreGrid);
    document.getElementById("exploreDestFilter")?.addEventListener("change", renderExploreGrid);
    document.getElementById("exploreCategoryChips")?.addEventListener("click", (e) => {
        const btn = e.target.closest(".chip-btn");
        if (!btn) return;
        document.querySelectorAll("#exploreCategoryChips .chip-btn").forEach(b => b.classList.remove("active"));
        btn.classList.add("active");
        activeCategory = btn.dataset.cat || "All";
        renderExploreGrid();
    });

    document.getElementById("savedSearch")?.addEventListener("input", renderSavedGrid);
    document.getElementById("savedCatFilter")?.addEventListener("change", renderSavedGrid);
    renderSavedGrid();
})();
