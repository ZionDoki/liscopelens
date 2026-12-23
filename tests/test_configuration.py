import unittest
from unittest.mock import patch

from liscopelens.app import cli
from liscopelens.parser.clang.entry import CParserEntry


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
