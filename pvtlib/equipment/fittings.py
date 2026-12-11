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
______________________________________________________________________________
Loss coefficients K of pipe fittings (elbows, tees, entrance, exit, area changes) and fully
open valves, for use as the K input of `pvtlib.equipment.pipes`.

The pressure drop over a fitting is dP = K rho v^2 / 2, with v the reference velocity stated for
each coefficient (normally the velocity in the connected pipe). For valves with a known flow
factor Kv, see `pvtlib.equipment.valves.K_from_Kv`.
"""

import math

import numpy as np

# Typical loss coefficients [-] per fitting type, no size or joint type, transcribed from US EPA,
# EPANET 2 Users Manual, EPA/600/R-00/057, 2000, Table 3.3 (p. 32). Valves fully open. K is based
# on the velocity in the connected pipe and does not include the wall friction of the pipe.
# The manual is a work of the US federal government (EPA report), and EPA states that EPANET is
# public domain (https://www.epa.gov/water-research/epanet, accessed 2026-12-11).
K_FITTINGS_EPANET = {
    'globe_valve': 10.0,
    'angle_valve': 5.0,
    'swing_check_valve': 2.5,
    'gate_valve': 0.2,
    'elbow_90_short_radius': 0.9,
    'elbow_90_medium_radius': 0.8,
    'elbow_90_long_radius': 0.6,
    'elbow_45': 0.4,
    'return_bend_180': 2.2,
    'tee_run': 0.6,
    'tee_branch': 1.8,
    'entrance_square': 0.5,
    'exit': 1.0,
}

_K_FITTING_TABLES = {'EPANET': K_FITTINGS_EPANET}


def K_fitting(fitting, source='EPANET'):
    r'''
    Tabulated loss coefficient K of a pipe fitting or fully open valve.

    The pressure drop over the fitting is :math:`\Delta P = K\rho v^2/2`, with v the velocity in the
    connected pipe. The values are typical values for a fitting type, with no size or joint type.
    Published K values for the same fitting type differ considerably between sources, also with
    size and joint type. Use measured or vendor data where available, and pass them directly as K
    to the pipe functions.

    Sources:

    - ``'EPANET'`` (default): US EPA EPANET 2 Users Manual, Table 3.3 [1]_. Public domain.

    The `source` argument is kept so that further sources can be added without changing existing
    calls. A source is only added when both its redistribution terms and the origin of its data are
    clear.

    Parameters
    ----------
    fitting : str
        Fitting name, a key of `K_FITTINGS_EPANET`: ``'globe_valve'``, ``'angle_valve'``,
        ``'swing_check_valve'``, ``'gate_valve'``, ``'elbow_90_short_radius'``,
        ``'elbow_90_medium_radius'``, ``'elbow_90_long_radius'``, ``'elbow_45'``,
        ``'return_bend_180'``, ``'tee_run'``, ``'tee_branch'``, ``'entrance_square'``, ``'exit'``.
    source : str, optional
        ``'EPANET'`` (default).

    Returns
    -------
    K : float
        Loss coefficient [-].

    Raises
    ------
    ValueError
        If `source` or `fitting` is unknown.

    References
    ----------
    .. [1] Rossman, L.A. (2000). EPANET 2 Users Manual. EPA/600/R-00/057, US Environmental
       Protection Agency. Table 3.3, p. 32. https://nepis.epa.gov/Adobe/PDF/P1007WWU.pdf
    '''
    if source not in _K_FITTING_TABLES:
        raise ValueError(f"Unknown source '{source}'. Use one of {tuple(_K_FITTING_TABLES)}.")
    table = _K_FITTING_TABLES[source]
    if fitting not in table:
        raise ValueError(f"Unknown fitting '{fitting}' for source '{source}'. Use one of {tuple(table)}.")
    return table[fitting]


def K_sudden_expansion(D1, D2, check_input=False):
    r'''
    Loss coefficient of a sudden expansion from inner diameter D1 to D2 (Borda-Carnot), turbulent
    flow.

    From the momentum and energy balance over the expansion [1]_ (eq. 11.48):

    .. math::
        K = \left(1 - \frac{A_1}{A_2}\right)^2 = \left(1 - \frac{D_1^2}{D_2^2}\right)^2

    **K is based on the upstream velocity** :math:`v_1` (in D1), not on the downstream pipe. It is
    the irreversible loss only. The static pressure change across the expansion also includes the
    change in velocity head, :math:`P_1 - P_2 = K\rho v_1^2/2 - \rho(v_1^2 - v_2^2)/2`, which is
    negative (a pressure rise) for an expansion. D2 -> infinity gives K = 1, the exit loss. Not
    valid for laminar flow; [1]_ gives a different expression (eq. 11.49) for that case, which is
    not implemented.

    Parameters
    ----------
    D1 : float
        Upstream (smaller) inner diameter [m].
    D2 : float
        Downstream (larger) inner diameter [m], D2 >= D1.
    check_input : bool, optional
        If True, raise ValueError for invalid input. If False (default), return NaN.

    Returns
    -------
    K : float
        Loss coefficient based on the upstream velocity [-].

    References
    ----------
    .. [1] Bar-Meir, G. (2022). Basics of Fluid Mechanics, version 0.6.7, GNU FDL. Section 11.2,
       eq. 11.48 (sudden expansion, turbulent flow). https://potto.org/fluidMechanics.pdf
    '''
    D1, D2 = float(D1), float(D2)
    if not (math.isfinite(D1) and math.isfinite(D2) and D2 >= D1 > 0):
        if check_input:
            raise ValueError('D1 and D2 must be finite with D2 >= D1 > 0')
        return np.nan
    return (1.0 - (D1 / D2) ** 2) ** 2
