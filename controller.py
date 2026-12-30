"""Causal width selection for suffix verification."""


class Controller:
    """Probe at width four, and use width eight when a copy is likely to persist."""

    __slots__ = ("_copied", "_width")

    def __init__(self):
        self._copied = False
        self._width = 4

    def choose(self, left):
        """Return the next graph width given the generation budget still available."""
        if type(left) is not int or left <= 0:
            raise ValueError("Expected a positive integer token budget")
        if left <= 2:
            return left
        return 4 if left <= 4 else self._width

    def observe(self, width, committed, overlap):
        """Record a completed dispatch. A partial commit includes its correction token."""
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

        if committed > 1:
            self._copied = True
        # A miss on a single-token suffix may lead into the first repeated span.
        # After the first successful copy, require a full block to stay wide.
        probe = not self._copied and overlap == 1
        self._width = 8 if probe or (width >= 4 and committed == width) else 4
