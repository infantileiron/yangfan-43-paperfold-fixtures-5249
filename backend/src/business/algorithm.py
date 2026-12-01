from .clustering import cluster
from .profiles import prepare
from .remeasure import overlay
from .scheduling import PRESSED, assign


def analyze(rows, parameter, measurement=None, carried=None):
    ordered, features = prepare(overlay(rows, measurement))
    representatives, iterations = cluster(features, parameter)
    output, remaining = assign(ordered, features, representatives, carried)
    return dict(rows=output, remaining=remaining,
                summary=f"{sum(row['fixture'] is not None for row in output)} / {len(output)} 张短单进入本班压机。",
                metrics=[dict(label="轮廓分族数", value=len(set(representatives))),
                         dict(label="消息迭代次数", value=int(iterations)),
                         dict(label="本班压次", value=sum(row["presses"] for row in output if row["fixture"])),
                         dict(label="已开压压次", value=sum(row["presses"] for row in output if row["decision"] == PRESSED)),
                         dict(label="压机占用分钟", value=max((row["finish"] for row in output if row["fixture"]), default=0)),
                         dict(label="补测夹具数", value=len(measurement or [])),
                         dict(label="已开压工票", value=sum(1 for row in output if row.get("pressed")))],
                notes=["以历史试条、在库夹具和该班订单共同分族。",
                       "补测值替换对应夹具的旧轮廓后重新分族。",
                       "已开压工票保留原夹具和时段，照扣压次。",
                       "班外另行压测，独立试压单保留原始排程原因。"])
