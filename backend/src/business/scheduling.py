import numpy as np

MINUTES_PER_PRESS = 2
PRESSED = "已开压"


def assign(rows, features, representatives, carried=None):
    carried = list(carried or [])
    stock = [i for i, row in enumerate(rows) if row["split"] == "夹具"]
    stock_ids = {rows[i]["sample_id"]: i for i in stock}
    available = {i: int(rows[i]["presses"]) for i in stock}
    index = {row["sample_id"]: i for i, row in enumerate(rows)}
    output = []
    taken = set()
    clock = 0
    last_fixture = None

    for ticket in sorted(carried, key=lambda item: (item.get("start") or 0, item["sample_id"])):
        identifier = ticket["sample_id"]
        if identifier in taken:
            continue
        fixture = ticket["fixture"]
        if fixture not in stock_ids:
            raise ValueError(f"已开压工票 {identifier} 的夹具 {fixture} 不在本次数据中。")
        j = stock_ids[fixture]
        presses = int(ticket["presses"])
        if available[j] < presses:
            raise ValueError(f"夹具 {fixture} 的余额不足以覆盖已开压工票 {identifier}。")
        available[j] -= presses
        taken.add(identifier)
        start = ticket.get("start")
        finish = ticket.get("finish")
        if start is None or finish is None:
            raise ValueError(f"已开压工票 {identifier} 缺少原始时段。")
        exemplar = rows[representatives[index[identifier]]]["sample_id"] if identifier in index else rows[representatives[j]]["sample_id"]
        output.append(dict(
            sample_id=identifier, exemplar=exemplar, fixture=fixture, presses=presses,
            due=ticket.get("due"), start=int(start), finish=int(finish),
            setup=int(ticket.get("setup") or 0), decision=PRESSED,
            carried=True, pressed=True, origin_run_id=ticket.get("origin_run_id"),
            origin_decision=ticket.get("origin_decision"),
        ))
        if finish > clock:
            clock = int(finish)
            last_fixture = j

    pending = [i for i, row in enumerate(rows) if row["split"] == "待排单" and rows[i]["sample_id"] not in taken]
    for i in sorted(pending, key=lambda i: (-rows[i]["priority"], rows[i]["due"], rows[i]["sample_id"])):
        job = rows[i]
        presses, due = int(job["presses"]), int(job["due"])
        item = dict(sample_id=job["sample_id"], exemplar=rows[representatives[i]]["sample_id"],
                    fixture=None, presses=presses, due=due, start=None, finish=None, setup=0,
                    decision="独立试压", carried=False, pressed=False)
        options = []
        for j in stock:
            difference = features[i] - features[j]
            if representatives[i] != representatives[j] or np.max(np.abs(difference)) > 1:
                continue
            if available[j] < presses:
                if item["decision"] == "独立试压":
                    item["decision"] = "压次不足"
                continue
            setup = 0 if last_fixture == j else int(rows[j]["setup"])
            end = clock + setup + MINUTES_PER_PRESS * presses
            if end > due:
                item["decision"] = "交样超时"
                continue
            options.append((end, float(np.dot(difference, difference)), rows[j]["sample_id"], j, setup))
        if options:
            end, _, fixture, last_fixture, setup = min(options)
            available[last_fixture] -= presses
            item.update(fixture=fixture, start=clock, finish=end, setup=setup, decision="本班走台")
            clock = end
        output.append(item)
    return output, {rows[i]["sample_id"]: count for i, count in available.items()}
