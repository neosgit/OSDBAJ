# Apply Link Health Checker

An automated daily link checker for opensourcedbajobs.com that validates external job application links and reports directly to GitHub Issues (which GitHub emails to the repo owner).

Every run:

1. **Counts every live job post** on the site (sitemap), opens each post, reads the **Apply Now** button, and records both the apply link **and the page it actually lands on** (redirects followed — the same destination a click reaches).
2. **Decides who is still hiring**, with strict no-false-alarm rules:
   | Status | Meaning |
   |---|---|
   | 🟢 ONLINE | Verified live (HTTP OK, ATS API, or a real-browser render) |
   | 🟠 CLOSED | Employer stopped hiring — visible "no longer available/closed" text, or a **passed apply-by date**, with no working Apply button |
   | 🔴 DEAD | Page gone — hard HTTP 404/410 |
   | 🟡 MANUAL REVIEW | Bot-wall/timeout/unclear — **never guessed dead**; click once yourself |
3. **Finds smart duplicates**: links differing only in tracking params, or different links landing on the **same page**, are grouped and tagged **`DUPLICATE_XXX`** (deterministic — same group keeps the same tag every day). Sort the CSV by `duplicate_tag`.
4. Emails an issue summary + uploads artifacts: **`report.html`** (interactive: summary cards, filter by status/tag, click column headers to sort), `report_final.csv`, `summary.json`.

**CSV columns:** `job_url, title, apply_url, landing_url, status, duplicate_tag, evidence` — **evidence** always says *why* the checker judged the link the way it did.

### How to use
- Runs automatically every day at **10:47 AM IST** (change `cron:` in `.github/workflows/link-check.yml`).
- Results arrive as **emailed GitHub Issues**; the run also shows the report under its Summary, and the HTML report is in the run's **Artifacts**.
- Manual run: **Actions → Daily Apply Link Checker → Run workflow**.
- **Read-only**: it never changes anything on the website or in WordPress.
- Setup for a fresh repo: see `SETUP_GUIDE.md`.
