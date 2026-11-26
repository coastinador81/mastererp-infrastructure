# TuMandadito installation adoption v2

Date: 2026-11-25. Environment: DEV. Account: `277352717693`. Region: `us-west-1`.

## Approved control-plane state

- Installation: `5aa86629-6433-4156-bcbd-252882d04dd2` (`tumandaito-dev`).
- Company: `8a13adba-1594-46e3-a41b-488fd91ea896`.
- Profile: `SCALE_RELATIONAL`.
- Isolation: `POOLED`.
- Plan v2: `6f739cde-9915-487b-9fe3-49d687247595`, `APPROVED`.
- Plan hash: `40db0a7967d5a9f55f5564e0fb288e87c0122fcacf27f53cd3001734f23cfbd1`.
- Deployment run: `1cbdf5be-8a05-4fc1-bf47-1a4126160020`, `SUCCEEDED`, mode `ADOPT_EXISTING`.
- Intent hash: `428826de3909ffaee2cfb98e606853b5f38a4fdacfc96bfc2b5ca233f69876d9`.

Plan v1, its queued run, the dedicated resource set and its company binding were
superseded. The second v2 preparation returned the same run with
`idempotent=true`.

## Read-only discovery

The approved intent was validated and used with
`scripts/inventory_customer_installation.py`. The real AWS inventory found:

- 25 active MasterERP CloudFormation stacks;
- 33 MasterERP Lambda functions;
- four MasterERP HTTP APIs;
- one MasterERP PostgreSQL instance;
- no `mastererp-dev-adoption` stack.

The relational resource set maps to `mastererp-dev-data` and
`mastererp-dev-application-data-access`. The single observed database is
`mastererp-dev-data`, which supports the selected pooled topology. It is
currently `PubliclyAccessible=true`; hardening it requires a separate reviewed
network change and is not part of this adoption.

## Ownership comparison

Every approved component maps to existing owner stacks. No component or stack
suffix is missing. The dedicated-isolation blocker no longer applies.

Two intentional atomic overlaps remain visible:

- `mastererp-dev-catalog`: Catalog and Inventory.
- `mastererp-dev-operations`: Inventory, Orders and Transport.

These resources must stay under their current atomic stack owners. Adoption
must not copy them into a new stack or transfer CloudFormation ownership
implicitly.

## Reviewed no-mutation completion

The versioned adoption policy reviewed the two intentional overlaps and selected
`EXISTING_OWNER_STACKS` with strategy `NO_MUTATION`. The reviewed comparison
returned:

- `adoption_ready=true`;
- `change_set_required=false`;
- no blockers.

The authenticated completion recorded the inventory/comparison hashes and
finished with installation, plan v2, pooled resource set and current binding in
`ACTIVE`; the deployment run is `SUCCEEDED`. Repeating the exact operation
returned the same run with `idempotent=true`. The previous plan, run and binding
remain `SUPERSEDED`, and the previous dedicated resource set remains
`DECOMMISSIONED`.

No adoption change set was required or executed. A final CloudFormation lookup
confirmed that `mastererp-dev-adoption` does not exist, so existing owner stacks
were preserved and no parallel infrastructure was created.

## Verification

```text
PYTHONPATH=scripts python3 -m unittest \
  scripts/test_inventory_customer_installation.py \
  scripts/test_compare_customer_installation.py

Ran 4 tests: OK
```

The live inventory and comparison JSON were generated under `/tmp`; they
contain no credentials and are intentionally not committed as mutable runtime
snapshots.
