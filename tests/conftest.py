"""
Stub out hardware and third-party dependencies so src/ modules can be
imported in a plain CI environment (no BLE adapter, no tshark, no rich, etc.).
"""

import sys
import types
from unittest.mock import MagicMock
from pathlib import Path

# Make src/ importable
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))


def _stub(name: str) -> types.ModuleType:
    m = types.ModuleType(name)
    m.__spec__ = None
    return m


# Third-party packages the src modules import at the top level
_STUBS = [
    "rich", "rich.table", "rich.live", "rich.panel", "rich.console",
    "pyfiglet",
    "requests",
    "scapy", "scapy.all", "scapy.layers", "scapy.layers.dot11",
    "manuf",
    "gps3",
    "bleak",
]

for _name in _STUBS:
    sys.modules.setdefault(_name, _stub(_name))

# Concrete attributes accessed at import time
_rc = sys.modules["rich.console"]
if not hasattr(_rc, "Console"):
    _rc.Console = MagicMock

_rt = sys.modules["rich.table"]
if not hasattr(_rt, "Table"):
    _rt.Table = MagicMock

_rl = sys.modules["rich.live"]
if not hasattr(_rl, "Live"):
    _rl.Live = MagicMock

_rp = sys.modules["rich.panel"]
if not hasattr(_rp, "Panel"):
    _rp.Panel = MagicMock

# scapy.all is imported with `from scapy.all import sniff, RadioTap, ...`
_scapy_all = sys.modules["scapy.all"]
for _attr in ("sniff", "RadioTap"):
    if not hasattr(_scapy_all, _attr):
        setattr(_scapy_all, _attr, MagicMock)

# scapy.layers.dot11 is imported with `from scapy.layers.dot11 import ...`
_scapy_dot11 = sys.modules["scapy.layers.dot11"]
for _attr in ("Dot11Elt", "Dot11Beacon"):
    if not hasattr(_scapy_dot11, _attr):
        setattr(_scapy_dot11, _attr, MagicMock)

_bleak = sys.modules["bleak"]
if not hasattr(_bleak, "BleakScanner"):
    _bleak.BleakScanner = MagicMock

_manuf = sys.modules["manuf"]
if not hasattr(_manuf, "MacParser"):
    _manuf.MacParser = MagicMock

_gps3_pkg = sys.modules["gps3"]
if not hasattr(_gps3_pkg, "gps3"):
    _gps3_pkg.gps3 = _stub("gps3.gps3")
