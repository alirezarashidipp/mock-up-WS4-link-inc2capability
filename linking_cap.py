import argparse
from pathlib import Path

import yaml

from app.llm_connection import llm_connection
from app.matching import match_batches
from app.read_capabilities import read_capabilities
from app.read_incidents import read_incidents
from app.save_results import save_results
from app.schema import LinkSettings, PROMPT_FILE


PROJECT_DIR = Path(__file__).resolve().parent
INCIDENT_CSV = PROJECT_DIR / "data/input/CLASSIFIED_INCIDENTS.csv"
CAPABILITY_EXCEL = PROJECT_DIR / "data/input/CAPABILITY_ALL.xlsx"
OUTPUT_CSV = PROJECT_DIR / "data/output/INCIDENT_CAPABILITY_MATCHES.csv"
CONFIG_FILE = PROJECT_DIR / "config.yaml"


def run_linking(incident_path: Path, catalog_path: Path, output_path: Path, config_path: Path):
    """Read the inputs, match each incident, and save its full row for each match."""
    destination = output_path.resolve()
    for source in (incident_path, catalog_path, config_path, PROMPT_FILE, PROJECT_DIR / "app/schema.py"):
        if source.resolve() == destination:
            raise ValueError("Choose an output CSV path separate from the project inputs.")

    config = yaml.safe_load(config_path.read_text(encoding="utf-8-sig"))
    settings = LinkSettings.model_validate(config)
    capabilities = read_capabilities(catalog_path)
    headers, incidents = read_incidents(incident_path)

    first_batch = True
    match_count = 0
    with llm_connection() as (llm_client, model, temperature):
        for incident in incidents:
            fields = [
                {"column_name": name, "definition": settings.definitions.get(name), "value": incident[name]}
                for name in settings.llm_incident_columns
            ]
            incident_matches = 0
            for matches in match_batches(llm_client, model, temperature, fields, capabilities, settings):
                rows = [
                    {**incident, "ai_capability_id": match["capability_id"],
                     "ai_capability_id_rationale": match["match_rationale"]}
                    for match in matches
                ]
                save_results(output_path, headers, rows, first_batch=first_batch)
                first_batch = False
                incident_matches += len(matches)

            if incident_matches == 0:
                save_results(output_path, headers, [incident], first_batch=first_batch)
                first_batch = False
            match_count += incident_matches

    if first_batch:
        save_results(output_path, headers, [], first_batch=True)
    return len(incidents), match_count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Match each incident against the capability catalogue.")
    parser.add_argument("--incidents", type=Path, default=INCIDENT_CSV)
    parser.add_argument("--capabilities", type=Path, default=CAPABILITY_EXCEL)
    parser.add_argument("--output", type=Path, default=OUTPUT_CSV)
    parser.add_argument("--config", type=Path, default=CONFIG_FILE)
    args = parser.parse_args()

    incident_count, match_count = run_linking(args.incidents, args.capabilities, args.output, args.config)
    print(f"Processed {incident_count} incidents. Found {match_count} matches. Output: {args.output}")
