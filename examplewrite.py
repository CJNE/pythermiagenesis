"""Write the comfort-wheel temperature in Celsius; changes heat-pump operation."""

import argparse
import asyncio
import logging
import sys

from pythermiagenesis import ThermiaConnectionError, ThermiaGenesis
from pythermiagenesis.const import ATTR_HOLDING_COMFORT_WHEEL_SETTING


async def main(args):
    try:
        thermia = ThermiaGenesis(args.host, port=args.port, kind=args.kind)
        await thermia.async_set(ATTR_HOLDING_COMFORT_WHEEL_SETTING, args.temperature)
    except (ThermiaConnectionError, TypeError, ValueError) as error:
        print(f"Write failed: {error}", file=sys.stderr)
        return 1

    print(f"Comfort-wheel write acknowledged (requested {args.temperature} °C).")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host", help="Heat-pump hostname or IP address")
    parser.add_argument("temperature", type=float, help="Requested comfort-wheel temperature (°C)")
    parser.add_argument("--port", type=int, default=502, help="Modbus TCP port (default: 502)")
    parser.add_argument("--kind", choices=("inverter", "mega"), default="inverter")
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
