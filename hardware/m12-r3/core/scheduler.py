"""Finite-state check of the abstract scheduler. No datapath or RTL is parsed."""
from collections import deque


def check(ok, claim):
    if not ok:
        raise RuntimeError("scheduler invariant failed: " + claim)


# Four stage IDs (oldest first), queue length, reservations, head, tail.
EMPTY = -1
START = ((EMPTY,)*4, 0, 0, 0, 0)


def edge(state, request, sink):
    stages, queued, reserved, head, tail = state
    take = request != EMPTY and request not in stages[1:] and reserved < 6
    commit = stages[0] != EMPTY
    consume = sink and queued > 0
    check(not commit or queued < 6, "space for every commit")
    check(not commit or not queued or tail != head, "held head cannot be overwritten")
    return (stages[1:] + (request if take else EMPTY,),
            queued + commit - consume, reserved + take - consume,
            (head + consume) % 6, (tail + commit) % 6)


def explore():
    """Enumerate all choices of bubble or context, and all sink choices."""
    todo = deque([START])
    seen = {START}
    drain_max = 0
    while todo:
        state = todo.popleft()
        stages, queued, reserved, head, tail = state
        active = [tag for tag in stages if tag != EMPTY]
        check(len(set(active)) == len(active), "no repeated in-flight context")
        check(0 <= queued <= reserved <= 6, "bounded occupancy")
        check(len(active)+queued == reserved, "conservation of reservations")
        check((head+queued) % 6 == tail, "ring layout")
        for request in range(EMPTY, 4):
            for sink in (False, True):
                nxt = edge(state, request, sink)
                if nxt not in seen:
                    seen.add(nxt)
                    todo.append(nxt)
        # Reset always returns to START. Check progress when the sink resumes
        # and no new work is offered, without assuming eventual ready otherwise.
        drain = 0
        while state[2]:
            state = edge(state, EMPTY, True)
            drain += 1
            check(drain <= 10, "bounded drain")
        drain_max = max(drain_max, drain)
    return {"reachable_states": len(seen), "nonreset_edges": 10*len(seen),
            "max_drain_cycles": drain_max}
