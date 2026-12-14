"""The CNC half: the serial port and grblHAL's text protocol. Below the contract.

Built 14 December 2026 and tested against our simulated board, which was corrected
against grblHAL's own firmware running on a desk. **Nothing here has met the real
PicoBOB.** See ``docs/architecture/README-MACHINE.md`` and
``plans/machine-control/02-cnc-half.md``.
"""
