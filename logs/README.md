# Runtime logs

The backend creates logs here when it starts. Runtime files are Git-ignored.

- `app-<pid>.log`: existing application diagnostics, provider failures and exception types/stack locations.
- `activity-<pid>.jsonl`: structured activity events, one JSON object per line.

Each file rotates at 5 MB with five backups (`.1`–`.5`). Each backend worker/reload process uses its own filenames to prevent competing workers from rotating the same file. Old process files remain until removed; rotation bounds each process's files, not all historical processes combined.

Recorded metadata includes UTC timestamps, request IDs, actor/project/document IDs, endpoint templates, HTTP status, duration, generation counts, ranking method, model IDs, OCR/page counts, changed profile field names and asset types. Request IDs are returned in the `X-Request-ID` response header and copied into per-state generation workers.

Events cover account/login, profile changes, project creation/opening, workspace saves, generation and selected-signal counts, feedback, image/poster generation, document operations, and best-effort browser selection/copy/download/logout actions. Reads, logo/reference updates and failures are also visible in request events. Browser events indicate an action was initiated; they do not prove a download finished. Typing, scrolling and full session replay are not collected. Feedback is recorded, not used for automatic retraining.

Passwords, tokens, request bodies, full prompts, generated copy, email addresses, PDF text, uploaded bytes, query strings and base64 image data are not intentionally recorded. Diagnostic output is restricted to application modules and redacts configured secrets and common credential formats. Exception messages and local variables are omitted; exception type and stack locations are retained. Do not add raw user/provider payloads to log calls.

Configuration in `src/backend/.env`:

```dotenv
WAVELENGTH_LOG_LEVEL=INFO
# Optional absolute folder path; default is <repository>/logs
WAVELENGTH_LOG_DIR=
```

Viewing logs from the repository root:

```bash
ls -lt logs
# Replace <pid> with the current backend process ID shown in the filenames.
tail -f logs/app-<pid>.log
tail -f logs/activity-<pid>.jsonl
```

The authenticated `/activity` endpoint only accepts predefined event types and limited metadata; any provided project ID is checked against the caller's ownership. Logs are local backend files, not a public website route. A failed login has a status/request ID but no email or actor ID. Successful actions include the account's internal ID. Existing content remains in its normal project/MongoDB storage, independently of these metadata logs.
