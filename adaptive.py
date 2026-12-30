"""Deterministic, causal width control. No prompt IDs, timings or benchmark labels."""


class Adaptive:
    def __init__(self):
        # A weak prior keeps short requests exploratory.
        self.hits, self.trials = 1.0, 3.0
        self.misses = 0
        self.previous = 0

    def choose(self, left):
        if type(left) is not int or left < 1:
            raise ValueError("Invalid remaining token count")
        if left == 1 or self.misses >= 3:
            return 1, min(3, left)
        rate = self.hits / self.trials
        if rate >= 0.67 or self.previous >= 4:
            width = 8
        elif rate >= 0.36 or self.previous >= 2:
            width = 4
        else:
            width = 2
        return min(width, 8 if left > 4 else 4 if left > 2 else 2), 1

    def observe(self, width, committed):
        if width == 1:
            if not 1 <= committed <= 3:
                raise ValueError("Invalid scalar burst")
            self.misses = self.previous = 0
            return
        if width not in (2, 4, 8) or not 1 <= committed <= width:
            raise ValueError("Invalid commit")
        # Only the first incorrect token was actually tested on the accepted prefix.
        # A full block includes one model prediction with no draft to compare.
        self.hits = 0.65 * self.hits + committed - 1
        self.trials = 0.65 * self.trials + min(committed, width - 1)
        self.misses = self.misses + 1 if committed == 1 else 0
        self.previous = committed if committed == width else 0


class LiveWidth:
    """Short answers. Stay exploratory, then back off for one step on persistent misses."""

    def __init__(self):
        self.rate = 0.5
        self.cold = 0
        self.hot = False

    def choose(self, left):
        if left <= 0:
            raise ValueError("Invalid remaining token count")
        if left == 1 or self.cold >= 4:
            return 1
        width = 8 if self.hot or self.rate >= 0.74 else 4 if self.rate >= 0.19 else 2
        return min(width, 8 if left > 4 else 4 if left > 2 else 2)

    def observe(self, width, count):
        if width not in (1, 2, 4, 8) or not 1 <= count <= width:
            raise ValueError("Invalid live commit")
        if width == 1:
            self.cold = 0
            self.hot = False
            return
        fraction = (count - 1) / min(count, width - 1)
        self.rate = 0.60 * self.rate + 0.40 * fraction
        self.cold = self.cold + 1 if count == 1 else 0
        self.hot = count == width and width >= 4
