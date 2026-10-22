"""Dispatch a fixed intake task without a PowerShell script dependency."""
import runpy
import sys
from pathlib import Path

TASKS = {'batch_intake', 'setup_colleague', 'self_check', 'auth_minimal',
         'usage_report', 'customer_alias', 'install_or_update'}


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in TASKS:
        print('Choose one task: ' + ', '.join(sorted(TASKS)))
        return 2
    script = Path(__file__).resolve().parent / (sys.argv[1] + '.py')
    sys.path.insert(0, str(script.parent))
    sys.argv = [str(script), *sys.argv[2:]]
    runpy.run_path(str(script), run_name='__main__')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
