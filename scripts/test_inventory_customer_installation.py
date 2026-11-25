import hashlib
import json
import unittest
from unittest.mock import MagicMock

from inventory_customer_installation import discover, validate_intent


def intent():
    value = {
        "schema_version": "deployment-intent-v1",
        "plan_sha256": "a" * 64,
        "operation_mode": "ADOPT_EXISTING",
        "installation_ref": "pilot-tumandaito",
        "source_release": "pilot",
        "target": {
            "account_id": "277352717693",
            "region": "us-west-1",
            "connection_ref": "nexus:aws:mastererp-dev",
            "stack_name": "mastererp-dev-adoption",
        },
        "stages": ["DISCOVER", "COMPARE", "REVIEW_CHANGE_SET"],
        "components": [],
    }
    raw = json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return {**value, "intent_sha256": hashlib.sha256(raw.encode()).hexdigest()}


class Paginator:
    def __init__(self, pages):
        self.pages = pages

    def paginate(self):
        return self.pages


class InventoryTests(unittest.TestCase):
    def test_hash_tampering_is_denied(self):
        value = intent()
        value["target"]["region"] = "eu-west-1"
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            validate_intent(value)

    def test_discovery_is_read_only_and_sanitized(self):
        session = MagicMock()
        clients = {
            "sts": MagicMock(get_caller_identity=MagicMock(return_value={"Account": "277352717693"})),
            "cloudformation": MagicMock(), "lambda": MagicMock(),
            "apigatewayv2": MagicMock(), "rds": MagicMock(),
        }
        session.client.side_effect = lambda name, **_: clients[name]
        clients["cloudformation"].get_paginator.return_value = Paginator([{
            "StackSummaries": [
                {"StackName": "mastererp-dev-operations", "StackStatus": "UPDATE_COMPLETE"},
                {"StackName": "unrelated", "StackStatus": "CREATE_COMPLETE"},
            ]
        }])
        clients["lambda"].get_paginator.return_value = Paginator([{
            "Functions": [{"FunctionName": "mastererp-dev-nodes"}, {"FunctionName": "other"}]
        }])
        clients["apigatewayv2"].get_paginator.return_value = Paginator([{
            "Items": [{"Name": "mastererp-dev-admin-api"}]
        }])
        clients["rds"].get_paginator.return_value = Paginator([{
            "DBInstances": [{"DBInstanceIdentifier": "mastererp-dev-data"}]
        }])
        result = discover(session, validate_intent(intent()))
        self.assertEqual(result["observed"]["lambda_functions"], ["mastererp-dev-nodes"])
        self.assertFalse(result["comparison"]["change_set_ready"])
        self.assertNotIn("credentials", json.dumps(result).lower())


if __name__ == "__main__":
    unittest.main()
