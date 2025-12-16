# from liscopelens import detect_license, check_compatibility

# print("Testing liscopelens imports...")
# detect_license("./")
# context, results = check_compatibility({}, "./graph.json", args="")
# print(f"Compatibility check completed. Results: {len(results)} conflict groups found.")

import itertools
from typing import Optional
from liscopelens.utils.structure import DualLicense, DualUnit, SPDXParser


def is_conflict_happened(
    dual_lic: Optional[DualLicense], conflicts: set[frozenset[str]]
) -> bool:
    """
    Check if the conflict happened in the dual license

    Any license group in the dual license that does not contain the conflict license will return False.

    Args:
        - dual_lic (DualLicense): The dual license
        - conflicts (set[frozenset[str]]): The conflict licenses

    Returns:
        bool: If the conflict happened
    """

    if not dual_lic:
        return False

    for group in dual_lic:
        if not any(
            lic in [du.unit_spdx for du in group] for lic in itertools.chain(*conflicts)
        ):
            return False

    return True


print(is_conflict_happened(
    SPDXParser()("Apache-2.0 OR GPL-2.0-only"),
    {frozenset({"GPL-2.0-only", "Apache-2.0"})},
))
