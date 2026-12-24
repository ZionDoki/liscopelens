import unittest
from unittest.mock import patch

from liscopelens.constants import CompatibleType
from liscopelens.parser.compatible import BaseCompatiblityParser
from liscopelens.utils import Config, DualLicense, DualUnit, GraphManager, Scope


class CompatibilityScopeTests(unittest.TestCase):
    def check_scopes(self, node_type):
        config = Config(literal_mapping={"shared_library": "DYNAMIC_LINKING"})
        licenses = DualLicense.from_list(
            [[DualUnit("LGPL-2.1-only"), DualUnit("Apache-2.0", "COMPILE")]]
        )
        graph = GraphManager()
        graph.add_node(graph.create_vertex("//lib", type=node_type, before_check=licenses))

        with patch("liscopelens.parser.compatible.Checker") as checker:
            check = checker.return_value.check_compatibility
            check.return_value = CompatibleType.UNCONDITIONAL_COMPATIBLE
            BaseCompatiblityParser(None, config)(graph)

        # License groups are unordered. Index checks by their source license.
        return {call.args[0]: call.kwargs["scope"] for call in check.call_args_list}

    def test_node_type_supplies_only_missing_scopes(self):
        scopes = self.check_scopes("shared_library")
        self.assertEqual(scopes["LGPL-2.1-only"], Scope({"DYNAMIC_LINKING": set()}))
        self.assertEqual(scopes["Apache-2.0"], Scope({"COMPILE": set()}))

    def test_unmapped_node_leaves_missing_scope_unset(self):
        scopes = self.check_scopes("unknown")
        self.assertIsNone(scopes["LGPL-2.1-only"])
        self.assertEqual(scopes["Apache-2.0"], Scope({"COMPILE": set()}))
