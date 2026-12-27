from ..core.io import IOType


def power_plans(schematic):
    """Regroupe the noms of nets of power supply/ground by plan declared.

    Returns {plan: {noms of nets}} of after the pins `set_power(..., plan=...)`.
    """
    plans = {}
    for net in schematic.nets:
        for pin in net.pins:
            if pin.io.type in (IOType.POWER, IOType.GROUND) and pin.io.plan is not None:
                # nommer the net on the object lui-same, with the same RULE that
                # BoardProject.resolve_net (first pin) : a nom in f"net_{id}"
                # not correspondrait to nothing then (route_all not would recognize not
                # the net like servi by a plan)
                if net.name is None:
                    p0 = net.pins[0]
                    net.name = f"{p0.component.designator}.{p0.io.name}"
                plans.setdefault(pin.io.plan, set()).add(net.name)
    return plans
