from ..core.io import IOType


def power_plans(schematic):
    """Regroupe les noms de nets d'alimentation/masse par plan déclaré.

    Retourne {plan: {noms de nets}} d'après les broches `set_power(..., plan=...)`.
    """
    plans = {}
    for net in schematic.nets:
        for pin in net.pins:
            if pin.io.type in (IOType.POWER, IOType.GROUND) and pin.io.plan is not None:
                # nommer le net sur l'objet lui-même, avec la même règle que
                # BoardProject.resolve_net (première broche) : un nom en f"net_{id}"
                # ne correspondrait à rien ensuite (route_all ne reconnaîtrait pas
                # le net comme servi par un plan)
                if net.name is None:
                    p0 = net.pins[0]
                    net.name = f"{p0.component.designator}.{p0.io.name}"
                plans.setdefault(pin.io.plan, set()).add(net.name)
    return plans
