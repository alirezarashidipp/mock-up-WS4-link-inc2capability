import csv
from pathlib import Path
from tempfile import TemporaryDirectory


RESULT_COLUMNS = ["ai_capability_id", "ai_capability_id_rationale"]


def save_results(path: Path, headers, incident_matches):
    """Write all matches and keep the previous CSV if writing fails."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as folder:
        temporary_csv = Path(folder) / "results.csv"
        with temporary_csv.open("w", encoding="utf-8-sig", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=headers + RESULT_COLUMNS)
            writer.writeheader()
            for incident, matches in incident_matches:
                if not matches:
                    writer.writerow(incident)
                    continue
                row = incident.copy()
                for match in matches:
                    row["ai_capability_id"] = match["capability_id"]
                    row["ai_capability_id_rationale"] = match["match_rationale"]
                    writer.writerow(row)
        temporary_csv.replace(path)
