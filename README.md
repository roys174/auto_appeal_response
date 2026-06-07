# Auto Appeal Response

Automatically generates and sends (or drafts) personalised email responses to student grade appeals, pulling data from a Google Sheet and using a JSON config file for message templates.

---

## Workflow

### Step 1 — Students submit appeals
Students fill out a Google Form with their appeal. Each submission automatically appears as a new row in a linked Google Sheet.

### Step 2 — Teachers export the form into Google Sheets
Open the Google Form → **Responses** tab → click the Google Sheets icon to link or create a spreadsheet. Each form response becomes one row, with column headers matching the form field names.

### Step 3 — Teachers fill in their responses
For each appeal row in the sheet, the teacher fills in:
- Their **written response** to the appeal (in the column referenced by `body`'s `{תשובה}` placeholder)
- Their **decision** — how many points to give back, or 0 if none (in the column referenced by `grade_changed_column` in the config)

### Step 4 — Connect your Gmail account to the script

**4a. Install dependencies**
```bash
pip install -r requirements.txt
```

**4b. Create a Google Cloud project**
1. Go to [console.cloud.google.com](https://console.cloud.google.com) and create a new project.
2. Enable the **Gmail API** and **Google Sheets API**.
3. Go to **APIs & Services → OAuth consent screen**:
   - User type: **External**
   - Go to the **Audience** sub-page and add your sending Gmail address as a test user
   - Go to the **Data Access** sub-page and add the scopes `gmail.compose` and `spreadsheets`
4. Go to **Credentials → Create Credentials → OAuth client ID**:
   - Application type: **Desktop app**
   - Download the JSON and save it as `credentials.json` in this folder

**4c. Share the spreadsheet**
Share the Google Sheet with your sending Gmail address with **Editor** access (Editor is required so the script can mark rows as processed).

**4d. Configure `email_config.json`**
Fill in the fields described in the [Configuration](#configuration) section below, then authenticate by running the script once — a browser window will open asking you to log in with your sending Gmail account. Credentials are cached in `token.pickle` for all future runs.

### Step 5 — Run the script

**Draft mode** (default — creates drafts in Gmail so you can review before sending):
```bash
python send_emails.py email_config.json
```

**Send mode** (sends emails immediately):
```bash
python send_emails.py email_config.json --send
```

The script prints one line per row and a summary:
```
Mode: DRAFT. Found 12 data rows.
  Row 2: draft created for student@example.com
  Row 3: skipping — no recipient in column 'Email Address'
  Row 4: already processed, skipping

Done. 10 drafted, 1 already processed, 1 skipped.
```

Rows that have already been processed (marked `TRUE` in the `Sent` column) are automatically skipped, so it is safe to run the script multiple times.

---

## Configuration

All settings live in a JSON file passed as the first argument to the script.

| Field | Required | Description |
|---|---|---|
| `spreadsheet_id` | Yes | The ID from the sheet URL (`/d/THIS_PART/edit`) |
| `sheet_name` | Yes | Tab name inside the spreadsheet |
| `recipient_column` | Yes | Column header containing the recipient email address |
| `sent_column` | No | Column header used to track processed rows (default: `"Sent"`, created automatically if absent) |
| `grade_changed_column` | No | Column header with the teacher's point decision (default: `"grade_changed"`). Any value other than empty / `0` / `FALSE` / `NO` is treated as a grade change. |
| `subject` | Yes | Email subject template |
| `body` | Yes | Email body template |
| `conditional_response` | No | Extra paragraph appended after the body when the grade changed |
| `suffix` | No | Closing paragraph always appended at the very end |
| `variables` | No | Static named values reusable across all templates (e.g. course name, year) |

### Template syntax

Use `{ColumnName}` anywhere in `subject`, `body`, `conditional_response`, or `suffix` to insert a value from that sheet column or from `variables`. If a sheet column and a `variables` entry share the same name, the sheet value wins.

### Text formatting

| Syntax | Result |
|---|---|
| `**text**` | **bold** |
| `*text*` | *italic* |
| `\n` | line break |

### Example config

```json
{
  "spreadsheet_id": "YOUR_SPREADSHEET_ID",
  "sheet_name": "Form Responses 1",
  "recipient_column": "Email Address",
  "sent_column": "Sent",
  "grade_changed_column": "Grade Changed",
  "variables": {
    "course": "Introduction to ML",
    "year": 2026,
    "moed": "Midterm"
  },
  "subject": "Response to {course} {year} appeal, {moed}, question {Question Number}",
  "body": "Dear {Student Name},\n\nThank you for submitting your appeal for question {Question Number}.\n\nOur response is:\n\n*{Response}*",
  "conditional_response": "Your grade will be updated in the coming days.",
  "suffix": "Best regards,\nThe Course Staff"
}
```

---

## Files

| File | Description |
|---|---|
| `send_emails.py` | Main script |
| `email_config.json` | Template and sheet configuration |
| `credentials.json` | OAuth client secrets — **never commit this** |
| `token.pickle` | Cached auth token — **never commit this** |
| `requirements.txt` | Python dependencies |
