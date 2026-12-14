// Voting system enhancements

document.addEventListener("DOMContentLoaded", () => {
    // Highlight selected ballot option (plurality)
    const options = document.querySelectorAll(".ballot-option");
    options.forEach((option) => {
        const input = option.querySelector("input[type='radio']");
        if (!input) return;
        input.addEventListener("change", () => {
            options.forEach((o) => o.classList.remove("selected"));
            if (input.checked) option.classList.add("selected");
        });
    });

    // Confirm before submitting a vote
    const voteForm = document.getElementById("vote-form");
    if (voteForm) {
        voteForm.addEventListener("submit", (e) => {
            const isRanked = voteForm.querySelector(".ranked-ballot") !== null;

            if (isRanked) {
                const selects = voteForm.querySelectorAll(".rank-select");
                const values = Array.from(selects).map((s) => s.value).filter(Boolean);
                if (values.length !== selects.length) {
                    e.preventDefault();
                    alert("Please rank all candidates before submitting.");
                    return;
                }
                const unique = new Set(values);
                if (unique.size !== values.length) {
                    e.preventDefault();
                    alert("Each rank must be unique. Please use each number only once.");
                    return;
                }
            } else {
                const selected = voteForm.querySelector("input[name='candidate_id']:checked");
                if (!selected) {
                    e.preventDefault();
                    alert("Please select a candidate before submitting.");
                    return;
                }
            }

            const confirmed = confirm("Submit your vote? This action cannot be undone.");
            if (!confirmed) e.preventDefault();
        });

        // Highlight ranked selections
        const rankSelects = voteForm.querySelectorAll(".rank-select");
        rankSelects.forEach((select) => {
            select.addEventListener("change", () => {
                const option = select.closest(".ballot-option");
                if (select.value) {
                    option.classList.add("selected");
                } else {
                    option.classList.remove("selected");
                }
            });
        });
    }

    // Auto-dismiss flash messages
    document.querySelectorAll(".flash").forEach((flash) => {
        setTimeout(() => {
            flash.style.transition = "opacity 0.4s ease";
            flash.style.opacity = "0";
            setTimeout(() => flash.remove(), 400);
        }, 5000);
    });

    // Receipt code copy to clipboard
    const receiptCode = document.querySelector(".receipt-code");
    if (receiptCode) {
        receiptCode.style.cursor = "pointer";
        receiptCode.title = "Click to copy";
        receiptCode.addEventListener("click", () => {
            navigator.clipboard.writeText(receiptCode.textContent.trim()).then(() => {
                const original = receiptCode.textContent;
                receiptCode.textContent = "Copied!";
                setTimeout(() => { receiptCode.textContent = original; }, 1500);
            });
        });
    }
});
