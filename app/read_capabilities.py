from contextlib import closing
from itertools import zip_longest
from pathlib import Path

from openpyxl import load_workbook


def field_key(label: str) -> str:
    return "".join(char for char in label.casefold() if char.isalnum())


def read_capabilities(path: Path):
    with closing(load_workbook(path, read_only=True, data_only=True)) as workbook:
        for sheet in workbook.worksheets:
            rows = []
            for cells in sheet.values:
                values = ["" if cell is None else str(cell).strip() for cell in cells]
                if any(values):
                    rows.append(values)
            columns = [column for column in zip_longest(*rows, fillvalue="") if any(column)]
            if not columns:
                continue

            for table in (list(zip(*columns)), columns):
                headers = table[0]
                if "Index" in headers and "Capability_ID" in headers:
                    records = []
                    for values in table[1:]:
                        record = dict(zip(headers, values))
                        record["Index"] = int(record["Index"])
                        records.append(record)
                    return records
    raise ValueError("No capability table found in the workbook.")
