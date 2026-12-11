"""Frozen four-city inputs; identical model construction, no optimizer imports."""

from hashlib import sha256
import json

from projection_data import ROOT, FROZEN
import numpy as np
from scipy.spatial import cKDTree


CITIES = ('shenzhen', 'beijing', 'shanghai', 'chongqing')
COUNTS = dict(shenzhen=(2395, 1475, 14514, 525), beijing=(3845, 2654, 20027, 527),
              shanghai=(4400, 2784, 25156, 526), chongqing=(4342, 3137, 19250, 525))


def inputs(city):
    source = FROZEN / f"{city}.npz"
    manifest = json.loads((ROOT / "data/inputs/manifest.json").read_text(encoding="utf-8"))
    digest = sha256(source.read_bytes()).hexdigest()
    assert digest == manifest[city]["sha256"], (city, "source hash mismatch")
    with np.load(source, allow_pickle=False) as arrays:
        dates = arrays['times'].astype('datetime64[D]')
        days = np.unique(dates)
        split = days[int(.7 * len(days))]
        mask = dates < split
        raw = arrays['demand'][mask].astype(np.int64)
        original = arrays['coordinates_m']
        cells = (arrays['cell_keys'] + .5) * 500
        cap = arrays['baseline_capacity'][mask].max(axis=0).astype(np.int64)
        positions = np.vstack((original, cells))
    _, groups = np.unique(np.floor(positions / 2000).astype(int), axis=0, return_inverse=True)
    base = np.r_[cap, np.zeros(len(cells), dtype=np.int64)]
    quotas = np.maximum(8, (np.bincount(groups, weights=base).astype(int) + 1) // 2)
    edges = cKDTree(positions).query_ball_point(cells, 800, return_sorted=True).tolist()
    counts = (len(cap), len(cells), sum(map(len, edges)), len(raw))
    assert counts == COUNTS[city], (city, counts)
    assert np.all(raw >= 0) and np.all(cap >= 0)
    metadata = dict(city=city, source=str(source), source_sha256=digest,
                    split_date=str(split), original_sites=len(cap), new_sites=len(cells),
                    sites=len(base), cells=len(cells), service_edges=counts[2],
                    periods=len(raw), access_groups=len(quotas))
    return dict(cap=cap, groups=groups, quotas=quotas, edges=edges), raw, base, metadata


if __name__ == '__main__':
    from projection_data import inputs as shenzhen_inputs
    for city in CITIES:
        graph, raw, base, info = inputs(city)
        if city == 'shenzhen':
            old, old_raw, old_base = shenzhen_inputs()
            for key in ('cap', 'groups', 'quotas'):
                assert np.array_equal(graph[key], old[key])
            assert graph['edges'] == old['edges']
            assert np.array_equal(raw, old_raw) and np.array_equal(base, old_base)
        print(json.dumps(info, ensure_ascii=False), flush=True)
