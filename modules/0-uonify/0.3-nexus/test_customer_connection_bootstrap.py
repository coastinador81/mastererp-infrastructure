import json
import unittest
from pathlib import Path


TEMPLATE = Path(__file__).with_name("customer-connection-bootstrap.json")


class CustomerConnectionBootstrapTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.template = json.loads(TEMPLATE.read_text(encoding="utf-8"))
        cls.role = cls.template["Resources"]["ConnectionVerifierRole"]["Properties"]

    def test_external_id_is_required_and_hidden(self):
        parameter = self.template["Parameters"]["ExternalId"]
        self.assertTrue(parameter["NoEcho"])
        self.assertGreaterEqual(parameter["MinLength"], 32)
        condition = self.role["AssumeRolePolicyDocument"]["Statement"][0]["Condition"]
        self.assertEqual(condition["StringEquals"]["sts:ExternalId"], {"Ref": "ExternalId"})
        self.assertEqual(condition["Bool"]["aws:SecureTransport"], "true")

    def test_role_is_short_lived_and_read_only(self):
        self.assertEqual(self.role["MaxSessionDuration"], 900)
        actions = {
            action
            for policy in self.role["Policies"]
            for statement in policy["PolicyDocument"]["Statement"]
            for action in statement["Action"]
        }
        self.assertEqual(actions, {
            "cloudformation:DescribeStacks", "cloudformation:ListStacks",
            "servicequotas:GetAWSDefaultServiceQuota", "servicequotas:GetServiceQuota",
            "servicequotas:ListServiceQuotas", "tag:GetResources",
        })
        forbidden = ("Create", "Put", "Update", "Delete", "GetSecretValue", "PassRole")
        self.assertFalse(any(fragment in action for action in actions for fragment in forbidden))

    def test_template_has_no_access_keys_or_secrets(self):
        serialized = json.dumps(self.template).lower()
        self.assertNotIn("accesskey", serialized)
        self.assertNotIn("secretaccesskey", serialized)
        self.assertNotIn("secretsmanager", serialized)

    def test_outputs_only_non_secret_identifiers(self):
        self.assertEqual(set(self.template["Outputs"]), {
            "AccountId", "VerifierRoleArn", "InstallationId", "ConnectionContractVersion",
        })


if __name__ == "__main__":
    unittest.main()
