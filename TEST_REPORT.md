# Application Testing Report

Tested on 9 December 2026 in the project workspace. Commands were run from the project folder using the existing `.venv`.

## Automated checks

| Test case | Expected result | Actual result | Pass/Fail |
|---|---|---|---|
| Unit and integration suite (`.venv\\Scripts\\python.exe -m unittest discover -s tests -v`) | Matching and complete report-to-recovery tests pass | 9 tests ran; all 9 passed. Includes six matching cases and three workflow integration cases. | Pass |
| Python syntax compilation (`compileall` on app, database, matcher, agents, tests) | Python files compile without syntax errors | Command exited 0 with no errors. | Pass |
| JavaScript syntax (`node --check static\\js\\app.js`) | Frontend script parses | Command exited 0 with no errors. | Pass |
| Main page and form/dashboard route rendering | Pages return HTTP 200 | Integration test requested Home, both report forms, Matching, Verification, My Reports, and Admin; each returned 200. | Pass |
| Database persistence and schema operations | Reports, matches, claims, notifications, and workflow stages are stored | Full integration test verified report rows, a potential match, verification question, claim, workflow stages, notifications, and returned status. | Pass |
| Image upload and retrieval | Valid image is saved under a safe generated name and can be retrieved | Integration test uploaded a PNG with a traversal-style client filename; saved name was a simple generated filename, file existed, and GET returned PNG bytes. | Pass |
| Invalid image upload | Invalid content is rejected without creating a report | Integration test submitted non-image bytes named `.png`; response showed the validation error and found-report count did not change. | Pass |
| Matching sample and ranking behavior | Similar reports rank above unrelated reports and include explanations | Six matcher unit tests passed, covering ranking, explanations, color conflict/missing color, filtering, and future image scorer injection. | Pass |
| Agent workflow | Report and claim stages are logged; answers are not logged as workflow details | Integration test verified the expected analysis, matching, verification, review, and recovery stages. It also verified the question avoids exposing a hidden detail. | Pass |
| Ownership verification and administrator review sequence | Claim remains pending until review; recovery is blocked until approval | Integration test confirmed pending claim, rejected early recovery with item still open, then approved and completed handover. | Pass |
| Notifications | Relevant users receive in-app notifications through the workflow | Integration test confirmed at least four notifications across matching, review, and recovery. | Pass |
| Recovery status | Approved handover marks item and claim returned; returned item leaves claim list | Integration test confirmed both database statuses are `returned` and item no longer appears on Verification. | Pass |
| Missing required report fields | Invalid form is rejected and does not create a report | Direct Flask test-client request returned HTTP 302 to the lost-report form. | Pass |
| Oversized request | Request above configured size limit is handled | Direct Flask test-client request returned HTTP 303 to Home through the 413 handler. | Pass |
| Missing URL | Friendly not-found route returns 404 | Direct Flask test-client request returned HTTP 404. | Pass |
| Public deployment admin gate | Admin dashboard rejects requests without the configured password and accepts correct credentials | Automated test confirmed HTTP 503 when no password is configured, HTTP 401 without credentials, and HTTP 200 with valid Basic credentials. | Pass |

## Findings that need attention

| Test case | Expected result | Actual result | Pass/Fail |
|---|---|---|---|
| Admin access control | Admin review and recovery actions require an administrator login | Public deployment mode now protects the dashboard and review/recovery routes with a generated administrator password. Automated test passed. Local demo mode remains open. | Pass for public mode; local demo is intentionally open |
| My Reports privacy | A person must prove access before seeing reports and notifications | The lookup accepts only a contact value. There is no account, PIN, or other verification. | Fail |
| Found-item detail privacy | Public pages reveal only enough detail to support safe matching and ownership questions | The Verification page renders found-item title, full description, location, date/time, and image before a claim is reviewed. | Fail |
| Image decoding/security | Uploaded image is fully validated as a decodable image | Current validation checks file extension and a short signature prefix. It rejected the tested fake file, but a crafted/truncated file with a matching prefix was not tested and may pass. | Fail (coverage/security gap) |
| Browser visual and interactive check | Pages render and navigation, mobile layout, previews, and buttons work in a real browser | Not run: visual browser interactions were not exercised during this deployment preparation. Route rendering and JavaScript syntax were checked, but that does not verify visual layout or browser interactions. | Not run |
| Render deployment | Service starts from the Render Blueprint and returns a public URL | Not run: no Render account has been connected and no web service has been created. | Not run |

## Scope and limits

The successful integration tests use a temporary SQLite database and temporary upload folder, so they did not alter the normal demo data. The HTTP checks used Flask's test client; the development server was not started for this review. These results do not establish production readiness. In particular, the access-control and found-detail privacy findings above should be fixed before using real reports or exposing the app to a network.
