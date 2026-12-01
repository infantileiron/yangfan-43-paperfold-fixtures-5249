import numpy as np

from .clustering import cluster
from .profiles import FEATURES, prepare


def normalize(items, columns, fixtures):
    """Validate remeasured fixture profiles against the updated source data."""
    limits = {column["key"]: column for column in columns if column["key"] in FEATURES}
    known = {row["sample_id"] for row in fixtures}
    seen = set()
    normalized = []
    for item in items:
        identifier = item["sample_id"]
        if identifier in seen:
            raise ValueError(f"夹具 {identifier} 的补测值重复提交。")
        if identifier not in known:
            raise ValueError(f"补测记录 {identifier} 不是源数据中的夹具。")
        record = {"sample_id": identifier}
        for key in FEATURES:
            value = item[key]
            field = limits[key]
            if value < field.get("min", float("-inf")) or value > field.get("max", float("inf")):
                raise ValueError(f"夹具 {identifier} 的「{field['label']}」超出允许范围。")
            record[key] = float(value)
        seen.add(identifier)
        normalized.append(record)
    return normalized


def overlay(rows, measurement):
    """Replace a fixture's recorded profile with the remeasured values."""
    overrides = {item["sample_id"]: item for item in measurement or []}
    if not overrides:
        return rows
    missing = set(overrides) - {row["sample_id"] for row in rows if row["split"] == "夹具"}
    if missing:
        raise ValueError(f"补测记录 {sorted(missing)[0]} 不是当前数据中的夹具。")
    result = []
    for row in rows:
        replacement = overrides.get(row["sample_id"])
        if replacement is not None and row["split"] == "夹具":
            row = {**row, **{key: replacement[key] for key in FEATURES}}
        else:
            row = dict(row)
        result.append(row)
    return result


def recheck(rows, measurement, parameter, sample_id, fixture_id):
    """Confirm an opened ticket still shares its fixture's family and per-column tolerances."""
    ordered, features = prepare(overlay(rows, measurement))
    representatives, _ = cluster(features, parameter)
    index = {row["sample_id"]: i for i, row in enumerate(ordered)}
    if sample_id not in index or ordered[index[sample_id]]["split"] != "待排单":
        raise ValueError("新源数据中没有这张短单工票，不能按旧工票开压。")
    if fixture_id not in index or ordered[index[fixture_id]]["split"] != "夹具":
        raise ValueError("新源数据中没有这张夹具，不能按旧工票开压。")
    i, j = index[sample_id], index[fixture_id]
    if representatives[i] != representatives[j]:
        raise ValueError("补测后工票与夹具不再同族，需按新班次表重新排程。")
    if np.max(np.abs(features[i] - features[j])) > 1:
        raise ValueError("补测后工票超出夹具逐项允差，需按新班次表重新排程。")
