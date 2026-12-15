"""The machine agent on a fake machine that can be made to misbehave, for
building the CNC screen (plans/machine-control/06-cnc-screen.md).

    python scripts/fake_agent.py --site http://localhost:5000

It serves the same local API as ``python -m machine.server --fake``, and reads
commands from the terminal, each a thing the fake machine's rig does:

    press E-stop        an input closes (its name as the screen shows it)
    release E-stop
    drop                the link to the board is lost
    restore
    fail home           the next of that action fails
    fail-line 12        the next program fails at that line
    inputs              the names of the inputs

Nothing here is installed on the laptop, and it keeps no settings.
"""
import argparse
import sys
import threading

from machine.fake import FakeMachine, RealClock
from machine.server.agent import Agent
from machine.server.api import LocalApi
from machine.server.settings import DEFAULT_PORT, new_settings


def rig(machine: FakeMachine, line: str) -> str:
    """Do one command. What to say about it."""
    command, _, rest = line.strip().partition(' ')
    rest = rest.strip()
    try:
        if command == 'press' and rest:
            machine.press(rest)
        elif command == 'release' and rest:
            machine.release(rest)
        elif command == 'drop':
            machine.drop_link()
        elif command == 'restore':
            machine.restore_link()
        elif command == 'fail' and rest:
            machine.fail_next(rest)
        elif command == 'fail-line' and rest:
            machine.fail_program_at(int(rest))
        elif command == 'inputs':
            return ', '.join(known.name for known in machine.status().inputs)
        elif command:
            return 'press <input> | release <input> | drop | restore | fail <action> | fail-line <n> | inputs'
    except (KeyError, ValueError) as problem:
        return str(problem).strip("'")
    status = machine.status()
    return f'{status.state.value}' + (f': {status.problem.sentence}' if status.problem else '')


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--site', default='http://localhost:5000',
                        help='the copy of the GPRO site whose pages may call')
    parser.add_argument('--listen', type=int, default=DEFAULT_PORT)
    parser.add_argument('--name', default='Fake agent')
    args = parser.parse_args()

    machine = FakeMachine(clock=RealClock()).start()
    agent = Agent(machine, new_settings(name=args.name, site=args.site, port=args.listen))
    agent.start()
    api = LocalApi(agent)
    threading.Thread(target=api.serve_forever, daemon=True).start()
    print(f'The fake machine is at http://localhost:{api.port} for {api.origin}. '
          f'Type a command, or Ctrl-D to end.', flush=True)
    try:
        for line in sys.stdin:
            print(rig(machine, line), flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        agent.bring_to_rest()
        api.close()
        agent.close()
        machine.close()


if __name__ == '__main__':
    main()
