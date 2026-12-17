import unittest
import json
from pathlib import Path
from phase7_templates import assemble


class Phase7TemplatesTest(unittest.TestCase):
    def test_domains_are_additive_and_authorized(self):
        expected = {"catalog": 7, "operations": 4, "transport": 1, "digital-sales": 2}
        for domain, functions in expected.items():
            stack, template = assemble(domain)
            self.assertEqual(stack, "mastererp-dev-" + domain)
            self.assertEqual(sum(item["Type"] == "AWS::Lambda::Function"
                                 for item in template["Resources"].values()), functions)

    def test_public_storefront_uses_client_api(self):
        _, template = assemble("digital-sales")
        route = template["Resources"]["PublicCatalogRouteV2"]["Properties"]
        self.assertEqual(route["ApiId"], {"Ref": "ExistingClientApiId"})
        self.assertEqual(route["AuthorizationType"], "NONE")

    def test_storefront_checkout_uses_its_cognito_authorizer(self):
        _, template = assemble("digital-sales")
        route = template["Resources"]["StorefrontCheckoutRouteV2"]["Properties"]
        self.assertEqual(route["ApiId"], {"Ref": "ExistingClientApiId"})
        self.assertEqual(route["AuthorizerId"], {"Ref": "StorefrontJwtAuthorizerV2"})

    def test_ecommerce_stripe_mode_defaults_to_test_and_is_declared_in_its_owner(self):
        root = Path(__file__).resolve().parents[1]
        template = json.loads((root / 'modules/2.3-ecommerce/2.3.2-stores/resources.yml').read_text())
        mode = template['Parameters']['NexusStripeMode']
        self.assertEqual(mode['Default'], 'test')
        self.assertEqual(mode['AllowedValues'], ['test', 'live'])
        self.assertEqual(template['Resources']['EcommerceFunction']['Properties']['Environment']
                         ['Variables']['NEXUS_STRIPE_MODE'], {'Ref': 'NexusStripeMode'})

    def test_exchange_rate_refresh_runs_twice_daily_outside_vpc(self):
        _, template = assemble("digital-sales")
        resources = template["Resources"]
        self.assertEqual(resources["ExchangeRateSchedule"]["Properties"]["ScheduleExpression"],
                         "cron(5 13,18 * * ? *)")
        self.assertNotIn("VpcConfig", resources["ExchangeRateFetcherFunction"]["Properties"])
        self.assertEqual(resources["CurrentExchangeRateRoute"]["Properties"]["AuthorizationType"], "JWT")


if __name__ == "__main__":
    unittest.main()
