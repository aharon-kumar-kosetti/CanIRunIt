import re


def compare(actual: str, spec: str, *, node: bool = True) -> bool | None:
    """Tri-state result for simple numeric intersections and Node alternatives."""
    def parts(value: str) -> tuple[int, ...]:
        return tuple(map(int, (value.split('.') + ['0', '0'])[:3]))

    spec = re.sub(r'([<>=~^]) +(?=[v0-9])', r'\1', spec)
    numeric = r'[0-9]{1,5}(?:\.[0-9]{1,5}){0,2}'
    if not re.fullmatch(numeric, actual):
        return None
    if node:
        if ',' in spec or '==' in spec or re.search(r'(?<![0-9])0[0-9]', spec):
            return None
    elif not all(re.fullmatch(r'(?:>=|<=|==|>|<)' + numeric, term.strip())
                 for term in spec.split(',')):
        return None
    current = parts(actual)
    results = []
    for group in spec.split('||'):
        terms = group.replace(',', ' ').split()
        if not terms:
            return None
        passes = True
        for term in terms:
            match = re.fullmatch(r'(>=|<=|==|>|<|\^|~|=)?v?(\d{1,5}(?:\.\d{1,5}){0,2})', term)
            if not match:
                return None
            op, number = match.groups()
            target = parts(number)
            n = number.count('.') + 1
            if node and op in ('>', '<=') and n < 3:
                higher = current[:n] > target[:n]
                ok = higher if op == '>' else not higher
            elif op in ('^', '~'):
                width = min(n, 2) if op == '~' else next(
                    (i + 1 for i, x in enumerate(target) if x), n)
                ok = current >= target and current[:width] == target[:width]
            elif op in (None, '='):
                ok = current[:n] == target[:n]
            else:
                ok = {'==': current == target, '>=': current >= target, '<=': current <= target,
                      '>': current > target, '<': current < target}[op]
            passes &= ok
        results.append(passes)
    return any(results)
