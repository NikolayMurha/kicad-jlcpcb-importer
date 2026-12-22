"""Canonical package and attribute values for the distributed catalog."""

from functools import lru_cache
import json
from pathlib import Path
import re

from .labels import HAN, technical_label
from .quantities import FIXED_UNITS, MEASUREMENTS, SCALES, parse_quantity

OUTLINE_PREFIX = (r"TSOT|SOT|SOD|TO|SC|TSSOP|MSOP|SSOP|VSSOP|SOP|SOIC|SO|TSOP|"
                  r"LQFP|TQFP|QFP|DFN|QFN|VQFN|WSON|DIP|PDIP|LGA|BGA")

_MOUNTS = {
    "插件": "THT", "THROUGHHOLE": "THT", "THROUGH-HOLE": "THT", "THT": "THT",
    "弯插": "THT (right angle)", "直插": "THT (straight)",
    "SMT": "SMD", "SMD": "SMD", "贴片": "SMD", "SURFACEMOUNT": "SMD", "SURFACE-MOUNT": "SMD",
    "卧贴": "SMD (horizontal)", "立贴": "SMD (vertical)", "侧贴": "SMD (side)",
    "反贴": "SMD (reverse)", "螺栓": "Bolt", "螺栓安装": "Bolt mount",
}
_NUMBER = r"[0-9]+(?:\.[0-9]+)?"
_OUTLINE = re.compile(
    rf"({OUTLINE_PREFIX}|PLCC|DO|USPC|SON|WLCSP|CSP|[TVWLUH]DFN|[TLUH]QFN|[FTU]BGA)"
    r"-?([0-9]+[A-Z]*(?:-[0-9]+[A-Z]*)?(?:-(?:1)?EP)?)")
_SIZE = re.compile(rf"({_NUMBER})[X×]({_NUMBER})(MM)?")
_DIAMETER = re.compile(rf"(?:D=?|Ø)({_NUMBER})(?:[X×]L=?({_NUMBER}))?MM")
_PITCH = re.compile(rf"P(?:ITCH)?=?({_NUMBER})MM")
_SMD = re.compile(r"SMD-?([0-9]{4})(-[0-9]+P)?")
_PINS = re.compile(r"(SMD|SMT|THT)-?([0-9]+)P")
_LEADED = re.compile(r"(插件|直插|弯插|贴片|卧贴|立贴)-?([0-9]+)P", re.I)
_HAN = re.compile(r"[\u3400-\u9fff]")
_HAN_WORD = re.compile(r"[\u3400-\u9fff]+")
_DESCRIPTORS = {
    "卧贴": "horizontal", "立贴": "vertical", "侧贴": "side mount", "反贴": "reverse mount",
    "正贴": "top mount", "沉板": "mid-mount", "夹板": "straddle mount", "交错脚": "staggered pins",
    "直针": "straight pins", "弯针": "right-angle pins", "卧式": "horizontal", "立式": "vertical",
    "带定位柱": "with locating posts", "无定位柱": "without locating posts", "带柱": "with posts",
    "母座": "Receptacle", "公座": "Male connector", "母头": "Female", "公头": "Male",
    "插座": "Socket", "排针": "Pin header", "排母": "Socket header", "螺母": "Nut",
    "屏蔽罩": "Shield", "隔离柱": "Standoff", "连接器": "Connector", "模块": "Module",
    "螺丝": "Screw", "铜柱": "Copper post", "散热片": "Heatsink", "卡座": "Card socket",
    "辅料": "Accessory", "未知": "Unspecified", "客户邮寄": "Customer supplied",
    "磁珠": "Ferrite bead", "晶振": "Crystal", "变压器": "Transformer", "电感": "Inductor",
    "共模电感": "Common-mode choke", "钽电容": "Tantalum capacitor", "径向引线": "Radial leads",
    "数码管": "Segment display", "继电器": "Relay", "蜂鸣器": "Buzzer", "双排": "Dual row",
    "黑色": "Black", "白色": "White", "红色": "Red", "黄色": "Yellow", "绿色": "Green",
    "蓝色": "Blue", "橙色": "Orange", "灰色": "Gray", "间距": "Pitch", "脚距": "Pin pitch",
    "高度": "Height", "外径": "Outer diameter", "内径": "Inner diameter", "直径": "Diameter",
    "插装": "THT", "立插": "THT (vertical)", "卧插": "THT (horizontal)",
    "屏蔽盖": "Shield cover", "屏蔽框": "Shield frame", "玻封": "Glass sealed",
    "无": "None", "焊接辅料": "Soldering accessory", "线束": "Wiring harness",
    "手工焊接": "Hand soldered", "防水线材": "Waterproof cable", "插针": "Pin",
    "贴片螺母": "SMD nut", "贴片铜柱": "SMD copper post", "立贴排母": "Vertical SMD socket header",
    "贴片排母": "SMD socket header", "贴片晶振": "SMD crystal", "贴片电感": "SMD inductor",
    "天线": "Antenna", "铜条": "Copper bar", "邮票孔": "Castellated holes",
    "上接": "Top contact", "下接": "Bottom contact", "单头": "Single-ended",
    "高": "Height", "宽": "Width", "厚": "Thickness", "长": "Length", "塑高": "Housing height",
    "单芯": "Single core", "轻触开关": "Tactile switch", "缺中间脚": "missing center pin",
}


def _package_aliases():
    result = {}
    for code, alias in [("TO-252", "DPAK"), ("TO-263", "D2PAK"), ("TO-263", "DDPAK"),
                        ("DO-214AC", "SMA"), ("DO-214AA", "SMB"), ("DO-214AB", "SMC")]:
        # Bare SMA and SMB can also designate RF connectors.
        label = f"{alias} ({code})" if code.startswith("DO-") else code
        result[code] = label
        if code.startswith("TO-"):
            result[alias] = label
        for a, b in ((code, alias), (alias, code)):
            for spelling in (f"{a}({b})", f"{a}/{b}", f"{a}-{b}"):
                result[spelling] = label
    for inch, metric in (("0201", "0603"), ("0402", "1005"), ("0603", "1608"),
                         ("0805", "2012"), ("1206", "3216"), ("1210", "3225"),
                         ("1812", "4532"), ("2010", "5025"), ("2512", "6432")):
        result[f"{inch}({metric}METRIC)"] = result[f"{inch}({metric})"] = inch
        result[f"{metric}({inch})"] = inch
    return result


_PACKAGE_ALIASES = _package_aliases()


def _decimal(text):
    whole, _, fraction = text.partition(".")
    return (whole.lstrip("0") or "0") + ("." + fraction.rstrip("0")).rstrip(".")


def _measure(raw, *, outline=False):
    text = raw.upper().replace(" ", "")
    if match := _PITCH.fullmatch(text):
        return f"P={_decimal(match[1])} mm"
    if match := _DIAMETER.fullmatch(text):
        length = f" × L{_decimal(match[2])}" if match[2] else ""
        return f"Ø{_decimal(match[1])}{length} mm"
    size = _SIZE.fullmatch(text)
    if size and (size[3] or outline):
        return f"{_decimal(size[1])} × {_decimal(size[2])} mm"
    return raw


def _outline_name(body):
    name = f"{body[1]}-{body[2]}"
    if body[1] == "SOT":
        name = re.sub(r"^SOT-(\d+-\d+)L$", r"SOT-\1", name)
    return {"TO-236": "SOT-23", "SOT-23-3": "SOT-23",
            "SOT-323-3": "SOT-323", "SOT-523-3": "SOT-523"}.get(name, name)


def _body(head):
    text = head.upper().replace(" ", "")
    if text in _PACKAGE_ALIASES:
        return _PACKAGE_ALIASES[text]
    if text in _MOUNTS:
        return _MOUNTS[text]
    if match := _LEADED.fullmatch(text):
        mount, _, orientation = _MOUNTS[match[1]].partition(" ")
        return f"{mount}-{match[2]}P" + (f" {orientation}" if orientation else "")
    if match := _SMD.fullmatch(text):
        return "SMD" + match[1] + match[2] if match[2] else match[1]
    if match := _PINS.fullmatch(text):
        return f"{_MOUNTS[match[1]]}-{match[2]}P"
    base, bracket, suffix = text.partition("(")
    body = None if re.search(r"[0-9]\s+[a-zA-Z]{4,}", head) else _OUTLINE.fullmatch(base)
    if not body:
        return _measure(head)
    name = _outline_name(body)
    if not bracket:
        return name
    if not suffix.endswith(")"):
        return head
    qualifier = suffix[:-1]
    if _SIZE.fullmatch(qualifier):
        return f"{name} ({_measure(qualifier, outline=True)})"
    other = _OUTLINE.fullmatch(qualifier)
    if other and _outline_name(other) == name:
        return name
    return head


def package_label(raw):
    """Retain axis order, lead counts, exposed pads and mount orientation."""
    if _HAN.search(raw):
        raw = raw.replace("，", ",").replace("（", "(").replace("）", ")")
        raw = raw.replace("(交错脚)", ", staggered pins")
    head, *extra = (part.strip() for part in raw.split(","))
    name = _body(head)
    if name == "SMD":
        for orientation in ("卧贴", "立贴", "侧贴", "反贴"):
            if orientation in extra:
                name = _MOUNTS[orientation]
                extra.remove(orientation)
                break
    labels = [name, *(_measure(q) for q in extra)]
    if not _HAN.search(raw):
        return ", ".join(labels)
    # Some package cells contain vendor prose or shipping instructions. Never
    # infer a footprint from a partial translation of an unknown description.
    for i, label in enumerate(labels):
        if _HAN.search(label):
            labels[i] = _HAN_WORD.sub(_package_term, label).strip()
    result = ", ".join(labels)
    return "Unclassified" if _HAN.search(result) else result


def _package_term(match):
    key = match[0]
    if key in _DESCRIPTORS or key in _MOUNTS:
        return " " + (_DESCRIPTORS.get(key) or _MOUNTS[key]) + " "
    return key


# Only explicit quantities of the expected physical dimension are comparable.
_UNITS = {name: unit for unit, names in MEASUREMENTS.items() for name in names}
_PREFIXES = {exp: prefix for prefix, exp in SCALES.items() if prefix not in ("K", "μ", "u")}
_MOUNT_VALUES = {
    "through hole": "THT", "through-hole": "THT", "plugin": "THT", "插件": "THT",
    "surface mount": "SMD", "surface mount (smd)": "SMD", "smt": "SMD", "贴片": "SMD",
    "right-angle": "Right Angle", "right angle": "Right Angle", "弯插": "Right Angle",
    "bend insert": "Right Angle", "panel mounting": "Panel Mount", "panel mount": "Panel Mount",
    "top-mount": "Top Mount", "top view mount": "Top Mount", "top mount": "Top Mount",
    "clamping plate": "Clamp plate", "standing paste": "SMD (vertical)",
    "surface mount,vertical": "SMD (vertical)", "surface mount, vertical": "SMD (vertical)",
    "surface mount, right angle": "SMD (right angle)",
}
_COLORS = {
    "amber color": "Amber", "cool white": "Cool White", "cold white": "Cool White",
    "emerald": "Emerald Green", "emerald green": "Emerald Green",
    "orange-red": "Orange Red", "orange red": "Orange Red",
    **{val.casefold(): val for val in ("Red", "Green", "Blue", "White", "Black", "Amber",
                                      "Yellow", "Orange", "Pink", "RGB", "Warm White", "Natural White")},
    **{key: val for key, val in _DESCRIPTORS.items() if key.endswith("色")},
}
_LABELS = {
    "Mounting Type": _MOUNT_VALUES, "Mounting Style": _MOUNT_VALUES,
    "Color": _COLORS, "Emitted Color": _COLORS,
    "Number of Rows": {"single row": "1", "double row": "2", "dual row": "2", "triple row": "3"},
    "Contact Plating": {"lead-tin": "Tin-Lead", "tin-lead": "Tin-Lead", "铅锡": "Tin-Lead",
                        "tinning": "Tin", "镀锡": "Tin", "镀金": "Gold", "镀银": "Silver"},
    "Diode Configuration": {
        "1 independent": "Single", "discrete diode": "Single", "single": "Single",
        "1 pair common cathode": "Dual Common Cathode", "1 pair of common cathodes": "Dual Common Cathode",
        "1 pair common anode": "Dual Common Anode", "1 pair of common anodes": "Dual Common Anode",
    },
}
_TEMPERATURE = {"Operating Temperature", "Storage Temperature", "Operating Junction Temperature Range"}
_TEMPERATURE_RANGE = re.compile(r"([+-]?[0-9]+(?:\.\d+)?)\s*°C\s*(?:~|～|to|…)\s*([+-]?[0-9]+(?:\.\d+)?)\s*°C")
NORMALIZED_FIELDS = frozenset(_UNITS) | {"Package"} | _LABELS.keys() | _TEMPERATURE


def attribute_value(name, raw):
    if name in METADATA or name == "LCSC Part Number":
        return raw
    if name in REVIEWED_VALUES:
        raw = REVIEWED_VALUES[name].get(raw, raw)
    value = _normalize(name, raw) if name in NORMALIZED_FIELDS else raw
    return technical_label(name, value)


@lru_cache(maxsize=16384)
def _normalize(name, raw):
    if name == "Package":
        return package_label(raw)
    text = raw.strip()
    if name in _LABELS:
        if name == "Emitted Color" and "," in text:
            return ", ".join(_COLORS.get(v.strip().casefold(), v.strip()) for v in text.split(","))
        return _LABELS[name].get(text.casefold(), text)
    if name in _TEMPERATURE:
        text = text.replace("℃", "°C")
        if match := _TEMPERATURE_RANGE.fullmatch(text):
            return f"{match[1].lstrip('+')}°C ~ {match[2].lstrip('+')}°C"
        return text
    unit = _UNITS[name]
    if len(text) > 28 or (len(text) > 1 and text[1] in "+-"):
        return raw
    sign = text[:1] if text.startswith(("±", "+", "-")) else ""
    value = parse_quantity(unit, text[len(sign):])
    if value is None:
        return raw
    if unit in FIXED_UNITS:
        return sign + _decimal(format(value, "f")) + unit
    # Keep electrolytics in µF and avoid rounding distinct values into one choice.
    maximum = -6 if unit == "F" else 9
    power = max(-12, min(maximum, value.adjusted() // 3 * 3)) if value else 0
    digits = _decimal(format(value.scaleb(-power), "f"))
    return sign + digits + _PREFIXES[power] + unit


ALIASES = {
    "Nominal Capacitance": "Capacitance",
    "DC Resistance(DCR)": "DC Resistance (DCR)",
    "Equivalent Series Resistance(ESR)": "Equivalent Series Resistance (ESR)",
    "Voltage - Supply": "Supply Voltage",
    "Current - Supply": "Supply Current",
    "Voltage - DC Reverse(Vr)": "Reverse Voltage (Vr)",
    "Current - DC Forward(If)": "Forward Current",
    "Current - Collector(Ic)": "Collector Current (Ic)",
    "Antistatic Capacity": "ESD Withstand Voltage",
    "Antistatic Ability": "ESD Withstand Voltage",
    "Installation Method": "Mounting Style",
    "Installation method": "Mounting Style",
    "φD": "Diameter",
    "Voltage Rating": "Voltage Rated",
    "Rated Voltage": "Voltage Rated",
    "Rated Current": "Current Rating",
    "Voltage - Forward(Vf)": "Forward Voltage (VF)",
    "Forward Voltage": "Forward Voltage (VF)",
    "Power Dissipation (Pd)": "Power Dissipation",
    "Pd - Power Dissipation": "Power Dissipation",
    "Operating Temperature Range": "Operating Temperature",
    "Power(Watts)": "Power",
    "Drain Source Voltage (Vdss)": "Drain to Source Voltage",
    "Current - Continuous Drain(Id)": "Continuous Drain Current (Id)",
    "moq": "Minimum Order Quantity (MOQ)",
    "number": "LCSC Part Number",
    "order_multiple": "Order Multiple",
    "packaging": "Packaging Type",
    "packaging_num": "Pieces per Package",
    "packaging_unit": "Packaging Unit",
    "sell_unit": "Sales Unit",
    "quantity": "LCSC Stock",
    "quantity1": "LCSC Quantity 1",
    "quantity3": "LCSC Quantity 3",
    "whs-hk": "Warehouse Stock (HK)",
    "whs-js": "Warehouse Stock (JS)",
    "whs-zh": "Warehouse Stock (ZH)",
    "rohs": "RoHS Compliance",
    "isPreSale": "Preorder",
    "title": "Product Name",
    "Material_ Shell": "Shell Material",
    "Output_ type": "Output Type",
}
METADATA = {"Last known", "id", "category", "subcategory", "description", "datasheet",
            "manufacturer", "package", "mpn", "images", "image", "url", "lcsc"}


def _reviewed_rules():
    # Model suggestions and review reports are never loaded by the builder.
    data = json.loads(Path(__file__).with_name("approved_labels.json").read_text(encoding="utf-8"))
    names = data["names"]
    values = data["values"]
    reserved = METADATA | {"Manufacturer", "LCSC Part Number", "Product Name", "Package"}
    if (names.keys() & (reserved | ALIASES.keys()) or set(names.values()) & reserved
            or (values.keys() & (reserved - {"Package"}))):
        raise ValueError("Reviewed rules may not overwrite metadata or built-in keys")
    for mapping in [{**ALIASES, **names}, *values.values()]:
        for raw, label in mapping.items():
            if not raw.strip() or not label.strip() or HAN.search(label) or label in mapping:
                raise ValueError(f"Invalid or chained catalog alias {raw!r} -> {label!r}")
    return names, values


_REVIEWED_NAMES, REVIEWED_VALUES = _reviewed_rules()
ALIASES.update(_REVIEWED_NAMES)


@lru_cache(maxsize=8192)
def attribute_name(key):
    if key in METADATA:
        return key
    if key in ALIASES:
        return ALIASES[key]
    if re.fullmatch(r"[a-z][a-z0-9 _-]*", key):
        return " ".join(word if word in {"and", "of", "per"} else word.capitalize()
                        for word in key.replace("_", " ").split())
    return key


def normalize_attributes(values):
    """Canonicalize once before serialization. Keep conflicting observations distinct."""
    result = {}
    sources = {}
    for key, value in values.items():
        name = attribute_name(key)
        if isinstance(value, str):
            field = "Package" if name == "package" else name
            value = attribute_value(field, value)
        if name in result:
            if result[name] == value:
                continue
            if key != name:
                result[key] = value
                continue
            result[sources[name]] = result[name]
        result[name] = value
        sources[name] = key
    return result
