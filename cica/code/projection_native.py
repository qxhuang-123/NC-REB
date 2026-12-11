"""Exact finite-menu search by connected spatial certificate and access components."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import platform
import sys
from time import perf_counter

from projection_data import ACCESS, ROOT, SHA, inputs

import numpy as np
from certifier import Certifier
from oracle import LocalOracle
from projection_screen import ProjectionScreen


class SearchLimit(Exception):
    pass


def keep_cheapest(frontier, state, cost, plan):
    incumbent = frontier.get(state)
    if incumbent is None or cost < incumbent[0]:
        frontier[state] = cost, plan


def useful_menus(requirements, site_rows, original_count):
    for site, rows in site_rows.items():
        need = max(requirements[index].half for index in rows)
        menu = ((1, 5), (2, 8)) if site < original_count else ((2, 13), (4, 23))
        yield site, menu if need > menu[0][0] else menu[:1]


def components(requirements, groups, quota, original_count):
    site_rows = defaultdict(set)
    for index, requirement in enumerate(requirements):
        for site in requirement.row.original | requirement.row.new:
            site_rows[site].add(index)

    menus = dict(useful_menus(requirements, site_rows, original_count))
    maximum = Counter()
    for site, menu in menus.items():
        maximum[int(groups[site])] += menu[-1][0]
    site_blocks, block_rows, block_limit = {}, defaultdict(set), {}
    for site, rows in site_rows.items():
        group = int(groups[site])
        limit = int(quota[group]) // 2
        block = (group, -1) if maximum[group] > limit else (group, site)
        site_blocks[site] = block
        block_rows[block].update(rows)
        block_limit[block] = limit

    unassigned = set(range(len(requirements)))
    while unassigned:
        queue = [min(unassigned)]
        unassigned.remove(queue[0])
        by_block = defaultdict(set)
        for index in queue:
            row = requirements[index].row
            for site in sorted(row.original | row.new):
                block = site_blocks[site]
                if block not in by_block:
                    neighbors = sorted(block_rows[block] & unassigned)
                    queue.extend(neighbors)
                    unassigned.difference_update(neighbors)
                by_block[block].add(site)
        yield queue, by_block, site_rows, block_limit, menus


def block_order(by_block, site_rows, coordinates):
    remaining = {
        block: {coordinates[row] for site in sites for row in site_rows[site]}
        for block, sites in by_block.items()
    }
    counts = Counter(row for footprint in remaining.values() for row in footprint)
    active = set()
    while remaining:
        block = min(remaining, key=lambda key: (
            sum(counts[row] > 1 and row not in active for row in remaining[key])
            - sum(counts[row] == 1 and row in active for row in remaining[key]), key))
        footprint = remaining.pop(block)
        active.update(footprint)
        counts.subtract(footprint)
        retired = {row for row in footprint if counts[row] == 0}
        active.difference_update(retired)
        yield block, retired


class ComponentSearch:
    def __init__(self, original_count, state_limit, deadline, stats):
        self.original_count = original_count
        self.state_limit = state_limit
        self.deadline = deadline
        self.stats = stats

    def check(self, size):
        self.stats['largest_frontier'] = max(size, self.stats['largest_frontier'])
        if size > self.state_limit or perf_counter() >= self.deadline:
            raise SearchLimit

    def group_frontier(self, sites, site_rows, coordinates, demand, quota, menus):
        by_use = {(0, (0,) * len(demand)): (0, ())}
        for site in sorted(sites):
            rows = [coordinates[row] for row in site_rows[site]]
            updated = by_use.copy()
            for index, ((used, coverage), (cost, plan)) in enumerate(by_use.items()):
                if index % 1024 == 0:
                    self.check(len(updated))
                for capacity, price in menus[site]:
                    if used + capacity > quota:
                        continue
                    reached = list(coverage)
                    for row in rows:
                        reached[row] = min(demand[row], reached[row] + capacity)
                    if tuple(reached) != coverage:
                        keep_cheapest(updated, (used + capacity, tuple(reached)), cost + price,
                                      plan + ((site, 2 * capacity),))
            self.check(len(updated))
            by_use = updated

        frontier = {}
        for (_, coverage), (cost, plan) in by_use.items():
            keep_cheapest(frontier, coverage, cost, plan)
        return frontier

    def solve(self, requirements, groups, quota):
        price, investments = 0, []
        sizes = []
        for rows, by_block, site_rows, block_limit, menus in components(
                requirements, groups, quota, self.original_count):
            sizes.append((len(rows), sum(map(len, by_block.values()))))
            demand = tuple(requirements[index].half for index in rows)
            coordinates = {index: position for position, index in enumerate(rows)}
            combined = {(0,) * len(rows): (0, ())}
            for block, retired in block_order(by_block, site_rows, coordinates):
                local = self.group_frontier(by_block[block], site_rows, coordinates, demand, block_limit[block], menus)
                updated = {}
                for coverage, (cost, plan) in combined.items():
                    self.check(len(updated))
                    for index, (addition, (fee, extra)) in enumerate(local.items()):
                        if index % 1024 == 0:
                            self.check(len(updated))
                        reached = tuple(min(cap, left + right) for cap, left, right in zip(demand, coverage, addition))
                        if any(reached[row] < demand[row] for row in retired):
                            continue
                        previous = updated.get(reached)
                        if previous is None or cost + fee < previous[0]:
                            updated[reached] = cost + fee, plan + extra
                self.check(len(updated))
                combined = updated
            if demand not in combined:
                return None, None, sizes
            cost, plan = combined[demand]
            price += cost
            investments.extend(plan)
        return price, investments, sizes
