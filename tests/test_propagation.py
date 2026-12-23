import unittest
from unittest.mock import patch

from liscopelens.parser.propagate import BasePropagateParser
from liscopelens.utils import Config, SPDXParser


class EdgePolicyTests(unittest.TestCase):
    def setUp(self):
        config = Config(
            edge_literal_mapping={"depends_on": "DEPENDENCY", "include": "INCLUDE"},
            edge_isolations=["DEPENDENCY"],
            edge_permissive_spreads=["INCLUDE"],
        )
        with patch("liscopelens.parser.propagate.Checker") as checker:
            checker.return_value.is_license_exist.return_value = True
            checker.return_value.is_copyleft.return_value = False
            self.parser = BasePropagateParser(None, config)

    def test_kind_can_block_propagation(self):
        edge = {"kind": "depends_on"}
        self.assertFalse(self.parser.should_propagate_through_edge(edge, "COMPILE"))

    def test_kind_applies_spread_policy(self):
        licenses = SPDXParser()("MIT")
        result = self.parser.apply_edge_propagation_rules(
            licenses, {"kind": "include"}, "STATIC_LINKING"
        )
        self.assertEqual(result, licenses.add_condition("STATIC_LINKING"))

    def test_type_and_label_keep_precedence(self):
        for edge in (
            {"type": "include", "label": "depends_on", "kind": "depends_on"},
            {"label": "include", "kind": "depends_on"},
        ):
            with self.subTest(edge=edge):
                self.assertTrue(self.parser.should_propagate_through_edge(edge, "COMPILE"))

    def test_unmapped_edges_follow_block_policy(self):
        self.parser.config.default_edge_behavior = "block"
        for edge in ({}, {"kind": "other"}, {"type": "other", "kind": "include"}):
            with self.subTest(edge=edge):
                self.assertFalse(self.parser.should_propagate_through_edge(edge, "COMPILE"))
