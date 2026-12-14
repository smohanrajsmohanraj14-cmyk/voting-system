// ChainVote UI behavior

document.addEventListener("DOMContentLoaded", () => {
  // Mobile navigation toggle
  const toggle = document.querySelector(".nav-toggle");
  const navLinks = document.getElementById("nav-links");
  if (toggle && navLinks) {
    toggle.addEventListener("click", () => {
      const isOpen = navLinks.classList.toggle("is-open");
      toggle.setAttribute("aria-expanded", String(isOpen));
    });

    // Close menu when a link is clicked (mobile)
    navLinks.querySelectorAll("a").forEach((link) => {
      link.addEventListener("click", () => {
        if (window.innerWidth <= 720) {
          navLinks.classList.remove("is-open");
          toggle.setAttribute("aria-expanded", "false");
        }
      });
    });

    // Reset on resize to desktop
    let resizeTimer;
    window.addEventListener("resize", () => {
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(() => {
        if (window.innerWidth > 720) {
          navLinks.classList.remove("is-open");
          toggle.setAttribute("aria-expanded", "false");
        }
      }, 100);
    });
  }

  // Plurality ballot: highlight selected option
  const radioOptions = document.querySelectorAll(".ballot-option input[type='radio']");
  radioOptions.forEach((input) => {
    const option = input.closest(".ballot-option");
    if (!option) return;

    const sync = () => {
      document.querySelectorAll(".ballot-option").forEach((o) => o.classList.remove("selected"));
      if (input.checked) option.classList.add("selected");
    };

    input.addEventListener("change", sync);
    // initialize
    if (input.checked) option.classList.add("selected");
  });

  // Ranked ballot: mark selected rows
  document.querySelectorAll(".rank-select").forEach((select) => {
    const option = select.closest(".ballot-option");
    if (!option) return;
    const sync = () => option.classList.toggle("selected", !!select.value);
    select.addEventListener("change", sync);
    sync();
  });

  // Vote form confirmation + validation guard (works with server-side validation)
  const voteForm = document.getElementById("vote-form");
  if (voteForm) {
    voteForm.addEventListener("submit", (e) => {
      const isRanked = voteForm.querySelector(".ranked-ballot") !== null;

      if (isRanked) {
        const selects = Array.from(voteForm.querySelectorAll(".rank-select"));
        const values = selects.map((s) => s.value).filter(Boolean);

        if (values.length !== selects.length) {
          e.preventDefault();
          window.alert("Please rank all candidates before submitting your ballot.");
          return;
        }
        const unique = new Set(values);
        if (unique.size !== values.length) {
          e.preventDefault();
          window.alert("Each rank must be unique. Please check your selections.");
          return;
        }
      } else {
        const selected = voteForm.querySelector("input[name='candidate_id']:checked");
        if (!selected) {
          e.preventDefault();
          window.alert("Please select a candidate before submitting your ballot.");
          return;
        }
      }

      const confirmed = window.confirm(
        "Submit your vote now? This action cannot be undone."
      );
      if (!confirmed) e.preventDefault();
    });
  }

  // Auto-dismiss flash messages (with pause on hover)
  document.querySelectorAll(".flash").forEach((flash) => {
    let timer = setTimeout(() => dismissFlash(flash), 5000);
    flash.addEventListener("mouseenter", () => clearTimeout(timer));
    flash.addEventListener("mouseleave", () => {
      timer = setTimeout(() => dismissFlash(flash), 2000);
    });
  });

  function dismissFlash(flash) {
    if (!flash.isConnected) return;
    flash.style.transition = "opacity 0.3s ease, transform 0.3s ease";
    flash.style.opacity = "0";
    flash.style.transform = "translateY(-4px)";
    setTimeout(() => flash.remove(), 300);
  }

  // Receipt code copy to clipboard
  const receiptCode = document.querySelector(".receipt-code");
  if (receiptCode) {
    receiptCode.style.cursor = "pointer";
    receiptCode.setAttribute("title", "Click to copy receipt code");
    receiptCode.setAttribute("role", "button");
    receiptCode.setAttribute("tabindex", "0");

    const copy = async () => {
      const text = receiptCode.textContent.trim();
      try {
        await navigator.clipboard.writeText(text);
        showCopied(receiptCode, text);
      } catch (_) {
        // Fallback
        const ta = document.createElement("textarea");
        ta.value = text;
        ta.style.position = "fixed";
        ta.style.left = "-9999px";
        document.body.appendChild(ta);
        ta.select();
        try { document.execCommand("copy"); showCopied(receiptCode, text); } catch (e) {}
        document.body.removeChild(ta);
      }
    };

    receiptCode.addEventListener("click", copy);
    receiptCode.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); copy(); }
    });
  }

  function showCopied(el, original) {
    el.textContent = "Copied!";
    el.style.color = "#1f8f5f";
    setTimeout(() => {
      el.textContent = original;
      el.style.color = "";
    }, 1400);
  }
});
