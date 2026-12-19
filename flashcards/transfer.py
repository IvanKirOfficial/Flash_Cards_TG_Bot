import csv
from io import BytesIO, StringIO
from urllib.parse import urlsplit
from zipfile import ZipFile

from openpyxl import Workbook, load_workbook
from sqlalchemy import select

from .database import Card, Deck, Domain

LIMITS = {
    "phrase": 500,
    "definition": 1400,
    "example": 350,
    "tags": 120,
    "notes": 350,
    "link": 500,
}
FIELDS = ("domain", "deck", *LIMITS, "difficulty", "archived", "media_type", "file_id")
MEDIA = ("photo", "video", "audio", "voice", "animation", "document")
MAX_BYTES = 5 * 1024**2


def clean(field, value):
    value = str(value).strip()
    if field in ("phrase", "definition", "domain", "deck", "name") and not value:
        raise ValueError(f"{field.title()} cannot be empty.")
    if field == "difficulty":
        if value not in ("1", "2", "3", "4", "5"):
            raise ValueError("Choose a difficulty from 1 to 5.")
        return int(value)
    limit = LIMITS.get(field, 48)
    if len(value) > limit or "\0" in value:
        raise ValueError(f"Use up to {limit} characters for {field}.")
    if field in ("name", "domain", "deck") and "\n" in value:
        raise ValueError("Use one line for the name.")
    if field == "link" and value:
        url = urlsplit(value)
        if (
            url.scheme not in ("http", "https")
            or not url.hostname
            or any(c.isspace() for c in value)
        ):
            raise ValueError("Send one complete http:// or https:// link.")
    return value


def rows_for_export(db):
    yield FIELDS
    for card in db.scalars(select(Card).order_by(Card.id)):
        yield (
            card.deck.domain.name,
            card.deck.name,
            *(getattr(card, k) for k in LIMITS),
            card.difficulty,
            int(card.archived),
            card.media_type,
            card.file_id,
        )


def export_data(db, kind):
    if kind == "csv":
        output = StringIO()
        writer = csv.writer(output)
        for row in rows_for_export(db):
            writer.writerow(
                [
                    "'" + v
                    if isinstance(v, str) and v.startswith(("=", "+", "-", "@", "'"))
                    else v
                    for v in row
                ]
            )
        return output.getvalue().encode("utf-8-sig")
    wb = Workbook()
    sheet = wb.active
    sheet.title = "Cards"
    sheet.freeze_panes = "C2"
    for column, width in zip(
        "ABCDEFGHIJKL", (22, 22, 32, 55, 32, 18, 30, 30, 14, 12, 16, 24), strict=False
    ):
        sheet.column_dimensions[column].width = width
    for row_number, row in enumerate(rows_for_export(db), 1):
        sheet.append(row)
        for column in range(1, len(row) + 1):
            cell = sheet.cell(row_number, column)
            if isinstance(cell.value, str):
                cell.data_type = "s"
    sheet.auto_filter.ref = sheet.dimensions
    data = BytesIO()
    wb.save(data)
    return data.getvalue()


def read_rows(data, kind):
    if len(data) > MAX_BYTES:
        raise ValueError("Send a file up to 5 MB.")
    if kind == "csv":
        for row in csv.reader(StringIO(data.decode("utf-8-sig")), strict=True):
            yield [x[1:] if x.startswith(("'=", "'+", "'-", "'@", "''")) else x for x in row]
    elif kind == "xlsx":
        with ZipFile(BytesIO(data)) as archive:
            if sum(item.file_size for item in archive.infolist()) > 32 * 1024**2:
                raise ValueError("Workbook is too large when unpacked.")
        wb = load_workbook(BytesIO(data), read_only=True, keep_links=False)
        try:
            sheet = wb.worksheets[0]
            if (sheet.max_column or 0) > len(FIELDS) or (sheet.max_row or 0) > 10001:
                raise ValueError(
                    "Check the sheet size. Use only card columns and up to 10,000 rows."
                )
            for row in sheet.iter_rows():
                if any(c.data_type == "f" for c in row):
                    raise ValueError("Replace formulas with plain values before importing.")
                yield [str(c.value) if c.value is not None else "" for c in row]
        finally:
            wb.close()
    else:
        raise ValueError("Send a CSV or XLSX file.")


def parse(data, kind):
    try:
        source = read_rows(data, kind)
        header = [s.strip().lower() for s in next(source, [])]
        if (
            len(set(header)) != len(header)
            or not {"phrase", "definition"} <= set(header)
            or set(header) - set(FIELDS)
        ):
            raise ValueError(
                "Check headers. Use phrase, definition and optional columns from the export."
            )
        records = []
        for n, row in enumerate(source, 2):
            if n > 10001:
                raise ValueError("Use up to 10,000 rows per import.")
            if not any(row):
                continue
            if len(row) > len(header):
                raise ValueError(f"Extra columns on row {n}.")
            item = dict(zip(header, row, strict=False))
            try:
                fields = {key: clean(key, item.get(key, "")) for key in LIMITS}
                for key in ("domain", "deck"):
                    fields[key] = clean(key, item[key]) if item.get(key) else ""
                fields["difficulty"] = clean("difficulty", item.get("difficulty") or "3")
                flag = item.get("archived", "").lower()
                if flag not in ("", "0", "1", "false", "true"):
                    raise ValueError("Use 0 or 1 for archived.")
                fields["archived"] = flag in ("1", "true")
                media, fid = item.get("media_type", ""), item.get("file_id", "")
                if (
                    bool(media) != bool(fid)
                    or (media and media not in MEDIA)
                    or len(fid) > 1024
                ):
                    raise ValueError("Invalid media fields.")
                records.append(dict(fields, media_type=media, file_id=fid))
            except ValueError as exc:
                raise ValueError(f"Row {n} · {exc}") from exc
        if not records:
            raise ValueError("The file contains no cards.")
        return records
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(
            "Could not read the file. Try UTF-8 CSV or a plain XLSX workbook."
        ) from exc


def import_records(db, records, current):
    domains = {d.name.casefold(): d for d in db.scalars(select(Domain))}
    decks = {(d.domain_id, d.name.casefold()): d for d in db.scalars(select(Deck))}
    known = set(db.execute(select(Card.deck_id, Card.phrase, Card.definition)))
    added = 0
    first = None
    for record in records:
        fields = record.copy()
        domain_name, deck_name = fields.pop("domain"), fields.pop("deck")
        if not domain_name and current:
            domain_name = current.domain.name
        if (
            not deck_name
            and current
            and domain_name.casefold() == current.domain.name.casefold()
        ):
            deck_name = current.name
        if not (domain_name and deck_name):
            raise ValueError(
                "Select a current deck or specify both domain and deck in your file."
            )
        key = domain_name.casefold()
        if key not in domains:
            domains[key] = Domain(name=domain_name)
            db.add(domains[key])
            db.flush()
        k = (domains[key].id, deck_name.casefold())
        if k not in decks:
            decks[k] = Deck(domain_id=k[0], name=deck_name)
            db.add(decks[k])
            db.flush()
        deck = decks[k]
        first = first or deck.id
        identity = (deck.id, fields["phrase"], fields["definition"])
        if identity not in known:
            db.add(Card(deck_id=deck.id, **fields))
            added += 1
            known.add(identity)
    return added, first
