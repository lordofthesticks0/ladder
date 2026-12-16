"""PLC vendor drivers package. Importing registers built-in drivers."""

from openplc.drivers import easycon, omron

__all__ = ["omron", "easycon"]
