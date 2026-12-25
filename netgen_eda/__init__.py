from .core import (
    Component,
    DRCError,
    IO,
    IOType,
    Net,
    PinRef,
    Schematic,
    current_schematic,
    new_schematic,
    register_library,
)


def display(format=None, check=True):
    return current_schematic().display(format=format, check=check)


def netlist(format=None):
    return current_schematic().netlist(format=format)


def write_netlist(path, format=None, check=True):
    return current_schematic().write_netlist(path, format=format, check=check)


def bom():
    return current_schematic().bom()


def display_bom():
    return current_schematic().display_bom()


def write_bom(path):
    return current_schematic().write_bom(path)


def power_analysis():
    return current_schematic().power_analysis()


def display_power():
    return current_schematic().display_power()
