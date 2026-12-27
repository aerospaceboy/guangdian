"""Windows console-free launcher. The analysis package never enumerates devices."""

from optolab.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main())
