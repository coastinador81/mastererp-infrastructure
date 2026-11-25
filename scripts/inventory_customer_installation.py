"""Read-only AWS discovery for an approved deployment intent.

This pilot adapter resolves an opaque NEXUS reference through an explicitly
selected local AWS profile. It never exports credentials and never creates,
updates, or deletes infrastructure.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any

import boto3


SCHEMA = "deployment-intent-v1"
OUTPUT_SCHEMA = "deployment-inventory-v1"
ACTIVE_STACKS = {
    "CREATE_COMPLETE", "UPDATE_COMPLETE", "UPDATE_ROLLBACK_COMPLETE",
    "IMPORT_COMPLETE", "IMPORT_ROLLBACK_COMPLETE",
}
ACCOUNT = re.compile(r"^[0-9]{12}$")
REGION = re.compile(r"^[a-z]{2}(-gov)?-[a-z]+-[0-9]+$")


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def validate_intent(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict) or value.get("schema_version") != SCHEMA:
        raise ValueError("unsupported deployment intent")
    expected = value.get("intent_sha256")
    unsigned = {key: item for key, item in value.items() if key != "intent_sha256"}
    actual = hashlib.sha256(_canonical(unsigned).encode()).hexdigest()
    if expected != actual:
        raise ValueError("deployment intent hash mismatch")
    target = value.get("target")
    if (not isinstance(target, dict) or set(target) != {
            "account_id", "region", "connection_ref", "stack_name"}
            or not ACCOUNT.fullmatch(str(target["account_id"]))
            or not REGION.fullmatch(str(target["region"]))):
        raise ValueError("invalid deployment target")
    return value


def _pages(client, operation: str, result_key: str):
    for page in client.get_paginator(operation).paginate():
        yield from page.get(result_key, [])


def discover(session, intent: dict[str, Any]) -> dict[str, Any]:
    target = intent["target"]
    identity = session.client("sts").get_caller_identity()
    if identity["Account"] != target["account_id"]:
        raise ValueError("AWS account differs from approved target")
    region = target["region"]
    cfn = session.client("cloudformation", region_name=region)
    lambdas = session.client("lambda", region_name=region)
    apis = session.client("apigatewayv2", region_name=region)
    rds = session.client("rds", region_name=region)

    stacks = sorted(
        ({"name": item["StackName"], "status": item["StackStatus"]}
         for item in _pages(cfn, "list_stacks", "StackSummaries")
         if item["StackStatus"] in ACTIVE_STACKS and item["StackName"].startswith("mastererp-")),
        key=lambda item: item["name"],
    )
    functions = sorted(
        item["FunctionName"] for item in _pages(lambdas, "list_functions", "Functions")
        if item["FunctionName"].startswith("mastererp-")
    )
    api_items = apis.get_paginator("get_apis").paginate()
    api_names = sorted(
        item["Name"] for page in api_items for item in page.get("Items", [])
        if item["Name"].startswith("mastererp-")
    )
    databases = sorted(
        item["DBInstanceIdentifier"] for item in _pages(rds, "describe_db_instances", "DBInstances")
        if item["DBInstanceIdentifier"].startswith("mastererp-")
    )
    target_stack = target["stack_name"]
    return {
        "schema_version": OUTPUT_SCHEMA,
        "intent_sha256": intent["intent_sha256"],
        "plan_sha256": intent["plan_sha256"],
        "operation_mode": intent["operation_mode"],
        "target": target,
        "observed": {
            "stacks": stacks,
            "lambda_functions": functions,
            "http_apis": api_names,
            "databases": databases,
        },
        "comparison": {
            "target_stack_exists": any(item["name"] == target_stack for item in stacks),
            "requires_component_ownership_mapping": True,
            "change_set_ready": False,
            "blockers": ["reusable_template_not_selected", "component_ownership_not_mapped"],
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--intent", type=Path, required=True)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    intent = validate_intent(json.loads(args.intent.read_text()))
    session = boto3.Session(profile_name=args.profile, region_name=intent["target"]["region"])
    result = discover(session, intent)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps({
        "schema_version": result["schema_version"],
        "intent_sha256": result["intent_sha256"],
        "stack_count": len(result["observed"]["stacks"]),
        "change_set_ready": result["comparison"]["change_set_ready"],
        "blockers": result["comparison"]["blockers"],
    }, sort_keys=True))


if __name__ == "__main__":
    main()
