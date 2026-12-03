import json
import unittest
from pathlib import Path

ROOT = Path(__file__).parent

class DomainReconcilerRoleTest(unittest.TestCase):
    def load(self, name): return json.loads((ROOT / name).read_text())

    def test_runtime_role_uses_exact_secret_and_customer_role(self):
        template = self.load("domain-reconciler-runtime-role.json")
        statements = template["Resources"]["DomainReconcilerRole"]["Properties"]["Policies"][0]["PolicyDocument"]["Statement"]
        resources = {item["Sid"]: item["Resource"] for item in statements}
        self.assertEqual(resources["ReadSingleOpaqueConnectionSecret"], {"Ref": "ConnectionSecretArn"})
        self.assertEqual(resources["AssumeSingleCustomerDomainRole"], {"Ref": "CustomerDomainRoleArn"})
        self.assertNotIn("*", json.dumps(resources))

    def test_customer_role_is_external_id_bound_for_fifteen_minutes(self):
        role = self.load("customer-domain-reconciler-role.json")["Resources"]["CustomerDomainReconcilerRole"]["Properties"]
        self.assertEqual(role["MaxSessionDuration"], 900)
        self.assertEqual(role["AssumeRolePolicyDocument"]["Statement"][0]["Condition"]["StringEquals"]["sts:ExternalId"], {"Ref": "ExternalId"})

    def test_dns_mutation_is_limited_to_claimed_record(self):
        statements = self.load("customer-domain-reconciler-role.json")["Resources"]["CustomerDomainReconcilerRole"]["Properties"]["Policies"][0]["PolicyDocument"]["Statement"]
        dns = next(item for item in statements if item["Sid"] == "ChangeOnlyClaimedRecord")
        values = dns["Condition"]["ForAllValues:StringEquals"]
        self.assertEqual(values["route53:ChangeResourceRecordSetsNormalizedRecordNames"], [{"Ref": "DomainName"}])
        self.assertEqual(values["route53:ChangeResourceRecordSetsRecordTypes"], ["CNAME"])

if __name__ == "__main__": unittest.main()
