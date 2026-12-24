# Library API Reference

Liscopelens provides a Python API for programmatic license compatibility analysis. This reference covers all public functions with complete examples.

## Installation

```bash
pip install liscopelens
```

## Quick Start

```python
from liscopelens.api import check_compatibility, check_license_compatibility
from liscopelens.utils import GraphManager

# Check compatibility between two licenses
result = check_license_compatibility("MIT", "GPL-3.0")
print(result["compatibility"])  # 0 = UNCONDITIONAL_COMPATIBLE

# Analyze a project's license compatibility
license_map = {
    "//src/main.c": "GPL-3.0-only",
    "//lib/helper.c": "MIT",
    "//lib/utils.c": "Apache-2.0"
}

# Build a minimal dependency graph (A -> B means A depends on B)
graph = GraphManager()
graph.add_node(graph.create_vertex("//src/main.c", type="code"))
graph.add_node(graph.create_vertex("//lib/helper.c", type="code"))
graph.add_node(graph.create_vertex("//lib/utils.c", type="code"))
graph.add_edge(graph.create_edge("//src/main.c", "//lib/helper.c", label="deps"))
graph.add_edge(graph.create_edge("//src/main.c", "//lib/utils.c", label="deps"))

context, results = check_compatibility(license_map, graph)
```

---

## Core Functions

### check_compatibility()

Execute the full license compatibility analysis pipeline on a dependency graph.

**Signature:**
```python
def check_compatibility(
    license_map: Mapping[str, str],
    graph_input: GraphManager | str | dict[str, Any],
    *,
    config: Config | dict[str, Any] | str | None = None,
    file_shadow: dict[str, str] | str | None = None,
    license_shadow: dict[str, list[str]] | str | None = None,
    args: ParserInitArgs = None,
) -> tuple[GraphManager, dict[str, dict]]
```

**Parameters:**

| Parameter | Type | Description |
|-----------|------|-------------|
| `license_map` | `Mapping[str, str]` | Mapping from node labels to SPDX expressions |
| `graph_input` | `GraphManager \| str \| dict` | Dependency graph (object, JSON string, or dict) |
| `config` | `Config \| dict \| str \| None` | Configuration (see [Configuration Guide](configuration.md)) |
| `file_shadow` | `dict[str, str] \| str \| None` | Override license detection for specific files |
| `license_shadow` | `dict[str, list[str]] \| str \| None` | Ignore specific license conflicts |
| `args` | `ParserInitArgs` | Additional parser arguments |

**Returns:**
- `tuple[GraphManager, dict[str, dict]]`: The processed graph and conflict results

**Graph Input Formats (`graph_input`)**

`graph_input` can be any of:

- `GraphManager`: recommended for programmatic use.
- `str`: a path to a graph export created by `GraphManager.save(...)` (JSON/GML), or a JSON string of node-link data.
- `dict`: a NetworkX node-link payload (the same shape as `GraphManager.save(..., save_format="json")`).

Minimal `GraphManager` construction:

```python
from liscopelens.utils import GraphManager

g = GraphManager()
g.add_node(g.create_vertex("//a.c", type="code"))
g.add_node(g.create_vertex("//b.c", type="code"))
g.add_edge(g.create_edge("//a.c", "//b.c", label="deps"))
```

**Example:**
```python
from liscopelens.api import check_compatibility

# Basic usage
license_map = {
    "//src/main.c": "GPL-3.0-only",
    "//lib/helper.c": "MIT",
}
from liscopelens.utils import GraphManager

graph = GraphManager()
graph.add_node(graph.create_vertex("//src/main.c", type="code"))
graph.add_node(graph.create_vertex("//lib/helper.c", type="code"))
graph.add_edge(graph.create_edge("//src/main.c", "//lib/helper.c", label="deps"))

context, results = check_compatibility(license_map, graph)

# Check for conflicts
for conflict_id, detail in results.items():
    print(conflict_id, detail["conflicts"])
```

---

### Shadow Parameters

#### file_shadow

Override detected licenses for specific file patterns. Useful when scancode misdetects a license.

**Type:** `dict[str, str] | str | None`

**Format:** Maps file path patterns to SPDX license expressions.

```python
file_shadow = {
    "//kernel/*": "Apache-2.0",           # All files under kernel/
    "//specific/file.c": "MIT",           # Specific file
    "//third_party/lib/*.h": "BSD-3-Clause"  # Pattern matching
}

# graph: a GraphManager instance (see `check_compatibility()` example above)
context, results = check_compatibility(
    license_map,
    graph,
    file_shadow=file_shadow
)
```

**Use Cases:**
- Scancode misdetects a license
- File has a license not in scancode's database
- Override for specific known files

---

#### license_shadow

Ignore specific license incompatibilities. Useful when you have explicit permission or dual-licensing arrangements.

**Type:** `dict[str, list[str]] | str | None`

**Format:** Maps a license to a list of licenses whose conflicts should be ignored.

```python
license_shadow = {
    "GPL-3.0-only": ["MIT", "Apache-2.0"],  # Ignore GPL-3.0/MIT and GPL-3.0/Apache-2.0 conflicts
    "LGPL-2.1-only": ["proprietary"]        # Ignore LGPL-2.1/proprietary conflicts
}

# graph: a GraphManager instance (see `check_compatibility()` example above)
context, results = check_compatibility(
    license_map,
    graph,
    license_shadow=license_shadow
)
```

**Use Cases:**
- You have explicit permission from the copyright holder
- Dual-licensing allows the combination
- Known false positive in compatibility rules

**JSON String Format:**
```python
license_shadow = '{"GPL-3.0-only": ["MIT", "Apache-2.0"]}'
```

---

### check_license_compatibility()

Query the compatibility between two specific licenses.

**Signature:**
```python
def check_license_compatibility(
    license_a: str,
    license_b: str,
    scope: Scope | dict[str, list[str]] | str | None = None,
) -> dict[str, Any]
```

**Parameters:**

| Parameter | Type | Description |
|-----------|------|-------------|
| `license_a` | `str` | SPDX ID of the first license |
| `license_b` | `str` | SPDX ID of the second license |
| `scope` | `Scope \| dict \| str \| None` | Optional usage scope for conditional check |

**Returns:**
```python
{
    "status": "success" | "error",
    "license_a": str,
    "license_b": str,
    "compatibility": int,  # CompatibleType enum value
    "message": str,
    "scope": str | dict | None  # For conditional compatibility (often a Scope JSON string)
}
```

Tip: if `result["scope"]` is a string, parse it with `Scope.from_str(result["scope"])`.

**Example:**
```python
from liscopelens.api import check_license_compatibility

# Basic check
result = check_license_compatibility("MIT", "GPL-3.0-only")
print(result["compatibility"])  # 0 = UNCONDITIONAL_COMPATIBLE
print(result["message"])        # "License 'MIT' is unconditionally compatible with 'GPL-3.0-only'"

# Check with scope
result = check_license_compatibility(
    "LGPL-2.1-only",
    "proprietary",
    scope={"DYNAMIC_LINKING": []}
)
```

---

### query_license_compatibility()

Get detailed compatibility information from the knowledge base, including scope conditions.

**Signature:**
```python
def query_license_compatibility(
    license_a: str,
    license_b: str,
) -> dict[str, Any]
```

**Parameters:**

| Parameter | Type | Description |
|-----------|------|-------------|
| `license_a` | `str` | SPDX ID of the first license |
| `license_b` | `str` | SPDX ID of the second license |

**Returns:**
```python
{
    "status": "success" | "error",
    "license_a": str,
    "license_b": str,
    "compatibility_type": str,  # CompatibleType name
    "scope": Scope | None,      # Scope conditions
    "message": str
}
```

**Example:**
```python
from liscopelens.api import query_license_compatibility

result = query_license_compatibility("GPL-3.0-only", "Apache-2.0")
print(result["compatibility_type"])  # "CONDITIONAL_COMPATIBLE"
if result["scope"]:
    print(f"Compatible under: {result['scope']}")
```

---

### regenerate_knowledge_base()

Regenerate the license compatibility knowledge graphs.

**Signature:**
```python
def regenerate_knowledge_base(
    force: bool = True
) -> tuple[dict[str, Any], bool]
```

**Parameters:**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `force` | `bool` | `True` | Regenerate even if graphs exist |

**Returns:**
```python
(
    {
        "message": str,
        "properties_graph_nodes": int,
        "properties_graph_edges": int,
        "compatible_graph_nodes": int,
        "compatible_graph_edges": int
    },
    bool  # Success status
)
```

**Example:**
```python
from liscopelens.api import regenerate_knowledge_base

result, success = regenerate_knowledge_base()
if success:
    print(f"Regenerated with {result['compatible_graph_nodes']} licenses")
```

---

## ScanCode Helpers

If you want to build `license_map` from a real repository, `liscopelens.api` also exposes thin wrappers around the ScanCode CLI:

### detect_license()

Run ScanCode once on a file or directory and return a `{label: spdx_expression}` mapping.

```python
from liscopelens.api import detect_license

license_map = detect_license("/path/to/project")
print(next(iter(license_map.items())))  # ("//relative/path", "MIT")
```

### detect_license_chunked()

Split very large directories into smaller ScanCode invocations, then merge back into one map.

```python
from liscopelens.api import detect_license_chunked

license_map = detect_license_chunked(
    "/path/to/project",
    split_threshold=1024,
    chunk_file_count=128,
)
```

These helpers require `scancode` to be installed and available on `PATH`.

---

## License Management Functions

### add_structured_license()

Add or update a structured license in the system.

**Signature:**
```python
def add_structured_license(
    license_data: str | dict,
    spdx_id: str | None = None,
    override: bool = True,
    regenerate_kb: bool = False,
) -> dict[str, Any]
```

**Parameters:**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `license_data` | `str \| dict` | - | License data as JSON string or dict |
| `spdx_id` | `str \| None` | `None` | SPDX ID (can be in license_data) |
| `override` | `bool` | `True` | Allow overwriting existing licenses |
| `regenerate_kb` | `bool` | `False` | Regenerate knowledge base after adding |

**License Data Structure:**
```python
{
    "can": {
        "action_name": {
            "protect_scope": [],    # Scope where action is allowed
            "escape_scope": []      # Exceptions to the scope
        }
    },
    "cannot": { ... },
    "must": { ... },
    "special": { ... }  # Optional
}
```

**Example:**
```python
from liscopelens.api import add_structured_license

license_data = {
    "can": {
        "modify": {"protect_scope": [], "escape_scope": []},
        "distribute": {"protect_scope": [], "escape_scope": []}
    },
    "must": {
        "include_license": {"protect_scope": [], "escape_scope": []}
    },
    "cannot": {}
}

result = add_structured_license(
    license_data,
    spdx_id="My-Custom-License-1.0",
    regenerate_kb=True
)
print(result["status"])  # "success"
print(result["file_path"])  # Path where license was saved
```

---

### list_structured_licenses()

List all available structured licenses.

**Signature:**
```python
def list_structured_licenses(
    only_custom: bool = False,
    include_metadata: bool = False,
) -> list[str] | dict[str, Any]
```

**Parameters:**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `only_custom` | `bool` | `False` | Only return custom licenses |
| `include_metadata` | `bool` | `False` | Return dict with metadata |

**Example:**
```python
from liscopelens.api import list_structured_licenses

# Simple list
licenses = list_structured_licenses()
print(licenses[:5])  # ['0BSD', 'AAL', 'AFL-1.1', ...]

# With metadata
result = list_structured_licenses(include_metadata=True)
print(result["count"])  # 150
print(result["licenses"][:3])
```

---

### get_structured_license()

Get detailed structured data for a specific license.

**Signature:**
```python
def get_structured_license(
    spdx_id: str,
    format: str = "json",
) -> str | dict[str, Any]
```

**Parameters:**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `spdx_id` | `str` | - | SPDX ID of the license |
| `format` | `str` | `"json"` | Output format: `"json"` or `"dict"` |

**Example:**
```python
from liscopelens.api import get_structured_license
import json

# Get as JSON string
license_json = get_structured_license("MIT", format="json")
license_data = json.loads(license_json)
print(license_data["can"].keys())

# Get as dict
result = get_structured_license("MIT", format="dict")
print(result["status"])  # "success"
print(result["data"]["must"])  # Required obligations
```

---

## Data Types

### Config

Configuration object for controlling propagation behavior.

```python
from liscopelens.utils.structure import Config

config = Config(
    blacklist=["GPL-3.0-only"],
    license_isolations=["EXECUTABLE"],
    permissive_spreads=["COMPILE", "STATIC_LINKING"],
    literal_mapping={"code": "COMPILE"},
    edge_literal_mapping={"depends_on": "DEPENDENCY"},
    edge_isolations=["RUNTIME_DEPENDENCY"],
    edge_permissive_spreads=["INCLUDE"],
    default_edge_behavior="inherit"
)
```

See [Configuration Guide](configuration.md) for details.

---

### CompatibleType

Enum for compatibility results.

```python
from liscopelens.constants import CompatibleType

CompatibleType.UNCONDITIONAL_COMPATIBLE  # 0
CompatibleType.CONDITIONAL_COMPATIBLE    # 1
CompatibleType.PARTIAL_INCOMPATIBLE      # 2
CompatibleType.INCOMPATIBLE              # 3
CompatibleType.UNKNOWN                   # 4
```

---

### DualLicense

Represents complex license combinations (AND/OR).

```python
from liscopelens.utils.structure import DualLicense, DualUnit

# Create from list
licenses = DualLicense.from_list([
    [DualUnit("MIT"), DualUnit("GPL-3.0-only")],  # MIT AND GPL-3.0
])

# Parse SPDX expression
from liscopelens.utils.structure import SPDXParser
parser = SPDXParser()
licenses = parser("MIT AND (GPL-3.0-only OR Apache-2.0)")

# Convert to SPDX expression
print(licenses.to_spdx_expression())  # "MIT AND (Apache-2.0 OR GPL-3.0-only)"
```

---

## Error Handling

All API functions return structured results with status information:

```python
result = check_license_compatibility("INVALID", "MIT")
if result["status"] == "error":
    print(result["message"])  # "License 'INVALID' does not exist..."
```

**Common Error Patterns:**

| Error | Cause | Solution |
|-------|-------|----------|
| License not found | Invalid SPDX ID | Check spelling, use `list_structured_licenses()` |
| Invalid JSON | Malformed JSON string | Validate JSON format |
| Invalid config | Missing required fields | Check config structure |

---

## Complete Example

```python
from liscopelens.api import (
    check_compatibility,
    check_license_compatibility,
    list_structured_licenses
)
from liscopelens.utils import load_config
from liscopelens.utils import GraphManager

# 1. Check available licenses
licenses = list_structured_licenses()
print(f"Available licenses: {len(licenses)}")

# 2. Quick compatibility check
result = check_license_compatibility("MIT", "Apache-2.0")
print(f"MIT + Apache-2.0: {result['message']}")

# 3. Full project analysis
license_map = {
    "//src/main.c": "GPL-3.0-only",
    "//lib/utils.c": "MIT",
    "//lib/crypto.c": "OpenSSL"
}

graph = GraphManager()
graph.add_node(graph.create_vertex("//src/main.c", type="code"))
graph.add_node(graph.create_vertex("//lib/utils.c", type="code"))
graph.add_node(graph.create_vertex("//lib/crypto.c", type="code"))
graph.add_edge(graph.create_edge("//src/main.c", "//lib/utils.c", label="deps"))
graph.add_edge(graph.create_edge("//src/main.c", "//lib/crypto.c", label="deps"))

# With custom config and shadow rules
config = load_config()
file_shadow = {"//lib/crypto.c": "Apache-2.0"}  # Override OpenSSL detection
license_shadow = {"GPL-3.0-only": ["OpenSSL"]}  # Ignore known exception

context, results = check_compatibility(
    license_map,
    graph,
    config=config,
    file_shadow=file_shadow,
    license_shadow=license_shadow
)

print(f"Analysis complete. Conflict groups: {len(results)}")
```

---

## Further Reading

- [Design Philosophy](design.md) - Understanding the analysis model
- [Configuration Guide](configuration.md) - All configuration options
