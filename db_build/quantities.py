"""Physical measurements recognized by the catalog builder."""

from decimal import Decimal
from functools import lru_cache
import re

MEASUREMENTS = {
    "mm": ("Pitch", "Lead Pitch", "Diameter", "φD", "Width", "Length", "Height"),
    "Ω": ("Resistance", "DC Resistance (DCR)", "Equivalent Series Resistance (ESR)"),
    "H": ("Inductance",),
    "F": ("Capacitance",),
    "W": ("Power", "Power Dissipation (Pd)", "Pd - Power Dissipation", "Power Dissipation"),
    "V": (
        "Supply Voltage",
        "ESD Withstand Voltage",
        "Voltage Rated",
        "Rated Voltage",
        "Forward Voltage",
        "Forward Voltage (VF)",
        "Reverse Voltage (Vr)",
        "Voltage - DC Reverse(Vr)",
        "Drain Source Voltage (Vdss)",
        "Drain to Source Voltage",
        "Collector - Emitter Voltage VCEO",
        "Output Voltage",
        "Voltage - Forward(Vf)",
    ),
    "A": (
        "Supply Current",
        "Forward Current",
        "Rated Current",
        "Current Rating",
        "Continuous Drain Current (Id)",
        "Current - Continuous Drain(Id)",
        "Collector Current (Ic)",
        "Current - Collector(Ic)",
        "Current - Rectified",
        "Rectified Current",
        "Average Rectified Current (Io)",
        "Output Current",
    ),
    "nm": ("Dominant Wavelength", "Peak Wavelength"),
    "Hz": ("Frequency",),
    "%": ("Tolerance",),
}

SCALES = {"p": -12, "n": -9, "µ": -6, "μ": -6, "u": -6, "m": -3,
          "": 0, "k": 3, "K": 3, "M": 6, "G": 9}
FIXED_UNITS = {"mm", "nm", "%"}


@lru_cache(maxsize=32)
def _pattern(unit):
    prefix = "" if unit in FIXED_UNITS else r"([pnuµμmkKMG]?)"
    return re.compile(r"([+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+))\s*" + prefix + re.escape(unit))


def parse_quantity(unit, label):
    """Accept complete quantities only. Prefix case distinguishes milli and mega."""
    if unit == "Ω":
        label = re.sub(r"ohms?$", "Ω", label, flags=re.I)
    match = _pattern(unit).fullmatch(label)
    if not match:
        return None
    value = Decimal(match[1])
    return value if unit in FIXED_UNITS else value.scaleb(SCALES[match[2]])
