"""Regression tests using the real library and a mocked Modbus transport only."""

import asyncio
from decimal import Decimal
from fractions import Fraction
from unittest.mock import Mock, call

import pytest

from pythermiagenesis import (
    ThermiaConnectionError,
    ThermiaException,
    ThermiaGenesis,
    ThermiaReadError,
    ThermiaWriteError,
)
from pythermiagenesis.const import (
    ATTR_COIL_ENABLE_FIXED_SYSTEM_SUPPLY_SET_POINT as ENABLE,
    ATTR_COIL_ENABLE_HEAT as HEAT,
    ATTR_HOLDING_COMFORT_WHEEL_SETTING as COMFORT,
    ATTR_HOLDING_FIXED_SYSTEM_SUPPLY_SET_POINT as FIXED,
    ATTR_INPUT_ROOM_TEMPERATURE_SENSOR as ROOM,
    ATTR_INPUT_SOFTWARE_VERSION_MAJOR as MAJOR,
    ATTR_INPUT_SOFTWARE_VERSION_MINOR as MINOR,
    ATTR_INPUT_SOFTWARE_VERSION_MICRO as MICRO,
    KEY_ADDRESS,
    KEY_DATATYPE,
    KEY_DEFAULT_POLL,
    KEY_REG_TYPE,
    KEY_SCALE,
    REGISTER_RANGES,
    REGISTERS,
    TYPE_LONG,
    TYPE_LONG_LE,
)


@pytest.fixture
def pump():
    """No transport method in this suite can contact a real heat pump."""
    thermia = ThermiaGenesis("192.0.2.1", delay=0)
    transport = Mock()
    transport.is_open.return_value = True
    transport.open.return_value = True
    transport.last_error.return_value = 1
    transport.read_coils.side_effect = lambda address, length: [True] * length
    transport.read_discrete_inputs.side_effect = lambda address, length: [False] * length
    transport.read_input_registers.side_effect = lambda address, length: [0] * length
    transport.read_holding_registers.side_effect = lambda address, length: [4500] * length
    transport.write_single_coil.return_value = True
    transport.write_single_register.return_value = True
    thermia._client = transport
    return thermia


def update(pump, registers):
    return asyncio.run(pump.async_update(only_registers=registers))


@pytest.mark.parametrize("register,value,method", [
    (HEAT, True, "write_single_coil"),
    (COMFORT, 21.5, "write_single_register"),
])
@pytest.mark.parametrize("response", [False, None])
def test_failed_write_is_not_success(pump, register, value, method, response):
    writer = getattr(pump._client, method)
    writer.return_value = response
    with pytest.raises(ThermiaConnectionError) as raised:
        asyncio.run(pump.async_set(register, value))
    assert register in str(raised.value)
    assert str(REGISTERS[register][KEY_ADDRESS]) in str(raised.value)
    assert "write" in str(raised.value).lower()
    assert isinstance(raised.value, ThermiaWriteError)
    writer.assert_called_once()  # Never retry a possibly applied write.
    pump._client.close.assert_called_once_with()


@pytest.mark.parametrize("register,method", [
    (HEAT, "write_single_coil"),
    (COMFORT, "write_single_register"),
])
@pytest.mark.parametrize("error", [OSError("socket failed"), RuntimeError("transport failed")])
def test_write_exception_keeps_cause(pump, register, method, error):
    writer = getattr(pump._client, method)
    writer.side_effect = error
    with pytest.raises(ThermiaConnectionError) as raised:
        asyncio.run(pump.async_set(register, 1))
    assert raised.value.__cause__ is error
    assert register in str(raised.value)
    writer.assert_called_once()
    pump._client.close.assert_called_once_with()


@pytest.mark.parametrize("kind", ["inverter", "mega"])
@pytest.mark.parametrize("register,value,method,encoded", [
    (HEAT, True, "write_single_coil", True),
    (HEAT, False, "write_single_coil", False),
    (HEAT, 0, "write_single_coil", False),
    (HEAT, 1, "write_single_coil", True),
    (HEAT, 0.0, "write_single_coil", False),
    (HEAT, 1.0, "write_single_coil", True),
    (HEAT, Decimal("0"), "write_single_coil", False),
    (HEAT, Fraction(1, 1), "write_single_coil", True),
    (COMFORT, 21.5, "write_single_register", 2150),
    (COMFORT, -5.5, "write_single_register", 65536 - 550),
    (COMFORT, -327.68, "write_single_register", 32768),
    (COMFORT, 327.67, "write_single_register", 32767),
    (COMFORT, -0.01, "write_single_register", 65535),
    (COMFORT, Decimal("20.15"), "write_single_register", 2015),
    (COMFORT, Fraction(1, 2), "write_single_register", 50),
    (COMFORT, True, "write_single_register", 100),
    ("holding_operational_mode", -32768, "write_single_register", 32768),
    ("holding_operational_mode", 32767, "write_single_register", 32767),
    (COMFORT, 327.669, "write_single_register", 32767),
    (COMFORT, -327.679, "write_single_register", 32768),
    (COMFORT, 20.15, "write_single_register", 2015),
    (COMFORT, -20.15, "write_single_register", 65536 - 2015),
    (COMFORT, 19.99, "write_single_register", 1999),
    (COMFORT, -19.99, "write_single_register", 65536 - 1999),
    (COMFORT, 1.005, "write_single_register", 100),
    (COMFORT, 1.015, "write_single_register", 102),
    (COMFORT, -1.005, "write_single_register", 65536 - 100),
    (COMFORT, -1.015, "write_single_register", 65536 - 102),
    (COMFORT, 20.154, "write_single_register", 2015),
    (COMFORT, 20.156, "write_single_register", 2016),
    (COMFORT, 0, "write_single_register", 0),
    ("holding_set_point_pool_hysteresis", 2.45, "write_single_register", 24),
    ("holding_set_point_pool_hysteresis", 2.55, "write_single_register", 26),
    ("holding_operational_mode", 2.5, "write_single_register", 2),
    ("holding_operational_mode", 3.5, "write_single_register", 4),
])
def test_successful_write_preserves_encoding(pump, kind, register, value, method, encoded):
    pump._kind = kind
    assert asyncio.run(pump.async_set(register, value)) is None
    getattr(pump._client, method).assert_called_once_with(
        REGISTERS[register][KEY_ADDRESS], encoded
    )
    assert not pump._client.read_coils.called
    assert not pump._client.read_holding_registers.called
    pump._client.close.assert_called_once_with()


@pytest.mark.parametrize("register,value,error", [
    (HEAT, "false", TypeError),
    (HEAT, "0", TypeError),
    (HEAT, None, TypeError),
    (HEAT, [], TypeError),
    (HEAT, 2, ValueError),
    (HEAT, -1, ValueError),
    (HEAT, 0.5, ValueError),
    (HEAT, float("nan"), ValueError),
    (HEAT, float("inf"), ValueError),
    (HEAT, Decimal("NaN"), ValueError),
    (HEAT, Decimal("sNaN"), ValueError),
    (COMFORT, "20.15", TypeError),
    (COMFORT, None, TypeError),
    (COMFORT, 1 + 0j, TypeError),
    (COMFORT, [], TypeError),
    (COMFORT, float("nan"), ValueError),
    (COMFORT, float("inf"), ValueError),
    (COMFORT, float("-inf"), ValueError),
    (COMFORT, Decimal("NaN"), ValueError),
    (COMFORT, Decimal("sNaN"), ValueError),
    (COMFORT, Decimal("Infinity"), ValueError),
    (COMFORT, Decimal("1e1000000"), ValueError),
    (COMFORT, -327.69, ValueError),
    (COMFORT, 327.68, ValueError),
    (COMFORT, 327.671, ValueError),
    (COMFORT, -327.681, ValueError),
    (COMFORT, 655.36, ValueError),
    (COMFORT, -(10 ** 400), ValueError),
    ("holding_operational_mode", -32769, ValueError),
    ("holding_operational_mode", 32768, ValueError),
])
def test_invalid_write_values_do_not_touch_transport(pump, register, value, error):
    pump._client.is_open.return_value = False
    with pytest.raises(error, match=register):
        asyncio.run(pump.async_set(register, value))
    assert pump._client.mock_calls == []


@pytest.mark.parametrize("value,expected", [
    (0, 0), (65535, 65535), (-1, None), (65536, None),
    (65534.6, 65535), (65535.1, None), (-0.1, None),
])
def test_unsigned_write_word_bounds(pump, monkeypatch, value, expected):
    meta = dict(REGISTERS[COMFORT], datatype="uint", scale=1)
    monkeypatch.setitem(REGISTERS, COMFORT, meta)
    if expected is None:
        with pytest.raises(ValueError, match=COMFORT):
            asyncio.run(pump.async_set(COMFORT, value))
        assert pump._client.mock_calls == []
    else:
        asyncio.run(pump.async_set(COMFORT, value))
        pump._client.write_single_register.assert_called_once_with(meta[KEY_ADDRESS], expected)


@pytest.mark.parametrize("last_error", [0, 1])
@pytest.mark.parametrize("response", [None, [], [0]])
def test_failed_later_chunk_does_not_publish_partial_snapshot(pump, response, last_error):
    previous = {HEAT: False, ROOM: 20}
    pump.data = previous
    pump.firmware = "old"
    pump._client.last_error.return_value = last_error
    pump._client.read_input_registers.side_effect = None
    pump._client.read_input_registers.return_value = response
    with pytest.raises(ThermiaConnectionError) as raised:
        update(pump, [HEAT, MAJOR, MINOR, MICRO, ROOM])
    assert "input" in str(raised.value)
    assert "length" in str(raised.value)
    assert isinstance(raised.value, ThermiaReadError)
    assert pump.data is previous
    assert pump.firmware == "old"
    pump._client.read_coils.assert_called_once()
    pump._client.close.assert_called_once_with()


@pytest.mark.parametrize("register,method", [
    (HEAT, "read_coils"),
    ("dinput_alarm_active_class_a", "read_discrete_inputs"),
    (ROOM, "read_input_registers"),
    (COMFORT, "read_holding_registers"),
])
@pytest.mark.parametrize("response", [None, []])
def test_each_read_type_rejects_failed_response(pump, register, method, response):
    reader = getattr(pump._client, method)
    reader.side_effect = None
    reader.return_value = response
    with pytest.raises(ThermiaConnectionError):
        update(pump, [register])
    assert pump.data == {}
    pump._client.close.assert_called_once_with()


@pytest.mark.parametrize("register,method", [
    (HEAT, "read_coils"),
    ("dinput_alarm_active_class_a", "read_discrete_inputs"),
    (ROOM, "read_input_registers"),
    (COMFORT, "read_holding_registers"),
])
def test_read_exception_keeps_cause(pump, register, method):
    error = OSError("socket failed")
    getattr(pump._client, method).side_effect = error
    with pytest.raises(ThermiaConnectionError) as raised:
        update(pump, [register])
    assert raised.value.__cause__ is error
    assert register in str(raised.value)
    pump._client.close.assert_called_once_with()


@pytest.mark.parametrize("kind", ["inverter", "mega"])
@pytest.mark.parametrize("cached", [None, False, True])
@pytest.mark.parametrize("enabled", [False, True])
@pytest.mark.parametrize("include_enable", [False, True])
def test_fixed_supply_uses_current_prerequisite(pump, kind, cached, enabled, include_enable):
    pump._kind = kind
    if cached is not None:
        pump.data = {ENABLE: cached, FIXED: 99}
    pump._client.read_coils.side_effect = lambda address, length: [enabled] * length
    registers = [FIXED, ENABLE] if include_enable else [FIXED]
    expected = {FIXED: 45.0} if enabled else {}
    if include_enable:
        expected[ENABLE] = enabled
    assert update(pump, registers) == expected
    assert pump.data == expected
    pump._client.read_coils.assert_called_once_with(REGISTERS[ENABLE][KEY_ADDRESS], 1)
    if enabled:
        pump._client.read_holding_registers.assert_called_once_with(
            REGISTERS[FIXED][KEY_ADDRESS], 1
        )
        coil_call = call.read_coils(REGISTERS[ENABLE][KEY_ADDRESS], 1)
        holding_call = call.read_holding_registers(REGISTERS[FIXED][KEY_ADDRESS], 1)
        assert pump._client.mock_calls.index(coil_call) < pump._client.mock_calls.index(holding_call)
    else:
        pump._client.read_holding_registers.assert_not_called()
    pump._client.close.assert_called_once_with()


def test_fixed_supply_transitions_and_filtering(pump):
    pump._client.read_coils.side_effect = [[True], [False], [True]]
    for enabled in (True, False, True):
        expected = {COMFORT: 45.0}
        if enabled:
            expected[FIXED] = 45.0
        assert update(pump, [FIXED, COMFORT]) == expected
        assert pump.data == expected
    assert pump._client.read_coils.call_count == 3
    # Filtering must not leak the implicit prerequisite or stale setpoint.
    assert ENABLE not in pump.data
    pump._client.read_input_registers.assert_not_called()


def test_failed_dependency_is_not_an_intentional_skip(pump):
    previous = {ENABLE: True, FIXED: 45}
    pump.data = previous
    pump._client.read_coils.side_effect = None
    pump._client.read_coils.return_value = None
    with pytest.raises(ThermiaConnectionError):
        update(pump, [FIXED])
    assert pump.data is previous
    pump._client.read_holding_registers.assert_not_called()
    pump._client.close.assert_called_once_with()


def test_unrelated_filter_does_not_read_prerequisite(pump):
    assert update(pump, [COMFORT]) == {COMFORT: 45.0}
    pump._client.read_coils.assert_not_called()


@pytest.mark.parametrize("operation", ["read", "write"])
@pytest.mark.parametrize("open_result", [False, OSError("connect failed")])
def test_connection_failure_always_closes(pump, operation, open_result):
    pump._client.is_open.return_value = False
    if isinstance(open_result, Exception):
        pump._client.open.side_effect = open_result
    else:
        pump._client.open.return_value = open_result
    with pytest.raises(ThermiaConnectionError) as raised:
        if operation == "read":
            update(pump, [HEAT])
        else:
            asyncio.run(pump.async_set(HEAT, True))
    assert "192.0.2.1:502" in str(raised.value)
    if isinstance(open_result, Exception):
        assert raised.value.__cause__ is open_result
    pump._client.close.assert_called_once_with()
    pump._client.read_coils.assert_not_called()
    pump._client.write_single_coil.assert_not_called()


@pytest.mark.parametrize("operation", ["read", "write"])
def test_cancelled_operation_closes(pump, monkeypatch, operation):
    async def cancel(delay):
        raise asyncio.CancelledError()

    monkeypatch.setattr("pythermiagenesis.asyncio.sleep", cancel)
    with pytest.raises(asyncio.CancelledError):
        if operation == "read":
            update(pump, [HEAT])
        else:
            asyncio.run(pump.async_set(HEAT, True))
    pump._client.close.assert_called_once_with()


def test_cleanup_failure_does_not_mask_operation_error(pump):
    error = OSError("write failed")
    pump._client.write_single_coil.side_effect = error
    pump._client.close.side_effect = OSError("close failed")
    with pytest.raises(ThermiaConnectionError) as raised:
        asyncio.run(pump.async_set(HEAT, True))
    assert raised.value.__cause__ is error
    assert HEAT in str(raised.value)


def test_public_close_can_be_called_repeatedly(pump):
    pump.close()
    pump.close()
    assert pump._client.close.call_count == 2


def test_exception_message_survives_string_conversion():
    error = ThermiaException("useful message")
    assert str(error) == error.message == "useful message"
    assert error.args == ("useful message",)
    assert error.code == "useful message"


def test_successful_update_closes_and_publishes(pump):
    assert update(pump, [HEAT, ROOM]) == {HEAT: True, ROOM: 0.0}
    assert pump.available
    pump._client.close.assert_called_once_with()


@pytest.mark.parametrize("kind", ["inverter", "mega"])
@pytest.mark.parametrize("register", [
    "input_first_prioritised_demand",
    "input_second_prioritised_demand",
    "input_third_prioritised_demand",
    "input_queued_demand_first_priority",
    "input_queued_demand_second_priority",
    "input_queued_demand_third_priority",
    "input_queued_demand_fourth_priority",
    "input_queued_demand_fifth_priority",
])
@pytest.mark.parametrize("raw,expected", [
    (0, "OFF"),
    (1, "Manual Operation"),
    (2, "Defrost"),
    (3, "Hot water"),
    (4, "Heat"),
    (5, "Cool"),
    (6, "Pool"),
    (7, "Anti legionella"),
    (8, "Passive Cooling"),
    (98, "Standby"),
    (99, "No demand"),
    (100, "OFF"),
    (42, "OFF"),
    (65535, "OFF"),
])
def test_demand_status_decoding(pump, kind, register, raw, expected):
    pump._kind = kind
    pump._client.read_input_registers.side_effect = None
    pump._client.read_input_registers.return_value = [raw]
    assert update(pump, [register]) == {register: expected}
    assert pump.data == {register: expected}
    pump._client.read_input_registers.assert_called_once_with(
        REGISTERS[register][KEY_ADDRESS], 1
    )
    pump._client.close.assert_called_once_with()


@pytest.mark.parametrize("limit", [1, 2, 16])
@pytest.mark.parametrize("kind,register,words,expected", [
    ("inverter", "input_compressor_operating_hours", [1, 2], 65538),
    ("mega", "input_compressor_operating_hours", [1, 2], 65538),
    ("inverter", "input_electric_meter_kwh_total", [2, 1], 6553.8),
])
def test_two_word_reads_preserve_decoding(pump, kind, register, words, expected, limit):
    pump._kind = kind
    pump.MAX_REGISTERS = limit
    pump._client.read_input_registers.side_effect = None
    pump._client.read_input_registers.return_value = words
    assert update(pump, [register]) == {register: expected}
    pump._client.read_input_registers.assert_called_once_with(
        REGISTERS[register][KEY_ADDRESS], 2
    )


@pytest.mark.parametrize("limit", [1, 16])
@pytest.mark.parametrize("kind,register", [
    ("inverter", "input_compressor_operating_hours"),
    ("mega", "input_compressor_operating_hours"),
    ("inverter", "input_electric_meter_kwh_total"),
])
def test_missing_second_word_is_a_failed_read(pump, kind, register, limit):
    pump._kind = kind
    pump.MAX_REGISTERS = limit
    previous = {HEAT: True, register: 123}
    pump.data = previous
    pump.firmware = "old"
    pump._client.read_input_registers.side_effect = None
    pump._client.read_input_registers.return_value = [1]
    with pytest.raises(ThermiaReadError, match="length 2"):
        update(pump, [register])
    assert pump.data is previous
    assert pump.firmware == "old"
    pump._client.close.assert_called_once_with()


@pytest.mark.parametrize("capacity", [-1, 0, 1])
@pytest.mark.parametrize("kind,first,register,words,expected,span", [
    ("inverter", "input_cooling_season_integral_value",
     "input_tap_water_operating_hours", [1, 2], 65538, 16),
    ("mega", "input_cooling_season_integral_value",
     "input_tap_water_operating_hours", [1, 2], 65538, 16),
    ("inverter", "input_condenser_circulation_pump_speed",
     "input_external_additional_heater_operating_hours", [1, 2], 65538, 15),
    ("mega", "input_condenser_circulation_pump_speed",
     "input_external_additional_heater_operating_hours", [1, 2], 65538, 15),
    ("inverter", "input_buffer_tank_charge_set_point",
     "input_electric_meter_kwh_total", [2, 1], 6553.8, 17),
])
def test_chunk_limit_counts_both_words(
    pump, kind, first, register, words, expected, span, capacity
):
    pump._kind = kind
    pump.MAX_REGISTERS = span + capacity
    start = REGISTERS[first][KEY_ADDRESS]
    address = REGISTERS[register][KEY_ADDRESS]
    raw = {address: words[0], address + 1: words[1]}
    pump._client.read_input_registers.side_effect = lambda a, n: [
        raw.get(i, 0) for i in range(a, a + n)
    ]
    assert update(pump, [register, first]) == {first: 0, register: expected}
    if capacity < 0:
        requests = [call(start, 1), call(address, 2)]
    else:
        requests = [call(start, span)]
    assert pump._client.read_input_registers.call_args_list == requests
    pump._client.close.assert_called_once_with()


@pytest.mark.parametrize("kind", ["inverter", "mega"])
@pytest.mark.parametrize("limit,requests", [
    (1, [call(48, 2), call(50, 2), call(52, 2)]),
    (2, [call(48, 2), call(50, 2), call(52, 2)]),
    (3, [call(48, 2), call(50, 2), call(52, 2)]),
    (4, [call(48, 4), call(52, 2)]),
    (5, [call(48, 4), call(52, 2)]),
    (6, [call(48, 6)]),
])
def test_adjacent_two_word_values_stay_intact(pump, kind, limit, requests):
    pump._kind = kind
    pump.MAX_REGISTERS = limit
    words = [1, 2, 3, 4, 5, 6]
    pump._client.read_input_registers.side_effect = lambda a, n: words[a - 48:a - 48 + n]
    expected = {
        "input_compressor_operating_hours": 65538,
        "input_tap_water_operating_hours": 196612,
        "input_external_additional_heater_operating_hours": 327686,
    }
    assert update(pump, list(reversed(expected))) == expected
    assert pump._client.read_input_registers.call_args_list == requests


@pytest.mark.parametrize("kind", ["inverter", "mega"])
@pytest.mark.parametrize("ranges,requests", [
    ([[0, 47], [48, 174]], [call(44, 1), call(48, 2)]),
    ([[0, 48], [48, 174]], [call(44, 1), call(48, 2)]),
    ([[0, 49], [50, 174]], [call(44, 6)]),
    ([[0, 48], [49, 174]], None),
])
def test_two_word_values_fit_a_whole_block(pump, monkeypatch, kind, ranges, requests):
    pump._kind = kind
    # Synthetic boundaries exercise both words without changing real model ranges.
    monkeypatch.setitem(REGISTER_RANGES[kind], "input", ranges)
    raw = {44: 1234, 48: 1, 49: 2}
    pump._client.read_input_registers.side_effect = lambda a, n: [
        raw.get(i, 0) for i in range(a, a + n)
    ]
    registers = ["input_brine_circulation_pump_speed", "input_compressor_operating_hours"]
    previous = {HEAT: True}
    pump.data = previous
    if requests is None:
        with pytest.raises(ThermiaReadError, match="input_compressor_operating_hours"):
            update(pump, registers)
        assert pump.data is previous
        pump._client.read_input_registers.assert_not_called()
    else:
        assert update(pump, registers) == {
            "input_brine_circulation_pump_speed": 12.34,
            "input_compressor_operating_hours": 65538,
        }
        assert pump._client.read_input_registers.call_args_list == requests
    pump._client.close.assert_called_once_with()


@pytest.mark.parametrize("limit,requests", [
    (1, [call(83, 2), call(86, 1)]),
    (2, [call(83, 2), call(86, 1)]),
    (3, [call(83, 2), call(86, 1)]),
    (4, [call(83, 4)]),
])
def test_energy_counter_can_share_a_chunk_with_a_later_value(pump, limit, requests):
    pump.MAX_REGISTERS = limit
    raw = {83: 2, 84: 1, 86: 1234}
    pump._client.read_input_registers.side_effect = lambda a, n: [
        raw.get(i, 0) for i in range(a, a + n)
    ]
    expected = {
        "input_electric_meter_kwh_total": 6553.8,
        "input_twc_valve_position": 12.34,
    }
    assert update(pump, list(expected)) == expected
    assert pump._client.read_input_registers.call_args_list == requests


@pytest.mark.parametrize("registers,method", [
    ([HEAT, "coil_enable_tap_water"], "read_coils"),
    (["dinput_alarm_active_class_a", "dinput_alarm_active_class_b"], "read_discrete_inputs"),
    ([COMFORT, "holding_set_point_heat_curve_y_1"], "read_holding_registers"),
])
def test_short_chunk_is_a_failed_read(pump, registers, method):
    reader = getattr(pump._client, method)
    reader.side_effect = None
    reader.return_value = [0]
    with pytest.raises(ThermiaReadError):
        update(pump, registers)
    assert pump.data == {}
    pump._client.close.assert_called_once_with()


@pytest.mark.parametrize("kind", ["inverter", "mega"])
@pytest.mark.parametrize("enabled", [False, True])
def test_default_poll_keeps_model_filtering(pump, kind, enabled):
    pump._kind = kind
    pump._client.read_coils.side_effect = lambda address, length: [enabled] * length
    data = asyncio.run(pump.async_update())
    expected = {
        name for name, meta in REGISTERS.items()
        if meta[kind] and meta.get(KEY_DEFAULT_POLL, True)
    }
    if not enabled:
        expected.discard(FIXED)
    assert data.keys() == expected
    pump._client.close.assert_called_once_with()
    for regtype, reader in (
        ("coil", pump._client.read_coils),
        ("dinput", pump._client.read_discrete_inputs),
        ("input", pump._client.read_input_registers),
        ("holding", pump._client.read_holding_registers),
    ):
        for request in reader.call_args_list:
            address, length = request.args
            assert length <= pump.MAX_REGISTERS
            assert any(
                start <= address and address + length - 1 <= end
                for start, end in REGISTER_RANGES[kind][regtype]
            ), (regtype, address, length)
    for request in pump._client.read_holding_registers.call_args_list:
        address, length = request.args
        if not enabled:
            assert not address <= REGISTERS[FIXED][KEY_ADDRESS] < address + length


@pytest.mark.parametrize("kind", ["inverter", "mega"])
def test_model_registers_fit_configured_ranges(kind):
    for name, meta in REGISTERS.items():
        if not meta[kind]:
            continue
        address = meta[KEY_ADDRESS]
        width = 2 if meta[KEY_DATATYPE] in (TYPE_LONG, TYPE_LONG_LE) else 1
        assert any(
            start <= address and address + width - 1 <= end
            for start, end in REGISTER_RANGES[kind][meta[KEY_REG_TYPE]]
        ), (kind, name, address)


@pytest.mark.parametrize("register,address", [
    ("dinput_alarm_active_class_e", 4),
    ("dinput_primary_unit_conflict_alarm", 84),
    ("dinput_primary_unit_no_secondary_alarm", 85),
    ("dinput_oil_boost_in_progress", 86),
])
def test_mega_digital_register_at_extended_boundary(pump, register, address):
    pump._kind = "mega"
    assert update(pump, [register]) == {register: False}
    pump._client.read_discrete_inputs.assert_called_once_with(address, 1)
    pump._client.read_coils.assert_not_called()
    pump._client.read_input_registers.assert_not_called()
    pump._client.read_holding_registers.assert_not_called()
    pump._client.close.assert_called_once_with()


def test_mega_digital_chunks_preserve_gaps(pump):
    pump._kind = "mega"
    # A large limit must not allow chunks to span the gaps between blocks.
    pump.MAX_REGISTERS = 256
    registers = [
        "dinput_alarm_active_class_d",  # 3
        "dinput_alarm_active_class_e",  # 4
        "dinput_high_pressure_switch_alarm",  # 9
        "dinput_genesis_secondary_unit_alarm",  # 83
        "dinput_primary_unit_conflict_alarm",  # 84
        "dinput_primary_unit_no_secondary_alarm",  # 85
        "dinput_oil_boost_in_progress",  # 86
        "dinput_compressor_control_signal",  # 199
        "dinput_refrigerant_safety_module_internal_failure_1", # 247
    ]
    assert update(pump, list(reversed(registers))) == {
        name: False for name in registers
    }
    assert pump._client.read_discrete_inputs.call_args_list == [
        call(3, 2), call(9, 78), call(199, 48), call(247, 1)
    ]
    pump._client.close.assert_called_once_with()


def test_firmware_is_from_current_successful_snapshot(pump):
    pump.data = {MAJOR: 0, MINOR: 0, MICRO: 0}
    pump._client.read_input_registers.side_effect = None
    pump._client.read_input_registers.return_value = [1, 2, 3]
    assert update(pump, [MAJOR, MINOR, MICRO]) == {MAJOR: 1, MINOR: 2, MICRO: 3}
    assert pump.firmware == "1.2.3"
    update(pump, [HEAT])
    assert pump.firmware == "1.2.3"  # Partial selection is not a firmware update.


@pytest.mark.parametrize("operation", ["read", "write"])
def test_successful_connection_open(pump, operation):
    pump._client.is_open.return_value = False
    if operation == "read":
        assert update(pump, [HEAT]) == {HEAT: True}
    else:
        asyncio.run(pump.async_set(HEAT, True))
    pump._client.open.assert_called_once_with()
    pump._client.close.assert_called_once_with()


@pytest.mark.parametrize("register,error", [(ROOM, ValueError), ("unknown_register", KeyError)])
def test_invalid_write_register_does_not_touch_transport(pump, register, error):
    pump._client.is_open.return_value = False
    with pytest.raises(error, match=register):
        asyncio.run(pump.async_set(register, 20))
    assert pump._client.mock_calls == []


def test_numeric_exception_code_keeps_legacy_message_args():
    error = ThermiaException(42, "useful message")
    assert error.code == 42
    assert error.args == ("useful message",)
    assert str(error) == "useful message"


@pytest.mark.parametrize("kind", ["inverter", "mega"])
@pytest.mark.parametrize("register,address", [
    ("input_pool_supply_line_temperature", 119),
    ("input_pool_return_line_temperature", 120),
])
@pytest.mark.parametrize("raw,expected", [
    (1836, 18.36), (0, 0.0), (65536 - 1836, -18.36),
])
def test_pool_temperature_scaling(pump, kind, register, address, raw, expected):
    """Pool temperatures use signed hundredths of Celsius on both models."""
    pump._kind = kind
    pump._client.read_input_registers.side_effect = None
    pump._client.read_input_registers.return_value = [raw]
    assert update(pump, [register]) == {register: expected}
    assert pump.data == {register: expected}
    pump._client.read_input_registers.assert_called_once_with(address, 1)
    pump._client.close.assert_called_once_with()


@pytest.mark.parametrize("kind", ["inverter", "mega"])
def test_pool_temperature_scaling_in_shared_chunk(pump, kind):
    pump._kind = kind
    pump._client.read_input_registers.side_effect = None
    pump._client.read_input_registers.return_value = [1836, 1725, 215]
    expected = {
        "input_pool_supply_line_temperature": 18.36,
        "input_pool_return_line_temperature": 17.25,
        ROOM: 21.5,
    }
    assert update(pump, list(expected)) == expected
    pump._client.read_input_registers.assert_called_once_with(119, 3)
    pump._client.close.assert_called_once_with()


@pytest.mark.parametrize("kind", ["inverter", "mega"])
@pytest.mark.parametrize("register_types", [
    [], ["coil"], ["dinput"], ["input"], ["holding"], ["coil", "input"],
])
@pytest.mark.parametrize("explicit", [False, True])
@pytest.mark.parametrize("default_poll", [None, True, False])
def test_register_type_filter(pump, monkeypatch, kind, register_types, explicit, default_poll):
    pump._kind = kind
    registers = [HEAT, "dinput_alarm_active_class_a", ROOM, COMFORT]
    if default_poll is not None:
        for name in registers:
            monkeypatch.setitem(REGISTERS[name], KEY_DEFAULT_POLL, default_poll)
    selection = registers if explicit else [
        name for name, meta in REGISTERS.items()
        if meta[kind] and meta.get(KEY_DEFAULT_POLL, True)
    ]
    # A disabled conditional setpoint is deliberately absent from default results.
    selection = [name for name in selection if name != FIXED]
    kwargs = {"only_registers": selection} if explicit else {}
    if not explicit:
        pump._client.read_coils.side_effect = lambda a, n: [False] * n
    data = asyncio.run(pump.async_update(register_types, **kwargs))
    expected = {
        name for name in selection if REGISTERS[name][KEY_REG_TYPE] in register_types
    }
    assert data.keys() == expected
    assert pump.data == data
    for regtype, reader in (
        ("coil", pump._client.read_coils),
        ("dinput", pump._client.read_discrete_inputs),
        ("input", pump._client.read_input_registers),
        ("holding", pump._client.read_holding_registers),
    ):
        # A holding-only default poll may still read its required enable coil.
        prerequisite = not explicit and "holding" in register_types
        if regtype not in register_types and not (regtype == "coil" and prerequisite):
            reader.assert_not_called()


@pytest.mark.parametrize("kind", ["inverter", "mega"])
@pytest.mark.parametrize("enabled", [False, True])
def test_default_excluded_prerequisite_is_still_read(pump, monkeypatch, kind, enabled):
    pump._kind = kind
    monkeypatch.setitem(REGISTERS[ENABLE], KEY_DEFAULT_POLL, False)
    pump._client.read_coils.side_effect = lambda a, n: [enabled] * n
    data = asyncio.run(pump.async_update())
    assert ENABLE not in data
    assert (FIXED in data) == enabled
    if enabled:
        assert data[FIXED] == 45.0
    assert pump._client.read_coils.call_args_list[0] == call(
        REGISTERS[ENABLE][KEY_ADDRESS], 1
    )


@pytest.mark.parametrize("kind", ["inverter", "mega"])
@pytest.mark.parametrize("enabled", [False, True])
def test_holding_filter_reads_but_does_not_return_prerequisite(pump, kind, enabled):
    pump._kind = kind
    pump._client.read_coils.side_effect = lambda a, n: [enabled] * n
    data = asyncio.run(pump.async_update(
        iter(["holding"]), only_registers=[FIXED, ENABLE, COMFORT]
    ))
    expected = {COMFORT: 45.0}
    if enabled:
        expected[FIXED] = 45.0
    assert data == expected
    pump._client.read_coils.assert_called_once_with(REGISTERS[ENABLE][KEY_ADDRESS], 1)


def test_filtered_out_setpoint_does_not_read_prerequisite(pump):
    assert asyncio.run(pump.async_update(["input"], only_registers=[FIXED])) == {}
    pump._client.read_coils.assert_not_called()
    pump._client.read_holding_registers.assert_not_called()


def test_type_filtered_dependency_failure_preserves_snapshot(pump):
    previous = {FIXED: 45}
    pump.data = previous
    pump._client.read_coils.side_effect = None
    pump._client.read_coils.return_value = None
    with pytest.raises(ThermiaReadError):
        asyncio.run(pump.async_update(["holding"], only_registers=[FIXED]))
    assert pump.data is previous
    pump._client.read_holding_registers.assert_not_called()
    pump._client.close.assert_called_once_with()


def test_empty_filter_does_not_read_any_register(pump):
    pump.data = {HEAT: True}
    assert update(pump, []) == {}
    assert pump.data == {}
    pump._client.read_coils.assert_not_called()
    pump._client.read_input_registers.assert_not_called()
    pump._client.close.assert_called_once_with()


MEGA_ONLY_REGISTER_CASES = [
    # naam, type, adres, schaal, datatype, read-methode, ruwe waarde, verwacht
    ("coil_external_brine_pump_control_enable_delta_control",
     "coil", 63, 1, "bit", "read_coils", True, True),
    ("coil_external_brine_pump_control_intermediate_heat_exchanger",
     "coil", 64, 1, "bit", "read_coils", True, True),

    ("dinput_refrigerant_safety_module_internal_failure_1",
     "dinput", 247, 1, "bit", "read_discrete_inputs", True, True),
    ("dinput_refrigerant_safety_module_internal_failure_2",
     "dinput", 248, 1, "bit", "read_discrete_inputs", True, True),
    ("dinput_ventilation_test_failed_pressure_sensor_triggered_before_test",
     "dinput", 249, 1, "bit", "read_discrete_inputs", True, True),
    ("dinput_ventilation_test_failed_pressure_sensor_not_triggered_during_test",
     "dinput", 250, 1, "bit", "read_discrete_inputs", True, True),
    ("dinput_refrigerant_leakage_detected",
     "dinput", 251, 1, "bit", "read_discrete_inputs", True, True),
    ("dinput_refrigerant_leakage_sensor_failure",
     "dinput", 252, 1, "bit", "read_discrete_inputs", True, True),
    ("dinput_refrigerant_safety_module_communication_error",
     "dinput", 253, 1, "bit", "read_discrete_inputs", True, True),
    ("dinput_ventilation_test_failed",
     "dinput", 254, 1, "bit", "read_discrete_inputs", True, True),

    ("dinput_distribution_circuit_2_pump_control_signal",
     "dinput", 270, 1, "bit", "read_discrete_inputs", True, True),
    ("dinput_distribution_circuit_3_pump_control_signal",
     "dinput", 271, 1, "bit", "read_discrete_inputs", True, True),
    ("dinput_distribution_circuit_4_pump_control_signal",
     "dinput", 272, 1, "bit", "read_discrete_inputs", True, True),
    ("dinput_distribution_circuit_5_pump_control_signal",
     "dinput", 273, 1, "bit", "read_discrete_inputs", True, True),
    ("dinput_compressor_allowed_to_run_status",
     "dinput", 274, 1, "bit", "read_discrete_inputs", True, True),

    ("input_ventilation_test_status",
     "input", 413, 1, "int", "read_input_registers", 2, 2),
    ("input_surplus_heat_mixing_valve_position",
     "input", 414, 100, "int", "read_input_registers", 4550, 45.5),
    ("input_distribution_circuit_2_humidity",
     "input", 422, 100, "int", "read_input_registers", 5875, 58.75),
    ("input_distribution_circuit_3_humidity",
     "input", 423, 100, "int", "read_input_registers", 5875, 58.75),
    ("input_distribution_circuit_4_humidity",
     "input", 424, 100, "int", "read_input_registers", 5875, 58.75),
    ("input_distribution_circuit_5_humidity",
     "input", 425, 100, "int", "read_input_registers", 5875, 58.75),

    ("holding_condenser_pump_minimum_speed_tap_water",
     "holding", 89, 100, "int", "read_holding_registers", 4550, 45.5),
    ("holding_external_brine_pump_control_desired_delta_temperature",
     "holding", 121, 100, "int", "read_holding_registers", 425, 4.25),
    ("holding_external_brine_pump_control_minimum_speed",
     "holding", 122, 100, "int", "read_holding_registers", 4550, 45.5),
    ("holding_external_brine_pump_control_maximum_speed",
     "holding", 123, 100, "int", "read_holding_registers", 4550, 45.5),
    ("holding_distribution_circuit_2_desired_room_temperature_setpoint",
     "holding", 322, 100, "int", "read_holding_registers", 2150, 21.5),
    ("holding_distribution_circuit_3_desired_room_temperature_setpoint",
     "holding", 323, 100, "int", "read_holding_registers", 2150, 21.5),
    ("holding_distribution_circuit_4_desired_room_temperature_setpoint",
     "holding", 324, 100, "int", "read_holding_registers", 2150, 21.5),
    ("holding_distribution_circuit_5_desired_room_temperature_setpoint",
     "holding", 325, 100, "int", "read_holding_registers", 2150, 21.5),
]


@pytest.mark.parametrize(
    "register,regtype,address,scale,datatype,reader_name,raw,expected",
    MEGA_ONLY_REGISTER_CASES,
)
def test_mega_only_register_metadata_and_reading(
    pump, register, regtype, address, scale, datatype, reader_name, raw, expected
):
    pump._kind = "mega"
    meta = REGISTERS[register]

    assert meta[KEY_REG_TYPE] == regtype
    assert meta[KEY_ADDRESS] == address
    assert meta[KEY_SCALE] == scale
    assert meta[KEY_DATATYPE] == datatype
    assert meta["mega"] is True
    assert meta["inverter"] is False
    assert any(
        start <= address <= end
        for start, end in REGISTER_RANGES["mega"][regtype]
    )

    reader = getattr(pump._client, reader_name)
    reader.side_effect = None
    reader.return_value = [raw]

    assert update(pump, [register]) == {register: expected}
    reader.assert_called_once_with(address, 1)
    pump._client.close.assert_called_once_with()


@pytest.mark.parametrize(
    "register,regtype,address,scale,datatype,reader_name,raw,expected",
    MEGA_ONLY_REGISTER_CASES,
)
def test_mega_only_registers_are_not_enabled_for_inverter(
    pump, register, regtype, address, scale, datatype, reader_name, raw, expected
):
    assert REGISTERS[register]["mega"] is True
    assert REGISTERS[register]["inverter"] is False


@pytest.mark.parametrize(
    "register,value,method,address,encoded",
    [
        (
            "coil_external_brine_pump_control_enable_delta_control",
            True, "write_single_coil", 63, True,
        ),
        (
            "coil_external_brine_pump_control_intermediate_heat_exchanger",
            False, "write_single_coil", 64, False,
        ),
        (
            "holding_condenser_pump_minimum_speed_tap_water",
            45.5, "write_single_register", 89, 4550,
        ),
        (
            "holding_external_brine_pump_control_desired_delta_temperature",
            4.25, "write_single_register", 121, 425,
        ),
        (
            "holding_external_brine_pump_control_minimum_speed",
            45.5, "write_single_register", 122, 4550,
        ),
        (
            "holding_external_brine_pump_control_maximum_speed",
            45.5, "write_single_register", 123, 4550,
        ),
        (
            "holding_distribution_circuit_2_desired_room_temperature_setpoint",
            21.5, "write_single_register", 322, 2150,
        ),
        (
            "holding_distribution_circuit_3_desired_room_temperature_setpoint",
            21.5, "write_single_register", 323, 2150,
        ),
        (
            "holding_distribution_circuit_4_desired_room_temperature_setpoint",
            21.5, "write_single_register", 324, 2150,
        ),
        (
            "holding_distribution_circuit_5_desired_room_temperature_setpoint",
            21.5, "write_single_register", 325, 2150,
        ),
    ],
)
def test_mega_only_writable_register_encoding(
    pump, register, value, method, address, encoded
):
    pump._kind = "mega"

    assert asyncio.run(pump.async_set(register, value)) is None

    getattr(pump._client, method).assert_called_once_with(address, encoded)
    pump._client.close.assert_called_once_with()


@pytest.mark.parametrize(
    "register",
    [
        case[0]
        for case in MEGA_ONLY_REGISTER_CASES
        if case[1] in ("dinput", "input")
    ],
)
def test_mega_only_read_registers_cannot_be_written(pump, register):
    with pytest.raises(ValueError):
        asyncio.run(pump.async_set(register, 1))

    pump._client.write_single_coil.assert_not_called()
    pump._client.write_single_register.assert_not_called()


SHARED_REGISTER_CASES = [
    # Naam, type, adres, schaal, datatype, read-methode, ruwe waarde, verwacht
    ("coil_enable_continuous_operation_mode_for_condenser_pump",
     "coil", 59, 1, "bit", "read_coils", True, True),
    ("coil_allow_current_limiter_to_restrict_external_additional_heater",
     "coil", 60, 1, "bit", "read_coils", True, True),
    ("coil_allow_current_limiter_to_restrict_secondary_heat_pump_units",
     "coil", 61, 1, "bit", "read_coils", True, True),
    ("dinput_tap_water_top_sensor_alarm",
     "dinput", 87, 1, "bit", "read_discrete_inputs", True, True),

    ("input_control_software_version_major",
     "input", 311, 1, "int", "read_input_registers", 17, 17),
    ("input_control_software_version_minor",
     "input", 312, 1, "int", "read_input_registers", 1, 1),
    ("input_control_software_version_micro",
     "input", 313, 1, "int", "read_input_registers", 2, 2),
    ("input_expansion_valve_opening_degree",
     "input", 315, 100, "int", "read_input_registers", 4550, 45.5),
    ("input_inverter_temperature",
     "input", 319, 1, "int", "read_input_registers", 35, 35),

    ("holding_outdoor_temperature_source",
     "holding", 117, 1, "int", "read_holding_registers", 1, 1),
    ("holding_bms_outdoor_temperature",
     "holding", 118, 100, "int", "read_holding_registers", 65536 - 1250, -12.5),
    ("holding_maximum_phase_current",
     "holding", 119, 1, "int", "read_holding_registers", 32, 32),
    ("holding_compressor_current_hysteresis",
     "holding", 120, 1, "int", "read_holding_registers", 4, 4),
    ("holding_desired_power_consumption_control_mode",
     "holding", 124, 1, "int", "read_holding_registers", 2, 2),
    ("holding_input_power_limit_during_power_limitation",
     "holding", 125, 10, "int", "read_holding_registers", 750, 75.0),
    ("holding_selected_mode_for_mixing_valve_1",
     "holding", 298, 1, "int", "read_holding_registers", 2, 2),
]


@pytest.mark.parametrize("kind", ["mega", "inverter"])
@pytest.mark.parametrize(
    "register,regtype,address,scale,datatype,reader_name,raw,expected",
    SHARED_REGISTER_CASES,
)
def test_shared_register_metadata_and_reading(
    pump, kind, register, regtype, address, scale, datatype,
    reader_name, raw, expected
):
    pump._kind = kind
    meta = REGISTERS[register]

    assert meta[KEY_REG_TYPE] == regtype
    assert meta[KEY_ADDRESS] == address
    assert meta[KEY_SCALE] == scale
    assert meta[KEY_DATATYPE] == datatype
    assert meta["mega"] is True
    assert meta["inverter"] is True
    assert any(
        start <= address <= end
        for start, end in REGISTER_RANGES[kind][regtype]
    )

    reader = getattr(pump._client, reader_name)
    reader.side_effect = None
    reader.return_value = [raw]

    assert update(pump, [register]) == {register: expected}
    reader.assert_called_once_with(address, 1)
    pump._client.close.assert_called_once_with()


@pytest.mark.parametrize("kind", ["mega", "inverter"])
@pytest.mark.parametrize(
    "register,value,method,address,encoded",
    [
        ("coil_enable_continuous_operation_mode_for_condenser_pump",
         True, "write_single_coil", 59, True),
        ("coil_allow_current_limiter_to_restrict_external_additional_heater",
         False, "write_single_coil", 60, False),
        ("coil_allow_current_limiter_to_restrict_secondary_heat_pump_units",
         True, "write_single_coil", 61, True),
        ("holding_outdoor_temperature_source",
         1, "write_single_register", 117, 1),
        ("holding_bms_outdoor_temperature",
         -12.5, "write_single_register", 118, 65536 - 1250),
        ("holding_maximum_phase_current",
         32, "write_single_register", 119, 32),
        ("holding_compressor_current_hysteresis",
         4, "write_single_register", 120, 4),
        ("holding_desired_power_consumption_control_mode",
         2, "write_single_register", 124, 2),
        ("holding_input_power_limit_during_power_limitation",
         75.0, "write_single_register", 125, 750),
        ("holding_selected_mode_for_mixing_valve_1",
         2, "write_single_register", 298, 2),
    ],
)
def test_shared_register_write_encoding(
    pump, kind, register, value, method, address, encoded
):
    pump._kind = kind

    assert asyncio.run(pump.async_set(register, value)) is None

    getattr(pump._client, method).assert_called_once_with(address, encoded)
    pump._client.close.assert_called_once_with()


@pytest.mark.parametrize(
    "register",
    [
        register
        for register, regtype, *_ in SHARED_REGISTER_CASES
        if regtype in ("dinput", "input")
    ],
)
def test_shared_read_only_registers_cannot_be_written(pump, register):
    with pytest.raises(ValueError):
        asyncio.run(pump.async_set(register, 1))

    pump._client.write_single_coil.assert_not_called()
    pump._client.write_single_register.assert_not_called()
