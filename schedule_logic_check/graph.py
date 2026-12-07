"""Small graph helpers: loops and redundant finish-to-start links."""

from typing import Dict, List, Optional, Set

from .model import Link


def adjacency(ids: List[str], links: List[Link], only_type: Optional[str] = None) -> Dict[str, List[str]]:
    adj: Dict[str, List[str]] = {task_id: [] for task_id in ids}
    for link in links:
        if only_type is None or link.type == only_type:
            adj[link.pred].append(link.succ)
    return adj


def reach(start: str, adj: Dict[str, List[str]]) -> Set[str]:
    seen: Set[str] = set()
    stack = list(adj[start])
    while stack:
        node = stack.pop()
        if node not in seen:
            seen.add(node)
            stack.extend(adj[node])
    return seen


def shortest_path(start: str, goal: str, adj: Dict[str, List[str]], skip_edge: bool) -> Optional[List[str]]:
    """Breadth-first path from start to goal; with skip_edge the direct start->goal edge is ignored."""
    parent: Dict[str, str] = {}
    queue = [start]
    seen = {start}
    index = 0
    while index < len(queue):
        node = queue[index]
        index += 1
        for nxt in adj[node]:
            if skip_edge and node == start and nxt == goal:
                continue
            if nxt in seen:
                continue
            seen.add(nxt)
            parent[nxt] = node
            if nxt == goal:
                path = [goal]
                while path[-1] != start:
                    path.append(parent[path[-1]])
                return path[::-1]
            queue.append(nxt)
    return None


def loops(ids: List[str], links: List[Link]) -> List[List[str]]:
    """Each group of tasks that can reach one another (size 2 or more), in file order."""
    adj = adjacency(ids, links)
    reached = {task_id: reach(task_id, adj) for task_id in ids}
    done: Set[str] = set()
    groups: List[List[str]] = []
    for task_id in ids:
        if task_id in done:
            continue
        group = [other for other in ids if other == task_id or (other in reached[task_id] and task_id in reached[other])]
        done.update(group)
        if len(group) > 1:
            groups.append(group)
    return groups


def loop_example(group: List[str], links: List[Link]) -> List[str]:
    """One shortest cycle through the first member of the group, as a list that repeats the first id at the end."""
    members = set(group)
    adj = adjacency(group, [link for link in links if link.pred in members and link.succ in members])
    first = group[0]
    best: Optional[List[str]] = None
    for nxt in adj[first]:
        path = shortest_path(nxt, first, adj, False)
        if path is not None and (best is None or len(path) + 1 < len(best)):
            best = [first] + path
    return best if best is not None else group + [first]


def redundant_links(ids: List[str], links: List[Link]) -> List[List[str]]:
    """Each FS link A->C that also has an FS-only path A->...->C of two or more links; returns that path."""
    fs_adj = adjacency(ids, links, "FS")
    found: List[List[str]] = []
    for link in links:
        if link.type == "FS":
            path = shortest_path(link.pred, link.succ, fs_adj, True)
            if path is not None:
                found.append(path)
    return found
