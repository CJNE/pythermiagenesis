"""
Python wrapper for getting data from Thermie Genesis heatpump using Modbus TCP
"""

import logging

import datetime
import asyncio
from contextlib import contextmanager
from decimal import Decimal
from numbers import Real

from time import sleep

from datetime import timedelta
from operator import itemgetter, attrgetter
import logging

from pyModbusTCP.client import ModbusClient
from pyModbusTCP.utils import *

from .const import *
from struct import unpack

_LOGGER = logging.getLogger(__name__)


class ThermiaException(Exception):
    def __init__(self, code=None, *args, **kwargs):
        self.message = ""
        if isinstance(code, str):
            args = (code,) + args
        super().__init__(*args, **kwargs)
        if code is not None:
            self.code = code
            if isinstance(code, str):
                self.message = self.code
                return


class ThermiaConnectionError(ThermiaException):
    pass


class ThermiaReadError(ThermiaConnectionError):
    """A Modbus read failed; no new snapshot was published."""


class ThermiaWriteError(ThermiaConnectionError):
    """A Modbus write was not acknowledged; its outcome may be uncertain."""


def num_to_bin(value):
    if value > -1:
        return value
    return 65536 + value


class ThermiaGenesis:  # pylint:disable=too-many-instance-attributes
    """Main class to perform modbus requests to heat pump."""

    def __init__(self, host, port=502, kind="inverter", delay=0.1, max_registers=16):
        """Initialize."""

        self.data = {}
        self._client = ModbusClient(host, port=port, unit_id=1, auto_open=True)
        self.firmware = None
        if kind == MODEL_MEGA:
            self.model = "Mega"
        else:
            self.model = "Diplomat Inverter"
        self._host = host
        self._port = port
        self._kind = kind
        self._delay = delay
        self.MAX_REGISTERS = max_registers

    def close(self):
        """Close the Modbus socket. Safe to call again after an operation."""
        self._client.close()

    @contextmanager
    def _connection(self):
        """Close on every exit, without masking an operation's exception."""
        try:
            if not self._client.is_open():
                _LOGGER.info(
                    "Attempting to open a Modbus TCP connection to %s:%s",
                    self._host,
                    self._port,
                )
                message = f"Failed to connect to {self._host}:{self._port}"
                try:
                    connected = self._client.open()
                except Exception as err:
                    raise ThermiaConnectionError(message) from err
                if not connected:
                    raise ThermiaConnectionError(message)
            yield
        except BaseException:
            # Includes cancellation, even on Python versions where it does not
            # inherit from Exception. Keep the original error and its cause.
            try:
                self.close()
            except Exception:
                _LOGGER.warning("Failed to close Modbus socket", exc_info=True)
            raise
        else:
            self.close()

    async def async_set(self, register, value):
        """Write once; raise ThermiaWriteError if not acknowledged."""
        await self._set_data(register, value)

    async def async_update(self, register_types=REG_TYPES, only_registers=None):
        """Publish a complete poll, or raise and keep the previous snapshot."""
        register_types = set(register_types)
        with self._connection():
            if only_registers is not None:
                use_registers = only_registers
            else:
                use_registers = [
                    name for name, meta in REGISTERS.items()
                    if meta[self._kind] and meta.get(KEY_DEFAULT_POLL, True)
                ]
            # Keep chunks ordered by register type and address.
            use_registers = sorted(
                (
                    name for name in use_registers
                    if REGISTERS[name][KEY_REG_TYPE] in register_types
                ),
                key=lambda name: (
                    REGISTERS[name][KEY_REG_TYPE], REGISTERS[name][KEY_ADDRESS]
                ),
            )
            data = await self._get_data(use_registers)

        self.data = data
        version_registers = (
            ATTR_INPUT_SOFTWARE_VERSION_MAJOR,
            ATTR_INPUT_SOFTWARE_VERSION_MINOR,
            ATTR_INPUT_SOFTWARE_VERSION_MICRO,
        )
        if all(name in data for name in version_registers):
            self.firmware = ".".join(str(data[name]) for name in version_registers)
        return data

    @property
    def available(self):
        """Return True is data is available."""
        return bool(self.data)

    async def _set_data(self, register, value):
        meta = REGISTERS[register]
        regtype = meta[KEY_REG_TYPE]
        address = meta[KEY_ADDRESS]
        scale = meta[KEY_SCALE]

        if regtype not in (REG_COIL, REG_HOLDING):
            raise ValueError(f"Register {register} cannot be changed")
        if not isinstance(value, (Real, Decimal)):
            raise TypeError(f"Register {register} requires a numeric value")
        if isinstance(value, Decimal) and not value.is_finite():
            raise ValueError(f"Register {register} requires a finite value")

        if regtype == REG_COIL:
            if value not in (0, 1):
                raise ValueError(f"Coil {register} requires a boolean or numeric 0/1")
            write = self._client.write_single_coil
            converted_value = bool(value)
        else:
            write = self._client.write_single_register
            minimum, maximum = (
                (-32768, 32767) if meta[KEY_DATATYPE] == TYPE_INT else (0, 65535)
            )
            # Quantize decimal float input, not its binary multiplication error.
            number = Decimal(str(value)) if isinstance(value, float) else value
            try:
                scaled_value = number * scale
                if not minimum <= scaled_value <= maximum:
                    raise ValueError(
                        f"Register {register} scaled value must be between "
                        f"{minimum} and {maximum}"
                    )
            except ArithmeticError as err:
                raise ValueError(f"Register {register} value is out of range") from err
            converted_value = round(scaled_value)
            if meta[KEY_DATATYPE] == TYPE_INT:
                converted_value = num_to_bin(converted_value)

        with self._connection():
            await asyncio.sleep(self._delay)
            _LOGGER.debug(
                "Set %s register %s at %s value %s (%s)",
                regtype, register, address, converted_value, value,
            )
            message = f"Failed to write {regtype} register {register} at address {address}"
            try:
                acknowledged = write(address, converted_value)
            except Exception as err:
                raise ThermiaWriteError(message) from err
            if not acknowledged:
                raise ThermiaWriteError(
                    f"{message} (Modbus error {self._client.last_error()})"
                )
        return value

    async def _get_data(self, registers):
        """Retrieve requested registers, resolving conditional reads first."""
        raw_data = {}
        if ATTR_HOLDING_FIXED_SYSTEM_SUPPLY_SET_POINT in registers:
            enable = ATTR_COIL_ENABLE_FIXED_SYSTEM_SUPPLY_SET_POINT
            # Resolve the prerequisite before building the remaining chunks,
            # never from cache. Only return its value if it was requested.
            prerequisite = await self._get_data([enable])
            if enable in registers:
                raw_data.update(prerequisite)
            registers = [
                name for name in registers
                if name != enable and (
                    name != ATTR_HOLDING_FIXED_SYSTEM_SUPPLY_SET_POINT
                    or prerequisite[enable]
                )
            ]
            # A disabled setpoint is deliberately absent, not a read failure.

        # Split into requests that reads up to self.MAX_REGISTERS within REGISTER_RANGES (register blocks) for the requested registers
        first_chunk_address = 0
        current_type = None
        chunks = []
        chunk = None
        for name in registers:
            meta = REGISTERS[name]

            reg_address = meta[KEY_ADDRESS]
            width = 2 if meta[KEY_DATATYPE] in (TYPE_LONG, TYPE_LONG_LE) else 1
            reg_end = reg_address + width - 1
            if (
                chunk == None  # First iteration
                or chunk[KEY_REG_TYPE] != meta[KEY_REG_TYPE]  # New register type
                or (reg_end - chunk["start"])
                >= self.MAX_REGISTERS  # Exceeds max number of registers per request
                or reg_end > chunk["range_end"]
            ):  # Address belongs to another register block
                if chunk != None:
                    chunks.append(chunk)
                start = meta[KEY_ADDRESS]
                chunk = {
                    KEY_REG_TYPE: meta[KEY_REG_TYPE],
                    "start": start,
                    "slots": {name: 0},
                }

                # An individual value stays intact even with max_registers=1.
                chunk["end"] = reg_end

                in_range = list(
                    filter(
                        lambda x: x[0] <= start and x[1] >= reg_end,
                        REGISTER_RANGES[self._kind][meta[KEY_REG_TYPE]],
                    )
                )
                if not in_range:
                    raise ThermiaReadError(
                        f"Cannot read {meta[KEY_REG_TYPE]} register {name} at address "
                        f"{start} length {width}: no configured block contains the whole value"
                    )
                chunk["range_end"] = in_range[0][1]

            else:
                chunk["slots"][name] = reg_address - start
                chunk["end"] = reg_end
        if chunk != None:
            chunks.append(chunk)
        _LOGGER.debug(
            f"Will make {len(chunks)} requests to read {len(registers)} registers"
        )

        for chunk in chunks:
            await asyncio.sleep(self._delay)
            start_address = chunk["start"]
            length = chunk["end"] - chunk["start"] + 1
            regtype = chunk[KEY_REG_TYPE]
            readers = {
                REG_COIL: self._client.read_coils,
                REG_DISCRETE_INPUT: self._client.read_discrete_inputs,
                REG_INPUT: self._client.read_input_registers,
                REG_HOLDING: self._client.read_holding_registers,
            }
            message = (
                f"Failed to read {regtype} at address {start_address} length {length}"
                f" ({', '.join(chunk['slots'])})"
            )
            _LOGGER.debug("Reading %s %s length %s", regtype, start_address, length)
            try:
                read_data = readers[regtype](start_address, length)
            except Exception as err:
                raise ThermiaReadError(message) from err
            # pyModbusTCP returns a list with the requested number of values,
            # or None on failure. Never decode or publish an incomplete chunk.
            if read_data is None or len(read_data) < length:
                raise ThermiaReadError(
                    f"{message} (Modbus error {self._client.last_error()})"
                )
            for i, (name, address) in enumerate(chunk["slots"].items()):
                info = REGISTERS[name]
                datatype = info[KEY_DATATYPE]
                scale = info[KEY_SCALE]
                val = read_data[address]
                if datatype == TYPE_LONG:
                    regs = read_data[address : (address + 2)]
                    val = word_list_to_long(regs)[0]
                elif datatype == TYPE_LONG_LE:
                    regs = read_data[address : (address + 2)]
                    val = word_list_to_long(regs, False)[0]
                elif datatype == TYPE_INT:
                    if val == 32767:
                        val = 0
                    if val > 32767:
                        val = val - 65536
                elif datatype == TYPE_STATUS:
                    status_str = "OFF"
                    if val == 1:
                        status_str = "Manual Operation"
                    elif val == 2:
                        status_str = "Defrost"
                    elif val == 3:
                        status_str = "Hot water"
                    elif val == 4:
                        status_str = "Heat"
                    elif val == 5:
                        status_str = "Cool"
                    elif val == 6:
                        status_str = "Pool"
                    elif val == 7:
                        status_str = "Anti legionella"
                    elif val == 8:
                        status_str = "Passive Cooling"
                    elif val == 98:
                        status_str = "Standby"
                    elif val == 99:
                        status_str = "No demand"
                    val = status_str

                if scale != 1:
                    val = val / scale
                raw_data[name] = val

        return raw_data
