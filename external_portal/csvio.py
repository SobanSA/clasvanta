"""Bounded CSV parser. Error messages never include row values or credentials."""
import csv
import io

MAX_FILE_BYTES = 256 * 1024
MAX_REQUEST_BYTES = MAX_FILE_BYTES + 32 * 1024
MAX_ROWS = 1000
HEADERS = {'STUDENT': 'registration_no', 'LECTURER': 'lecturer_id'}


class CSVError(ValueError):
    pass


def parse_csv(raw, role):
    if len(raw) > MAX_FILE_BYTES or not raw:
        raise CSVError('Upload a non-empty CSV file of at most 256 KiB.')
    try:
        reader = csv.reader(io.StringIO(raw.decode('utf-8-sig'), newline=''), strict=True)
        expected = [HEADERS[role], 'portal_username', 'portal_password']
        if next(reader, None) != expected:
            raise CSVError('CSV headers must be exactly: ' + ','.join(expected))
        rows, errors = [], []
        seen = set()
        for number, row in enumerate(reader, 2):
            if number > MAX_ROWS + 1:
                raise CSVError('Maximum 1,000 data rows per upload.')
            if len(row) != 3:
                errors.append(f'Row {number}: expected three columns.')
                continue
            identifier, username, password = row
            identifier = identifier.strip()
            if (not identifier or len(identifier) > 150 or not username or not username.strip()
                    or len(username) > 256 or not password or not password.strip() or len(password) > 512
                    or any(ord(c) < 32 or ord(c) == 127 for v in (identifier, username, password) for c in v)):
                errors.append(f'Row {number}: missing or invalid field.')
                continue
            folded = identifier.casefold()
            if folded in seen:
                errors.append(f'Row {number}: duplicate account identifier.')
                continue
            seen.add(folded)
            rows.append((number, identifier, username, password))
        if errors:
            raise CSVError(' '.join(errors[:20]) + (f' ({len(errors)} errors total.)' if len(errors) > 20 else ''))
        if not rows:
            raise CSVError('No data rows found.')
        return rows
    except (UnicodeDecodeError, csv.Error):
        raise CSVError('Invalid UTF-8 or malformed CSV. No credentials were imported.') from None
