import csv
import json
import unittest
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

import yaml
from openpyxl import Workbook
from pydantic import ValidationError

from app.schema import CapabilityDecision
from linking_cap import run_linking


SOURCE_COLUMNS = ["incident_id", "incident_description", "internal_reference"]
RESULT_COLUMNS = ["ai_capability_id", "ai_capability_id_rationale"]
DESCRIPTION = 'Payment failed, then timed out.\nSecond line with "quotes".'


def write_catalog(path, capability_ids, transposed=False, indices=None):
    if indices is None:
        indices = range(1, len(capability_ids) + 1)
    rows = [["Index", "Capability_ID", "Capability_Level_2_Question", "Help_text"]]
    for index, capability_id in zip(indices, capability_ids, strict=True):
        rows.append([index, capability_id, f"Question for practice {index}?", "Assessment guidance"])
    if transposed:
        rows = list(zip(*rows))

    workbook = Workbook()
    for row in rows:
        workbook.active.append(row)
    workbook.save(path)
    workbook.close()


def make_model_response(request, matches, indices=None):
    if indices is None:
        payload = json.loads(request["messages"][1]["content"])
        table = payload["capabilities"]
        index_column = table["columns"].index("Index")
        indices = [row[index_column] for row in table["rows"]]
    decisions = [{"Index": index, "match_rationale": matches.get(index)} for index in indices]

    schema = request["response_format"]
    parsed = schema.model_validate({"decisions": decisions})
    message = SimpleNamespace(parsed=parsed, refusal=None)
    return SimpleNamespace(choices=[SimpleNamespace(message=message, finish_reason="stop")])


class LinkIncidentsTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        folder = Path(self.directory.name)
        self.incident_path = folder / "CLASSIFIED_INCIDENTS.csv"
        self.catalog_path = folder / "CAPABILITY_ALL.xlsx"
        self.config_path = folder / "config.yaml"
        self.output_path = folder / "matches.csv"
        self.client = Mock()
        self.parse = self.client.chat.completions.parse

        self.source_values = ["000123", DESCRIPTION, "LOCAL-CONTENT-ONLY"]
        with self.incident_path.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(SOURCE_COLUMNS)
            writer.writerow(self.source_values)

        config = {
            "llm_incident_columns": ["incident_description"],
            "capability_batch_size": 7,
            "capability_field_definitions": {
                "Index": "Workbook number",
                "Capability_Level_2_Question": "Assessment question",
                "Help_text": "Help for this question",
                "unused_workbook_field": "UNUSED-CATALOGUE-DEFINITION",
            },
            "definitions": {
                "incident_id": "Local identifier",
                "incident_description": "Incident narrative",
                "internal_reference": "LOCAL-DEFINITION-ONLY",
            },
        }
        self.config_path.write_text(yaml.safe_dump(config), encoding="utf-8")

    def run_workflow(self):
        connection = nullcontext((self.client, "offline-test-model", 0))
        with patch("linking_cap.llm_connection", return_value=connection):
            run_linking(self.incident_path, self.catalog_path, self.output_path, self.config_path)

    def read_output(self):
        with self.output_path.open(encoding="utf-8-sig", newline="") as handle:
            return list(csv.reader(handle))

    def test_twenty_matches_keep_source_values_and_only_send_selected_fields(self):
        ids = [f"CAP-{number:02d}" for number in range(1, 21)]
        indices = list(range(100, 80, -1))
        matches = {index: f"Finding for practice {index}." for index in indices}
        write_catalog(self.catalog_path, ids, indices=indices)
        self.parse.side_effect = lambda **request: make_model_response(request, matches)

        self.run_workflow()

        header, *rows = self.read_output()
        self.assertEqual(header, SOURCE_COLUMNS + RESULT_COLUMNS)
        expected = [self.source_values + [capability_id, matches[index]] for index, capability_id in zip(indices, ids)]
        self.assertEqual(rows, expected)

        prompt_path = Path(__file__).resolve().parents[1] / "prompt.yml"
        expected_prompt = yaml.safe_load(prompt_path.read_text(encoding="utf-8-sig"))["system_prompt"]
        sizes = []
        numbers = []
        for call in self.parse.call_args_list:
            request = call.kwargs
            self.assertIs(request["store"], False)
            self.assertEqual(request["messages"][0], {"role": "system", "content": expected_prompt})
            self.assertEqual(request["messages"][1]["role"], "user")
            payload = json.loads(request["messages"][1]["content"])
            self.assertEqual(set(payload), {"incident", "field_definitions", "capabilities"})
            self.assertEqual(payload["incident"], [{
                "column_name": "incident_description", "definition": "Incident narrative", "value": DESCRIPTION,
            }])
            table = payload["capabilities"]
            self.assertEqual(table["columns"], ["Index", "Capability_Level_2_Question", "Help_text"])
            field_definitions = payload["field_definitions"]["capability"]
            self.assertEqual(set(field_definitions), set(table["columns"]))
            self.assertEqual(field_definitions["Help_text"], "Help for this question")
            self.assertEqual(field_definitions["Index"], "Workbook number")
            for number, question, help_text in table["rows"]:
                self.assertIs(type(number), int)
                self.assertEqual(question, f"Question for practice {number}?")
                self.assertEqual(help_text, "Assessment guidance")
                numbers.append(number)
            messages = json.dumps(request["messages"], ensure_ascii=False)
            self.assertNotIn("LOCAL-CONTENT-ONLY", messages)
            self.assertNotIn("LOCAL-DEFINITION-ONLY", messages)
            self.assertNotIn("000123", messages)
            self.assertNotIn("CAP-", messages)
            self.assertNotIn("UNUSED-CATALOGUE-DEFINITION", messages)
            sizes.append(len(table["rows"]))
        self.assertEqual(sizes, [7, 7, 6])
        self.assertEqual(numbers, indices)

    def test_only_missing_index_is_retried_and_keeps_its_catalogue_position(self):
        write_catalog(self.catalog_path, ["A", "B", "C"], indices=[91, 7, 55])
        matches = {91: "First reason.", 7: "Second reason.", 55: "Third reason."}
        batches = []

        def reply(**request):
            payload = json.loads(request["messages"][1]["content"])
            table = payload["capabilities"]
            batches.append([row[0] for row in table["rows"]])
            if len(batches) == 1:
                return make_model_response(request, matches, [55, 91])
            return make_model_response(request, matches)

        self.parse.side_effect = reply
        self.run_workflow()

        self.assertEqual(batches, [[91, 7, 55], [7]])
        self.assertEqual(self.read_output()[1:], [
            self.source_values + ["A", "First reason."],
            self.source_values + ["B", "Second reason."],
            self.source_values + ["C", "Third reason."],
        ])

    def test_selected_id_and_unknown_fields_keep_values_and_column_order(self):
        config = {
            "llm_incident_columns": ["incident_id", "incident_description"],
            "capability_batch_size": 3,
            "definitions": {"incident_id": "Incident identifier"},
        }
        self.config_path.write_text(yaml.safe_dump(config), encoding="utf-8")
        workbook = Workbook()
        workbook.active.append(["Reference", "Help_text", "Index", "Capability_ID", "Additional field"])
        workbook.active.append(["Service Management", "Use the service map.", 12, "SEMA08", "Example value"])
        workbook.save(self.catalog_path)
        workbook.close()
        self.parse.side_effect = lambda **request: make_model_response(request, {12: "Linked."})

        self.run_workflow()

        payload = json.loads(self.parse.call_args.kwargs["messages"][1]["content"])
        self.assertEqual(payload["incident"], [
            {"column_name": "incident_id", "definition": "Incident identifier", "value": "000123"},
            {"column_name": "incident_description", "definition": None, "value": DESCRIPTION},
        ])
        self.assertEqual(payload["capabilities"], {
            "columns": ["Index", "Reference", "Help_text", "Additional field"],
            "rows": [[12, "Service Management", "Use the service map.", "Example value"]],
        })
        self.assertIsNone(payload["field_definitions"]["capability"]["Additional field"])
        self.assertEqual(self.read_output()[1], self.source_values + ["SEMA08", "Linked."])

    def test_zero_matches_preserve_incident_once(self):
        write_catalog(self.catalog_path, ["CAP-1", "CAP-2"])
        self.parse.side_effect = lambda **request: make_model_response(request, {})

        self.run_workflow()

        self.assertEqual(self.read_output(), [
            SOURCE_COLUMNS + RESULT_COLUMNS,
            self.source_values + ["", ""],
        ])

    def test_transposed_workbook_uses_capability_columns(self):
        write_catalog(self.catalog_path, ["DBAP36", "SEMA08"], transposed=True, indices=[73, 12])
        matches = {12: "Dependency was missing from the service map."}
        self.parse.side_effect = lambda **request: make_model_response(request, matches)

        self.run_workflow()

        self.assertEqual(self.read_output(), [
            SOURCE_COLUMNS + RESULT_COLUMNS,
            self.source_values + ["SEMA08", matches[12]],
        ])

    def test_response_schema_requires_an_integer_index(self):
        for fields in ({"Index": 0}, {"Index": 101}, {"Index": "12"}, {"Index": True}, {"Index": 12.0}, {"capability_id": "SEMA08"},
                       {"Index": 12, "capability_id": "FABRICATED"}):
            with self.subTest(fields=fields), self.assertRaises(ValidationError):
                CapabilityDecision.model_validate({**fields, "match_rationale": None})

    def test_duplicate_and_unrequested_model_indices_are_rejected(self):
        write_catalog(self.catalog_path, ["CAP-A", "CAP-B"], indices=[12, 73])
        previous_file = b"previous completed run"
        self.output_path.write_bytes(previous_file)
        for indices, message in (([12, 12], "Duplicate model decision"), ([12, 55], "not in the current request")):
            with self.subTest(indices=indices):
                self.parse.side_effect = lambda **request: make_model_response(request, {}, indices)
                with self.assertRaisesRegex(ValueError, message):
                    self.run_workflow()
                self.assertEqual(self.output_path.read_bytes(), previous_file)

    def test_retry_rejects_an_index_already_answered(self):
        write_catalog(self.catalog_path, ["CAP-A", "CAP-B"], indices=[12, 73])
        self.parse.side_effect = lambda **request: make_model_response(request, {}, [12])

        with self.assertRaisesRegex(ValueError, "Index 12 was not in the current request"):
            self.run_workflow()
        self.assertEqual(self.parse.call_count, 2)
        self.assertFalse(self.output_path.exists())

    def test_failure_in_later_batch_preserves_previous_output(self):
        ids = [f"CAP-{number}" for number in range(8)]
        write_catalog(self.catalog_path, ids)
        previous_file = b"previous,completed,output\r\n"
        self.output_path.write_bytes(previous_file)

        def fail_after_first_batch(**request):
            if self.parse.call_count > 1:
                raise RuntimeError("Synthetic provider failure")
            return make_model_response(request, {1: "Example evidence."})

        self.parse.side_effect = fail_after_first_batch
        with self.assertRaises(RuntimeError):
            self.run_workflow()

        self.assertEqual(self.output_path.read_bytes(), previous_file)


if __name__ == "__main__":
    unittest.main()
