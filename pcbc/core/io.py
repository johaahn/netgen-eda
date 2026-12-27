from enum import Enum


class IOType(Enum):
    PASSIVE = "passive"
    INPUT = "entree"
    OUTPUT = "sortie"
    POWER = "power"
    GROUND = "ground"
    NC = "nc"


class IO:
    def __init__(self, name, type, number=None):
        self.name = name
        self.type = type
        self.number = number
        self.voltage = None
        self.plan = None
        self.current_limit = None

    def set_power(self, voltage, plan="main", current_limit=None):
        self.type = IOType.POWER
        self.voltage = float(voltage)
        self.plan = plan
        self.current_limit = current_limit
