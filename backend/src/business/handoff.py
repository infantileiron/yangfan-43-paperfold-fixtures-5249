def project_handoff(result, approved, pressed=()):
    pressed = set(pressed)
    stations = {key: dict(remaining=value, planned=[], authorized=[], pressed=[], released=[])
                for key, value in result["remaining"].items()}
    deferred = []
    machine_timeline = []
    for row in result["rows"]:
        identifier = row["sample_id"]
        signed = identifier in approved
        fixture = row["fixture"]
        opened = bool(row.get("pressed")) or identifier in pressed
        if fixture is None:
            deferred.append(dict(sample_id=identifier, due=row["due"], cause=row["decision"], approved=signed,
                                 pressed=opened))
            continue
        station = stations[fixture]
        station["planned"].append(identifier)
        if signed:
            station["authorized"].append(identifier)
        if opened:
            station["pressed"].append(identifier)
        else:
            station["released"].append(identifier)
        machine_timeline.append(dict(
            sample_id=identifier, fixture=fixture, start=row["start"], finish=row["finish"],
            setup=row["setup"], authorized=signed, pressed=opened,
            carried=bool(row.get("carried")), origin_run_id=row.get("origin_run_id"),
            origin_decision=row.get("origin_decision"),
        ))
    return dict(rows=result["rows"], stations=stations, deferred=deferred, machine_timeline=machine_timeline)
