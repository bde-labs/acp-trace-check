"""Command line interface."""
import argparse
import sys
from typing import List, Tuple
from .checker import check_trace, count_lines
from .report import format_report

def main(argv: List[str]) -> int:
    parser = argparse.ArgumentParser(prog='acp-trace-check')
    parser.add_argument('files', nargs='+', metavar='TRACE')
    args = parser.parse_args(argv)
    recordings = []  # type: List[Tuple[str, bytes]]
    for name in args.files:
        try:
            with open(name, 'rb') as stream: recordings.append((name, stream.read()))
        except OSError:
            print('acp-trace-check: error: %s: cannot read file' % name, file=sys.stderr)
            return 2
    output, code = format_report([(name, count_lines(data), check_trace(data)) for name, data in recordings])
    for line in output: print(line)
    return code


def main_cli() -> int:
    return main(sys.argv[1:])
