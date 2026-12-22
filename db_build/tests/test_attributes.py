"""Normalization runs before building indexes, with the source left intact."""

import unittest

from db_build.attributes import attribute_value, normalize_attributes


class AttributeTests(unittest.TestCase):
    def test_conflicts_are_not_lost_regardless_of_key_order(self):
        for attrs in ({"Power": "2W", "Power(Watts)": "0.5W"},
                      {"Power(Watts)": "0.5W", "Power": "2W"}):
            self.assertEqual(normalize_attributes(attrs), {"Power": "2W", "Power(Watts)": "500mW"})
        self.assertEqual(normalize_attributes({"Power(Watts)": "0.5W", "Power": "500mW"}),
                         {"Power": "500mW"})
        self.assertEqual(normalize_attributes({"packaging_num": 1000, "quantity": 0, "rohs": True,
                                               "category": {"name1": "原名"}, "Last known": "2026-12-17"}),
                         {"Pieces per Package": 1000, "LCSC Stock": 0, "RoHS Compliance": True,
                          "category": {"name1": "原名"}, "Last known": "2026-12-17"})

    def test_package_spellings_and_qualifiers(self):
        cases = {
            "THT": ["插件", "Through hole", "ThroughHole", "THROUGH-HOLE"],
            "THT, P=2.54 mm": ["插件,P=2.540mm", "Through Hole,P=2.54mm"],
            "THT, Ø3 mm": ["插件,D=3mm", "THT,D3.0MM"],
            "THT, Ø2.4 × L6.4 mm": ["插件,D2.4xL6.4mm"],
            "SMD-4P, 1.6 × 1.5 mm": ["SMD-4P,1.6x1.5mm"],
            "PLCC-2 (2.8 × 3 mm)": ["PLCC-2(2.8x3)", "PLCC2(2.80×3.0mm)"],
            "SOT-23": ["SOT23", "SOT-23-3L", "SOT-23(TO-236)"],
            "SOT-23-5": ["SOT23-5", "SOT-23-5L"],
            "QFN-24-EP (4 × 4 mm)": ["QFN24-EP(4x4)"],
            "SMD3225-6P": ["smd-3225-6p"],
            "SMD (horizontal), P=0.5 mm": ["SMD,P=0.50mm,卧贴", "卧贴,P=0.5mm"],
            "SMD, P=1 mm, staggered pins": ["SMD,P=1mm(交错脚)"],
            "THT-4P, 6 × 6 mm": ["插件-4P,6x6mm"],
            "THT-3P (right angle)": ["弯插-3P"],
            "TO-252": ["DPAK", "DPAK(TO-252)", "TO-252(DPAK)"],
            "TO-263": ["D2PAK", "TO-263(D2PAK)"],
            "SMA (DO-214AC)": ["SMA(DO-214AC)", "DO-214AC(SMA)", "DO-214AC"],
            "0603": ["0603(1608Metric)", "1608(0603)"],
            "2835": ["SMD2835", "SMD-2835"],
            "Unclassified": ["库中特殊说明"],
        }
        for key, spellings in cases.items():
            for raw in [key, *spellings]:
                self.assertEqual(attribute_value("Package", raw), key, raw)
        distinct = ["插件", "弯插", "直插", "SMD", "卧贴", "插件,P=2mm", "插件,D=2mm",
                    "插件,D=3mm", "P=2mm", "SMD,3x4mm", "SMD,4x3mm", "0603", "0603x4",
                    "1608", "5050", "SMD5050-2P", "SMD5050-3P", "SMA", "SMA(DO-214AC)",
                    "SOT23", "SOT23-5", "SOT-23-6", "QFN-24-EP(4x4)", "QFN-24(4x4)", "QFN-24",
                    "SOP8", "SOIC-8", "SOT-323", "SC-70", "Custom_AbC", "Custom_abc"]
        self.assertEqual(len({attribute_value("Package", v) for v in distinct}), len(distinct))

    def test_other_facets(self):
        for key, raw, name, value in [
            ("Voltage - Supply", "3300mV", "Supply Voltage", "3.3V"),
            ("Current - Supply", "0.001A", "Supply Current", "1mA"),
            ("DC Resistance(DCR)", "0.10 Ohm", "DC Resistance (DCR)", "100mΩ"),
            ("Antistatic Ability", "2000V", "ESD Withstand Voltage", "2kV"),
            ("Illumination Color", "Red,Emerald", "Emitted Color", "Red, Emerald Green"),
            ("Number of Rows", "双排", "Number of Rows", "2"),
            ("Contact Plating", "Lead-tin", "Contact Plating", "Tin-Lead"),
            ("Installation method", "Top-mount", "Mounting Style", "Top Mount"),
            ("Mounting Sytle", "Right-Angle", "Mounting Style", "Right Angle"),
            ("Diode Configuration", "1 pair of common cathodes", "Diode Configuration", "Dual Common Cathode"),
            ("Wavelength - Dominant", "525.0 nm", "Dominant Wavelength", "525nm"),
            ("Operating Temperature Range", "-40℃~+85℃", "Operating Temperature", "-40°C ~ 85°C"),
            ("Voltage Rating (Max)", "2V", "Voltage Rating (Max)", "2V"),
        ]:
            result = normalize_attributes({key: raw})
            self.assertEqual(result, {name: value})
            self.assertEqual(normalize_attributes(result), result)

    def test_only_exact_quantities_of_known_fields_merge(self):
        for name, raw, expected in [
            ("Capacitance", "0.1uF", "100nF"), ("Capacitance", "1mF", "1000µF"),
            ("Resistance", "10000 Ohm", "10kΩ"), ("Resistance", "1mΩ", "1mΩ"),
            ("Resistance", "1MΩ", "1MΩ"), ("Power", "0.500 W", "500mW"),
            ("Power", "0.500000000000001W", "500.000000000001mW"),
            ("Pitch", "2.540 mm", "2.54mm"), ("Frequency", "50000kHz", "50MHz"),
            ("Tolerance", "±1.0%", "±1%"), ("Tolerance", "1%", "1%"),
            ("Voltage Rated", "3V~30V", "3V~30V"), ("Voltage Rated", "1mA", "1mA"),
            ("Manufacturer", "SOT23", "SOT23"), ("MPN", "10000Ω", "10000Ω"),
        ]:
            self.assertEqual(attribute_value(name, raw), expected)
            self.assertEqual(attribute_value(name, expected), expected)
