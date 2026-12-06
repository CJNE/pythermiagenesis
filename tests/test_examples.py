"""Exercise the example entry points with real library code and mocked Modbus."""

import asyncio
from pathlib import Path
import runpy
import sys
from unittest.mock import Mock

import pytest

from pythermiagenesis.const import (
    ATTR_HOLDING_COMFORT_WHEEL_SETTING as COMFORT,
    KEY_ADDRESS,
    REGISTERS,
)


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def transport(monkeypatch):
    """Every entry point is isolated from sockets, including failed assertions."""
    client = Mock()
    client.is_open.return_value = True
    client.open.return_value = True
    client.last_error.return_value = 1
    client.read_coils.side_effect = lambda a, n: [True] * n
    client.read_discrete_inputs.side_effect = lambda a, n: [False] * n
    client.read_input_registers.side_effect = lambda a, n: [0] * n
    client.read_holding_registers.side_effect = lambda a, n: [4500] * n
    client.write_single_register.return_value = True
    factory = Mock(return_value=client)
    monkeypatch.setattr("pythermiagenesis.ModbusClient", factory)

    async def no_delay(delay):
        pass

    monkeypatch.setattr(asyncio, "sleep", no_delay)
    return factory, client


def run_example(monkeypatch, script, args):
    monkeypatch.setattr(sys, "argv", [script] + args)
    # Match Python 3.14 startup: there need not be an existing event loop.
    asyncio.set_event_loop(None)
    with pytest.raises(SystemExit) as raised:
        runpy.run_path(str(ROOT / script), run_name="__main__")
    return raised.value.code


@pytest.mark.parametrize("script", ["example.py", "examplewrite.py"])
def test_import_does_not_run_example(transport, script):
    runpy.run_path(str(ROOT / script), run_name="example_import")
    factory, client = transport
    factory.assert_not_called()
    assert client.mock_calls == []


@pytest.mark.parametrize("script,args,code", [
    ("example.py", [], 2),
    ("example.py", ["--help"], 0),
    ("example.py", [""], 2),
    ("example.py", ["192.0.2.1", "--port", "bad"], 2),
    ("example.py", ["192.0.2.1", "--port", "0"], 2),
    ("example.py", ["192.0.2.1", "--kind", "unknown"], 2),
    ("examplewrite.py", [], 2),
    ("examplewrite.py", ["--help"], 0),
    ("examplewrite.py", ["192.0.2.1"], 2),
    ("examplewrite.py", ["", "20.15"], 2),
    ("examplewrite.py", ["192.0.2.1", "bad"], 2),
    ("examplewrite.py", ["192.0.2.1", "20.15", "--port", "65536"], 2),
    ("examplewrite.py", ["192.0.2.1", "20.15", "--kind", "unknown"], 2),
])
def test_cli_validation_precedes_client_creation(transport, monkeypatch, script, args, code):
    assert run_example(monkeypatch, script, args) == code
    factory, client = transport
    factory.assert_not_called()
    assert client.mock_calls == []


@pytest.mark.parametrize("options,model,port", [
    ([], "Diplomat Inverter", 502),
    (["--kind", "mega", "--port", "1502"], "Mega", 1502),
])
def test_read_example_polls_and_prints_without_writing(
    transport, monkeypatch, capsys, options, model, port
):
    assert run_example(monkeypatch, "example.py", ["192.0.2.1"] + options) == 0
    factory, client = transport
    assert factory.call_args.kwargs["port"] == port
    output = capsys.readouterr()
    assert "Model: " + model in output.out
    assert "Firmware: 0.0.0" in output.out
    assert "input_room_temperature_sensor" in output.out
    assert not output.err
    client.read_input_registers.assert_called()
    client.read_coils.assert_called()
    client.write_single_coil.assert_not_called()
    client.write_single_register.assert_not_called()
    client.close.assert_called_once_with()


@pytest.mark.parametrize("kind", ["inverter", "mega"])
@pytest.mark.parametrize("value,encoded", [("20.15", 2015), ("-5.5", 65536 - 550)])
def test_write_example_acknowledges_one_requested_write(
    transport, monkeypatch, capsys, kind, value, encoded
):
    args = ["192.0.2.1", value, "--kind", kind, "--port", "1502"]
    assert run_example(monkeypatch, "examplewrite.py", args) == 0
    factory, client = transport
    assert factory.call_args.kwargs["port"] == 1502
    client.write_single_register.assert_called_once_with(
        REGISTERS[COMFORT][KEY_ADDRESS], encoded
    )
    client.write_single_coil.assert_not_called()
    client.read_coils.assert_not_called()
    client.read_input_registers.assert_not_called()
    client.read_holding_registers.assert_not_called()
    client.close.assert_called_once_with()
    output = capsys.readouterr()
    assert "acknowledged" in output.out
    assert value in output.out
    assert not output.err


@pytest.mark.parametrize("script,method,response", [
    ("example.py", "open", False),
    ("example.py", "read_input_registers", None),
    ("examplewrite.py", "open", False),
    ("examplewrite.py", "write_single_register", False),
    ("examplewrite.py", "write_single_register", OSError("socket failed")),
])
def test_examples_report_library_errors_without_retrying(
    transport, monkeypatch, capsys, script, method, response
):
    factory, client = transport
    if method == "open":
        client.is_open.return_value = False
    operation = getattr(client, method)
    operation.side_effect = None
    if isinstance(response, Exception):
        operation.side_effect = response
    else:
        operation.return_value = response
    args = ["192.0.2.1"] + (["20.15"] if script == "examplewrite.py" else [])
    assert run_example(monkeypatch, script, args) == 1
    output = capsys.readouterr()
    assert "failed" in output.err.lower()
    assert not output.out
    client.close.assert_called_once_with()
    if script == "examplewrite.py" and method != "open":
        client.write_single_register.assert_called_once()
    else:
        client.write_single_register.assert_not_called()
    client.write_single_coil.assert_not_called()


@pytest.mark.parametrize("value", ["nan", "inf", "-327.69"])
def test_write_example_reports_invalid_values_without_transport(
    transport, monkeypatch, capsys, value
):
    assert run_example(monkeypatch, "examplewrite.py", ["192.0.2.1", value]) == 1
    factory, client = transport
    factory.assert_called_once()
    assert client.mock_calls == []
    output = capsys.readouterr()
    assert COMFORT in output.err
    assert not output.out
