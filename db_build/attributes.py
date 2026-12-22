"""Canonical package and attribute values for the distributed catalog."""

from functools import lru_cache
import json
from pathlib import Path
import re

from .labels import HAN, technical_label
from .quantities import FIXED_UNITS, MEASUREMENTS, SCALES, parse_quantity

OUTLINE_PREFIX = (r"TSOT|SOT|SOD|TO|SC|TSSOP|MSOP|SSOP|VSSOP|SOP|SOIC|SO|TSOP|"
                  r"LQFP|TQFP|QFP|DFN|QFN|VQFN|WSON|DIP|PDIP|LGA|BGA")
# In these families the integer is a lead/ball count. Do not invert JEDEC
# designations like TO-220, SOT-23 or DO-214.
_COUNTED = (r"PLCC|[A-Z]{0,3}BGA|[LT]?QFP|[VTLUH]?QFN|[TVWLUH]?DFN|[PW]?SON|"
            r"[PTCS]?DIP|TSSOP|MSOP|SSOP|VSSOP|SOP|TSOP|SOIC|SOJ|LGA|WLCSP")
_COUNT_FIRST = re.compile(rf"([1-9]\d{{0,3}})[-_]({_COUNTED})")
_COUNT_LAST = re.compile(rf"({_COUNTED})[-_]?([1-9]\d{{0,3}})")
_CASE_CODE = re.compile(r"(?:LED|RES|CAP|IND|R|L|C)[-_]?(01005|\d{4})|(01005|\d{4})[-_]?(?:LED|RES|CAP|IND|R|L|C)")
_CHIP_SIZES = frozenset("01005 0201 0402 0603 0805 1008 1206 1210 1808 1812 2010 2220 2225 2512".split())

_MOUNTS = {
    "插件": "THT", "THROUGHHOLE": "THT", "THROUGH-HOLE": "THT", "THT": "THT",
    "THOUGHHOLE": "THT", "THRUHOLE": "THT", "THRU-HOLE": "THT", "THROUGHOLE": "THT",
    "TTHROUGHHOLE": "THT", "TROUGHHOLE": "THT", "THROUGH-HOLETECHNOLOGY": "THT",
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
    **json.loads(Path(__file__).with_name("package_terms.json").read_text(encoding="utf-8")),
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
    "母": "Female", "公": "Male", "孔": "Holes", "位": "Positions", "脚": "Pins", "针": "Pins",
    "座": "Socket", "线径": "Wire diameter", "线": "Wire", "总高": "Total height",
    "端子": "Terminal", "双针": "Dual pin", "管": "Tube", "卡": "Card", "封装": "Package",
    "方孔": "Square hole", "圆孔": "Round hole", "缺": "Missing", "尺寸": "Size", "度": "Degrees",
    "黑": "Black", "白": "White", "红": "Red", "橙": "Orange", "绿": "Green", "蓝": "Blue",
    "綠色": "Green", "黄": "Yellow", "白光": "White light", "翠绿": "Emerald green",
    "绿灯": "Green LED", "红灯": "Red LED", "灯": "Lamp", "蓝灯": "Blue LED",
    "表贴": "SMD", "线材": "Wire", "转接板": "Adapter board", "电源线": "Power cable",
    "散热器": "Heatsink", "铝散热器": "Aluminum heatsink", "电容": "Capacitor",
    "高座": "High socket", "共模滤波器": "Common-mode filter", "贴片螺柱": "SMD stud",
    "手焊": "Hand soldered", "直角": "Right angle", "铜片": "Copper strip", "镍片": "Nickel strip",
    "垫片": "Washer", "漆包线": "Enamelled wire", "接插件": "Connector", "拨码开关": "DIP switch",
    "双排母座": "Dual-row socket", "排针插件": "THT pin header", "耳机接口": "Headphone jack",
    "硅胶线": "Silicone wire", "端子线": "Terminal wire", "直插瓷片电容": "THT ceramic capacitor",
    "型": "Type", "芯": "Cores", "双向": "Bidirectional", "测试座": "Test socket",
    "红光": "Red light", "暖白": "Warm white", "蓝光": "Blue light", "绿光": "Green light",
    "橙光": "Orange light", "高亮": "High brightness", "双色": "Bicolor",
    "翻盖式": "Flip-top", "直插排母": "THT socket header", "耳机座": "Headphone jack",
    "贴片插座": "SMD socket", "双": "Dual", "无源": "Passive", "双排针": "Dual row header",
    "直脚": "Straight pins", "弯脚": "Bent pins", "板对板连接器": "Board-to-board connector",
    "间隔柱": "Spacer", "双槽": "Dual slot", "按键": "Button", "镀金": "Gold plated",
    "带锁扣": "With latch", "棕色": "Brown", "针座": "Pin header", "功率电感": "Power inductor",
    "立贴排针": "Vertical SMD pin header", "弹簧": "Spring", "铝基板": "Aluminum substrate",
    "铜镀锡": "Tin-plated copper", "排阻": "Resistor array", "焊接": "Solder",
    "网口变压器": "Ethernet transformer", "共阴": "Common cathode", "共阳": "Common anode",
    "防水": "Waterproof", "通孔": "Through hole", "无柱": "Without posts",
    "电位器": "Potentiometer", "立式贴片": "Vertical SMD", "拨动开关": "Slide switch",
    "针长": "Pin length", "排距": "Row spacing", "厚度": "Thickness", "定制": "Custom",
    "集成电路": "IC", "定位柱": "Locating post", "电解电容": "Electrolytic capacitor",
    "音频连接器": "Audio connector", "侧发光": "Side emitting", "接口": "Interface",
    "弯针座": "Right-angle header", "黄线": "Yellow wire", "正极": "Positive",
    "铜块": "Copper block", "紫色": "Purple", "发光二极管": "LED", "沉板式": "Mid-mount",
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
    if match := _CASE_CODE.fullmatch(text):
        code = match[1] or match[2]
        if "LED" in text or code in _CHIP_SIZES:
            return code
    base, bracket, suffix = text.partition("(")
    if match := _COUNT_FIRST.fullmatch(base):
        base = match[2] + "-" + match[1]
    if match := _COUNT_LAST.fullmatch(base):
        outline = match[1] + "-" + match[2]
        if not bracket:
            return outline
        if suffix.endswith(")") and _SIZE.fullmatch(suffix[:-1]):
            return f"{outline} ({_measure(suffix[:-1], outline=True)})"
    body = None if re.search(r"[0-9]\s+[a-zA-Z]{4,}", head) else _OUTLINE.fullmatch(base)
    if not body:
        return _measure(head)
    name = _outline_name(body)
    if not bracket:
        return _PACKAGE_ALIASES.get(name, name)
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
    original = raw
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
    return original if _HAN.search(result) else result


def _package_term(match):
    key = match[0]
    if key in _DESCRIPTORS or key in _MOUNTS:
        return " " + (_DESCRIPTORS.get(key) or _MOUNTS[key]) + " "
    return key


@lru_cache(maxsize=32768)
def _package_fields(package):
    """Extract explicit information only. JLC's solder-joint estimate is not a pin count."""
    result = {}
    if HAN.search(package):
        return result
    body, *details = package.split(", ")
    if match := re.fullmatch(r"(?:SMD)?(01005|[0-9]{4})(?:-[1-9]\d*P)?", body):
        result["Package Size"] = match[1]
    if match := re.fullmatch(r"(THT|SMD)(?:[0-9]{4})?(?:-([1-9]\d*)P)?(?: \([a-z ]+\))?", body):
        result["Mounting Style"] = match[1]
        if match[2]:
            result["Number of Pins"] = match[2]
    if match := _COUNT_LAST.fullmatch(body.partition(" (")[0]):
        result["Number of Pins"] = match[2]
    pitches = {item[2:-3] for item in details + [body] if re.fullmatch(r"P=\d+(?:\.\d+)? mm", item)}
    if len(pitches) == 1:
        result["Pitch"] = pitches.pop() + "mm"
    return result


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


@lru_cache(maxsize=65536)
def attribute_value(name, raw):
    if name in METADATA or name == "LCSC Part Number":
        return raw
    if name in REVIEWED_VALUES:
        raw = REVIEWED_VALUES[name].get(raw, raw)
    value = _normalize(name, raw) if name in NORMALIZED_FIELDS or _unit_for(name) else raw
    value = technical_label(name, value)
    # Never group unrelated supplier strings behind a shared placeholder or
    # return a partially translated value. Keep qualifiers and punctuation.
    if not value or HAN.search(value):
        return raw
    if name in REVIEWED_VALUES:
        value = REVIEWED_VALUES[name].get(value, value)
    return value


# The field determines the unit. Never interpret identifiers, package codes or
# qualified measurements as bare quantities simply because they end in V or A.
_DIMENSIONS = [
    (re.compile(pattern, re.I), unit) for pattern, unit in (
        (r"voltage|\b[Vv](?:f|ceo|ds|gs|in|out)\b", "V"),
        (r"current|\b(?:id|io|if|ic|ipp)\b", "A"),
        (r"capacitance|\bcapacitive load\b", "F"),
        (r"resistance|impedance|rds\(on\)", "Ω"),
        (r"inductance", "H"), (r"frequency|bandwidth|clock rate", "Hz"),
        (r"\bpower\b|wattage", "W"), (r"charge\b", "C"),
        (r"\btime\b|delay|timeout|duration|pulse width", "s"),
        (r"width|height|length|spacing|pitch|diameter|thickness|distance", "mm"),
        (r"\benergy\b", "J"), (r"wavelength", "nm"),
    )
]


@lru_cache(maxsize=4096)
def _unit_for(name):
    if name in _UNITS:
        return _UNITS[name]
    if "wavelength" in name.lower():
        return "nm"
    return next((unit for pattern, unit in _DIMENSIONS if pattern.search(name)), None)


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
    unit = _unit_for(name)
    if "~" in text or "～" in text:
        bounds = re.split(r"\s*[~～]\s*", text)
        if len(bounds) == 2 and all(parse_quantity(unit, v) is not None for v in bounds):
            return "~".join(_normalize(name, v) for v in bounds)
        return raw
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
    # Normalize known spellings only. Future vendor keys can contain codes.
    return ALIASES.get(key, key)


# These literal translations have contradictory examples. Only disambiguate
# when the same part's source description independently names one option.
_MOUNT_HINTS = {
    "Brick nogging": "SMD (vertical)",
    "Positive Stick": "Top Mount", "Positive post": "Top Mount",
    "Counterpost": "Reverse Mount", "Side Adhesive": "Side Mount",
    "Side sticker": "Side Mount", "Side stickers": "Side Mount",
}
_MOUNT_PATTERNS = {
    "SMD (vertical)": re.compile(r"\bsurface mount,\s*vertical\b", re.I),
    "Top Mount": re.compile(r"\btop(?: view)?[- ]mount\b", re.I),
    "Side Mount": re.compile(r"\bside(?: view)?[- ]mount\b", re.I),
    "Reverse Mount": re.compile(r"\breverse[- ]mount\b", re.I),
}
_OTHER_MOUNT = re.compile(r"\b(?:THT|through[- ]hole|right[- ]angle|horizontal)\b", re.I)
_GENDER_HINTS = {"Mother": "Female", "Public": "Male"}
_GENDER = re.compile(r"\b(?:male|female)\b", re.I)


def _from_description(field, value, description, package):
    if field == "Mounting Style" and value in _MOUNT_HINTS:
        if _OTHER_MOUNT.search(description) or _OTHER_MOUNT.search(package):
            return value
        expected = _MOUNT_HINTS[value]
        matches = {key for key, pattern in _MOUNT_PATTERNS.items() if pattern.search(description)}
        if matches == {expected}:
            return expected
    elif field == "Gender" and value in _GENDER_HINTS:
        expected = _GENDER_HINTS[value]
        if {s.title() for s in _GENDER.findall(description)} == {expected}:
            return expected
    return value


def normalize_attributes(values, *, package="", description=""):
    """Canonicalize once before serialization. Keep conflicting observations distinct."""
    result = {}
    sources = {}
    for key, value in values.items():
        name = attribute_name(key)
        if isinstance(value, str):
            field = "Package" if name == "package" else name
            value = attribute_value(field, value)
            if description and field in ("Mounting Style", "Gender"):
                value = _from_description(field, value, description, package)
        if name in result:
            if result[name] == value:
                continue
            if key != name:
                result[key] = value
                continue
            result[sources[name]] = result[name]
        result[name] = value
        sources[name] = key
    if package:
        for name, value in _package_fields(package).items():
            if result.get(name) in (None, "", "-", "—", "null", "N/A"):
                result[name] = value
    return result
