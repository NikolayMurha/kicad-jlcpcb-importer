"""Field-aware English filter labels. Used only by the catalog builder."""

from decimal import Decimal
from functools import lru_cache
import re

from .translations import TERMS

HAN = re.compile(r"[\u3400-\u9fff]+")
_DUAL_NAME = re.compile(r"(?<=[a-zA-Z0-9])/[\u3400-\u9fff]+(?=\s|$)")
_CYCLES = re.compile(r"([0-9]+(?:\.[0-9]+)?)\s*(千|万)?次")
_PITCH = re.compile(r"\bPitch\s*([0-9]+(?:\.[0-9]+)?)\s*mm\b")
_CONTACTS = re.compile(r"([单双一二三四五六七八九十])刀([单双一二三四五六七八九十])掷(?:\(([A-Za-z0-9]+)\))?")
_CN_NUM = dict(zip("单双一二三四五六七八九十", (1, 2, *range(1, 11))))
_LENS_COLORS = {
    "黄": "Yellow", "黄绿": "Yellow Green", "白": "White", "红": "Red", "绿": "Green",
    "普绿": "Green", "蓝": "Blue", "橙": "Orange", "粉": "Pink", "琥珀": "Amber",
    "青": "Cyan", "黑": "Black", "无": "Colorless", "无色透明": "Clear", "透明": "Clear",
    "半透明": "Translucent", "": "",
}
_FINISH = {"frosted": "Frosted", "foggy": "Frosted", "mist": "Frosted", "misty": "Frosted",
           "fog": "Frosted", "diffused": "Diffused", "translucent": "Translucent",
           "semi-transparent": "Translucent", "transparent": "Transparent"}
_CLEAR = {"water clear", "water-clear", "colorless transparent", "colorless transparence",
          "clear", "transparent", "colourless transparent"}


def _lens(text):
    """Normalize one lens without mixing tint, finish or channel order."""
    if HAN.search(text):
        color = text.removesuffix("透镜").replace("雾状", "").removesuffix("色")
        if color in _LENS_COLORS:
            text = ("Frosted " if "雾状" in text else "") + _LENS_COLORS[color]
    text = re.sub(r"\blens(?:es)?\b", "", text.casefold()).strip()
    if text in _CLEAR:
        return "Clear"
    words = text.split()
    finishes = {_FINISH[w] for w in words if w in _FINISH}
    tint = " ".join(w for w in words if w not in _FINISH).title()
    if tint in ("", "Colorless") and "Transparent" in finishes:
        finishes.remove("Transparent")
        tint = "Clear"
    return " ".join([*sorted(finishes), tint]).strip()


def lens_color(value):
    # A compound value may represent several distinct channels.
    pieces = re.split(r"\s*[,;，；]\s*", value)
    if len(pieces) > 1 and value.lower().endswith(" lenses") and value.lower().startswith("diffused "):
        pieces = [pieces[0], *("Diffused " + v for v in pieces[1:])]
    return ", ".join(_lens(part) for part in pieces if part)


_PLATING = {
    "gold plating": "Gold", "gold plated": "Gold", "tin plated": "Tin",
    "tin bismuth": "Tin-Bismuth", "sn-bi": "Tin-Bismuth", "gold-nickel": "Gold-Nickel",
    "pdni": "Palladium Nickel", "palladium nickel": "Palladium Nickel",
    **{s.lower(): s for s in ("Silver", "Gold", "Tin", "Nickel", "Copper", "Matte Tin", "Tin-Lead")},
}
_DIODE = {
    "1 pair series connection": "Dual Series", "1 pair in series": "Dual Series",
    "common anode": "Common Anode", "common cathode": "Common Cathode",
    "2 independent": "2 Independent", "3 independent": "3 Independent",
}
_MOUNT = {
    "surface mount, right angle": "SMD (right angle)", "surface mount,vertical": "SMD (vertical)",
    "plug-in": "THT", "free-hanging": "Free Hanging", "straight pin": "Straight Pin",
    "straight needle": "Straight Pin", "horizontal attachment": "SMD (horizontal)",
    "side view mount": "Side Mount", "side mount": "Side Mount",
}
_COLOR = {
    "yellow-green": "Yellow Green", "yellow green": "Yellow Green", "green-yellow": "Green Yellow",
    "white light": "White", "warm white": "Warm White", "cool white": "Cool White",
    "natural white": "Natural White", "rgb": "RGB", "rgbw": "RGBW",
    **{s.lower(): s for s in ("Light Gray", "Light Brown", "Gray", "Brown", "Violet", "Purple",
                              "Orange", "White", "Green", "Red", "Blue", "Yellow", "Pink", "Amber",
                              "Milky White", "Emerald Green", "Black", "Ivory White", "Transparent")},
}
_LENS_WORDS = (set(_FINISH.values()) | set(_LENS_COLORS.values()) | {"Clear", "Colorless", "Ice"}
               | {word for color in _COLOR.values() for word in color.split()})
_ROWS = {"four rows": "4", "six rows": "6", "eight rows": "8"}
_ENUM = {"Contact Plating": _PLATING, "Mounting Type": _MOUNT, "Mounting Style": _MOUNT,
         "Number of Rows": _ROWS, "Diode Configuration": _DIODE}
_ENUM.update({
    "Contact Material": {v.casefold(): v for v in
                         ("Copper Alloy", "Phosphor Bronze", "Brass Alloy", "Beryllium Copper",
                          "Beryllium Copper Alloy", "Stainless Steel", "Silver Alloy", "Copper", "Brass")},
    "Gender": {"male": "Male", "female": "Female"},
    "Program Memory Type": {"flash": "Flash"},
    "Switch tube (built-in/external)": {"built-in": "Internal", "built in": "Internal"},
    "Number of Channels": {"single-channel": "Single Channel", "single channel": "Single Channel",
                           "dual-channel": "Dual Channel", "dual channel": "Dual Channel"},
    "Output Type": {"push pull": "Push-Pull", "push-pull": "Push-Pull", "open drain": "Open Drain",
                    "open-drain": "Open Drain", "clipped sine wave": "Clipped Sine Wave"},
    "Chip Type": {"voltage detector": "Voltage Detector"},
    "CPU Core": {"other series": "Other Series"},
    "Core Size": {f"{n}{sep}bit": f"{n}-Bit" for n in (8, 16, 32, 64) for sep in (" ", "-")},
    "Type": {"metal foil resistor": "Metal foil resistor"},
})
# Multi-value descriptions contain thousands of combinations. Match whole
# terms within a field so qualifiers, negation and the original order survive.
_FEATURES = {
    "Short Circuit Protection": ("Short-Circuit Protection", "Short Circuit Protection (SCP)",
                                 "Short Circuit Protection(SCP)"),
    "Overcurrent Protection": ("Over Current Protection", "Over-Current Protection",
                               "Overcurrent Protection (OCP)", "Overcurrent Protection(OCP)"),
    "Overtemperature Protection": ("Over Temperature Protection", "Over-Temperature Protection",
                                    "Overtemperature Protection (OTP)"),
    "Overvoltage Protection": ("Over Voltage Protection", "Over-Voltage Protection",
                               "Overvoltage Protection (OVP)"),
    "Undervoltage Protection": ("Under Voltage Protection", "Under-Voltage Protection"),
    "Undervoltage Lockout": ("Under-Voltage Lockout", "Under Voltage Lockout",
                              "Undervoltage Lockout (UVLO)", "Under-Voltage Lockout (UVLO)"),
    "Power-on Reset": ("Power-on Reset (POR)",),
    "Thermal Shutdown": ("Thermal Shutdown Protection",),
    "Supports SyncE": ("SupportSyncE",), "Supports MACsec": ("SupportMACsec",),
    "Supports EtherCAT": ("SupportEtherCAT",), "Supports TSN": ("SupportTSN",),
    "PWM Optocouplers": ("PWMOptocouplers",),
}
_GATES = {f"{gate} Gate": (f"{gate}Gate", f"{gate} Gates")
          for gate in ("AND", "NAND", "OR", "NOR", "XOR", "XNOR", "NOT")}
_GATES["AND Gate"] += ("And",)
_GATES["Configurable Multi-Function Gate"] = ("ConfigurableMultipleFunction",)
_TERMS = {
    field: {item.casefold(): target for target, synonyms in groups.items()
            for item in (target, *synonyms)}
    for field, groups in {
        "Features": _FEATURES,
        "Logic Gate Type": _GATES,
        "Logic Type": {**_GATES, "BCD Counter": ("BCDCounter",), "SR Latch": ("S-R Latch",),
                       "D-Type Latch": ("D-Typelocking Latch",)},
        "Output Type": {"Open Drain": ("Open-Drain", "OpenDrain"),
                        "Push-Pull": ("Push Pull", "Push-pull type"),
                        "Three-State": ("Tri-State",), "Open Collector": ("Open-Collector",),
                        "Clipped Sine Wave": (), "Sine Wave": ("Sinewave",)},
    }.items()
}
_COLOR_FIELDS = {"Emitted Color", "Color", "Luminous Color"}
_TEXT_FIELDS = _ENUM.keys() | _COLOR_FIELDS | {"Lens Color", "Number of Pins", "Circuit",
                                              "Number", "Level of Protection"}


def _switch(match):
    poles, throws = (_CN_NUM[x] for x in match.group(1, 2))
    code = {1: "S", 2: "D"}
    name = f"{code.get(poles, poles)}P{code.get(throws, throws)}T"
    return name if not match[3] or name == match[3].upper() else match[0]


def _english(value):
    if value in {"单S极", "单N极"}:
        return value[1] + " pole only"
    if value == "1对共阴式":
        return "Dual Common Cathode"
    if value == "1个共阴极":
        return "Common Cathode"
    if value == "并口(Parallel)":
        return "Parallel"
    if value == "用户线路接口概念(SLIC)":
        return "Subscriber Line Interface Circuit (SLIC)"
    if "长 x" in value and "宽 x" in value:
        value = value.replace("长", "L").replace("宽", "W").replace("高", "H")
    value = value.replace("远程开/关", "Remote on/off")
    if match := _CYCLES.fullmatch(value):
        n = Decimal(match[1]) * {None: 1, "千": 1000, "万": 10000}[match[2]]
        return f"{n:f} cycles"
    value = value.replace("（", "(").replace("）", ")").replace("，", ",")
    if "掷" in value:
        value = _CONTACTS.sub(_switch, value)
    def substitute(match):
        term = TERMS.get(match[0], match[0]).strip()
        before = match.start() > 0 and value[match.start() - 1].isalnum()
        after = match.end() < len(value) and value[match.end()].isalnum()
        return (" " if before else "") + term + (" " if after else "")
    return HAN.sub(substitute, value).strip()


def needs_review(field, value):
    """Report ambiguous labels without changing their stored representation."""
    return bool(HAN.search(value) or value == "Unclassified" or
                (field == "Number of Rows" and value.casefold() == "plugin"))


_PIN_LAYOUT = re.compile(
    r"(\d+)[xX×](\d+)P(?: \((?:missing (\d+)P|(\d+) pins? missing)\))?", re.I)
_CYCLE_FIELDS = {"Life", "Mechanical Life", "Operating Life", "Connect-Disconnect Life",
                 "Switch Life", "Switching Life", "Elastic Life", "Working Life"}
_CYCLE_COUNT = re.compile(
    r"(one|\d{1,3}(?:,\d{3})+|\d{1,12})(?:\.0+)?(?: (thousand|million))? (?:times|cycles)", re.I)
_CHANNEL = r"([1-9]\d*)\s*(?:pcs|pieces?)?\s*([np])-?channels?"
_CHANNELS = re.compile(
    rf"{_CHANNEL}(?:\s*[+&]\s*{_CHANNEL})?(?:\s*\((Common Drain|Common Source|"
    r"Half Bridge|Full[- ]?Bridge|3-Phase Bridge|Pairing)\))?", re.I)


def technical_label(field, value):
    if field in _CYCLE_FIELDS:
        text = _label(field, value) if HAN.search(value) else value
        if match := _CYCLE_COUNT.fullmatch(text.casefold()):
            n = 1 if match[1] == "one" else int(match[1].replace(",", ""))
            factor = {"thousand": 1000, "million": 1000000, None: 1}[match[2]]
            return f"{n * factor:,} cycles"
        return text
    if field == "Data Retention - TDR (Year)" and (years := re.fullmatch(
            r"(\d+(?:\.\d+)?) years?", value, re.I)):
        return years[1] + (" year" if years[1] == "1" else " years")
    if field in ("Type", "Number") and (channels := _CHANNELS.fullmatch(value)):
        result = f"{channels[1]} {channels[2].upper()}-Channel"
        if channels[3]:
            result += f" + {channels[3]} {channels[4].upper()}-Channel"
        if channels[5]:
            qualifier = channels[5].title()
            if qualifier in ("Fullbridge", "Full-Bridge"):
                qualifier = "Full Bridge"
            result += f" ({qualifier})"
        return result
    if field == "Pin Structure" and (layout := _PIN_LAYOUT.fullmatch(value)):
        missing = layout[3] or layout[4]
        return f"{layout[1]}×{layout[2]}P" + (f" (missing {missing}P)" if missing else "")
    if field == "Package":
        if HAN.search(value):
            return value
        value = value.strip(" ,")
        if "Pitch " in value or "  " in value:
            return _PITCH.sub(lambda m: f"P={Decimal(m[1]).normalize():f} mm", " ".join(value.split()))
        return value
    if field in _TERMS:
        text = _label(field, value) if HAN.search(value) else value
        if HAN.search(text):
            return value
        terms = _TERMS[field]
        pieces = re.split(r"(\s*[,;]\s*)", text)
        depth = 0
        for i in range(0, len(pieces), 2):
            part = pieces[i]
            if depth == 0:
                pieces[i] = terms.get(" ".join(part.split()).casefold(), part)
            depth += part.count("(") - part.count(")")
        return "".join(pieces)
    if field not in _TEXT_FIELDS and not HAN.search(value):
        return value
    return _label(field, value)


@lru_cache(maxsize=8192)
def _label(field, value):
    text = " ".join(value.split()).replace("，", ",")
    if field == "Lens Color":
        text = lens_color(text)
        if not text or any(word not in _LENS_WORDS for word in text.replace(",", " ").split()):
            return value
    elif field in ("Manufacturer", "Product Name"):
        # A bilingual brand sometimes appears as Latin name/Chinese name.
        return _DUAL_NAME.sub("", value)
    if HAN.search(text):
        text = _english(text)
    if HAN.search(text):
        return value
    if field in _COLOR_FIELDS:
        items = re.split(r"\s*[,;]\s*", text)
        return ", ".join(_COLOR.get(item.casefold(), item) for item in items)
    if field == "Number of Pins":
        if match := re.fullmatch(r"([1-9][0-9]*)\s*(?:p|pins?)", text, re.I):
            return match[1]
    if field in {"Number", "Type"}:
        if match := re.fullmatch(r"([0-9]+ )?([NP])[- ]channel", text, re.I):
            return (match[1] or "") + match[2].upper() + "-Channel"
    if field == "Circuit" and re.fullmatch(r"[SD0-9]+P[SD0-9]+T *- *N[OC]", text):
        return text.replace(" ", "")
    if field in _ENUM:
        text = _ENUM[field].get(text.casefold(), text)
    return text
