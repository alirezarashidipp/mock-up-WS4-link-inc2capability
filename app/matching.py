import json

from app.match_results import collect_matches
from app.prepare_request import build_batch_payload
from app.schema import BatchResponse, SYSTEM_PROMPT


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
