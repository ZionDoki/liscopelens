import unittest
from unittest.mock import patch

from liscopelens.app import cli
from liscopelens.parser.clang.entry import CParserEntry
from liscopelens.utils import load_config


class CliConfigurationTests(unittest.TestCase):
    def test_config_position(self):
        scan = ["clang", "--gn-file", "gn.json", "--scancode-file", "scan.json"]
        cases = [
            (scan, ()),
            (["--config", "hvigor", *scan], ("hvigor",)),
            ([*scan, "-c", "custom.toml"], ("custom.toml",)),
        ]
        for arguments, expected in cases:
            with (
                self.subTest(arguments=arguments),
                patch("sys.argv", ["liscopelens", ".", *arguments]),
                patch("liscopelens.app.Console"),
                patch("liscopelens.app.load_config") as load,
                patch.object(CParserEntry, "parse"),
            ):
                cli()
                load.assert_called_once_with(*expected)


class EdgeConfigurationTests(unittest.TestCase):
    def test_builtin_edge_policy(self):
        config = load_config("edge_example")
        self.assertEqual(config.edge_isolations, ["RUNTIME_DEPENDENCY"])
        self.assertEqual(config.edge_permissive_spreads, ["INCLUDE", "LINKING"])
        self.assertEqual(config.default_edge_behavior, "inherit")
        self.assertNotIn("default_edge_behavior", config.edge_literal_mapping)
        self.assertEqual(config.edge_literal2enum("runtime_depends"), "RUNTIME_DEPENDENCY")
