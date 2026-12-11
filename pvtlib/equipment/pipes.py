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
Single-phase pressure drop in pipes, and flow rate from pressure drop.

The functions are stand-alone: density, viscosity and velocity (or pressures) are inputs, and the
caller decides where the fluid properties come from. Loss coefficients K of fittings and valves
are inputs as well; see `pvtlib.equipment.fittings` and `pvtlib.equipment.valves.K_from_Kv`.

Units follow the other pvtlib functions: lengths and diameters [m], velocity [m/s], density
[kg/m3], dynamic viscosity [Pa s], differential pressure [mbar], absolute pressure [bara], mass
flow [kg/h], volume flow [m3/h].

Sign convention: dP = P_inlet - P_outlet, positive in the flow direction. dz is the elevation of
the outlet above the inlet.
"""

import math

import numpy as np
from scipy.optimize import brentq

from pvtlib.constants import G_N
from pvtlib.fluid_mechanics import (
    RE_LAMINAR_MAX,
    RE_TURBULENT_MIN,
    _TURBULENT_FRICTION,
    _check_friction_factor_method,
    _churchill_1977,
    _relative_roughness_in_domain,
    friction_factor,
    reynolds_number,
)


def _is_finite(*values):
    '''True if all values are finite numbers (no NaN, no inf).'''
    return all(math.isfinite(x) for x in values)


def _as_floats(*values):
    '''
    Inputs as Python floats (binary64). NumPy integer or float32 scalars would otherwise overflow or
    lose precision in intermediate results such as v**2. Non-numeric input raises TypeError or
    ValueError (a programming error).
    '''
    return tuple(float(x) for x in values)


_NOT_REPRESENTABLE = 'Result not representable in floating point (input values far outside physical ranges)'
_NOT_CONVERGED = 'Root solver did not converge'


def _checked(results, check_input):
    '''
    Results unchanged if no value is infinite; otherwise all NaN, or ValueError with check_input.
    Extreme but finite input values can give results that are not representable.
    '''
    if any(math.isinf(x) for x in results.values()):
        if check_input:
            raise ValueError(_NOT_REPRESENTABLE)
        return {key: np.nan for key in results}
    return results


#%% Incompressible flow
def pressure_drop_pipe(v, rho, mu, D, L, roughness, K=0.0, dz=0.0, method='colebrook', check_input=False):
    r'''
    Pressure drop for incompressible single-phase flow in a pipe with fittings and elevation.

    Darcy-Weisbach with loss coefficients [1]_ and static head:

    .. math::
        \Delta P = \left(f\frac{L}{D} + \sum K\right)\frac{\rho v^2}{2} + \rho g \Delta z

    with f from `pvtlib.fluid_mechanics.friction_factor` and g the standard acceleration of free
    fall. Valid for liquids. For gases the density changes and the gas accelerates along the pipe;
    the equation is only adequate when both the relative pressure drop dP/P and the term
    :math:`\rho v^2/P` (the square of the velocity relative to the isothermal speed of sound
    :math:`\sqrt{P/\rho}`) are small. The local pressure gradient of isothermal gas flow is larger
    than the incompressible one by the factor :math:`1/(1 - \rho v^2/P)`, so at
    :math:`\rho v^2/P = 0.1` this equation is about 10 % low even over a short pipe with a small
    pressure drop. Use `outlet_pressure_gas_pipe_isothermal` otherwise. All K values must be based on
    the velocity v in this pipe. The result is the static pressure difference between two points
    with the same velocity (same diameter). For a line with several diameters, call the function
    once per section; the static pressure then also changes with the velocity head,
    :math:`\rho (v_{out}^2 - v_{in}^2)/2`, and each area change has its own loss coefficient with
    its own reference velocity (e.g. `pvtlib.equipment.fittings.K_sudden_expansion`).

    Parameters
    ----------
    v : float
        Mean velocity in the pipe [m/s], >= 0. v = 0 gives the static head only.
    rho : float
        Density [kg/m3].
    mu : float
        Dynamic viscosity [Pa s].
    D : float
        Inner diameter [m].
    L : float
        Pipe length [m]. L = 0 is allowed (fittings only).
    roughness : float
        Absolute wall roughness [m].
    K : float, optional
        Sum of loss coefficients of fittings and valves, based on the pipe velocity [-].
        The default is 0.
    dz : float, optional
        Elevation of the outlet above the inlet [m]. The default is 0.
    method : str, optional
        Friction factor method, see `pvtlib.fluid_mechanics.friction_factor`. The default is
        ``'colebrook'``, which gives NaN friction in the transitional range 2300 < Re < 4000.
    check_input : bool, optional
        If True, raise ValueError for invalid input or a transitional Reynolds number. If False
        (default), return NaN.

    Returns
    -------
    results : dict
        Dictionary containing the following keys:

        - 'dP': total pressure drop, inlet minus outlet [mbar].
        - 'dP_friction': pipe wall friction [mbar].
        - 'dP_fittings': fittings and valves [mbar].
        - 'dP_elevation': static head [mbar].
        - 'Re': Reynolds number [-].
        - 'f': Darcy friction factor [-]. NaN at v = 0, and in the transitional range with
          ``'colebrook'``, ``'haaland'`` and ``'swamee_jain'``.

    Raises
    ------
    ValueError
        If `method` is unknown (always), or, with `check_input` True, if an input is invalid or
        the Reynolds number is in the transitional range (with L > 0).

    References
    ----------
    .. [1] Bar-Meir, G. (2022). Basics of Fluid Mechanics, version 0.6.7, GNU FDL. Eq. 11.52
       (total loss of a conduit with loss coefficients). https://potto.org/fluidMechanics.pdf
    '''
    _check_friction_factor_method(method)
    results = {key: np.nan for key in ['dP', 'dP_friction', 'dP_fittings', 'dP_elevation', 'Re', 'f']}
    v, rho, mu, D, L, roughness, K, dz = _as_floats(v, rho, mu, D, L, roughness, K, dz)
    valid = (_is_finite(v, rho, mu, D, L, roughness, K, dz)
             and v >= 0 and rho > 0 and mu > 0 and D > 0 and L >= 0 and roughness >= 0 and K >= 0)
    if not valid:
        if check_input:
            raise ValueError('Inputs must be finite; v >= 0; rho, mu, D > 0; L, roughness, K >= 0')
        return results

    try:
        dP_elevation_Pa = rho * G_N * dz
        q_dyn_Pa = 0.5 * rho * v**2  # dynamic pressure, the common reference for f L/D and K
    except OverflowError:
        dP_elevation_Pa = q_dyn_Pa = math.inf
    if math.isinf(dP_elevation_Pa) or math.isinf(q_dyn_Pa):
        if check_input:
            raise ValueError(_NOT_REPRESENTABLE)
        return results

    if v > 0:
        Re = reynolds_number(rho=rho, v=v, D=D, mu=mu)
        # f is only needed with pipe length; with L = 0 it is reported for information and must
        # not raise in the transitional range.
        f = friction_factor(Re, roughness / D, method=method, check_input=check_input and L > 0)
    else:
        Re, f = 0.0, np.nan

    # Wall friction only where there is pipe length and flow; this keeps fittings-only (L = 0)
    # and no-flow cases valid even though f is undefined there.
    dP_friction_Pa = f * L / D * q_dyn_Pa if (L > 0 and v > 0) else 0.0
    dP_fittings_Pa = K * q_dyn_Pa
    dP_total_Pa = dP_friction_Pa + dP_fittings_Pa + dP_elevation_Pa
    if any(math.isinf(x) for x in (dP_friction_Pa, dP_fittings_Pa, dP_total_Pa)):
        if check_input:
            raise ValueError(_NOT_REPRESENTABLE)
        return results

    results['dP_friction'] = dP_friction_Pa / 100.0  # Pa -> mbar
    results['dP_fittings'] = dP_fittings_Pa / 100.0
    results['dP_elevation'] = dP_elevation_Pa / 100.0
    results['dP'] = dP_total_Pa / 100.0
    results['Re'] = Re
    results['f'] = f
    return _checked(results, check_input)


def _snap_to_branch(Re, branch):
    '''
    Keep Re on the friction branch the solution was found on.

    A solution accepted at a branch limit within round-off can lie just inside the transitional
    range; it is moved onto that branch's limit (2300 for 'laminar', 4000 for 'turbulent'). Re
    values already inside the branch are not changed.
    '''
    if branch == 'laminar':
        return min(Re, RE_LAMINAR_MAX)
    if branch == 'turbulent':
        return max(Re, RE_TURBULENT_MIN)
    return Re


def _solve_branch(residual, x_low, x_high, tol):
    '''
    Root of a continuous, increasing residual in [x_low, x_high], expanding x_high by doubling.

    If residual(x_low) is positive but within tol (round-off at the branch limit), x_low is
    returned. Returns NaN if residual(x_low) > tol (no root above x_low) or no sign change is found.
    '''
    r_low = residual(x_low)
    if r_low > tol:
        return np.nan
    if r_low >= 0:
        return x_low
    for _ in range(200):
        if residual(x_high) >= 0:
            return brentq(residual, x_low, x_high, xtol=1e-300, rtol=4 * np.finfo(float).eps)
        x_low, x_high = x_high, 2.0 * x_high
    return np.nan


def flow_from_pressure_drop_pipe(dP, rho, mu, D, L, roughness, K=0.0, dz=0.0, method='colebrook',
                                 check_input=False):
    r'''
    Flow rate for incompressible single-phase flow in a pipe, from the pressure drop.

    Inverse of `pressure_drop_pipe`, same equation and assumptions. The static head
    :math:`\rho g \Delta z` is removed first; the rest (friction and fittings) drives the flow.
    The velocity is then found on one continuous friction branch at a time, so a solution is
    never taken across the jump between the laminar and turbulent equations:

    - laminar (Re <= 2300): explicit, :math:`(K\rho/2) v^2 + (32\mu L/D^2) v = \Delta P_{dyn}`;
    - turbulent (Re >= 4000): root finding (Brent's method) with the selected friction method;
    - with ``'colebrook'``, ``'haaland'`` and ``'swamee_jain'``, a driving pressure drop between
      the two branches corresponds to the transitional range and gives NaN;
    - with ``'churchill'`` the friction factor is continuous and one search is used.

    Parameters
    ----------
    dP : float
        Total pressure drop, inlet minus outlet [mbar].
    rho : float
        Density [kg/m3].
    mu : float
        Dynamic viscosity [Pa s].
    D : float
        Inner diameter [m].
    L : float
        Pipe length [m]. L > 0 or K > 0 is required.
    roughness : float
        Absolute wall roughness [m].
    K : float, optional
        Sum of loss coefficients of fittings and valves, based on the pipe velocity [-].
    dz : float, optional
        Elevation of the outlet above the inlet [m].
    method : str, optional
        Friction factor method, see `pvtlib.fluid_mechanics.friction_factor`.
    check_input : bool, optional
        If True, raise ValueError when no valid solution exists. If False (default), return NaN.

    Returns
    -------
    results : dict
        Dictionary containing the following keys:

        - 'MassFlow': mass flow rate [kg/h].
        - 'VolFlow': volume flow rate [m3/h].
        - 'Velocity': mean velocity [m/s].
        - 'Re': Reynolds number [-].
        - 'f': Darcy friction factor [-].

        Zero flow if dP equals the static head. NaN if dP is below the static head (flow would be
        in the reverse direction), or the solution is in the transitional range.

    Raises
    ------
    ValueError
        If `method` is unknown (always), or, with `check_input` True, if an input is invalid, no
        valid solution exists or the root solver does not converge.
    '''
    _check_friction_factor_method(method)
    results = {key: np.nan for key in ['MassFlow', 'VolFlow', 'Velocity', 'Re', 'f']}
    dP, rho, mu, D, L, roughness, K, dz = _as_floats(dP, rho, mu, D, L, roughness, K, dz)
    valid = (_is_finite(dP, rho, mu, D, L, roughness, K, dz)
             and rho > 0 and mu > 0 and D > 0 and L >= 0 and roughness >= 0 and K >= 0 and (L > 0 or K > 0)
             # Roughness only matters with pipe length, as in pressure_drop_pipe.
             and (L == 0 or _relative_roughness_in_domain(roughness / D, method)))
    if not valid:
        if check_input:
            raise ValueError('Inputs must be finite; rho, mu, D > 0; L, roughness, K >= 0; L or K > 0; '
                             'roughness / D within the domain of the friction equation')
        return results

    # Driving pressure drop: total minus static head. The static head is subtracted in mbar, with
    # the same arithmetic as pressure_drop_pipe, so a forward result with zero flow inverts
    # exactly to zero flow.
    dP_static_mbar = rho * G_N * dz / 100.0
    dP_dyn_Pa = (dP - dP_static_mbar) * 100.0
    # Absolute round-off in dP_dyn from the subtraction [Pa]. It sets the tolerance at zero flow
    # and at the regime limits; with a large static head it is much larger than the round-off of
    # dP_dyn itself.
    dP_dyn_roundoff_Pa = 16.0 * np.finfo(float).eps * (abs(dP) + abs(dP_static_mbar)) * 100.0
    if not (math.isfinite(dP_dyn_Pa) and math.isfinite(dP_dyn_roundoff_Pa)):
        if check_input:
            raise ValueError(_NOT_REPRESENTABLE)
        return results
    if -dP_dyn_roundoff_Pa <= dP_dyn_Pa < 0:
        dP_dyn_Pa = 0.0  # round-off
    if dP_dyn_Pa < 0:
        if check_input:
            raise ValueError('dP is below the static head rho*g*dz: no flow from inlet to outlet')
        return results

    try:
        eD = roughness / D
        v_per_Re = mu / (rho * D)  # velocity per unit Reynolds number [m/s]
        a = 0.5 * K * rho  # fittings term coefficient [Pa/(m/s)^2]
        b = 32.0 * mu * L / D**2  # laminar wall-friction coefficient (f = 64/Re) [Pa/(m/s)]
        if not (0.0 < v_per_Re < math.inf and math.isfinite(eD) and math.isfinite(b)):
            raise OverflowError  # an intermediate value underflowed or overflowed
    except (ZeroDivisionError, OverflowError):
        # Input values so extreme that intermediate values are not representable.
        if check_input:
            raise ValueError(_NOT_REPRESENTABLE)
        return results
    # Relative tolerance at the regime limits: round-off only, capped at 1e-3, far below the factor
    # 1.7 jump in f between the branches, so the branches stay distinct.
    rel_tol = min(max(1e-10, dP_dyn_roundoff_Pa / dP_dyn_Pa), 1e-3) if dP_dyn_Pa > 0 else 1e-10
    tol = 2.0 * rel_tol * dP_dyn_Pa  # residual tolerance at the turbulent branch limit [Pa]

    def residual(v, f):
        return (f * L / D + K) * 0.5 * rho * v**2 - dP_dyn_Pa

    def laminar_velocity():
        # a v^2 + b v = dP_dyn, solved in the numerically stable form of the quadratic root.
        return 2.0 * dP_dyn_Pa / (b + math.sqrt(b**2 + 4.0 * a * dP_dyn_Pa))

    branch = None
    try:
        if dP_dyn_Pa == 0:
            v = 0.0
        elif L == 0:
            # Fittings only: no wall friction, so no flow-regime dependence.
            v = math.sqrt(dP_dyn_Pa / a)
        elif method == 'churchill':
            # Below Re = 1 Churchill equals 64/Re to machine precision: explicit laminar solution
            # there; above, search the continuous Churchill equation.
            v_lam = laminar_velocity()
            if v_lam <= v_per_Re:
                v = v_lam
            else:
                v = _solve_branch(lambda v: residual(v, _churchill_1977(v / v_per_Re, eD)),
                                  v_per_Re, 2.0 * v_per_Re, tol)
        else:
            v_lam = laminar_velocity()
            if v_lam / v_per_Re <= RE_LAMINAR_MAX * (1.0 + rel_tol):
                v, branch = v_lam, 'laminar'
            else:
                branch = 'turbulent'
                v_turb_min = RE_TURBULENT_MIN * v_per_Re
                v = _solve_branch(lambda v: residual(v, _TURBULENT_FRICTION[method](v / v_per_Re, eD)),
                                  v_turb_min, 2.0 * v_turb_min, tol)
    except RuntimeError as exc:
        # Solver non-convergence says nothing about the flow regime; report it as such.
        if check_input:
            raise ValueError(_NOT_CONVERGED) from exc
        v = np.nan
    except (ValueError, ZeroDivisionError, OverflowError):
        v = np.nan

    if np.isnan(v):
        if check_input:
            raise ValueError('No valid solution: the flow is in the transitional range 2300 < Re < 4000')
        return results

    area_m2 = math.pi * D**2 / 4.0
    results['Velocity'] = v
    results['VolFlow'] = v * area_m2 * 3600.0  # m3/s -> m3/h
    results['MassFlow'] = results['VolFlow'] * rho
    results['Re'] = _snap_to_branch(v / v_per_Re, branch)
    results['f'] = friction_factor(results['Re'], eD, method=method) if v > 0 else np.nan
    return _checked(results, check_input)


#%% Isothermal compressible gas flow
def _isothermal_mass_flux_squared(y, P1_Pa, rho1, fLD):
    '''
    Mass flux squared [kg2/(m4 s2)] from the isothermal gas pipe equation, for y = (P1 - P2)/P1.

    Written in y with log1p so that very small pressure drops keep full precision.
    '''
    if y == 0:
        return 0.0
    return rho1 * P1_Pa * y * (2.0 - y) / (fLD - 2.0 * math.log1p(-y))


def _isothermal_choke_pressure_ratio(fLD):
    '''
    Outlet/inlet pressure ratio r at which the isothermal mass flux is at its maximum.

    Setting dG/dP2 = 0 in the isothermal gas pipe equation gives r^2 (fL/D + 1 - 2 ln r) = 1. The
    left side increases monotonically with r, so there is one root in (0, 1). At
    r = 0.5/sqrt(fL/D + 1) the left side is below 1 for all fL/D >= 0, so [0.5/sqrt(fL/D + 1), 1]
    always brackets the root.
    '''
    r_low = 0.5 / math.sqrt(fLD + 1.0)
    return brentq(lambda r: r**2 * (fLD + 1.0 - 2.0 * math.log(r)) - 1.0, r_low, 1.0, xtol=1e-15)


def outlet_pressure_gas_pipe_isothermal(v1, P1, rho1, mu, D, L, roughness, method='colebrook',
                                        check_input=False):
    r'''
    Outlet pressure for isothermal compressible gas flow in a horizontal pipe.

    Momentum balance and mass conservation [1]_ with density proportional to pressure (constant
    temperature and compressibility factor Z) and constant viscosity, integrated over the pipe
    (Darcy friction factor):

    .. math::
        P_1^2 - P_2^2 = G^2\frac{P_1}{\rho_1}\left(f\frac{L}{D} + 2\ln\frac{P_1}{P_2}\right)

    with :math:`G = \rho_1 v_1` the mass flux. With constant viscosity the Reynolds number, and
    therefore f, is constant along the pipe. The mass flux has a maximum (isothermal choking) at
    the outlet pressure ratio :math:`r = P_2/P_1` that satisfies :math:`r^2(fL/D + 1 - 2\ln r) = 1`,
    where the outlet velocity equals the isothermal speed of sound :math:`\sqrt{P/\rho}`. NaN is
    returned if the given flow exceeds this maximum.

    Not included: elevation, fittings, heat transfer and Joule-Thomson cooling. Accuracy depends
    on how much Z and viscosity change along the pipe. For one case (methane, 50 bara, 40 degC,
    D = 0.1 m, L = 1000 m) the result was within 1 % of a real-gas integration with AGA8 GERG-2008
    up to (P1 - P2)/P1 of about 25 %; this is a result for that case, not a general limit.

    Parameters
    ----------
    v1 : float
        Velocity at the inlet [m/s].
    P1 : float
        Inlet pressure [bara].
    rho1 : float
        Density at inlet pressure and flowing temperature [kg/m3].
    mu : float
        Dynamic viscosity, taken as constant [Pa s].
    D : float
        Inner diameter [m].
    L : float
        Pipe length [m].
    roughness : float
        Absolute wall roughness [m].
    method : str, optional
        Friction factor method, see `pvtlib.fluid_mechanics.friction_factor`.
    check_input : bool, optional
        If True, raise ValueError for invalid input, a transitional Reynolds number or choked flow.
        If False (default), return NaN.

    Returns
    -------
    results : dict
        Dictionary containing the following keys:

        - 'P2': outlet pressure [bara].
        - 'dP': P1 - P2 [mbar].
        - 'Velocity_outlet': velocity at the outlet [m/s].
        - 'Re': Reynolds number [-].
        - 'f': Darcy friction factor [-].

    Raises
    ------
    ValueError
        If `method` is unknown (always), or, with `check_input` True, as described above or if
        the root solver does not converge.

    References
    ----------
    .. [1] Bar-Meir, G. (2021). Fundamentals of Compressible Fluid Mechanics, version 0.5.0, GNU
       FDL. Chapter 9 (isothermal flow), eq. 9.2 (momentum) and 9.4 (mass), here integrated with
       density proportional to pressure. Eq. 9.42 in [1] gives the same relation in Fanning and
       Mach number form, but is printed with the opposite sign on the logarithmic term.
       https://potto.org/gd.pdf
    '''
    _check_friction_factor_method(method)
    results = {key: np.nan for key in ['P2', 'dP', 'Velocity_outlet', 'Re', 'f']}
    v1, P1, rho1, mu, D, L, roughness = _as_floats(v1, P1, rho1, mu, D, L, roughness)
    valid = (_is_finite(v1, P1, rho1, mu, D, L, roughness)
             and v1 > 0 and P1 > 0 and rho1 > 0 and mu > 0 and D > 0 and L > 0 and roughness >= 0
             and _relative_roughness_in_domain(roughness / D, method))
    if not valid:
        if check_input:
            raise ValueError('Inputs must be finite; v1, P1, rho1, mu, D, L > 0; roughness >= 0 and roughness / D '
                             'within the domain of the friction equation')
        return results

    P1_Pa = P1 * 1e5  # bara -> Pa
    G = rho1 * v1
    Re = reynolds_number(rho=rho1, v=v1, D=D, mu=mu)  # constant along the pipe for constant mu
    f = friction_factor(Re, roughness / D, method=method, check_input=check_input)
    if np.isnan(f):
        return results
    fLD = f * L / D

    try:
        # Highest mass flux the pipe can carry is at the choke pressure ratio.
        y_choke = 1.0 - _isothermal_choke_pressure_ratio(fLD)
        G2_max = _isothermal_mass_flux_squared(y_choke, P1_Pa, rho1, fLD)
        if abs(G2_max - G**2) <= 1e-12 * G**2:
            y = y_choke  # at the choke point within round-off (G^2(y) is flat there)
        elif G2_max < G**2:
            y = np.nan  # choked: flow above the isothermal maximum
        else:
            # Subsonic branch: G^2(y) increases from 0 at y = 0 to its maximum at y_choke.
            y = brentq(lambda y: _isothermal_mass_flux_squared(y, P1_Pa, rho1, fLD) - G**2,
                       0.0, y_choke, xtol=1e-300, rtol=4 * np.finfo(float).eps)
    except RuntimeError as exc:
        # Solver non-convergence says nothing about the flow regime; report it as such.
        if check_input:
            raise ValueError(_NOT_CONVERGED) from exc
        y = np.nan
    except (ValueError, ZeroDivisionError, OverflowError):
        y = np.nan

    if np.isnan(y):
        if check_input:
            raise ValueError('Flow is choked: the pipe cannot carry this flow isothermally')
        return results

    results['P2'] = P1 * (1.0 - y)
    results['dP'] = P1_Pa * y / 100.0  # Pa -> mbar
    results['Velocity_outlet'] = v1 / (1.0 - y)  # density proportional to pressure
    results['Re'] = Re
    results['f'] = f
    return _checked(results, check_input)


def flow_from_pressure_drop_gas_pipe_isothermal(P1, P2, rho1, mu, D, L, roughness, method='colebrook',
                                                check_input=False):
    r'''
    Flow rate for isothermal compressible gas flow in a horizontal pipe, from P1 and P2.

    Inverse of `outlet_pressure_gas_pipe_isothermal`, same equation and assumptions. P2 is the
    pressure at the pipe outlet. If the outlet velocity of the solution would exceed the isothermal
    speed of sound, :math:`G > (P_2/P_1)\sqrt{\rho_1 P_1}`, the pipe outlet is choked: P2 is then
    a downstream back pressure, not the pipe outlet pressure, and NaN is returned. Laminar and
    turbulent branches are solved separately, as in `flow_from_pressure_drop_pipe`.

    Because P2 is given as an absolute pressure, the relative precision of the flow is limited to
    about machine epsilon times P1/(P1 - P2) for very small pressure drops.

    Parameters
    ----------
    P1 : float
        Inlet pressure [bara].
    P2 : float
        Outlet pressure [bara], 0 < P2 < P1.
    rho1 : float
        Density at inlet pressure and flowing temperature [kg/m3].
    mu : float
        Dynamic viscosity, taken as constant [Pa s].
    D : float
        Inner diameter [m].
    L : float
        Pipe length [m].
    roughness : float
        Absolute wall roughness [m].
    method : str, optional
        Friction factor method, see `pvtlib.fluid_mechanics.friction_factor`.
    check_input : bool, optional
        If True, raise ValueError when no valid solution exists. If False (default), return NaN.

    Returns
    -------
    results : dict
        Dictionary containing the following keys:

        - 'MassFlow': mass flow rate [kg/h].
        - 'VolFlow': volume flow rate at inlet conditions (P1, rho1) [m3/h].
        - 'Velocity': velocity at the inlet [m/s].
        - 'Velocity_outlet': velocity at the outlet [m/s].
        - 'Re': Reynolds number [-].
        - 'f': Darcy friction factor [-].

    Raises
    ------
    ValueError
        If `method` is unknown (always), or, with `check_input` True, if an input is invalid, no
        valid solution exists or the root solver does not converge.

    References
    ----------
    See `outlet_pressure_gas_pipe_isothermal`.
    '''
    _check_friction_factor_method(method)
    results = {key: np.nan for key in ['MassFlow', 'VolFlow', 'Velocity', 'Velocity_outlet', 'Re', 'f']}
    P1, P2, rho1, mu, D, L, roughness = _as_floats(P1, P2, rho1, mu, D, L, roughness)
    valid = (_is_finite(P1, P2, rho1, mu, D, L, roughness)
             and P1 > P2 > 0 and rho1 > 0 and mu > 0 and D > 0 and L > 0 and roughness >= 0
             and _relative_roughness_in_domain(roughness / D, method))
    if not valid:
        if check_input:
            raise ValueError('Inputs must be finite; P1 > P2 > 0; rho1, mu, D, L > 0; roughness >= 0 and '
                             'roughness / D within the domain of the friction equation')
        return results

    P1_Pa = P1 * 1e5  # bara -> Pa
    y = (P1 - P2) / P1
    eD = roughness / D
    G_per_Re = mu / D  # mass flux per unit Reynolds number [kg/(m2 s)]
    if not 0.0 < G_per_Re < math.inf:
        # mu / D underflowed or overflowed: input values far outside physical ranges.
        if check_input:
            raise ValueError(_NOT_REPRESENTABLE)
        return results
    C = rho1 * P1_Pa * y * (2.0 - y)  # (P1^2 - P2^2) rho1/P1 [kg2/(m4 s2)]
    # 2 ln(P1/P2): log1p keeps precision for small pressure drops; logs of P1 and P2 avoid
    # log1p(-1) when P2 is many orders of magnitude below P1.
    log_term = -2.0 * math.log1p(-y) if y < 0.5 else 2.0 * (math.log(P1) - math.log(P2))
    # Relative precision of G is limited by P2 being an absolute pressure, about
    # eps * P1/(P1 - P2). Used as tolerance at the regime limits, capped at 1e-3, far below the
    # factor 1.7 jump in f, so the two branches stay distinct.
    rel_tol = min(max(1e-10, 16.0 * np.finfo(float).eps / y), 1e-3)

    def residual(G, f):
        return G**2 * (f * L / D + log_term) - C

    def laminar_G():
        # With f = 64/Re: log_term G^2 + (64 mu L / D^2) G - C = 0, stable root form.
        b = 64.0 * mu * L / D**2
        return 2.0 * C / (b + math.sqrt(b**2 + 4.0 * log_term * C))

    branch = None
    try:
        G_lam = laminar_G()
        if method == 'churchill':
            if G_lam <= G_per_Re:
                G = G_lam
            else:
                G = _solve_branch(lambda G: residual(G, _churchill_1977(G / G_per_Re, eD)),
                                  G_per_Re, 2.0 * G_per_Re, 2.0 * rel_tol * C)
        elif G_lam / G_per_Re <= RE_LAMINAR_MAX * (1.0 + rel_tol):
            G, branch = G_lam, 'laminar'
        else:
            branch = 'turbulent'
            G_turb_min = RE_TURBULENT_MIN * G_per_Re
            G = _solve_branch(lambda G: residual(G, _TURBULENT_FRICTION[method](G / G_per_Re, eD)),
                              G_turb_min, 2.0 * G_turb_min, 2.0 * rel_tol * C)
    except RuntimeError as exc:
        # Solver non-convergence says nothing about the flow regime; report it as such.
        if check_input:
            raise ValueError(_NOT_CONVERGED) from exc
        G = np.nan
    except (ValueError, ZeroDivisionError, OverflowError):
        G = np.nan

    # Choke check on the given outlet: the outlet velocity must not exceed sqrt(P2/rho2), i.e.
    # G <= (P2/P1) sqrt(rho1 P1). Written without squaring P2 to avoid underflow.
    choked = (not np.isnan(G)) and G > (P2 / P1) * math.sqrt(rho1 * P1_Pa) * (1.0 + 1e-12)
    if np.isnan(G) or choked:
        if check_input:
            raise ValueError('No valid solution: choked outlet (P2 below the choke pressure) or '
                             'transitional range 2300 < Re < 4000')
        return results

    area_m2 = math.pi * D**2 / 4.0
    v1 = G / rho1
    results['Velocity'] = v1
    results['Velocity_outlet'] = v1 * P1 / P2  # density proportional to pressure
    results['VolFlow'] = v1 * area_m2 * 3600.0  # m3/s -> m3/h
    results['MassFlow'] = G * area_m2 * 3600.0  # kg/s -> kg/h
    results['Re'] = _snap_to_branch(G / G_per_Re, branch)
    results['f'] = friction_factor(results['Re'], eD, method=method)
    return _checked(results, check_input)
