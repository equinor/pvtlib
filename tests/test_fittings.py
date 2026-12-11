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

import math

import fluids.fittings
import numpy as np
import pytest

from pvtlib.equipment.fittings import K_fitting, K_sudden_expansion


def test_K_fitting_epanet_values():
    '''Values as printed in EPANET 2 Users Manual, EPA/600/R-00/057, Table 3.3, p. 32.'''
    expected = {
        'globe_valve': 10.0, 'angle_valve': 5.0, 'swing_check_valve': 2.5, 'gate_valve': 0.2,
        'elbow_90_short_radius': 0.9, 'elbow_90_medium_radius': 0.8, 'elbow_90_long_radius': 0.6,
        'elbow_45': 0.4, 'return_bend_180': 2.2, 'tee_run': 0.6, 'tee_branch': 1.8,
        'entrance_square': 0.5, 'exit': 1.0,
    }
    for fitting, K in expected.items():
        assert K_fitting(fitting) == K, fitting
        assert K_fitting(fitting, source='EPANET') == K, fitting


def test_K_fitting_unknown_name_or_source_raises():
    with pytest.raises(ValueError):
        K_fitting('elbow_90')
    with pytest.raises(ValueError):
        K_fitting('elbow_90_long_radius', source='Crane')


def test_K_sudden_expansion():
    '''Borda-Carnot, K = (1 - (D1/D2)^2)^2: D1/D2 = 0.5 gives 0.5625; equal diameters 0; a very
    large D2 tends to the exit loss K = 1.'''
    assert math.isclose(K_sudden_expansion(0.05, 0.1), 0.5625, rel_tol=1e-15)
    assert K_sudden_expansion(0.1, 0.1) == 0.0
    assert math.isclose(K_sudden_expansion(0.1, 100.0), (1.0 - 1e-6) ** 2, rel_tol=1e-15)


def test_K_sudden_expansion_matches_fluids():
    '''fluids.fittings.diffuser_sharp with method 'Rennels' is the same Borda-Carnot expression.'''
    for D1, D2 in [(0.05, 0.1), (0.0254, 0.17308), (0.1, 0.11), (0.1, 1.0)]:
        assert math.isclose(K_sudden_expansion(D1, D2), fluids.fittings.diffuser_sharp(D1, D2, method='Rennels'),
                            rel_tol=1e-12), (D1, D2)


def test_K_sudden_expansion_invalid():
    for D1, D2 in [(0.1, 0.05), (0.0, 0.1), (-0.1, 0.1), (np.nan, 0.1), (0.1, np.inf)]:
        assert math.isnan(K_sudden_expansion(D1, D2)), (D1, D2)
        with pytest.raises(ValueError):
            K_sudden_expansion(D1, D2, check_input=True)
