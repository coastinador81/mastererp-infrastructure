"""Map approved deployment components to existing owner stacks without mutation."""
import argparse
import json
from pathlib import Path
from typing import Any

from inventory_customer_installation import validate_intent


SCHEMA = "deployment-comparison-v1"


def _owner_stack(stacks: list[dict[str, Any]], suffix: str) -> dict[str, Any] | None:
    matches = [item for item in stacks if item["name"].endswith("-" + suffix)]
    if len(matches) > 1:
        raise ValueError(f"ambiguous owner stack suffix: {suffix}")
    return matches[0] if matches else None


def _mapping(component, rule, stacks):
    owners = [_owner_stack(stacks, suffix) for suffix in rule["stack_suffixes"]]
    missing = [suffix for suffix, owner in zip(rule["stack_suffixes"], owners) if owner is None]
    return {
        "kind": component["kind"],
        "ref": component["ref"],
        "adoption": rule["adoption"],
        "owner_stacks": [owner["name"] for owner in owners if owner],
        "missing_stack_suffixes": missing,
    }


def _review_overlap(overlap, policy):
    allowed = policy.get("allowed_atomic_overlaps", [])
    return any(item.get("stack_suffix") and overlap["stack"].endswith("-" + item["stack_suffix"])
               and sorted(item.get("components", [])) == overlap["components"] for item in allowed)


def compare(intent, inventory, ownership, policy=None):
    intent = validate_intent(intent)
    if (inventory.get("schema_version") != "deployment-inventory-v1"
            or inventory.get("intent_sha256") != intent["intent_sha256"]):
        raise ValueError("inventory does not belong to deployment intent")
    if ownership.get("schema_version") != "deployment-ownership-v1":
        raise ValueError("unsupported ownership map")
    stacks = inventory["observed"]["stacks"]
    mappings = []
    blockers = set()
    stack_components: dict[str, set[str]] = {}
    for component in intent["components"]:
        if component["kind"] == "FOUNDATION":
            rule = ownership["foundation"].get(component["ref"])
        elif component["kind"] == "RESOURCE_SET":
            rule = ownership["profiles"].get(component["profile"])
        else:
            rule = ownership["entitlements"].get(component["ref"])
        if not rule:
            mappings.append({"kind": component["kind"], "ref": component["ref"],
                             "adoption": "UNMAPPED", "owner_stacks": [],
                             "missing_stack_suffixes": []})
            blockers.add("component_ownership_unmapped")
            continue
        mapped = _mapping(component, rule, stacks)
        mappings.append(mapped)
        if mapped["missing_stack_suffixes"]:
            blockers.add("owner_stack_missing")
        if rule["adoption"] == "VERIFY_ISOLATION" and component.get("isolation") == "DEDICATED":
            blockers.add("dedicated_resource_set_isolation_unverified")
        for stack in mapped["owner_stacks"]:
            stack_components.setdefault(stack, set()).add(component["ref"])
    overlaps = [
        {"stack": stack, "components": sorted(components)}
        for stack, components in sorted(stack_components.items()) if len(components) > 1
    ]
    if overlaps and not policy:
        blockers.add("atomic_stack_spans_multiple_components")
    if policy:
        if (policy.get("schema_version") != "deployment-adoption-policy-v1"
                or policy.get("operation_mode") != "ADOPT_EXISTING"
                or policy.get("strategy") != "NO_MUTATION"):
            raise ValueError("unsupported adoption policy")
        if any(not _review_overlap(item, policy) for item in overlaps):
            blockers.add("atomic_stack_spans_multiple_components")
        if policy.get("template_selection") != "EXISTING_OWNER_STACKS":
            blockers.add("reusable_template_not_selected")
    else:
        blockers.add("reusable_template_not_selected")
    ready = not blockers and intent["operation_mode"] == "ADOPT_EXISTING"
    return {
        "schema_version": SCHEMA,
        "intent_sha256": intent["intent_sha256"],
        "operation_mode": intent["operation_mode"],
        "mappings": mappings,
        "shared_stack_overlaps": overlaps,
        "decision": {
            "adoption_ready": ready,
            "change_set_required": False if ready else None,
            "change_set_ready": False,
            "blockers": sorted(blockers),
            "next_action": "RECORD_NO_MUTATION_RECEIPT" if ready else "REVIEW_OWNERSHIP_AND_ISOLATION",
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--intent", type=Path, required=True)
    parser.add_argument("--inventory", type=Path, required=True)
    parser.add_argument("--ownership", type=Path, required=True)
    parser.add_argument("--policy", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = compare(
        json.loads(args.intent.read_text()), json.loads(args.inventory.read_text()),
        json.loads(args.ownership.read_text()),
        json.loads(args.policy.read_text()) if args.policy else None,
    )
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps({
        "schema_version": result["schema_version"],
        "mapping_count": len(result["mappings"]),
        "shared_stack_overlap_count": len(result["shared_stack_overlaps"]),
        **result["decision"],
    }, sort_keys=True))


if __name__ == "__main__":
    main()
