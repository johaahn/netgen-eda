from netgen_eda.components.passives import Capacitor, Resistor


class Resistor0603(Resistor):
    def __init__(self, value=None, tol="5%", mounted=True):
        super().__init__(value=value, tol=tol, footprint="R_0603_1608Metric", mounted=mounted)


class Capacitor0603(Capacitor):
    def __init__(self, value=None, tol="10%", vrating="50V", mounted=True):
        super().__init__(value=value, tol=tol, vrating=vrating, footprint="C_0603_1608Metric", mounted=mounted)


class Capacitor0805(Capacitor):
    def __init__(self, value=None, tol="20%", vrating="25V", mounted=True):
        super().__init__(value=value, tol=tol, vrating=vrating, footprint="C_0805_2012Metric", mounted=mounted)


class Resistor0603_10k(Resistor0603):
    def __init__(self, value="10k", tol="1%", mounted=True):
        super().__init__(value=value, tol=tol, mounted=mounted)
        self.mpns = ["ERA3AHD103V", "CRCW060310K0FKEI", "RC0603FR-0710KL"]


class Resistor0603_5k1(Resistor0603):
    def __init__(self, value="5.1k", tol="1%", mounted=True):
        super().__init__(value=value, tol=tol, mounted=mounted)
        self.mpns = ["ERA3AHD512V", "CRCW06035K10FKEA"]


class Capacitor0603_100n(Capacitor0603):
    def __init__(self, value="100n", tol="10%", vrating="50V", mounted=True):
        super().__init__(value=value, tol=tol, vrating=vrating, mounted=mounted)
        self.mpns = ["GRM188R61H104KA93D", "CL10B104KB8NNNC", "C0603C104K5RACTU"]


class Capacitor0805_10u(Capacitor0805):
    def __init__(self, value="10u", tol="20%", vrating="25V", mounted=True):
        super().__init__(value=value, tol=tol, vrating=vrating, mounted=mounted)
        self.mpns = ["GRM21BR61E106KA12L", "CL21A106MAYNNNC", "C0805C106M4RACTU"]
