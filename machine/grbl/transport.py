"""Bytes to and from the board, and finding which port it is on.

A transport knows nothing about what the bytes mean. ``SerialTransport`` is the
real USB port; ``machine.sim.SimTransport`` is a simulated board behind the same
interface.
"""
from dataclasses import dataclass
from typing import List, Optional, Protocol

from machine.grbl.errors import TransportError

# The PicoBOB is an RP2040, whose USB serial normally reports Raspberry Pi's
# vendor id. To verify on the real board (plans/machine-control/hardware.md).
LIKELY_VENDOR_IDS = (0x2E8A,)
BAUD_RATE = 115200  # ignored by USB serial, but pyserial wants one


class Transport(Protocol):
    """What the link needs from a connection."""

    name: str

    def open(self) -> None: ...

    def close(self) -> None: ...

    def write(self, data: bytes) -> None: ...

    def read(self, timeout: float) -> bytes:
        """Whatever has arrived, waiting up to ``timeout`` seconds. May be empty."""


@dataclass(frozen=True)
class PortInfo:
    device: str
    description: str
    vendor_id: Optional[int]
    product_id: Optional[int]

    @property
    def likely_board(self) -> bool:
        return self.vendor_id in LIKELY_VENDOR_IDS

    @property
    def usb_id(self) -> str:
        if self.vendor_id is None:
            return 'not USB'
        return f'{self.vendor_id:04X}:{self.product_id or 0:04X}'


def list_ports() -> List[PortInfo]:
    """Every serial port on this computer."""
    from serial.tools import list_ports as serial_ports
    return [PortInfo(port.device, port.description or '', port.vid, port.pid)
            for port in sorted(serial_ports.comports(), key=lambda port: port.device)]


def find_board() -> PortInfo:
    """The one port that looks like the board, by USB identity."""
    candidates = [port for port in list_ports() if port.likely_board]
    if not candidates:
        raise TransportError(
            'No controller found on USB. Is the control box on and the cable in? '
            "Run 'python -m machine ports' to see every port, and use --port to pick one.")
    if len(candidates) > 1:
        devices = ', '.join(port.device for port in candidates)
        raise TransportError(f'More than one possible controller ({devices}). Pick one with --port.')
    return candidates[0]


class SerialTransport:
    """A USB serial port, through pyserial."""

    def __init__(self, device: str):
        self.name = device
        self._serial = None

    def open(self) -> None:
        import serial
        try:
            self._serial = serial.Serial(self.name, BAUD_RATE, timeout=0, write_timeout=2)
        except (serial.SerialException, OSError) as e:
            raise TransportError(f'Could not open {self.name}: {e}') from e

    def close(self) -> None:
        if self._serial is not None:
            try:
                self._serial.close()
            except Exception:
                pass
            self._serial = None

    def write(self, data: bytes) -> None:
        import serial
        if self._serial is None:
            raise TransportError(f'{self.name} is not open')
        try:
            self._serial.write(data)
        except (serial.SerialException, OSError) as e:
            raise TransportError(f'Lost the connection on {self.name}: {e}') from e

    def read(self, timeout: float) -> bytes:
        import serial
        if self._serial is None:
            raise TransportError(f'{self.name} is not open')
        try:
            self._serial.timeout = timeout
            first = self._serial.read(1)
            if not first:
                return b''
            return first + self._serial.read(self._serial.in_waiting)
        except (serial.SerialException, OSError, TypeError) as e:
            raise TransportError(f'Lost the connection on {self.name}: {e}') from e
