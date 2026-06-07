#!/usr/bin/env python3
import argparse
import base64
import json
import os
import pickle
import re
from email.message import EmailMessage

from google.auth.transport.requests import Request
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/gmail.compose",
]
TOKEN_FILE = "token.pickle"
CREDENTIALS_FILE = "credentials.json"


def get_google_credentials():
    creds = None
    if os.path.exists(TOKEN_FILE):
        with open(TOKEN_FILE, "rb") as f:
            creds = pickle.load(f)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
            creds = flow.run_local_server(port=0)
        with open(TOKEN_FILE, "wb") as f:
            pickle.dump(creds, f)
    return creds


def col_letter(index: int) -> str:
    """Convert 0-based column index to A1 column letter (A, B, ..., Z, AA, ...)."""
    result = ""
    index += 1
    while index:
        index, remainder = divmod(index - 1, 26)
        result = chr(65 + remainder) + result
    return result


def read_sheet_raw(service, spreadsheet_id, sheet_name):
    result = (
        service.spreadsheets()
        .values()
        .get(spreadsheetId=spreadsheet_id, range=sheet_name)
        .execute()
    )
    return result.get("values", [])


def ensure_sent_column(service, spreadsheet_id, sheet_name, headers, sent_col_name):
    """Return the 0-based column index of the sent column, creating it if absent."""
    if sent_col_name in headers:
        return headers.index(sent_col_name)

    new_index = len(headers)
    new_col = col_letter(new_index)
    service.spreadsheets().values().update(
        spreadsheetId=spreadsheet_id,
        range=f"{sheet_name}!{new_col}1",
        valueInputOption="RAW",
        body={"values": [[sent_col_name]]},
    ).execute()
    print(f"Created '{sent_col_name}' column at {new_col}.")
    return new_index


def mark_sent(service, spreadsheet_id, sheet_name, sheet_row: int, col_index: int):
    cell = f"{sheet_name}!{col_letter(col_index)}{sheet_row}"
    service.spreadsheets().values().update(
        spreadsheetId=spreadsheet_id,
        range=cell,
        valueInputOption="RAW",
        body={"values": [["TRUE"]]},
    ).execute()


def render(template: str, row: dict, config_vars: dict) -> str:
    context = {**config_vars, **row}

    def replace(match):
        key = match.group(1)
        if key not in context:
            raise ValueError(f"Template references missing column or variable: '{key}'")
        return str(context[key])

    return re.sub(r"\{([^}]+)\}", replace, template)


def to_html(text: str) -> str:
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"\*(.+?)\*", r"<em>\1</em>", text)
    text = text.replace("\n", "<br>\n")
    return f"<html><body dir='rtl'>{text}</body></html>"


def to_plain(text: str) -> str:
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"\*(.+?)\*", r"\1", text)
    return text


def build_email(recipient: str, subject: str, body: str) -> dict:
    msg = EmailMessage()
    msg["To"] = recipient
    msg["Subject"] = subject
    msg.set_content(to_plain(body), charset="utf-8")
    msg.add_alternative(to_html(body), subtype="html", charset="utf-8")
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    return {"raw": raw}


def main():
    parser = argparse.ArgumentParser(description="Send or draft appeal response emails.")
    parser.add_argument(
        "config",
        help="Path to the JSON config file (e.g. email_config.json)",
    )
    parser.add_argument(
        "--send",
        action="store_true",
        help="Actually send emails. Omit to create drafts only.",
    )
    args = parser.parse_args()
    mode = "send" if args.send else "draft"

    with open(args.config, encoding="utf-8") as f:
        config = json.load(f)

    spreadsheet_id = config["spreadsheet_id"]
    sheet_name = config.get("sheet_name", "Sheet1")
    recipient_column = config["recipient_column"]
    sent_col_name = config.get("sent_column", "Sent")
    subject_template = config["subject"]
    body_template = config["body"]
    conditional_response_template = config.get("conditional_response", "")
    grade_changed_column = config.get("grade_changed_column", "grade_changed")
    suffix_template = config.get("suffix", "")
    config_vars = config.get("variables", {})

    creds = get_google_credentials()
    sheets_service = build("sheets", "v4", credentials=creds)
    gmail_service = build("gmail", "v1", credentials=creds)

    raw_rows = read_sheet_raw(sheets_service, spreadsheet_id, sheet_name)
    if not raw_rows:
        print("Sheet is empty.")
        return

    headers = raw_rows[0]
    sent_col_index = ensure_sent_column(
        sheets_service, spreadsheet_id, sheet_name, headers, sent_col_name
    )

    processed = skipped = already_done = 0
    print(f"Mode: {'SEND' if args.send else 'DRAFT'}. Found {len(raw_rows) - 1} data rows.")

    for sheet_row, raw_row in enumerate(raw_rows[1:], start=2):
        row = {headers[i]: raw_row[i] if i < len(raw_row) else "" for i in range(len(headers))}

        # Skip if already sent/drafted
        sent_value = raw_row[sent_col_index] if sent_col_index < len(raw_row) else ""
        if sent_value.upper() in ("TRUE", "1", "YES"):
            already_done += 1
            continue

        recipient = row.get(recipient_column, "").strip()
        if not recipient:
            print(f"  Row {sheet_row}: skipping — no recipient in column '{recipient_column}'")
            skipped += 1
            continue

        subject = render(subject_template, row, config_vars)
        body = render(body_template, row, config_vars)

        grade_changed = row.get(grade_changed_column, "").strip().upper()
        if grade_changed and grade_changed not in ("FALSE", "0", "NO", ""):
            body += "\n\n" + render(conditional_response_template, row, config_vars)

        if suffix_template:
            body += "\n\n" + render(suffix_template, row, config_vars)

        email_msg = build_email(recipient, subject, body)

        if mode == "send":
            gmail_service.users().messages().send(userId="me", body=email_msg).execute()
            print(f"  Row {sheet_row}: sent to {recipient}")
        else:
            gmail_service.users().drafts().create(
                userId="me", body={"message": email_msg}
            ).execute()
            print(f"  Row {sheet_row}: draft created for {recipient}")

        mark_sent(sheets_service, spreadsheet_id, sheet_name, sheet_row, sent_col_index)
        processed += 1

    print(
        f"\nDone. {processed} {'sent' if mode == 'send' else 'drafted'}, "
        f"{already_done} already processed, {skipped} skipped."
    )


if __name__ == "__main__":
    main()
