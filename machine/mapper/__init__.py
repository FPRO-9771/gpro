"""The mapper: the contract, implemented for a grblHAL board. Below the contract.

The only code that knows both ``machine.contract`` and ``machine.grbl``. It
translates up (what the board says, into the contract's status) and down (the
contract's actions, into what the board needs).

Built 14 December 2026 against our simulated board. **Nothing here has met the
real PicoBOB:** most of what bring-up finds is fixed here, much of it in
``profile.py``. See ``docs/architecture/README-MACHINE.md`` and
``plans/machine-control/03-mapper.md``.
"""
