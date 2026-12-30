# pythermiagenesis

A python library for Thermia Diplomat Inverter/Mega heatpumps.

This library communicates with the device using Modbus TCP.
Set BMC to Modbus TCP on your heat pump to enable communication through this library.

## Update Modbus Protocol Genesis platform: Version 17.1 (0.1.12)
Modbus protocol Genesis platform Version 10 updated to Version 17.1.  
Only extra adressed added and none changed or deleted to keep compatibility with older 
installed modbus protocols.

## Pool temperature scaling (0.1.11)

Pool supply and return line temperatures (input-register addresses 119 and 120)
now use the documented scale of 100 for both Mega and Diplomat Inverter models.
For example, raw `1836` is returned as `18.36` °C, not `1836` °C. Signed decoding
is unchanged and runs before scaling. Register names and the async API are
unchanged; callers should use the corrected Celsius values without additional
scaling. This does not change pool setpoint writes or other temperature scales.

## Operation and failure behavior (0.1.10)

The public `await thermia.async_update(...)` and
`await thermia.async_set(register, value)` APIs are unchanged. Successful writes
still return `None`; successful updates return a dictionary.

- Failed reads raise `ThermiaReadError`, including a `None`, empty or short
  Modbus response. A failure in any requested chunk fails the whole poll.
  `data` and `firmware` retain the last successful snapshot, rather than being
  replaced with partial results. `available` only indicates whether cached data
  exists; callers must handle the exception to track connection health.
- Writes are attempted once. A failed acknowledgement (`None` or `False`) or a
  raised transport error produces `ThermiaWriteError`, with the register name,
  type and address. There is **no automatic retry or readback comparison**:
  a failed acknowledgement does not prove that the device did not apply the
  write, and devices may clamp values or implement momentary controls.
- Both new exceptions inherit from `ThermiaConnectionError`, which inherits
  from `ThermiaException`. Existing `except ThermiaConnectionError` handlers
  therefore catch connection, read and write failures. Wrapped transport
  exceptions remain available as `__cause__`. Error messages are available via
  both `str(error)` and the existing `error.message` property. Local input
  errors are not transport failures: unknown register names raise `KeyError`,
  and attempts to write read-only registers raise `ValueError`.
- Sockets are closed after success, failure and coroutine cancellation. The
  synchronous public `thermia.close()` method can also be called repeatedly;
  callers no longer need to access `thermia._client`. If cleanup itself fails
  while handling an operation error, it is logged without masking that error.

### Default register selection

Without `only_registers`, `async_update()` selects registers enabled for the model
unless their metadata sets `KEY_DEFAULT_POLL` (`"default_poll"`) to `False`.
An omitted flag means `True`, preserving existing defaults. No existing register
entries are changed by the introduction of this flag.

Model flags describe applicability; the default-poll flag only controls implicit
selection. Integrations can request excluded entries through `only_registers`,
subject to the usual register-type filter and read-error handling. New register
entries can use `KEY_DEFAULT_POLL: False` to extend the catalog without expanding
default polls. This does not detect firmware capabilities or prevent an address
from being read as part of a batch or as another register's required prerequisite.

### Register-type filtering

`async_update(register_types=...)` selects register types from `coil`, `dinput`,
`input`, and `holding`; the default includes all four. An empty iterable selects
nothing. When combined with `only_registers`, both filters apply. Without an
explicit register list, model selection still applies.

A selected conditional setpoint may require a coil read even when only holding
registers were selected. That prerequisite is not returned unless both filters
also select it. A filtered-out setpoint does not trigger a prerequisite read.

### Conditional fixed-system-supply setpoint

Requesting `holding_fixed_system_supply_set_point` automatically reads the
**current** `coil_enable_fixed_system_supply_set_point` first (documented coil
42, zero-based Modbus address 41). No cached enable value is used, and callers
need not request or expose a separate switch entity.

When the coil is false, the protected holding register is deliberately not read
and its key is **absent** from the returned dictionary and new `data` snapshot.
This is a successful conditional skip, not a failed read. Requesting only this
disabled setpoint consequently returns `{}`. A failed prerequisite read instead
raises `ThermiaReadError` and preserves the previous snapshot. The implicit coil
is returned only if explicitly requested (or included by the default model
selection); other `only_registers` filtering remains intact.

### Write precision

Holding-register writes round to the nearest register unit after scaling, with
halfway values rounded to even. Floats use their decimal string representation
before scaling, so `20.15` at scale 100 is encoded as `2015`, not `2014`.
For example, `1.005` and `1.015` at that scale encode as `100` and `102`.
Representation bounds are checked before rounding; out-of-range inputs are not
rounded back into range. Signed encoding follows rounding; coil writes are unchanged.

### Async callers and Home Assistant

These coroutines still execute **synchronous pyModbusTCP socket I/O** internally.
Run operations outside an application's event loop and serialize operations and
explicit closes on the same instance. Cancellation cannot interrupt a blocking
socket call; cleanup runs when control returns to the coroutine. This version
does not introduce an asynchronous transport or thread-safety guarantees.

Home Assistant integrations already catching `ThermiaConnectionError` (and
`OSError`) need no exception-handler changes. They can replace private
`thermia._client.close()` cleanup with `thermia.close()`. Treat an intentionally
absent fixed-supply setpoint as unavailable rather than a transport failure;
a general empty-dictionary guard should account for a request containing only
that disabled register. Continue handling actual read/write exceptions as failed
operations, and do not automatically retry a failed write.

### Write-value validation

Local write errors are rejected before opening or otherwise touching the
transport. Coils accept booleans and numeric `0`/`1`, not arbitrary truthy values
such as the string `"false"`. Holding registers accept finite real numbers
(including `Decimal`); their scaled values must fit the register's 16-bit signed
or unsigned representation. These are encoding limits, not device-specific
operating limits.

Unsupported value types raise `TypeError`; invalid numeric values and read-only
registers raise `ValueError`; unknown names raise `KeyError`. Messages identify
the register. These are not uncertain transport writes and are not wrapped as
`ThermiaWriteError`. Valid writes retain the existing acknowledgement and cleanup
behavior.

### Mega default polls

The Mega discrete-input block endpoints now include the documented alarm class E
at address 4 and primary-unit/oil-boost statuses at addresses 84–86. Both full
polls and targeted reads of these registers no longer fail during chunk
construction. The gaps between blocks and the Inverter ranges are unchanged.

## Examples

These scripts contact real equipment. Use them only with the owner's permission
and replace the documentation-only address below with the intended heat pump.
Neither script runs on import or supplies a default host. Use `--help` to see the
arguments without opening a connection.

Read a complete snapshot (the default model is `inverter` and port is `502`):

```sh
python example.py 192.0.2.1
python example.py 192.0.2.1 --kind mega --port 1502
```

**The write example changes the comfort-wheel setting.** Both the host and the
requested Celsius value are required; there is no default write value:

```sh
python examplewrite.py 192.0.2.1 20.15
```

It writes once and reports acknowledgement, not a readback or a guarantee that
the device retained the exact requested value. Do not retry automatically after
a missing acknowledgement: the write may already have been applied. Argument
errors exit with status 2; operation failures print to stderr and exit with
status 1; success exits with status 0. `--port` and `--kind` replace the old
positional connection options in both scripts.

## Tests

Use a separate development environment, not a running Home Assistant environment:

```sh
python3 -m venv /tmp/pythermiagenesis-dev
/tmp/pythermiagenesis-dev/bin/python -m pip install -e . pytest pytest-cov
/tmp/pythermiagenesis-dev/bin/python -m pytest
```

The regression suite uses the real library with a mocked Modbus transport. It
does not connect to or write to a physical heat pump.

## Releases

See the [maintainer release process](.github/RELEASING.md) for automatic
version-driven publishing, prerelease tags and recovery from failed uploads.

## documentation

Thermia Modbus TCP documentation according to model:  
MEGA <https://www.geotherma.be/wp-content/uploads/2026/02/Modbus-protocol-for-Genesis-platform-17.1-MEGA.pdf>  
Atlas, Calibra & Diplomat Inverter <https://www.geotherma.be/wp-content/uploads/2026/02/Modbus-protocol-for-Genesis-platform-17.1-Calibra.pdf>  
~~Athena <https://www.geotherma.be/wp-content/uploads/2026/02/Modbus-protocol-for-Genesis-platform-17.1-Athena.pdf>~~

## Request batching

`max_registers` controls how many Modbus addresses a request may span (default
`16`). Both words of a 32-bit value count toward this limit. If a value would
extend a batch past the limit or its configured readable block, it starts a new
request instead. Both words must fit within one configured block.

`max_registers=1` retains individual logical-value reads: a 32-bit value still
uses one **two-word request**, not two separate reads. Operating-hour counters
and the total-energy counter are combined automatically, including their word
order and scaling. Other values are read individually with this setting.

Batching may still include unused addresses within a configured block. The
configured limit is not a guarantee that every firmware supports that batch size.
