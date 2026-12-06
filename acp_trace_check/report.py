"""Format findings across recordings."""
from typing import Dict, List, Tuple
from .checker import Finding

def format_report(results: List[Tuple[str, int, List[Finding]]]) -> Tuple[List[str], int]:
    output = []  # type: List[str]
    counts = {}  # type: Dict[str, int]
    severity = {'error': 0, 'warning': 0, 'info': 0}
    total = 0
    for name, line_count, findings in results:
        total += line_count
        for finding in findings:
            output.append('%s:%d %s %s: %s' % (name, finding.line, finding.code, finding.severity, finding.message))
            counts[finding.code] = counts.get(finding.code, 0) + 1
            severity[finding.severity] += 1
    for code in sorted(counts): output.append('count %s %d' % (code, counts[code]))
    output.append('summary: files=%d lines=%d errors=%d warnings=%d info=%d' % (len(results), total, severity['error'], severity['warning'], severity['info']))
    return output, int(severity['error'] > 0)
