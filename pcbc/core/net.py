class Net:
    def __init__(self, name=None):
        self.name = name
        self.pins = []
        self.current_a = None  # max current of net (A) -> DRC trace_ampacity
        self.voltage_v = None  # voltage of net (V) -> DRC voltage_clearance


class PinRef:
    def __init__(self, component, io):
        self.component = component
        self.io = io
        self.net = None

    def set_power(self, voltage, plan="hand", current_limit=None):
        self.io.set_power(voltage, plan=plan, current_limit=current_limit)

    def __repr__(self):
        des = getattr(self.component, "designator", None) or self.component.__class__.__name__
        return f"{des}.{self.io.name}"
