from ..core.io import IOType


def power_plans(schematic):
    """Regroupe les noms de nets d'alimentation/masse par plan déclaré.

    Retourne {plan: {noms de nets}} d'après les broches `set_power(..., plan=...)`.
    """
    plans = {}
    for net in schematic.nets:
        for pin in net.pins:
            if pin.io.type in (IOType.POWER, IOType.GROUND) and pin.io.plan is not None:
                plans.setdefault(pin.io.plan, set()).add(net.name or f"net_{id(net)}")
    return plans
