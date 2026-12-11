"""MIT License

Copyright (c) 2025 Christian Hågenvik

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""

"""Guard that the shared constants in pvtlib.constants are defined in one place only.

The standard acceleration of free fall, the standard atmosphere and 0 degC in kelvin must be
imported from pvtlib.constants, not written as numbers in other modules. Docstrings and comments
may mention the values; only code is checked.
"""

import io
import re
import tokenize
from pathlib import Path

import pvtlib

PACKAGE_DIR = Path(pvtlib.__file__).resolve().parent

# Numeric literals of the shared constants, as they could be written in code.
SHARED_CONSTANT_LITERALS = re.compile(r'^(9\.81|9\.8066[5]?|101\.325|101325(\.0*)?|1\.01325|273\.15)$')


def _numbers_in_code(path):
    """Numeric literals in the code of a Python file (strings and comments excluded)."""
    with open(path, encoding='utf-8') as fh:
        tokens = tokenize.generate_tokens(io.StringIO(fh.read()).readline)
        return [(tok.start[0], tok.string) for tok in tokens if tok.type == tokenize.NUMBER]


def test_shared_constants_are_only_defined_in_constants_module():
    offenders = []
    for path in sorted(PACKAGE_DIR.rglob('*.py')):
        if path.name in ('constants.py', '_version.py'):
            continue
        for line, number in _numbers_in_code(path):
            if SHARED_CONSTANT_LITERALS.match(number):
                offenders.append(f'{path.relative_to(PACKAGE_DIR)}:{line}: {number}')
    assert offenders == [], 'Use pvtlib.constants instead of: ' + ', '.join(offenders)
