# The Lost & Found Detective

A beginner-friendly lost and found web app built with HTML, CSS, JavaScript, Python Flask, and SQLite. It saves lost and found reports, suggests possible matches with simple local scoring, and lets a person submit ownership details for review. It does not use paid services or external AI APIs.

## Project structure

```text
lost-and-found-detective/
├── app.py                  # Flask routes, uploads, and app startup
├── database.py             # SQLite setup and connection helpers
├── matcher.py              # Explainable rule-based matching logic
├── schema.sql              # SQLite table definitions
├── requirements.txt        # Python dependency list
├── README.md               # Setup and usage guide
├── .gitignore              # Local files Git should ignore
├── agents/                 # Modular rule-based workflow agents
│   ├── workflow_coordinator.py
│   ├── image_analysis_agent.py
│   ├── description_analysis_agent.py
│   ├── matching_agent.py
│   ├── ownership_verification_agent.py
│   ├── notification_agent.py
│   └── recovery_coordination_agent.py
├── sample_data/
│   └── matching_cases.json # Example lost/found reports for matching
├── tests/
│   └── test_matcher.py      # Standard-library matching tests
├── templates/
│   ├── base.html           # Shared navigation and page shell
│   ├── home.html           # Home and recent activity
│   ├── report_form.html    # Lost/found report forms
│   ├── matching.html       # Match suggestions
│   ├── verification.html   # Ownership claim forms
│   ├── my_reports.html     # Contact-based report lookup
│   ├── admin.html          # Demo claim review dashboard
│   └── error.html          # Friendly 404 and server error page
└── static/
    ├── css/style.css       # Responsive page styling
    └── js/app.js           # Browser form validation
```

The `instance/` folder, `lost_found.sqlite3` database, and `instance/uploads/` image folder are created automatically. They are local data and are ignored by Git. The database contains `users`, `lost_items`, `found_items`, `potential_matches`, `verification_questions`, `notifications`, `ownership_claims`, and `workflow_logs` tables. Existing rows in the earlier `reports` and `claims` tables are copied into the new tables when the app starts.

## Requirements

- Windows 10 or 11
- Python 3.10 or newer
- PowerShell

## Setup on Windows

1. Open PowerShell in this project folder.
2. Create a virtual environment:

   ```powershell
   py -m venv .venv
   ```

3. Activate it:

   ```powershell
   .\.venv\Scripts\Activate.ps1
   ```

   If PowerShell blocks activation, run this for the current PowerShell window and try activation again:

   ```powershell
   Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
   .\.venv\Scripts\Activate.ps1
   ```

4. Install Flask, the only required package:

   ```powershell
   py -m pip install -r requirements.txt
   ```

5. Initialise the database tables (the app also does this automatically on startup):

   ```powershell
   py -m flask --app app init-db
   ```

6. Start the local development server:

   ```powershell
   py app.py
   ```

7. Open <http://127.0.0.1:5000> in your browser. Stop the server with `Ctrl+C` in PowerShell.

## Free online demo on Render

The repository includes `render.yaml` for a free Render preview. Push the project to GitHub, sign in to Render, choose **New → Blueprint**, and select this repository. Render builds the app with Gunicorn and gives it an `onrender.com` address. The service can sleep when idle, so its first request after a quiet period may take about a minute.

This free preview uses temporary storage. The local SQLite database and uploaded images can disappear after a restart, redeploy, or sleep. Use fake demo entries only; do not enter real names, contact details, or ownership answers. The Render Blueprint enables an HTTP Basic password prompt for administrator pages and generates an `ADMIN_PASSWORD`; the username is `admin`. Set or view that value in the service's environment settings. For a lasting service, use persistent storage or a managed database and update the app's storage configuration before collecting real reports.

To use a `.com` domain later, first register a domain with a domain provider (registration costs vary and renew yearly). In Render, open the service's **Settings → Custom Domains**, add the domain, then set the DNS records requested by Render at the domain provider. Render provides TLS for the connected domain. A domain registration is separate from hosting and is not included in the free preview.

Before making this app public for real users, add administrator authentication, protect My Reports with verified sign-in, and limit public found-item details. The current demo does not provide those protections.

## How to use it

Use the navigation to move between Home, Report Lost Item, Report Found Item, AI Matching Dashboard, Ownership Verification, My Reports, and Admin Dashboard. Report forms collect the reporter name and contact plus the item name, category, description, location, date/time, and an optional PNG, JPG, GIF, or WEBP photo (up to 5 MB). Uploads are checked by file extension and image signature, renamed to a random filename, and stored in `instance/uploads/`. The browser shows a photo preview before submission.

Lost reports are compared with found reports on the matching dashboard. Suitable pairs are stored as potential matches and create in-app notifications for both reporters. Ownership claims are saved as pending for review. The admin demo page can approve or decline claims; after approval, a separate handover action marks the item as returned.

## Agent workflow

`agents/workflow_coordinator.py` coordinates six small agents. Report submission runs description clue extraction, image availability/optional analysis, candidate ranking, safe verification-prompt preparation, and in-app notifications. A claimant's answer always stays pending for administrator review. After approval, the admin must use **Confirm handover** as a separate action; only then does the recovery agent mark the found item and claim as returned. Other open claims on that item are closed and notified.

Each stage is recorded in `workflow_logs` and shown in the Admin Dashboard. Logs contain stage summaries and item/claim IDs, not ownership answers or image contents. The default image agent only checks whether a safely uploaded image is available. It accepts an optional adapter for later image analysis and pair similarity; no model or paid API is configured by default.

The My Reports page searches by the exact contact value entered on a report. Since there are no accounts, this is only a demo lookup and not secure identity verification.

## How matching works

`matcher.py` compares item names, categories, descriptions, detected colors, locations, and report times. Its default weights are name 25%, category 20%, description 20%, color 10%, location 15%, and date 10%. If optional information such as a color is missing, that factor is left out and the other available factors are reweighted. It ranks matches from highest to lowest and returns up to five suggestions scoring at least 20.

The displayed percentage is a heuristic clue-similarity score, not a calibrated probability and never proof of ownership. The dashboard lists the overlapping clues so a person can review why a pair was suggested. Uploaded pictures are shown for visual comparison but are not analyzed. `explain_match` and `rank_candidates` accept an optional `image_scorer` callback (a callable returning 0–1 similarity), so a future vision model can be plugged in without changing the Flask routes. No paid API is used now.

## Try the matching samples

The sample lost report and several found reports are in `sample_data/matching_cases.json`. Run the engine tests from the project folder:

```powershell
python -m unittest discover -s tests -v
```

These tests use Python's built-in `unittest`; no extra test package is needed.

## Database and privacy

SQLite stores users, reports, potential matches, verification prompts, claims, in-app notifications, and workflow logs in `instance/lost_found.sqlite3`; uploaded pictures are stored in `instance/uploads/`. This demo has no login, no external email/text notifications, and the admin page is not protected by authentication. The approval-before-return workflow is enforced by application state, but production use also needs authenticated administrator accounts. “My Reports” uses the contact value as a simple lookup, not secure identity verification. Contact information, ownership answers, and photos are stored locally without encryption. Use sample data while experimenting; do not put this demo online with real personal information. Add authentication, access controls, secure deployment settings, and a reviewed handoff process before using real reports.

## Future improvements

- Analyze image contents with an optional vision service after planning for consent and privacy.
- Add administrator login and permissions.
- Send notifications after choosing an email service.
