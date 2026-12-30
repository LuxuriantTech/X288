"""Original English requests. The task key is never passed to the generator."""


def coding(values=(3, 7, 12)):
    for k in values:
        prices = [k, k + 4, 2 * k, k - 1]
        xs = [k, k + 2, k, k - 2]
        examples = [
            (f"prices = {prices}\nprint(sum(p for p in prices if p >= {k + 1}))", 3 * k + 4),
            (f"queue = {xs}\nqueue.pop(1)\nprint(queue[-1])", k - 2),
            (f"units = {k}\nprint((units + 3) // 4)", (k + 3) // 4),
            (f"data = {xs}\nprint(len(set(data)))", 3),
            (f"rows = [[1, {k}], [3, {k + 2}]]\nprint(sum(r[1] for r in rows))", 2 * k + 2),
            (f"field = 'sensor-{k:03}'\nprint(int(field.split('-')[1]) + 1)", k + 1),
            (f"items = list(range({k + 5}))\nprint(len(items[1::2]))", (k + 5) // 2),
            (
                f"counter = {{'red': {k}, 'blue': 2}}\nprint(counter.get('green', 0) + counter['red'])",
                k,
            ),
            (f"values = {prices}\nprint(max(values) - min(values))", max(prices) - min(prices)),
            (f"n = {k}\nfor i in range(3):\n    n = 2*n + 1\nprint(n)", 8 * k + 7),
            (f"mask = {k}\nprint(mask & 5)", k & 5),
            (f"events = ['ok', 'fail'] * {k}\nprint(events.count('fail'))", k),
            (f"a = [{k}]\nb = a\nb.append(10)\nprint(sum(a))", k + 10),
            (f"left = {xs}\nright = [1, 2]\nprint(sum(a*b for a,b in zip(left,right)))", 3 * k + 4),
            (
                f"qty = {k}\ndef quote(x, fee=3):\n    return x*5 + fee\nprint(quote(qty, 2))",
                k * 5 + 2,
            ),
            (f"parts = 'a,b,,c'.split(',')\nprint(len(parts) * {k})", 4 * k),
            (f"pairs = [(1, {k}), (2, 4)]\nprint(dict(pairs)[1] + 4)", k + 4),
            (f"duration = {k} * 60 + 35\nprint(divmod(duration, 60)[0])", k),
            (f"samples = {prices}\nprint(sorted(samples)[1])", sorted(prices)[1]),
            (f"last = {k}\nprint(sum(range(1, last + 1)))", k * (k + 1) // 2),
        ]
        for code, answer in examples:
            yield (
                "What integer does this Python 3 snippet print? Return that integer alone.\n\n"
                + code,
                str(answer),
            )
    for (
        prompt
    ) in """A Python function has a list as a default argument. Show a safe two-line replacement.
Write a SQL query that counts active orders per customer and hides groups below five.
Why does my browser send an OPTIONS request before a cross-origin JSON POST?
Show a JavaScript one-liner that removes duplicate strings and preserves their order.
My CSV starts with a byte order mark. How should I open it in Python?
Write a small pytest assertion for a total of 19.99 when rounding error is possible.
What does the Python expression items[:] copy when items contains nested lists?
Explain the difference between HTTP 409 and HTTP 422 using one checkout example.
Suggest an index for SELECT id FROM messages WHERE room_id = ? ORDER BY created_at DESC LIMIT 10.
Write a TypeScript type for a job that is either pending or completed with a URL.
In one sentence, explain why a React list key should be stable.
What command shows files in a Git commit without printing the patch?
Write a CSS grid rule for columns that are at least 220 pixels wide.
How can I parse a YYYY-MM-DD string into a date using Python's standard library?
Show one way to add timeouts to a Python requests call.
Why does adding an item during a loop over the same list sometimes cause an endless loop?
Turn the string 'red|blue|red' into a count per color with Python.
Write an SQL expression that substitutes zero for a missing quantity.
What does a 304 response mean to an HTTP cache?
Suggest a minimal test for a function that converts seconds to full minutes.""".splitlines():
        yield prompt, None


def math(values=(3, 6, 9, 13)):
    for n in values:
        qs = [
            (
                f"A warehouse sends out {n} cartons of 24 mugs. Five mugs break. How many arrive intact?",
                n * 24 - 5,
            ),
            (f"My train travels {n * 60} km in {n} hours. What is its average speed in km/h?", 60),
            (
                f"Two colleagues split a bill of {2 * (n + 17)} euros equally. How much does each pay?",
                n + 17,
            ),
            (
                f"A file contains {n * 4 + 1} records. Each page holds four. How many pages do I need?",
                n + 1,
            ),
            (
                f"A shop offers a 20 percent discount on a {5 * (n + 7)} euro jacket. What is the sale price in euros?",
                4 * (n + 7),
            ),
            (
                f"My garden is {n + 5} metres long and {n} metres wide. What is its perimeter in metres?",
                4 * n + 10,
            ),
            (
                f"I drove {n * 8} miles before lunch and {n * 3} after. How many miles am I short of {n * 12 + 4}?",
                n + 4,
            ),
            (
                f"A recipe uses 3 eggs for 8 servings. How many eggs for {8 * n} servings at the same ratio?",
                3 * n,
            ),
            (
                f"An event starts at 09:15 and runs for {n} hours and 20 minutes. What is the duration in minutes?",
                60 * n + 20,
            ),
            (
                f"Three packages weigh {n + 2}, {n + 9} and {n + 1} kg. What is their mean weight in kg?",
                n + 4,
            ),
            (
                f"We have {n + 7} seats per row and {n + 1} rows. Eight seats are reserved. How many are available?",
                (n + 7) * (n + 1) - 8,
            ),
            (f"If 4x + 7 = {4 * n + 7}, what is x?", n),
            (
                f"A shop sells {n} notebooks for 4 euros each and two pens for 3 euros each. What is the total?",
                4 * n + 6,
            ),
            (f"Find the median of {n + 2}, {n + 9}, {n - 1}, {n + 4}, {n + 1}.", n + 2),
            (
                f"A box holds {n * 7 + 3} screws. How many remain after filling bags of seven as far as possible?",
                3,
            ),
            (
                f"I downloaded {n * 15} megabytes at 5 megabytes per second. How many seconds did that take?",
                3 * n,
            ),
            (f"How many whole 25 cm strips can I cut from {n} metres of ribbon?", n * 4),
            (
                f"Two teams merged. Each had {n + 11} people and they shared three members. How many distinct people are there?",
                2 * n + 19,
            ),
            (
                f"A cafe has {n + 5} tables. Each table needs 4 chairs. We own {2 * n + 3} chairs. How many more are required?",
                2 * n + 17,
            ),
            (f"How many minutes pass between 08:{n:02d} and 10:30 on the same day?", 150 - n),
        ]
        for question, answer in qs:
            yield question + " Reply with the integer alone.", str(answer)


def conversation():
    from pathlib import Path

    lines = Path(__file__).with_name("conversation.txt").read_text(encoding="utf-8").splitlines()
    for line in lines:
        if line.strip():
            yield line, None


def cases():
    rows = []
    for category, gen in [("Coding", coding), ("Math", math), ("Conversation", conversation)]:
        batch = list(gen())
        if len(batch) != 80:
            raise ValueError(f"{category} has {len(batch)} requests")
        for i, (prompt, key) in enumerate(batch):
            rows.append(
                dict(
                    category=category,
                    id=f"{category[0:2]}-{i:02d}" if category != "Conversation" else f"Ch-{i:02d}",
                    prompt=prompt,
                    expected=key,
                )
            )
    if len(set(r["prompt"] for r in rows)) != len(rows):
        raise ValueError("Repeated request")
    return rows


def transfer():
    """New values in the same 40 template families. This tests transfer within a family."""
    fresh = []
    for category, gen in [("Coding", coding), ("Math", math)]:
        for i, (prompt, key) in enumerate(gen((5, 11))):
            if key is not None:
                fresh.append(
                    dict(
                        category=category, id=f"T{category[0]}-{i:02d}", prompt=prompt, expected=key
                    )
                )
    if len(fresh) != 80 or len(set(v["prompt"] for v in cases() + fresh)) != 320:
        raise ValueError("Check transfer set")
    return fresh


def instruction_cases():
    rows = []
    for category, gen in [("Coding", coding), ("Math", math)]:
        for i, (prompt, key) in enumerate(gen((8, 14))):
            if key is not None:
                rows.append(
                    dict(
                        category=category, id=f"I{category[0]}-{i:02d}", prompt=prompt, expected=key
                    )
                )
    if len(rows) != 80 or len(set(v["prompt"] for v in cases() + transfer() + rows)) != 400:
        raise ValueError("Check instruction set")
    return rows
