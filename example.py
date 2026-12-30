"""Read a complete snapshot from an explicitly selected heat pump."""

import argparse
import asyncio
import logging
import sys

from pythermiagenesis import ThermiaConnectionError, ThermiaGenesis, ThermiaReadError
from pythermiagenesis.const import KEY_ADDRESS, REGISTERS, KEY_DEFAULT_POLL


async def main(args):
    try:
        thermia = ThermiaGenesis(args.host, port=args.port, kind=args.kind, delay=0.15)
        data = await thermia.async_update()
        read_errors = 0
        if args.include_non_default:
            non_default_registers = [
                name
                for name, meta in REGISTERS.items()
                if meta.get(args.kind, False)
                and meta.get(KEY_DEFAULT_POLL, True) is False
            ]

            for name in non_default_registers:
                try:
                    extra_data = await thermia.async_update(
                        only_registers=[name]
                    )
                except ThermiaReadError as error:
                    read_errors += 1
                    print(
                        f"Non-default register {name} read failed: {error}",
                        file=sys.stderr,
                    )
                    continue

                if name in extra_data:
                    data[name] = extra_data[name]
                else:
                    print(
                        f"{name}: not returned "
                        "(possibly skipped conditionally)"
                    )
    except (ThermiaConnectionError, TypeError, ValueError) as error:
        print(f"Read failed: {error}", file=sys.stderr)
        return 1

    print(f"Model: {thermia.model}")
    print(f"Firmware: {thermia.firmware}")
    for name, value in data.items():
        print(f"{REGISTERS[name][KEY_ADDRESS]}\t{name}\t{value}")
    return 1 if read_errors else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host", help="Heat-pump hostname or IP address")
    parser.add_argument("--port", type=int, default=502, help="Modbus TCP port (default: 502)")
    parser.add_argument("--kind", choices=("inverter", "mega"), default="inverter")
    parser.add_argument("--include-non-default", action="store_true", help="Read non-default registers individually")
    args = parser.parse_args()
    if not args.host.strip():
        parser.error("host must not be empty")
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")

    logging.basicConfig(level=logging.INFO)
    # Explicit loop setup supports Python 3.6 as well as Python 3.14.
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        sys.exit(loop.run_until_complete(main(args)))
    finally:
        loop.close()
        asyncio.set_event_loop(None)
