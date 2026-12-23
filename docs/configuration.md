# Configuration Guide

Liscopelens uses TOML configuration files to define **how license obligations propagate on your dependency graph**.

The configuration is intentionally split into two concerns:

1. **Mapping**: translate your graph’s node/edge “literals” (build-system specific names) into a small, enumerable set of concepts (e.g. `COMPILE`, `STATIC_LINKING`, `EXECUTABLE`).
2. **Policy**: decide which concepts form propagation boundaries and when permissive licenses should propagate.

This guide is a full reference for every option, the built-in enum values, and (most importantly) the precise behavioral effect when you change them.

> Note: Liscopelens helps you *model* and *compute* potential license-risk propagation. It is not legal advice.

## Overview

### Where Each Option Takes Effect

Liscopelens runs a multi-stage pipeline. The same config object is shared across stages, but different fields are consumed in different places:

- **Node type mapping** (`literal_mapping`) is used when reading `node["type"]` to decide the node’s condition (`ScopeElement`).
  - Used by the **propagation** stage and the **compatibility** stage.
- **Propagation policy**:
  - `license_isolations` and `permissive_spreads` are applied when computing each node’s outbound obligations.
- **Edge policy** (`edge_literal_mapping`, `edge_isolations`, `edge_permissive_spreads`, `default_edge_behavior`) is applied while traversing edges during propagation.
  - Edge rules only have an effect if your graph edges carry a “kind” attribute (see the Edge section below).
- **Blacklist** (`blacklist`) is not a propagation filter; it is treated as an immediate incompatibility signal in compatibility checking and is also used during exception processing for “-or-later” variants.

### Loading Configuration

```python
from liscopelens.utils import load_config

# Load default configuration
config = load_config()

# Load from file path
config = load_config("path/to/custom.toml")

# Load built-in config by name (without .toml extension)
config = load_config("edge_example")
```

**Important (Name vs Path Resolution)**

`load_config()` treats strings without the `.toml` suffix as **built-in config names** (loaded from `liscopelens/config/*.toml` inside the package). If you have a local file, make sure it ends with `.toml` (or pass an absolute/relative path with that suffix), otherwise it will not be treated as a filesystem path.

CLI uses the same loader:

```bash
liscopelens /path/to/project clang ... -c edge_example
liscopelens /path/to/project clang ... -c ./my-policy.toml
```

### Configuration in API Calls

The `check_compatibility()` function accepts configuration in multiple formats:

```python
from liscopelens.api import check_compatibility

# Using Config object
config = load_config("custom.toml")
context, results = check_compatibility(license_map, graph, config=config)

# Using dict
config_dict = {
    "blacklist": ["GPL-3.0-only"],
    "license_isolations": ["EXECUTABLE"],
    "permissive_spreads": ["COMPILE"]
}
context, results = check_compatibility(license_map, graph, config=config_dict)

# Using JSON string
config_json = '{"blacklist": ["GPL-3.0-only"]}'
context, results = check_compatibility(license_map, graph, config=config_json)
```

## Configuration Options

### Node-Level Configuration

#### blacklist

Licenses treated as **immediate incompatibilities** during compatibility checking.

This is primarily a *policy shortcut*: if a license appears anywhere in a propagated license group, that group is treated as conflicting. In addition, the exception stage uses `blacklist` when normalizing certain `-or-later` compatibility edges.

| Property | Value |
|----------|-------|
| Type | `list[str]` |
| Default | `[]` |
| Effect | Any license group containing a blacklisted SPDX ID is treated as a conflict in the compatibility stage |

```toml
blacklist = ["GPL-3.0-only", "AGPL-3.0-only"]
```

**What it does *not* do:** it does not “stop propagation” in the graph construction / propagation stage; the license may still appear in intermediate `outbound` data, but it will be flagged as incompatible when checking combinations.

---

#### license_isolations

Node conditions that block license propagation. When a node has one of these conditions, licenses do not propagate from that node to its parents.

| Property | Value |
|----------|-------|
| Type | `list[str]` |
| Default | `[]` |
| Effect | Nodes with these conditions become propagation boundaries |

```toml
license_isolations = ["EXECUTABLE", "GENERATED"]
```

**Effect:** An `EXECUTABLE` node with GPL-3.0 dependencies won't propagate GPL-3.0 to components that depend on the executable.

**Precise semantics (current implementation):**

- The condition compared here is the **mapped** condition (output of `literal_mapping`), not the raw `node["type"]`.
- A node whose mapped condition is in `license_isolations` will not emit outbound licenses to its parents.
- Additionally, if a propagated license unit already carries a `condition` that is in `license_isolations`, it will not propagate further upstream. This makes isolation act like a “boundary tag” that can stop propagation even after traversal continues.

---

#### permissive_spreads

Conditions under which permissive licenses (MIT, Apache-2.0, BSD, etc.) should propagate.

| Property | Value |
|----------|-------|
| Type | `list[str]` |
| Default | `[]` |
| Effect | Permissive licenses propagate only through nodes with these conditions |

```toml
permissive_spreads = ["COMPILE", "STATIC_LINKING"]
```

**Special Value:** If `"DEFAULT"` is in the list, permissive licenses propagate in all circumstances.

**Precise semantics (current implementation):**

- “Copyleft vs permissive” is determined by the built-in knowledge base (it is not configured here).
- Copyleft licenses propagate whenever they are eligible to propagate (subject to `license_isolations`).
- Non-copyleft licenses propagate only when:
  - the current node’s mapped condition is in `permissive_spreads`, **or**
  - `"DEFAULT"` is present in `permissive_spreads`, **or**
  - the current node has no mapped condition (`condition is None`).

That last rule means: if your `literal_mapping` is incomplete and a node’s `type` cannot be mapped, permissive licenses may propagate more broadly than you expect. To get stable, reviewable results, fully map your node types.

---

#### literal_mapping

Maps node type literals from your build system to internal ScopeElement enums.

| Property | Value |
|----------|-------|
| Type | `dict[str, str]` |
| Default | `{}` |
| Effect | Translates build system terminology to liscopelens concepts |

```toml
[literal_mapping]
code = "COMPILE"
shared_library = "DYNAMIC_LINKING"
static_library = "STATIC_LINKING"
executable = "EXECUTABLE"
generated_file = "GENERATED"
```

**Rules and pitfalls:**

- Keys must match the exact `node["type"]` strings in your graph (case-sensitive).
- Values should be one of the built-in `ScopeElement` strings (see the Enums section below). Misspelled/unknown values won’t raise an error, but they will behave like a distinct condition and likely produce incorrect results.
- If a node type is not present in `literal_mapping`, its mapped condition becomes `None`, which can change propagation behavior (notably for permissive licenses) and can change how conditional-compatibility checks are scoped.

**Practical tip:** for the built-in GN pipeline, file nodes use `type="code"`, and GN targets use the `meta["type"]` string from GN’s JSON (commonly `executable`, `static_library`, `shared_library`, etc.). Make sure your mapping covers all node types you care about.

---

### Edge-Level Configuration

Edge controls are optional. If you do not set any edge configuration (both `edge_literal_mapping` and `edge_isolations` are empty), the propagation stage ignores edge kinds and behaves as “legacy/default”: obligations can flow across any edge that exists in the graph.

To make edge rules effective, your graph edges must carry a “kind” field that the propagation stage can read and map. In the built-in GN pipeline, edge kind is stored on the attribute `label` (typically `deps` and `sources`). In custom graphs you may prefer an explicit `type` attribute.

#### edge_literal_mapping

Maps edge type literals to internal relationship enums.

| Property | Value |
|----------|-------|
| Type | `dict[str, str]` |
| Default | `{}` |

```toml
[edge_literal_mapping]
depends_on = "DEPENDENCY"
includes = "INCLUDE"
links_to = "LINKING"
runtime_depends = "RUNTIME_DEPENDENCY"
```

**Rules and pitfalls:**

- Keys must match the exact edge kind strings present in your graph (for GN this is usually `deps` / `sources`).
- Values are **free-form tokens** used for comparison against `edge_isolations` and `edge_permissive_spreads`. They are not required to be `ScopeElement` values.
- If an edge kind is present but not mapped, `default_edge_behavior` decides whether it propagates.

---

#### edge_isolations

Edge types that block license propagation entirely.

| Property | Value |
|----------|-------|
| Type | `list[str]` |
| Default | `[]` |
| Effect | Licenses do not propagate through edges of these types |

```toml
edge_isolations = ["RUNTIME_DEPENDENCY"]
```

**Precise semantics:**

- This list is matched against the **mapped** edge condition (the value from `edge_literal_mapping`), not the raw edge literal.
- If an edge is blocked here, licenses do not flow from the child node to the parent node across that edge.

---

#### edge_permissive_spreads

Edge types that allow permissive license propagation.

| Property | Value |
|----------|-------|
| Type | `list[str]` |
| Default | `[]` |

```toml
edge_permissive_spreads = ["INCLUDE", "LINKING"]
```

**Precise semantics (current implementation):**

- This list is matched against the **mapped** edge condition (the value from `edge_literal_mapping`).
- For edges in this list, the propagation stage may treat the edge as explicitly permitted (useful when you want to restrict which edge kinds can carry obligations).
- This option also participates in the “isolated node vs edge kind” check inside the propagation stage: for nodes whose condition is in `license_isolations`, only explicitly permitted edge kinds can be considered for propagation decisions.

---

#### default_edge_behavior

Default behavior for edge types not mapped in `edge_literal_mapping`.

| Property | Value |
|----------|-------|
| Type | `str` |
| Default | `"inherit"` |
| Valid Values | `"allow"`, `"block"`, `"inherit"` |

| Value | Behavior |
|-------|----------|
| `"allow"` | Unmapped edge types allow license propagation |
| `"block"` | Unmapped edge types block license propagation |
| `"inherit"` | Unmapped edge types use legacy/default behavior |

```toml
default_edge_behavior = "inherit"
```

**Important details:**

- `default_edge_behavior` is only consulted when edge rules are active. If both `edge_literal_mapping` and `edge_isolations` are empty, the propagation stage uses legacy behavior and this setting has no effect.
- Values are case-sensitive. Unknown values behave like `"inherit"` in practice.

---

## Built-in Enums

### ScopeElement (Node/Edge Conditions)

| Value | Description | Typical Use |
|-------|-------------|-------------|
| `COMPILE` | Source code compilation | General source files |
| `DYNAMIC_LINKING` | Dynamic/shared library linking | `.so`, `.dll` files |
| `STATIC_LINKING` | Static library linking | `.a`, `.lib` files |
| `EXECUTABLE` | Executable binary | Final binaries, tests |
| `GENERATED` | Auto-generated code | Build-generated files |
| `IN_CATEGORY` | Category membership | Grouping construct |
| `TRADEMARK` | Trademark-related | Brand/logo usage |
| `SOURCE_FORM` | Source code form | Distribution as source |
| `OBJECT_FORM` | Object/binary form | Distribution as binary |
| `DERIVED` | Derived work | Modified versions |
| `ASK_FOR_AUTH` | Requires authorization | Special permission needed |

**How these strings are used:**

- In config files, `license_isolations` and `permissive_spreads` should contain these values.
- In config files, `literal_mapping` values should be chosen from these values.
- In API calls, `Scope` dictionaries typically use these values as keys.

All of them are compared as **case-sensitive strings**. A typo will usually not crash the program, but it will silently change behavior (because it won’t match any rule you intended).

### Magic Value: `DEFAULT`

`DEFAULT` is not a `ScopeElement`. It is a special sentinel string recognized in `permissive_spreads`:

```toml
permissive_spreads = ["DEFAULT"]
```

With this setting, permissive licenses are allowed to propagate from any mapped condition.

---

### CompatibleType (Compatibility Results)

| Value | Integer | Description |
|-------|---------|-------------|
| `UNCONDITIONAL_COMPATIBLE` | 0 | Licenses are always compatible |
| `CONDITIONAL_COMPATIBLE` | 1 | Compatible under specific conditions |
| `PARTIAL_INCOMPATIBLE` | 2 | Partially incompatible |
| `INCOMPATIBLE` | 3 | Licenses are never compatible |
| `UNKNOWN` | 4 | Compatibility cannot be determined |

These values appear in:

- `check_license_compatibility(...): result["compatibility"]` (integer value)
- `query_license_compatibility(...): result["compatibility_type"]` (enum name string)

---

### FeatureType (License Modals)

| Value | Description | Example Actions |
|-------|-------------|-----------------|
| `can` | Permitted actions | modify, distribute, sublicense |
| `cannot` | Prohibited actions | use_trademark, hold_liable |
| `must` | Required obligations | include_license, disclose_source |
| `special` | Special characteristics | relicense, immutable |

---

## Configuration Examples

### Default Configuration

```toml
blacklist = ["GPL-3.0-only"]
license_isolations = ["EXECUTABLE"]
permissive_spreads = ["COMPILE", "STATIC_LINKING"]

[literal_mapping]
code = "COMPILE"
shared_library = "DYNAMIC_LINKING"
static_library = "STATIC_LINKING"
executable = "EXECUTABLE"
generated_file = "GENERATED"
```

### Full Configuration with Edge Types

Place all policy settings before the first TOML table. Keys following
`[edge_literal_mapping]` become entries in that mapping.

```toml
blacklist = ["GPL-3.0-only"]
license_isolations = ["EXECUTABLE"]
permissive_spreads = ["COMPILE", "STATIC_LINKING"]
edge_isolations = ["RUNTIME_DEPENDENCY"]
edge_permissive_spreads = ["INCLUDE", "LINKING"]
default_edge_behavior = "inherit"

[literal_mapping]
code = "COMPILE"
shared_library = "DYNAMIC_LINKING"
static_library = "STATIC_LINKING"
executable = "EXECUTABLE"
generated_file = "GENERATED"

[edge_literal_mapping]
depends_on = "DEPENDENCY"
includes = "INCLUDE"
links_to = "LINKING"
runtime_depends = "RUNTIME_DEPENDENCY"
```

---

## Authoring Checklist

When a config “does nothing”, it is almost always because the literals in your graph don’t match your mappings. A quick checklist:

1. **Inspect node types**: your graph must have `node["type"]` for nodes you care about (e.g. `code`, `executable`, `static_library`).
2. **Map node types**: ensure every `node["type"]` you care about appears as a key in `[literal_mapping]`.
3. **Pick boundaries**: set `license_isolations` to the conditions that should stop obligations (e.g. `EXECUTABLE`).
4. **Pick permissive spread rules**: set `permissive_spreads` (or use `"DEFAULT"` if you want permissive licenses to always propagate).
5. **(Optional) Inspect edge kinds**: decide whether your edge kind is stored in `label` (GN) or `type` (custom), then map it via `[edge_literal_mapping]`.
6. **Decide unmapped-edge behavior**: set `default_edge_behavior` to `"block"` if you want to treat unmapped edges as non-propagating.

## Debugging Tips

- CLI prints the loaded config object at startup; confirm what it actually loaded.
- Export graphs (e.g. `out/propagated.json`, `out/compatible_checked.json`) and inspect:
  - node `type` values
  - edge `label` / `type` values

## Propagation Behavior Matrix

| Node Condition | In `license_isolations`? | Copyleft Propagates? | Permissive Propagates? |
|----------------|--------------------------|----------------------|------------------------|
| EXECUTABLE | Yes | No | No |
| COMPILE | No | Yes | If in `permissive_spreads` |
| STATIC_LINKING | No | Yes | If in `permissive_spreads` |
| DYNAMIC_LINKING | No | Yes | If in `permissive_spreads` |

Notes:

- If `"DEFAULT"` is in `permissive_spreads`, permissive licenses propagate under all node conditions.
- If a node’s condition is `None` (because `literal_mapping` did not map its `type`), permissive licenses currently propagate as a fallback.
- `license_isolations` is checked both on the current node condition and on the “carried” condition stored on propagated license units.

---

## Common Scenarios

### Treat GPL as Conflict (Blacklist)

```toml
blacklist = ["GPL-2.0-only", "GPL-2.0-or-later", "GPL-3.0-only", "GPL-3.0-or-later"]
```

### Allow Permissive Through Dynamic Linking

```toml
permissive_spreads = ["COMPILE", "STATIC_LINKING", "DYNAMIC_LINKING"]
```

### Strict Mode - Block Unmapped Edge Kinds

To make this effective, you must enable edge rules by providing an `edge_literal_mapping` (and ensure your graph edges carry a kind field such as `label` or `type`).

```toml
default_edge_behavior = "block"

[edge_literal_mapping]
deps = "DEPENDENCY"
sources = "COMPILE_DEPENDENCY"
```

### GN Graph: Map `deps` vs `sources`

In the built-in GN pipeline, edges carry `label="deps"` and `label="sources"`. You can map these labels and then selectively block/allow propagation per edge kind:

```toml
# Block propagation across all other edge kinds.
default_edge_behavior = "block"

[edge_literal_mapping]
deps = "DEPENDENCY"
sources = "SOURCE_INTEGRATION"
```

---

## Further Reading

- [Design Philosophy](design.md) - Understanding the propagation model
- [Library API Reference](library-api.md) - Using configuration in code
