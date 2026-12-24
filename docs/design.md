# Design Philosophy

Liscopelens is built on a graph-driven approach to license compatibility analysis. This document explains the core concepts, architecture, and design decisions that make the system work.

## Design Goals & Philosophy

Liscopelens is designed around a pragmatic observation:

1. **License obligations propagate through integration relationships**, and software integration is naturally a graph.
2. **“How code interacts” is enumerable**: build systems may use different terms, but the underlying integration / interaction relations fall into a small, finite set (compile, static link, dynamic link, executable boundary, generated code, etc.).
3. **Legal interpretation is (partly) a policy layer**: when a relation forms a “propagation boundary” is a policy decision. Liscopelens makes that policy explicit and configurable rather than hard-coding one opinion.

In other words: we separate “what the project graph looks like” from “how obligations should flow on that graph”.

## Terminology (What the Graph Represents)

Liscopelens uses a dependency graph where:

- **Node**: a software component. In the default C/C++ pipeline this includes build targets (e.g. `executable`, `static_library`) and source files (`type="code"`).
- **Edge**: an integration / dependency relationship. In the GN pipeline you will typically see:
  - `label="deps"`: target → dependency target
  - `label="sources"`: target → source file

The propagation algorithm treats edges as “obligations flow from child to parent”: if `A → B`, then obligations from `B` may propagate into `A` depending on configuration.

## Core Concepts

### Graph-Driven License Propagation

Software projects are naturally represented as dependency graphs. Each component (source file, library, executable) is a node, and dependencies between them are edges. Liscopelens leverages this structure to propagate license obligations through the dependency chain.

```mermaid
graph TD
    subgraph "Dependency Graph with Licenses"
        A[executable<br/>No License] --> B[static_lib<br/>MIT]
        A --> C[shared_lib<br/>Apache-2.0]
        B --> D[source.c<br/>MIT]
        B --> E[helper.c<br/>GPL-3.0]
        C --> F[api.c<br/>Apache-2.0]
    end
```

**Why Graph-Based?**
- Accurately models real software dependencies
- Enables bottom-up propagation of license obligations
- Supports complex multi-path dependency analysis
- Allows conditional propagation based on relationship types

### Two-Graph Architecture

Liscopelens maintains two separate knowledge graphs for license analysis:

```mermaid
graph LR
    subgraph "Properties Graph"
        MIT_P[MIT] -->|can| M1[modify]
        MIT_P -->|can| M2[distribute]
        MIT_P -->|must| M3[include_license]
        GPL_P[GPL-3.0] -->|must| G1[disclose_source]
        GPL_P -->|cannot| G2[sublicense]
    end

    subgraph "Compatibility Graph"
        MIT_C[MIT] -->|UNCONDITIONAL| Apache[Apache-2.0]
        MIT_C -->|UNCONDITIONAL| GPL_C[GPL-3.0]
        Apache -->|CONDITIONAL| GPL_C
    end
```

**Properties Graph**: Stores license features organized by modality:
- `can`: Actions permitted by the license (modify, distribute, sublicense)
- `must`: Obligations required by the license (include_license, disclose_source)
- `cannot`: Actions prohibited by the license (use_trademark, hold_liable)
- `special`: Special characteristics (relicense, immutable)

**Compatibility Graph**: Stores pairwise compatibility relationships between licenses with:
- Compatibility type (unconditional, conditional, incompatible)
- Scope conditions for conditional compatibility
- Reasoning for the compatibility judgment

### Scope-Based Reasoning

License obligations often depend on how software is used. A `Scope` represents the conditions under which license terms apply or don't apply.

```python
# Scope structure: {condition: {excluded_conditions}}
scope = {
    "COMPILE": set(),           # Applies in all compilation contexts
    "STATIC_LINKING": {"EXECUTABLE"}  # Applies to static linking, except executables
}
```

**Scope Operations**:
- **Union (`|`)**: Combines scopes, keeping all conditions
- **Intersection (`&`)**: Finds common conditions between scopes
- **Negation (`negate()`)**: Inverts the scope

This enables nuanced compatibility judgments:
- "MIT is compatible with GPL-3.0 unconditionally"
- "LGPL-2.1 is compatible with proprietary code only when dynamically linked"

### Configuration-Driven Propagation

A key insight is that **code integration relationships are enumerable**. There are only a finite number of ways software components can interact, even if your build system uses many different labels:

| Relationship | Description | License Impact |
|--------------|-------------|----------------|
| COMPILE | Source code compilation | Full obligation propagation |
| STATIC_LINKING | Static library linking | Strong copyleft propagation |
| DYNAMIC_LINKING | Shared library linking | Weak copyleft boundary |
| EXECUTABLE | Final binary | Propagation boundary |
| GENERATED | Auto-generated code | May have different rules |

Liscopelens operationalizes this via **configuration-as-mapping**:

- You map your graph’s **node `type` literals** (e.g. `static_library`, `executable`) to built-in `ScopeElement` values (e.g. `STATIC_LINKING`, `EXECUTABLE`).
- Optionally, you map your graph’s **edge “type/label” literals** (e.g. `deps`, `sources`, or build-system-specific labels) into a smaller set of edge classes and define which edge classes allow/deny propagation.

This approach makes “what counts as integration” explicit and reviewable: you can enumerate relations, define boundaries, and keep the policy close to the build graph.

## Processing Pipeline

Liscopelens processes projects through a modular pipeline:

```mermaid
flowchart LR
    subgraph Input
        GN[GN JSON<br/>Dependency Graph]
        SC[Scancode JSON<br/>License Report]
    end

    subgraph Pipeline
        P1[Graph<br/>Construction]
        P2[License<br/>Annotation]
        P3[Exception<br/>Handling]
        P4[Cycle<br/>Detection]
        P5[Obligation<br/>Propagation]
        P6[Conflict<br/>Detection]
    end

    subgraph Output
        R[results.json<br/>Conflict Report]
    end

    GN --> P1
    SC --> P2
    P1 --> P2 --> P3 --> P4 --> P5 --> P6 --> R
```

### Pipeline Stages

1. **Graph Construction**: Parse the GN JSON to build an in-memory dependency graph using NetworkX.

2. **License Annotation**: Parse the Scancode JSON to annotate each node with its detected license(s). Supports SPDX expressions like `MIT AND Apache-2.0` or `GPL-2.0 OR MIT`.

3. **Exception Handling**: Apply license exceptions (e.g., `GPL-2.0 WITH Classpath-exception-2.0`) to modify license obligations.

4. **Cycle Detection**: Convert the dependency graph to a DAG by detecting and handling cycles. Cycles are collapsed into single nodes for propagation purposes.

5. **Obligation Propagation**: Traverse the graph bottom-up (reverse topological order), propagating license obligations from dependencies to dependents based on configuration rules.

6. **Conflict Detection**: Check each node for conflicts between its own license and inherited obligations using the compatibility knowledge graph.

## Rule Chain Architecture

Compatibility checking uses a chain-of-responsibility pattern with modular rules:

```mermaid
flowchart TD
    Start[Check A vs B] --> R1[PublicDomainRule]
    R1 -->|not public domain| R2[ImmutabilityRule]
    R1 -->|public domain| Compatible[UNCONDITIONAL_COMPATIBLE]
    R2 -->|not immutable| R3[ExceptRelicenseRule]
    R2 -->|immutable| Incompatible[INCOMPATIBLE]
    R3 --> R4[OrLaterRelicenseRule]
    R4 --> R5[ComplianceRequirementRule]
    R5 -->|compliant| R6[ClauseConflictRule]
    R5 -->|non-compliant| Incompatible
    R6 -->|no conflict| R7[DefaultCompatibleRule]
    R6 -->|conflict in scope| Conditional[CONDITIONAL_COMPATIBLE]
    R6 -->|universal conflict| Incompatible
    R7 --> Compatible
```

### Rule Execution Order

1. **PublicDomainRule**: Public domain works are compatible with everything
2. **ImmutabilityRule**: Immutable licenses cannot combine with others
3. **ExceptRelicenseRule**: Check if relicensing provides compatibility
4. **OrLaterRelicenseRule**: Handle "or-later" version identifiers
5. **ComplianceRequirementRule**: Validate compliance requirements are satisfiable
6. **ClauseConflictRule**: Detect conflicts between can/must/cannot clauses
7. **DefaultCompatibleRule**: If no conflicts found, licenses are compatible

### Default-Allow Strategy

The rule chain follows a "default allow" strategy:
- Licenses are assumed compatible unless a specific rule finds a conflict
- This reduces false positives
- Explicit conflict rules must be defined to block compatibility

## Propagation Algorithm

The propagation algorithm processes nodes in reverse topological order (leaves to roots):

```python
for node in reverse_topological_sort(graph):
    # Collect licenses from all children
    inherited_licenses = DualLicense()

    for child in node.children:
        # Check if propagation is allowed through this edge
        if should_propagate_through_edge(edge, node.condition):
            # Apply edge-specific rules
            child_licenses = apply_edge_propagation_rules(child, edge)
            inherited_licenses |= child_licenses

    # Filter through node's isolation rules
    node.outbound_licenses = get_outbound(inherited_licenses, node)
```

### Key Propagation Decisions

**License Isolation**: Nodes with conditions in `license_isolations` block propagation:
```toml
license_isolations = ["EXECUTABLE"]  # Executables don't propagate licenses upstream
```

**Permissive Spread**: Controls when permissive licenses (MIT, Apache-2.0) propagate:
```toml
permissive_spreads = ["COMPILE", "STATIC_LINKING"]  # Permissive licenses spread in these contexts
```

**Edge-Based Control**: Different edge types can have different propagation rules:
```toml
edge_isolations = ["RUNTIME_DEPENDENCY"]  # Runtime deps don't propagate licenses
edge_permissive_spreads = ["INCLUDE", "LINKING"]  # Permissive licenses spread through these edges
```

**Important Detail (Mapping Is the Contract)**:

- If a node’s `type` is not mapped by `literal_mapping`, its condition becomes `None`. This can change propagation behavior (see the Configuration Guide for the exact semantics).
- Edge controls apply only when edge metadata is present and mapped. In the default GN graph, edge “kind” is stored on the edge attribute `label` (e.g. `deps`, `sources`).

## Design Principles Summary

1. **Graph-Driven**: Model software as dependency graphs for accurate analysis
2. **Scope-Aware**: License obligations depend on usage context
3. **Configuration-Driven**: Adapt to different build systems and legal interpretations
4. **Modular Rules**: Extensible compatibility checking through rule chains
5. **Default-Allow**: Minimize false positives with explicit conflict detection
6. **Bidirectional Checking**: Compatibility is directional (A→B may differ from B→A)

## Further Reading

- [Configuration Guide](configuration.md) - Detailed configuration options
- [Library API Reference](library-api.md) - Programmatic usage
