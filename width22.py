"""Causal greedy verification widths and a fallback for previously unseen tokens."""

# Rebuild from v2.0 development data with test_width22.py. Numeric order is for review.
DEFAULT = 279
PRIOR = {
    0: 5692,
    4: 11089,
    12: 1565,
    13: 5692,
    15: 15,
    16: 13,
    17: 13,
    18: 3613,
    19: 7424,
    20: 296,
    22: 44922,
    25: 2303,
    32: 3070,
    43: 488,
    47: 284,
    59: 1318,
    63: 11397,
    76: 92,
    90: 76,
    92: 284,
    220: 16,
    256: 481,
    264: 22756,
    279: 13027,
    284: 220,
    311: 1477,
    320: 43,
    334: 323,
    340: 13874,
    362: 3745,
    374: 1447,
    382: 4416,
    387: 3931,
    400: 220,
    429: 3070,
    432: 1447,
    444: 284,
    467: 340,
    481: 220,
    488: 220,
    498: 646,
    510: 12,
    525: 2661,
    532: 14085,
    553: 3019,
    576: 1140,
    582: 990,
    594: 264,
    624: 12,
    646: 990,
    653: 432,
    700: 1246,
    714: 807,
    785: 4024,
    817: 2150,
    1019: 12,
    1075: 1447,
    1124: 15136,
    1140: 1565,
    1171: 13874,
    1184: 311,
    1205: 525,
    1246: 1657,
    1249: 1477,
    1318: 90,
    1366: 311,
    1372: 315,
    1378: 17639,
    1410: 387,
    1414: 421,
    1438: 1495,
    1447: 73594,
    1462: 92,
    1483: 369,
    1576: 315,
    1616: 311,
    1654: 525,
    1817: 1965,
    2038: 1447,
    2083: 1030,
    2176: 3039,
    2303: 12,
    2326: 14185,
    2379: 3070,
    2494: 1075,
    2546: 13874,
    2610: 23108,
    2661: 1447,
    2790: 1372,
    2833: 315,
    2889: 54236,
    3003: 16227,
    3019: 553,
    3039: 311,
    3070: 15,
    3110: 1447,
    3229: 1447,
    3267: 32333,
    3363: 498,
    3417: 35702,
    3988: 1125,
    4024: 3349,
    4227: 1526,
    4416: 11,
    5692: 594,
    5929: 13874,
    8420: 594,
    10061: 594,
    11248: 14085,
    12669: 198,
    13060: 498,
    13874: 19324,
    14085: 198,
    14319: 29208,
    14374: 14822,
    14806: 1447,
    14822: 14319,
    15136: 220,
    19324: 14374,
    22043: 510,
    23473: 11,
    29208: 1447,
    29985: 1447,
    35702: 1318,
    37018: 35702,
    39814: 0,
    73594: 12669,
    95456: 0,
}


def propose(token):
    """Return seven candidates for a zero-overlap dispatch, never committed output."""
    draft = []
    for _ in range(7):
        token = PRIOR.get(token, DEFAULT)
        draft.append(token)
    return draft


class Width22:
    """A full block earns one wide attempt. Partial commits return to four."""

    __slots__ = ("_width",)

    def __init__(self):
        self._width = 4

    def choose(self, left):
        """Use the generation budget, which may exceed the distance to the next stop."""
        if type(left) is not int or left <= 0:
            raise ValueError("Expected a positive integer token budget")
        if left <= 2:
            return left
        return 4 if left <= 4 else self._width

    def observe(self, width, committed, overlap):
        """Accept early termination, including a one-token correction or stop."""
        if (
            type(width) is not int
            or width not in (1, 2, 4, 8)
            or type(committed) is not int
            or not 1 <= committed <= width
            or type(overlap) is not int
            or not 0 <= overlap <= 24
            or (width == 1 and overlap)
        ):
            raise ValueError("Invalid verification result")
        self._width = 8 if width >= 4 and committed == width else 4
