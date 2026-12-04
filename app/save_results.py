import csv


RESULT_COLUMNS = ["ai_capability_id", "ai_capability_id_rationale"]


def save_results(path, headers, rows, *, first_batch):
    """Close the CSV after each batch so the results are visible immediately."""
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = "w" if first_batch else "a"
    with path.open(mode, encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=headers + RESULT_COLUMNS)
        if first_batch:
            writer.writeheader()
        writer.writerows(rows)
