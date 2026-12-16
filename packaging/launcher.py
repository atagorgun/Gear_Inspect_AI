"""PyInstaller entry point for GearInspect.exe (same as ``python -m gearinspect``)."""

from gearinspect.app.bootstrap import main

raise SystemExit(main())
