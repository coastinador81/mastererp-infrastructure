import hashlib
import json
import unittest
from pathlib import Path

from compare_customer_installation import compare


ROOT = Path(__file__).resolve().parents[1]
OWNERSHIP = json.loads((ROOT / "modules/1.0-platform-base/1.1-tenant-onboarding/deployment-ownership-v1.json").read_text())


class ComparisonTests(unittest.TestCase):
    def test_maps_shared_stacks_and_blocks_unverified_dedicated_adoption(self):
        intent = {
            "schema_version": "deployment-intent-v1", "plan_sha256": "a" * 64,
            "operation_mode": "ADOPT_EXISTING", "installation_ref": "pilot",
            "source_release": "pilot",
            "target": {"account_id": "277352717693", "region": "us-west-1",
                       "connection_ref": "nexus:aws:test", "stack_name": "mastererp-dev-adoption"},
            "stages": ["DISCOVER", "COMPARE", "REVIEW_CHANGE_SET"],
            "components": [
                {"kind": "FOUNDATION", "ref": "installation-foundation", "version": "1.0.0"},
                {"kind": "RESOURCE_SET", "ref": "relational", "profile": "SCALE_RELATIONAL",
                 "isolation": "DEDICATED", "contract_version": 1},
                {"kind": "ENTITLEMENT", "ref": "erp.inventory@1"},
                {"kind": "ENTITLEMENT", "ref": "erp.orders@1"},
            ],
        }
        raw = json.dumps(intent, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        intent["intent_sha256"] = hashlib.sha256(raw.encode()).hexdigest()
        suffixes = ["identity", "http-apis", "onboarding", "data",
                    "application-data-access", "catalog", "operations", "inventory-frontend"]
        inventory = {
            "schema_version": "deployment-inventory-v1", "intent_sha256": intent["intent_sha256"],
            "observed": {"stacks": [{"name": "mastererp-dev-" + suffix, "status": "UPDATE_COMPLETE"}
                                      for suffix in suffixes]},
        }
        result = compare(intent, inventory, OWNERSHIP)
        self.assertEqual(len(result["mappings"]), 4)
        self.assertIn("dedicated_resource_set_isolation_unverified", result["decision"]["blockers"])
        self.assertIn("atomic_stack_spans_multiple_components", result["decision"]["blockers"])
        self.assertTrue(any(item["stack"] == "mastererp-dev-operations"
                            for item in result["shared_stack_overlaps"]))
        self.assertFalse(result["decision"]["change_set_ready"])

    def test_no_mutation_policy_accepts_exact_atomic_overlap(self):
        intent = {
            "schema_version": "deployment-intent-v1", "plan_sha256": "a" * 64,
            "operation_mode": "ADOPT_EXISTING", "installation_ref": "pilot",
            "source_release": "pilot",
            "target": {"account_id": "277352717693", "region": "us-west-1",
                       "connection_ref": "nexus:aws:test", "stack_name": "mastererp-dev-adoption"},
            "stages": ["DISCOVER", "COMPARE", "REVIEW_CHANGE_SET"],
            "components": [
                {"kind": "FOUNDATION", "ref": "installation-foundation", "version": "1.0.0"},
                {"kind": "RESOURCE_SET", "ref": "relational", "profile": "SCALE_RELATIONAL",
                 "isolation": "POOLED", "contract_version": 1},
                {"kind": "ENTITLEMENT", "ref": "erp.inventory@1"},
                {"kind": "ENTITLEMENT", "ref": "erp.orders@1"},
            ],
        }
        raw = json.dumps(intent, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        intent["intent_sha256"] = hashlib.sha256(raw.encode()).hexdigest()
        suffixes = ["identity", "http-apis", "onboarding", "data",
                    "application-data-access", "catalog", "operations", "inventory-frontend"]
        inventory = {"schema_version": "deployment-inventory-v1",
                     "intent_sha256": intent["intent_sha256"],
                     "observed": {"stacks": [{"name": "mastererp-dev-" + suffix,
                                                "status": "UPDATE_COMPLETE"} for suffix in suffixes]}}
        policy = {"schema_version": "deployment-adoption-policy-v1",
                  "operation_mode": "ADOPT_EXISTING", "strategy": "NO_MUTATION",
                  "template_selection": "EXISTING_OWNER_STACKS",
                  "allowed_atomic_overlaps": [{"stack_suffix": "operations",
                                                "components": ["erp.inventory@1", "erp.orders@1"]}]}
        result = compare(intent, inventory, OWNERSHIP, policy)
        self.assertTrue(result["decision"]["adoption_ready"])
        self.assertFalse(result["decision"]["change_set_required"])
        self.assertEqual([], result["decision"]["blockers"])


if __name__ == "__main__":
    unittest.main()
