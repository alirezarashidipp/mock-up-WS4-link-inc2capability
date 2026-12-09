# Incident to capability matching

Run the linker from the project root in PowerShell. Supply a classified incident CSV and an Excel capability catalogue. The script writes a CSV with every original column in its original order followed by `ai_capability_id` and `ai_capability_id_rationale`.

## Project status on 4 December 2026

The Python workflow reads both input formats, sends structured matching requests to OpenAI or Azure OpenAI, and writes the result CSV. The current configuration selects eight incident fields and assesses 15 capabilities per request.

All nine offline workflow tests passed on 4 December 2026. The local `data/input/` and `data/output/` directories were empty at verification time. The verified results come from synthetic files and a simulated model. Match accuracy on real incidents and connectivity to a live deployment remain unverified.

## Select the incident fields the model can read

Edit `llm_incident_columns` at the top of `config/config.yaml`. Use the exact CSV header names. The current selection is shown below.

```yaml
llm_incident_columns:
  - incident_short_description
  - incident_description
  - incident_business_impact
  - incident_cause_details
  - problem_root_cause
  - root_cause_notes
  - incident_work_notes
  - incident_resolution_notes
```

For example, selecting five fields from an 80-column CSV sends five incident values to the model. The output has 82 columns, with all 80 source columns followed by the two AI columns. The `definitions` section describes the eight selected incident fields. When selecting another field, add its description here if the model needs it. Each request includes only the selected incident values and definitions for those selected names where available. A field can appear in the CSV without a definition. The input must contain `incident_id` and each selected column. An unselected column such as `incident_id` stays in the local CSV.

## Prepare the inputs

- Place the comma-delimited UTF-8 incident file at `data/input/CLASSIFIED_INCIDENTS.csv`. The reader supports a UTF-8 BOM, quoted fields and embedded line breaks. The PoC loads complete rows as text and preserves leading zeroes. Incident input rows stay in memory. Each validated batch is saved before the next request. Size the PoC input accordingly. The PoC assumes the supplied columns and rows are valid. The two AI output column names are reserved.
- Place the catalogue at `data/input/CAPABILITY_ALL.xlsx`. Use one worksheet containing the catalogue. Its first populated row or column contains the field names. The reader supports one capability per row or one capability per column. In the latter layout, column A lists field names and columns B onward each describe a capability. Empty rows, empty columns and unrelated worksheets are skipped. Give each record a unique `Index` (a positive integer), a unique `Capability_ID` and assessment text such as `Capability_Level_2_Question`, `Help_text` or `Guidance`. Indices can have gaps and appear in any order.
- Configure the provider in the project-root `.env` or the process environment. For OpenAI, set `LLM_PROVIDER=openai`, `OPENAI_API_KEY`, `OPENAI_MODEL` and `LLM_TEMPERATURE`. For Azure, set `LLM_PROVIDER=azure`, `AZURE_TENANT_ID`, `AZURE_CLIENT_ID`, `AZURE_CLIENT_SECRET`, `AZURE_OPENAI_TOKEN_SCOPE`, `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_VERSION`, `AZURE_OPENAI_DEPLOYMENT` and `LLM_TEMPERATURE`. Select a deployment that supports structured chat completions and the configured temperature.

## Run

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

The default result is `data/output/INCIDENT_CAPABILITY_MATCHES.csv`. To use different paths, pass `--incidents`, `--capabilities`, `--config` or `--output`. Example:

```powershell
.\.venv\Scripts\python.exe main.py --config config/config.yaml --output data/output/review.csv
```

## Where to edit the code

| Task | File |
|---|---|
| Run the workflow | `main.py` |
| Choose the incident fields and catalogue batch size | `config/config.yaml` |
| Read the incident CSV | `app/read_incidents.py` |
| Read the Excel catalogue | `app/read_capabilities.py` |
| Save the results CSV | `app/save_results.py` |
| Select the active system prompt | `PROMPT_FILE` in `app/schema.py` points to the version in `prompts/` |
| Edit the Pydantic schemas | `app/schema.py` |
| Prepare incident fields and the capability table for each request | `app/prepare_request.py` |
| Send each batch to the model and read its structured response | `app/matching.py` |
| Validate match decisions and look up the capability IDs | `app/match_results.py` |
| Connect to the configured provider | `app/llm_connection.py` |

The initial version is [prompts/v1.yml](../prompts/v1.yml). To revise it, copy the active file to the next numbered file (for example, `prompts/v2.yml`), edit its `system_prompt`, and point `PROMPT_FILE` to it. To use an earlier version again, point `PROMPT_FILE` back to that file.

## What happens for each incident

1. The workflow keeps the complete source row locally and selects the incident fields listed in the config.
2. The model assesses one incident against successive catalogue batches. `capability_batch_size` defaults to 15 and controls how many catalogue records go into a request. The number of matches across the whole catalogue can range from zero to the full catalogue size.
3. The system message comes from `system_prompt` in the selected prompt file. The user message contains the selected incident fields and one table of candidate capabilities. The request format is illustrated below. The model assesses every row and returns only matches for which its own confidence exceeds 80%. Each match gets one short English sentence naming the exact incident column and linking a fact from its value to the assessment question. An empty decisions list means no capability qualified. Catalogue questions and guidance define the capability's scope.
4. The code calls `client.chat.completions.parse` with `response_format=BatchResponse`, the configured temperature and `store=False`. Pydantic parses the response into a list named `decisions`. Each decision contains a positive integer `Index` and a `match_rationale`. The linker checks each index against the rows in that request. Omitted indices are skipped. For each match, it takes `Capability_ID` from the corresponding source row and writes the results in workbook order. Repeated or unexpected indices, empty rationales and failed requests stop the run. The first saved batch starts a fresh CSV and subsequent batches append to it. Earlier batches remain visible if a later request fails. An incident with no matches gets its empty result row after all its batches finish.
5. A source row with eight matches appears eight times, once per capability. A source row with zero matches appears once with both AI columns empty. The same empty-result rule applies when all selected incident values are blank.

## Model request example

[Open the example JSON for incident inc2](llm_request_example.json). It uses the card-authorisation incident description and two illustrative Excel entries. In this example the workbook pairs `73` with `DBAP36` and `12` with `SEMA08`. The example explicitly selects `incident_id`, `incident_description` and `incident_resolution_notes`. The default eight-field selection is listed above.

- `incident` lists the configured CSV columns in selection order. Each entry has a `column_name`, its `definition` from the incident dictionary, and its source `value`.
- `field_definitions.capability` contains one description per column in this batch. Edit the workbook field descriptions under `capability_field_definitions` in `config/config.yaml`. An unknown incident or capability field keeps its value and has a JSON `null` definition.
- `capabilities.columns` gives the order of values in each array in `capabilities.rows`. The first column is the workbook's `Index`. The remaining columns contain the other catalogue fields in workbook order, excluding the local `Capability_ID` column.

Example model response for `inc2` when the recorded use of the dependency map supports the service-mapping capability.

```json
{
  "decisions": [
    {"Index": 12, "match_rationale": "incident_resolution_notes records that support used the dependency map to identify the affected gateway."}
  ]
}
```

The linker writes `SEMA08` and its rationale to the CSV for `inc2`. The source workbook determines the ID. The model still judges whether the incident evidence supports that capability.

## Output example

The two appended columns are `ai_capability_id` (the exact Excel ID) and `ai_capability_id_rationale` (the English reason for that particular match). The writer keeps the incidents in input order and the matches for each incident in catalogue order.

In this example only `incident_description` goes to the model. Incident `0017` has two matches and `0018` has none. The local note and the original identifier appear on every corresponding output row.

```csv
incident_id,incident_description,local_note,ai_capability_id,ai_capability_id_rationale
0017,Payments used an unapproved architecture pattern and its database dependency was missing from the service map.,Review 12,DBAP36,incident_description records that the payment component used an unapproved architecture pattern.
0017,Payments used an unapproved architecture pattern and its database dependency was missing from the service map.,Review 12,SEMA08,incident_description identifies a database dependency missing from the service map.
0018,Support received a ticket.,Review 13,,
```

## Verification

The offline tests in `tests/test_linking.py` cover the following cases.

- Twenty matches span three requests. Each request contains only the selected incident field and its definition, and uses the selected prompt version. The CSV retains the full source row on every match.
- A partial list of matches completes the batch in one request. Matches stay in workbook order even if the model replies in a different order.
- An explicitly selected incident ID travels with its definition and value. Additional fields keep their values and positions when definitions are unavailable.
- An incident with zero matches appears once with two empty result cells.
- A transposed capability workbook produces the expected match.
- The response schema requires an integer `Index`. A repeated index or one outside the current request stops the run.
- The first batch is visible before the second request and survives a later model failure.

Run the tests from the project root. They create disposable input files and use a simulated model.

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
```
