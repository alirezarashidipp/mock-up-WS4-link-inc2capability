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
