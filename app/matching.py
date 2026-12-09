import json

from app.read_capabilities import field_key
from app.schema import BatchResponse, SYSTEM_PROMPT


def select_incident_fields(incident, settings):
    fields = []
    for name in settings.llm_incident_columns:
        fields.append({
            "column_name": name,
            "definition": settings.definitions.get(name),
            "value": incident[name],
        })
    return fields


def match_batches(client, model, temperature, fields, capabilities, settings):
    """Yield one list of validated matches per catalogue batch."""
    if not any(field["value"].strip() for field in fields):
        return

    batch_size = settings.capability_batch_size
    for start in range(0, len(capabilities), batch_size):
        batch = capabilities[start:start + batch_size]
        payload = build_batch_payload(fields, batch, settings.capability_field_definitions)
        decisions = request_decisions(client, model, temperature, payload)
        yield collect_matches(batch, decisions)


def build_batch_payload(fields, batch, field_definitions):
    columns = ["Index"]
    for name in batch[0]:
        if name not in ("Index", "Capability_ID"):
            columns.append(name)

    descriptions = {"index": "Source Excel number for this capability. Return it as an integer."}
    for name, description in field_definitions.items():
        descriptions[field_key(name)] = description
    column_definitions = {name: descriptions.get(field_key(name)) for name in columns}

    rows = []
    for capability in batch:
        rows.append([capability[name] for name in columns])

    return {
        "incident": fields,
        "field_definitions": {"capability": column_definitions},
        "capabilities": {"columns": columns, "rows": rows},
    }


def request_decisions(client, model, temperature, payload):
    response = client.chat.completions.parse(
        model=model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False, default=str)},
        ],
        response_format=BatchResponse,
        temperature=temperature,
        store=False,
    )
    if not response.choices:
        raise ValueError("The model returned no completion choices.")

    choice = response.choices[0]
    if choice.message.refusal:
        raise ValueError("The model refused this matching request.")
    if choice.finish_reason != "stop" or choice.message.parsed is None:
        raise ValueError(f"Incomplete structured response (finish reason: {choice.finish_reason}).")
    return choice.message.parsed.decisions


def collect_matches(batch, decisions):
    """Validate the model's indices, then return local IDs in workbook order."""
    batch_indices = {row["Index"] for row in batch}
    reasons_by_index = {}
    for decision in decisions:
        index = decision.index
        if index not in batch_indices:
            raise ValueError(f"Index {index} was not in the current request.")
        if index in reasons_by_index:
            raise ValueError(f"Duplicate model decision for Index {index}.")

        reason = decision.match_rationale.strip()
        if not reason:
            raise ValueError(f"Empty match rationale for Index {index}.")
        reasons_by_index[index] = reason

    matches = []
    for row in batch:
        index = row["Index"]
        if index in reasons_by_index:
            matches.append({
                "capability_id": row["Capability_ID"],
                "match_rationale": reasons_by_index[index],
            })
    return matches
