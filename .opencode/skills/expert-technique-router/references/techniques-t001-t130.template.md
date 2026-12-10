# Canonical T001-T130 Technique Registry

This file is intentionally a **grounding registry**, not a place to invent technique names.

## Important

The user's T001-T130 catalog already exists in prior CRIBA / BLACKFORGE / SUPRA blueprints.
Populate this file only from the canonical source.

A technique being present in the catalog means **registered**, not necessarily implemented.

Known historical rule:
- `REGISTERED != IMPLEMENTED`
- Some techniques have existed in `PLANNED` state.
- Preserve any canonical BLACKFORGE mapping:
  `BF-DIRECT`, `BF-SPECIALIZED`, `BF-ORCHESTRATED`, `BF-OPTIONAL`.

## Required record format

Use one section per technique.

```yaml
- id: T001
  name: "<canonical name>"
  description: "<canonical definition>"
  domains: []
  intents: []
  inputs: []
  outputs: []
  preconditions: []
  incompatible_with: []
  synergies: []
  cost: unknown
  risk: unknown
  implementation_state: REGISTERED
  evidence: []
  blackforge_mapping: null
  source: "<canonical file + location>"
  notes: ""
```

Repeat through `T130`.

## Valid implementation states

- REGISTERED
- PLANNED
- DESIGNED
- IMPLEMENTED
- VERIFIED
- BLOCKED
- DEPRECATED
- UNKNOWN

## Population procedure

1. Locate the authoritative blueprint(s) or registry.
2. Extract T001 through T130.
3. Verify that every ID appears exactly once.
4. Preserve canonical names and descriptions verbatim enough to avoid semantic drift.
5. Record source locations.
6. Preserve implementation states if stated.
7. Do not infer `IMPLEMENTED` from roadmap presence.
8. Preserve BLACKFORGE classification if present.
9. Run the integrity checks below.

## Integrity checks

The populated registry must satisfy:

```text
count(unique technique IDs) == 130
min ID == T001
max ID == T130
no duplicate IDs
no missing IDs
all state values valid
all BF mappings valid or null
every non-UNKNOWN fact has a source
```

## Machine-checkable ID set

Expected IDs are T001..T130 inclusive.

A helper can generate them as:

```python
expected = {f"T{i:03d}" for i in range(1, 131)}
```

Compare with the parsed registry:

```python
missing = expected - found
extra = found - expected
duplicates = ...
```

Do not activate canonical technique routing until missing/duplicate errors are resolved.
