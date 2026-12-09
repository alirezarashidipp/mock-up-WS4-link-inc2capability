from app.read_capabilities import field_key


def select_incident_fields(incident, settings):
    fields = []
    for name in settings.llm_incident_columns:
        fields.append({
            "column_name": name,
            "definition": settings.definitions.get(name),
            "value": incident[name],
        })
    return fields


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
