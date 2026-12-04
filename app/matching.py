import json

from app.read_capabilities import field_key
from app.schema import BatchResponse, SYSTEM_PROMPT


def match_incident(client, model, temperature, fields, capabilities, settings):
    if not any(field["value"].strip() for field in fields):
        return []

    matches = []
    size = settings.capability_batch_size
    for start in range(0, len(capabilities), size):
        batch = capabilities[start:start + size]
        reasons = ask_batch(client, model, temperature, fields, batch, settings)

        missing = [row for row in batch if row["Index"] not in reasons]
        if missing:
            reasons.update(ask_batch(client, model, temperature, fields, missing, settings))

        for row in batch:
            index = row["Index"]
            if index not in reasons:
                raise ValueError(f"Missing decision for Index {index} after retry.")
            reason = reasons[index]
            if reason:
                matches.append({"capability_id": row["Capability_ID"], "match_rationale": reason})
    return matches


def request_structured_response(client, model, payload, prompt, temperature, schema):
    response = client.chat.completions.parse(
        model=model,
        messages=[
            {"role": "system", "content": prompt},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False, default=str)},
        ],
        response_format=schema,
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
    return choice.message.parsed


def ask_batch(client, model, temperature, fields, batch, settings):
    columns = ["Index"] + [name for name in batch[0] if name not in ("Index", "Capability_ID")]
    descriptions = {field_key(name): text for name, text in settings.capability_field_definitions.items()}
    descriptions.setdefault("index", "Source Excel number for this capability. Return it as an integer.")
    payload = {
        "incident": fields,
        "field_definitions": {"capability": {name: descriptions.get(field_key(name)) for name in columns}},
        "capabilities": {
            "columns": columns,
            "rows": [[row[name] for name in columns] for row in batch],
        },
    }
    response = request_structured_response(client, model, payload, SYSTEM_PROMPT, temperature, BatchResponse)
    return reasons_by_index(response.decisions, batch)


def reasons_by_index(decisions, rows):
    """Keep one reason per Excel index supplied in this request."""
    allowed = {row["Index"] for row in rows}
    reasons = {}
    for decision in decisions:
        index = decision.index
        if index not in allowed:
            raise ValueError(f"Index {index} was not in the current request.")
        if index in reasons:
            raise ValueError(f"Duplicate model decision for Index {index}.")
        reason = decision.match_rationale
        if reason is not None:
            reason = reason.strip()
            if not reason:
                raise ValueError(f"Empty match rationale for Index {index}.")
        reasons[index] = reason
    return reasons
