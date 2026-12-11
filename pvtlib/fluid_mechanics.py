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
from math import pi
import numpy as np

from pvtlib.constants import G_N

# Kept for existing code that uses this name; the value is defined once, in pvtlib.constants.
GRAVITATIONAL_ACCELERATION = G_N  # Standard acceleration of free fall g_n [m/s2]

def reynolds_number(rho: float, v: float, D: float, mu: float) -> float:
    '''
    Calculate Reynolds number for a fluid flow.
    
    Parameters
    ----------
    rho : float
        Fluid density [kg/m3].
    v : float
        Fluid velocity [m/s].
    D : float
        Inner pipe diameter [m].
    mu : float
        Fluid dynamic viscosity [Pa⋅s].

    Returns
    -------
    Re : float
        Reynolds number [-].

    '''
    
    if rho <= 0 or v <= 0 or D <= 0 or mu <= 0:
        return np.nan
    
    Re = rho * v * D / mu
    
    return Re


#%% Friction factor
RE_LAMINAR_MAX = 2300.0  # Laminar flow up to this Reynolds number [-], Moody diagram in [1] of friction_factor, Fig. 11.3
RE_TURBULENT_MIN = 4000.0  # Turbulent flow from this Reynolds number [-], [1] of friction_factor, section 11.1


def _colebrook(Re, relative_roughness):
    '''
    Darcy friction factor from the Colebrook equation, solved with Newton's method.

    With x = 1/sqrt(f), a = (eps/D)/3.7 and b = 2.51/Re the Colebrook equation is

        g(x) = x + 2 log10(a + b x) = 0,  g'(x) = 1 + (2/ln 10) b / (a + b x).

    g is increasing and concave, so the tangent lies above g: after the first Newton step every
    iterate is at or below the root and increases monotonically towards it. The start value must
    satisfy a + b x < 1 for the first step to stay at x > 0; the Haaland approximation is used when
    it does. The root is positive when a < 1 (eps/D < 3.7), which the caller checks.

    Near the roughness limit a + b x is close to 1, and log10(a + b x) is evaluated as
    log1p(b x - (1 - a)) / ln 10 with 1 - a = (3.7 - eps/D)/3.7, to avoid cancellation; elsewhere
    the logarithm of a + b x is used directly. The iteration stops when the step is at round-off
    level, or not positive after the first step (monotone in exact arithmetic, so a non-positive
    step is round-off). NaN if it does not converge.
    '''
    ln10 = math.log(10.0)
    a = relative_roughness / 3.7
    one_minus_a = (3.7 - relative_roughness) / 3.7
    b = 2.51 / Re
    # Start value from Haaland, 1/sqrt(f) = -1.8 log10((eps/D/3.7)^1.11 + 6.9/Re).
    x = -1.8 * math.log10(a**1.11 + 6.9 / Re)
    if not (x > 0.0 and b * x < one_minus_a):
        x = 0.5 * one_minus_a / b
    tol = 4.0 * np.finfo(float).eps
    for iteration in range(100):
        s_minus_1 = b * x - one_minus_a  # a + b x - 1
        if abs(s_minus_1) < 0.5:
            s, ln_s = 1.0 + s_minus_1, math.log1p(s_minus_1)
        else:
            s = a + b * x
            ln_s = math.log(s)
        dx = (x + 2.0 * ln_s / ln10) / (1.0 + 2.0 * b / (s * ln10))
        x -= dx
        if abs(dx) <= tol * x or (iteration > 0 and dx >= 0.0):
            return 1.0 / (x * x)
    return np.nan


def _churchill_1977(Re, relative_roughness):
    '''
    Darcy friction factor from Churchill (1977), one equation for laminar, transitional and
    turbulent flow [1]_, as printed in eq. (2) of [2]_.

    References
    ----------
    .. [1] Churchill, S.W. (1977). Friction-factor equation spans all fluid-flow regimes. Chemical
       Engineering 84(24), 91-92.
    .. [2] Brkic, D., Praks, P. (2018). Unified friction formulation from laminar to fully rough
       turbulent flow. Applied Sciences 8(11), 2036. doi:10.3390/app8112036 (open access).
    '''
    A = (2.457 * math.log(1.0 / ((7.0 / Re) ** 0.9 + 0.27 * relative_roughness))) ** 16
    B = (37530.0 / Re) ** 16
    return 8.0 * ((8.0 / Re) ** 12 + (A + B) ** -1.5) ** (1.0 / 12.0)


def _haaland(Re, relative_roughness):
    '''Darcy friction factor, Haaland (1983) explicit approximation of Colebrook, turbulent flow.
    Eq. 11.36 in Bar-Meir, Basics of Fluid Mechanics, v0.6.7.'''
    return (-1.8 * math.log10((relative_roughness / 3.7) ** 1.11 + 6.9 / Re)) ** -2


def _swamee_jain(Re, relative_roughness):
    '''Darcy friction factor, Swamee and Jain (1976) explicit approximation of Colebrook, turbulent
    flow. Eq. 11.35 in Bar-Meir, Basics of Fluid Mechanics, v0.6.7.'''
    return 0.25 / math.log10(relative_roughness / 3.7 + 5.74 / Re**0.9) ** 2


# Turbulent-branch formula per method. These methods share 64/Re up to Re = 2300 and NaN in the
# transitional range. 'churchill' is handled separately because it is continuous.
_TURBULENT_FRICTION = {
    'colebrook': _colebrook,
    'haaland': _haaland,
    'swamee_jain': _swamee_jain,
}
FRICTION_FACTOR_METHODS = ('colebrook', 'churchill', 'haaland', 'swamee_jain')


def _relative_roughness_in_domain(relative_roughness, method):
    '''
    True if the turbulent friction equation of `method` has a valid (finite, positive) solution
    for this relative roughness at every Re >= 4000.

    The logarithms in the equations must have arguments below 1. The arguments decrease with Re,
    so Re = 4000 is the worst case. Colebrook: eps/D/3.7 < 1 (as Re -> infinity the equation
    becomes 1/sqrt(f) = -2 log10(eps/D/3.7)). Churchill: 0.27 eps/D < 1. These are mathematical
    limits, far above roughnesses of real pipes; they are not validity limits of the equations.
    '''
    # Compared with precomputed bounds, so that no power of a possibly extreme input is evaluated.
    return relative_roughness < _RELATIVE_ROUGHNESS_LIMIT.get(method, -1.0)


# Upper limits of relative roughness from the conditions in _relative_roughness_in_domain.
_RELATIVE_ROUGHNESS_LIMIT = {
    'colebrook': 3.7,
    'churchill': 1.0 / 0.27,
    'haaland': 3.7 * (1.0 - 6.9 / RE_TURBULENT_MIN) ** (1.0 / 1.11),  # 3.6942
    'swamee_jain': 3.7 * (1.0 - 5.74 / RE_TURBULENT_MIN**0.9),  # 3.6878
}


def _check_friction_factor_method(method):
    '''Raise ValueError for an unknown friction factor method (a programming error).'''
    if method not in FRICTION_FACTOR_METHODS:
        raise ValueError(f"Unknown friction factor method '{method}'. Use one of {FRICTION_FACTOR_METHODS}.")


def friction_factor(Re, relative_roughness, method='colebrook', check_input=False):
    r'''
    Darcy friction factor for fully developed single-phase flow in a circular pipe.

    The Darcy friction factor is four times the Fanning friction factor. Methods:

    - ``'colebrook'`` (default): laminar :math:`f = 64/Re` for Re <= 2300 [1]_, the Colebrook
      equation for Re >= 4000 [1]_, solved to machine precision with Newton's method.
      NaN in the transitional range 2300 < Re < 4000, where neither equation is valid.
    - ``'churchill'``: Churchill (1977) [2]_, one continuous equation for laminar, transitional and
      turbulent flow. Below Re = 1 it equals 64/Re to machine precision, and 64/Re is used there.
      Use it where a continuous result through the transitional range is needed; the value in
      that range is an interpolation, not a validated prediction.
    - ``'haaland'`` [1]_ and ``'swamee_jain'`` [1]_: explicit approximations of Colebrook, for
      reproducing other tools (e.g. NeqSim uses Haaland). Same structure as ``'colebrook'``: 64/Re
      to Re = 2300, NaN in the transitional range, the approximation from Re = 4000.

    Largest deviation from the Colebrook equation found on a grid of 400 Re values from 4e3 to 1e8
    and 63 relative roughness values from 0 to 0.05: Haaland 1.42 %, Churchill 3.15 %, Swamee-Jain
    3.36 %. These are grid results, not proven bounds.

    A Reynolds number within a few units of the last place (8 machine epsilon, relative) outside
    2300 or 4000 is taken as that limit, so that round-off in Re = rho v D / mu does not move a
    value at a limit into the transitional range. NaN (or ValueError with check_input) is
    returned if the equation of method has no valid solution for the relative roughness, i.e.
    above about 3.7 (Colebrook, Haaland, Swamee-Jain) or 3.7037 (Churchill). These are
    mathematical limits, far above the roughness of real pipes; the accuracy figures above were
    evaluated for relative roughness from 0 to 0.05. Close to these limits f is extremely
    sensitive to the relative roughness (f tends to infinity at the limit).

    Colebrook equation:

    .. math::
        \frac{1}{\sqrt{f}} = -2\log_{10}\left(\frac{\varepsilon/D}{3.7} + \frac{2.51}{Re\sqrt{f}}\right)

    Parameters
    ----------
    Re : float
        Reynolds number [-], see `reynolds_number`.
    relative_roughness : float
        Absolute wall roughness divided by inner diameter, :math:`\varepsilon/D` [-].
    method : str, optional
        ``'colebrook'`` (default), ``'churchill'``, ``'haaland'`` or ``'swamee_jain'``.
    check_input : bool, optional
        If True, raise ValueError for invalid input or a Reynolds number in the transitional range.
        If False (default), return NaN.

    Returns
    -------
    f : float
        Darcy friction factor [-].

    Raises
    ------
    ValueError
        If `method` is unknown (always), or, with `check_input` True, if `Re` or
        `relative_roughness` is invalid or `Re` is in the transitional range.

    References
    ----------
    .. [1] Bar-Meir, G. (2022). Basics of Fluid Mechanics, version 0.6.7, GNU FDL. Eq. 11.17
       (laminar flow), Fig. 11.3 (Moody diagram, laminar Re <= 2300), section 11.1 (turbulent above
       Re = 4000), eq. 11.33 (Colebrook-White), eq. 11.35 (Swamee-Jain), eq. 11.36 (Haaland).
       https://potto.org/fluidMechanics.pdf
    .. [2] Churchill, S.W. (1977). Friction-factor equation spans all fluid-flow regimes. Chemical
       Engineering 84(24), 91-92. Printed as eq. (2) in Brkic, D., Praks, P. (2018), Applied
       Sciences 8(11), 2036, doi:10.3390/app8112036.
    '''
    _check_friction_factor_method(method)

    # Plain floats: NumPy integer or float32 scalars would otherwise lose range or precision in the
    # intermediate powers.
    Re, relative_roughness = float(Re), float(relative_roughness)
    valid = (math.isfinite(Re) and math.isfinite(relative_roughness)
             and Re > 0 and relative_roughness >= 0
             and _relative_roughness_in_domain(relative_roughness, method))
    if not valid:
        if check_input:
            raise ValueError('Re must be finite and > 0; relative_roughness finite, >= 0 and within the '
                             'domain of the friction equation')
        return np.nan

    if method == 'churchill':
        # Below Re = 1 Churchill equals 64/Re to machine precision; 64/Re there avoids overflow of
        # (8/Re)^12 at extremely small Re.
        try:
            f = 64.0 / Re if Re < 1.0 else _churchill_1977(Re, relative_roughness)
        except (ZeroDivisionError, OverflowError):
            f = math.inf
        return _finite_friction_factor(f, Re, relative_roughness, check_input)

    # Round-off tolerance at the regime limits (a few units in the last place).
    snap = 8.0 * np.finfo(float).eps
    if Re <= RE_LAMINAR_MAX * (1.0 + snap):
        return _finite_friction_factor(64.0 / min(Re, RE_LAMINAR_MAX), Re, relative_roughness, check_input)
    if Re < RE_TURBULENT_MIN * (1.0 - snap):
        if check_input:
            raise ValueError(f'Re = {Re:.0f} is in the transitional range 2300 < Re < 4000; '
                             "use method='churchill' for a continuous value")
        return np.nan
    try:
        f = _TURBULENT_FRICTION[method](Re, relative_roughness)
    except (ValueError, ZeroDivisionError, OverflowError):
        f = np.nan
    return _finite_friction_factor(f, Re, relative_roughness, check_input)


def _finite_friction_factor(f, Re, relative_roughness, check_input):
    '''f if it is finite and positive; otherwise NaN, or ValueError with check_input. Extreme but
    finite input can give a friction factor that is not representable, e.g. 64/Re for Re = 5e-324.'''
    if math.isfinite(f) and f > 0:
        return f
    if check_input:
        raise ValueError(f'No finite friction factor for Re = {Re}, relative_roughness = {relative_roughness}')
    return np.nan


def superficial_velocity(Q_phase, D):
    '''
    Calculates superficial velocity of a phase
    
    Parameters
    ----------
    Q_phase : float
        Volume flow rate of the phase [m3/h].
    D : float
        Inner pipe diameter [m].

    Returns
    -------
    Us : float
        Superficial velcotiy of the phase [m/s]

    '''
    
    A = pi * ((D/2)**2)
    
    if A==0:
        Us = np.nan
    else:
        Us = (Q_phase/3600) / A

    return Us


def mixture_density_homogeneous(volume_fractions, densities):
    '''
    Calculate the density of a mixture of fluids or components assuming a homogeneous mixture (no slip between phases/components and no interaction between phases/components).
    The volume fractions do not need to sum to 1, as they will be normalized in the function. 
    This allows for easy use of volume fractions given in percentage (0-100 %) or with volume flowrates as direct input.

    Parameters
    ----------
    volume_fractions : list or np.ndarray of float
        Volume fractions of each phase [-].
    densities : list or np.ndarray of float
        Densities of each phase [kg/m3].

    Returns
    -------
    rho_mixture : float
        Mixture density [kg/m3].
    
    '''
    vf = np.array(volume_fractions, dtype=float)
    rho = np.array(densities, dtype=float)

    if vf.shape != rho.shape:
        raise ValueError("Length of volume_fractions and densities must be the same.")

    if np.any(vf < 0):
        return np.nan

    # Filter out phases with zero volume fraction
    non_zero_mask = vf != 0
    vf_active = vf[non_zero_mask]
    rho_active = rho[non_zero_mask]

    # Check if any active phases have invalid densities
    if np.any(rho_active <= 0) or np.any(np.isnan(rho_active)):
        return np.nan

    vf_sum = np.sum(vf_active)
    if vf_sum == 0:
        return np.nan

    vf_normalized = vf_active / vf_sum

    rho_mixture = np.dot(vf_normalized, rho_active)

    return rho_mixture


def GMF_to_GVF(GMF, rho_gas, rho_liquid):
    '''
    Convert from gas mass fraction (GMF) to gas volume fraction (GVF).
    
    Parameters
    ----------
    GMF : float
        Gas mass fraction [-].
    rho_gas : float
        Gas density [kg/m3].
    rho_liquid : float
        Liquid density [kg/m3].
    
    Returns
    -------
    GVF : float
        Gas volume fraction [-]. NaN for non-finite or non-physical input.
    '''
    if (not np.all(np.isfinite([GMF, rho_gas, rho_liquid]))
            or GMF < 0 or GMF > 1 or rho_gas <= 0 or rho_liquid <= 0):
        return np.nan
    if GMF == 0:
        return 0.0
    
    GVF = 1 / (1 + ((1 - GMF) / GMF) * (rho_gas / rho_liquid))

    return GVF


def GVF_to_GMF(GVF, rho_gas, rho_liquid):
    '''
    Convert from gas volume fraction (GVF) to gas mass fraction (GMF).

    Parameters
    ----------
    GVF : float
        Gas volume fraction [-].
    rho_gas : float
        Gas density [kg/m3].
    rho_liquid : float
        Liquid density [kg/m3].

    Returns
    -------
    GMF : float
        Gas mass fraction [-]. NaN for non-finite or non-physical input.
    '''
    if (not np.all(np.isfinite([GVF, rho_gas, rho_liquid]))
            or GVF < 0 or GVF > 1 or rho_gas <= 0 or rho_liquid <= 0):
        return np.nan
    if GVF == 0:
        return 0.0

    GMF = 1 / (1 + ((1 - GVF) / GVF) * (rho_liquid / rho_gas))

    return GMF


def lockhart_martinelli_parameter(mass_flow_rate_liquid, mass_flow_rate_gas, density_liquid, density_gas):
    '''
    Calculate the Lockhart-Martinelli parameter X.

    Note: The units for mass flow rates and densities must be consistent between phases,
    but do not need to be SI units (e.g., both in kg/h and both in kg/m3 are valid).

    Parameters
    ----------
    mass_flow_rate_liquid : float
        Mass flow rate of liquid phase [kg/h or kg/s].
    mass_flow_rate_gas : float
        Mass flow rate of gas phase [kg/h or kg/s].
    density_liquid : float
        Density of liquid phase [kg/m3].
    density_gas : float
        Density of gas phase [kg/m3].

    Returns
    -------
    X : float
        Lockhart-Martinelli parameter [-]. Zero for zero liquid flow.
        NaN for non-finite input, negative liquid flow, non-positive gas
        flow or non-positive densities.
    '''

    if (not np.all(np.isfinite([mass_flow_rate_liquid, mass_flow_rate_gas, density_liquid, density_gas]))
            or mass_flow_rate_liquid < 0 or mass_flow_rate_gas <= 0
            or density_gas <= 0 or density_liquid <= 0):
        return np.nan

    X = (mass_flow_rate_liquid / mass_flow_rate_gas) * ((density_gas / density_liquid) ** 0.5)

    return X


def froude_number(v, D):
    """
    Calculate the ratio of flow velocity to the gravity-wave velocity scale.

    Parameters
    ----------
    v : float
        Non-negative characteristic velocity [m/s].
    D : float
        Positive characteristic length; inner diameter for pipe flow [m].

    Returns
    -------
    Fr : float
        Froude number, ``v / sqrt(g * D)`` [-]. NaN for non-finite or
        non-physical input. Zero velocity gives zero.

    Notes
    -----
    Uses the standard acceleration of free fall, g_n = 9.806 65 m/s2
    exactly [1]_. This is the ordinary Froude number, not the
    density-weighted Froude number used in gas-liquid flow correlations.

    References
    ----------
    .. [1] NIST Special Publication 811, Appendix B.8, "acceleration of
       free fall, standard (g_n)".
       https://www.nist.gov/pml/special-publication-811/nist-guide-si-appendix-b-conversion-factors/nist-guide-si-appendix-b8
    """
    if not np.all(np.isfinite([v, D])) or v < 0 or D <= 0:
        return np.nan

    return v / np.sqrt(GRAVITATIONAL_ACCELERATION * D)


def densimetric_froude_number(v, D, rho_phase, rho_other):
    """
    Calculate the lighter phase's density-weighted Froude number.

    Compares inertia of the lighter phase with the buoyancy velocity scale.
    The same definition is used by the wet-gas venturi and USM corrections.

    Parameters
    ----------
    v : float
        Non-negative superficial velocity of the lighter phase [m/s].
    D : float
        Positive inner pipe diameter [m].
    rho_phase : float
        Positive density of the lighter phase, normally gas [kg/m3].
    rho_other : float
        Density of the heavier phase, greater than ``rho_phase`` [kg/m3].

    Returns
    -------
    Fr : float
        ``v / sqrt(g * D) * sqrt(rho_phase / (rho_other - rho_phase))``
        [-]. NaN for non-finite or non-physical input.

    Notes
    -----
    Uses the standard acceleration of free fall, g_n = 9.806 65 m/s2
    exactly [3]_. The velocity is superficial, not the in-situ phase
    velocity. This definition does not cover a phase denser than its
    surroundings; no absolute density difference is substituted.

    References
    ----------
    .. [1] Reader-Harris and Graham, "An improved model for venturi-tube
       overreading in wet gas", NSFMW, 2009.
    .. [2] van Putten et al., "Ultrasonic Meters in Wet Gas Application",
       North Sea Flow Measurement Workshop (NSFMW), 2015, Equation (7).
       https://nfogm.no/wp-content/uploads/2019/02/2015-02-Ultrasonic-Meters-in-Wet-Gas-Application-van-Putten-DNV-GL.pdf
    .. [3] NIST Special Publication 811, Appendix B.8, "acceleration of
       free fall, standard (g_n)".
       https://www.nist.gov/pml/special-publication-811/nist-guide-si-appendix-b-conversion-factors/nist-guide-si-appendix-b8
    """
    if (not np.all(np.isfinite([v, D, rho_phase, rho_other]))
            or v < 0 or D <= 0 or rho_phase <= 0 or rho_other <= rho_phase):
        return np.nan

    # Apply the buoyancy density scaling to the ordinary Froude number.
    return froude_number(v, D) * np.sqrt(rho_phase / (rho_other - rho_phase))


def ohnesorge_number(mu, rho, D, surface_tension):
    """
    Calculate the viscous-to-inertial/capillary scale ratio.

    Parameters
    ----------
    mu : float
        Positive dynamic viscosity of the phase [Pa.s].
    rho : float
        Positive density of the same phase [kg/m3].
    D : float
        Positive characteristic length [m].
    surface_tension : float
        Positive interfacial tension [N/m].

    Returns
    -------
    Oh : float
        Ohnesorge number, ``mu / sqrt(rho * surface_tension * D)``
        [-]. NaN for non-finite or non-physical input.

    Notes
    -----
    Independent of velocity. Equals ``sqrt(We) / Re`` when We and Re use
    the same properties, length and non-zero velocity. Use gas properties
    and inner pipe diameter for the Van Putten critical-Froude correlation.
    """
    if (not np.all(np.isfinite([mu, rho, D, surface_tension]))
            or mu <= 0 or rho <= 0 or D <= 0 or surface_tension <= 0):
        return np.nan

    return mu / np.sqrt(rho * surface_tension * D)


def gas_liquid_density_ratio(rho_gas, rho_liquid):
    """
    Calculate the gas-to-liquid density ratio at the same conditions.

    Parameters
    ----------
    rho_gas : float
        Positive gas density [kg/m3].
    rho_liquid : float
        Positive liquid density [kg/m3].

    Returns
    -------
    DR : float
        ``rho_gas / rho_liquid`` [-]. NaN for non-finite or non-positive
        densities. No pressure is inferred from this ratio.
    """
    if (not np.all(np.isfinite([rho_gas, rho_liquid]))
            or rho_gas <= 0 or rho_liquid <= 0):
        return np.nan

    return rho_gas / rho_liquid


def GVF_to_lockhart_martinelli(GVF, density_liquid, density_gas):
    """
    Calculate liquid loading X from the flowing gas volume fraction.

    Parameters
    ----------
    GVF : float
        ``Q_gas / (Q_gas + Q_liquid)`` at line conditions [-], in (0, 1].
        This is a flow fraction, not the in-situ gas void fraction.
    density_liquid : float
        Positive liquid density at line conditions [kg/m3].
    density_gas : float
        Positive gas density at the same conditions [kg/m3].

    Returns
    -------
    X : float
        Lockhart-Martinelli parameter [-]. Zero for dry gas (GVF = 1).
        NaN for non-finite or non-physical input.

    Notes
    -----
    Equivalent to ``((1 - GVF) / GVF) * sqrt(density_liquid / density_gas)``.
    Reuses the mass-flow definition rather than maintaining a second X
    correlation for volume-based meters.

    See Also
    --------
    lockhart_martinelli_parameter : Mass-flow definition of X.
    lockhart_martinelli_to_GVF : Inverse conversion.
    """
    if (not np.all(np.isfinite([GVF, density_liquid, density_gas]))
            or not 0 < GVF <= 1 or density_liquid <= 0 or density_gas <= 0):
        return np.nan

    # An arbitrary total volume flow of 1 m3/h gives the required mass ratio.
    return lockhart_martinelli_parameter(
        mass_flow_rate_liquid=(1 - GVF) * density_liquid,
        mass_flow_rate_gas=GVF * density_gas,
        density_liquid=density_liquid,
        density_gas=density_gas,
    )


def lockhart_martinelli_to_GVF(X, density_liquid, density_gas):
    """
    Convert liquid loading X to the flowing gas volume fraction.

    Parameters
    ----------
    X : float
        Non-negative Lockhart-Martinelli parameter [-].
    density_liquid : float
        Positive liquid density at line conditions [kg/m3].
    density_gas : float
        Positive gas density at the same conditions [kg/m3].

    Returns
    -------
    GVF : float
        ``1 / (1 + X * sqrt(density_gas / density_liquid))`` [-].
        NaN for non-finite or non-physical input.

    See Also
    --------
    GVF_to_lockhart_martinelli : Forward conversion.
    """
    if (not np.all(np.isfinite([X, density_liquid, density_gas]))
            or X < 0 or density_liquid <= 0 or density_gas <= 0):
        return np.nan

    return 1 / (1 + X * np.sqrt(density_gas / density_liquid))


def gas_liquid_interfacial_tension_linear_mixing(WLR, surface_tension_oil, surface_tension_water):
    """
    Estimate gas-liquid interfacial tension by simplified volume-split weighting.

    Parameters
    ----------
    WLR : float
        Water volume flow / total oil-water volume flow [-], in [0, 1].
        Volume flows must refer to the same line conditions.
    surface_tension_oil : float
        Positive gas-oil interfacial tension at line conditions [N/m].
    surface_tension_water : float
        Positive gas-water interfacial tension at the same conditions [N/m].

    Returns
    -------
    surface_tension : float
        Approximate gas-liquid interfacial tension [N/m], weighted by the
        oil-water liquid volumetric-flow split.
        NaN for non-finite or non-physical input.

    Notes
    -----
    This is a simplified linear mixing rule, not a general method for
    calculating the interfacial tension of an oil-water mixture against gas.
    It implements the approximation in Equation (43) of [1]:

    ``surface_tension = (1 - WLR) * surface_tension_oil + WLR * surface_tension_water``

    The weights are the oil and water fractions of the total liquid volume
    flow: ``1 - WLR`` and ``WLR``, respectively. They are not mass fractions
    or in-situ liquid holdups. The rule assumes that the two supplied
    gas-liquid interfacial tensions can be combined linearly; applicability
    to the actual fluid system must be assessed separately.
    Both supplied tensions must be positive, even at the pure-component
    endpoints.

    References
    ----------
    .. [1] van Putten et al., "Ultrasonic Meters in Wet Gas Application",
       North Sea Flow Measurement Workshop (NSFMW), 2015, Equation (43).
       https://nfogm.no/wp-content/uploads/2019/02/2015-02-Ultrasonic-Meters-in-Wet-Gas-Application-van-Putten-DNV-GL.pdf
    """
    if (not np.all(np.isfinite([WLR, surface_tension_oil, surface_tension_water]))
            or not 0 <= WLR <= 1 or surface_tension_oil <= 0 or surface_tension_water <= 0):
        return np.nan

    # Weight the gas-oil and gas-water tensions by the liquid volumetric-flow split.
    return (1 - WLR) * surface_tension_oil + WLR * surface_tension_water


def liquid_holdup_from_density(measured_density, liquid_density, gas_density):
    '''
    Based on a measured mix density and liquid and gas densities, calculate liquid hold-up.
    Assuming no slip between gas and liquid.
    
    If measured density is higher then liquid density, return 1 in liquid hold-up. 
    If measured density is lower then gas density, return 0 in liquid hold-up.

    Parameters
    ----------
    measured_density : float
        Measured mix density [kg/m3]
    liquid_density : float
        Liquid density [kg/m3]
    gas_density : float
        Gas density [kg/m3]

    Returns
    -------
    liquid holdup, float
        Liquid holdup fraction, assuming no slip [-].

    '''
    
    if measured_density>liquid_density:
        return 1.0
    
    if measured_density<gas_density:
        return 0.0
    
    if liquid_density==gas_density:
        return np.nan
    else:
        return (measured_density-gas_density)/(liquid_density-gas_density)
    
    
    
#%% Equations used to evaluate the critical velocity (minimum velocity) required to achieve a uniform dispersion of water in oil

def critical_velocity_for_uniform_wio_dispersion_horizontal(ST_oil_aq, rho_o, rho_aq, Visc_o, D, K1=2.02, G=10):
    '''
    Calculate critical (minimum) velocity for maintaining a dispersion degree G, based on NFOGM HANDBOOK of Water Fraction Metering [1]_.
    
    The value G = 10 gives a concentration ratio 0.9, and is recommended by ISO 3171. This corresponds to ±5 % deviation from the mean concentration and it is in
    practise considered as a homogeneous mixture.
    
    The numerical constant K1 depends on the unit system being used, and the default K1 corresponds to SI units, which is being used in this function.
    The function will also work for field SI units (K1 = 0.5), but the units will no longer be valid. 
    
    The method described here should be used with care since it is based on a simplified
    concentration model, as well as other simplified and semi-theoretical models. The
    water concentration model is only valid for small water volume fractions, i.e. less
    than approximately 10–15 % water in oil. 
    
    Equation and info from NFOGM HANDBOOK of Water Fraction Metering (Revision 2, December 2004), chapter 5.1, Equation 2. 

    Parameters
    ----------
    ST_oil_aq : float
        Interfacial (surface) tension between oil and water [N/m].
    rho_o : float
        Oil density [kg/m3].
    rho_aq : float
        Aqueous density [kg/m3].
    Visc_o : float
        Oil viscosity [Pa⋅s].
    D : float
        Inner pipe diameter [m].
    K1 : float
        Constant depending on unit system (SI or field units) The default is 2.02 which corresponds to SI units.
    G : float, optional
        Parameter defining the degree of dispersion (usually G = 10). The default is 10.

    Returns
    -------
    Vc : float
        Critical (minimum) velocity for maintaining a dispersion degree G [m/s].

    References
    ----------
    .. [1] NFOGM, Handbook of Water Fraction Metering. Revision 2 ed. 2004
    '''
    

    if rho_o == 0 or Visc_o == 0:
        Vc = np.nan
    else:
        Vc = K1 * (G ** 0.325) * (ST_oil_aq ** 0.39) * (((rho_aq - rho_o) ** 0.325) / (rho_o ** 0.283)) * ((D ** 0.366) / (Visc_o ** 0.431))    
    
    return  Vc

   
def critical_velocity_for_uniform_wio_dispersion_vertical(beta, ST_oil_aq, rho_o, rho_aq, Visc_o, D, K2=2910):
    '''
    Calculate the critical (minimum) velocity Vc which is required to maintain a homogeneous flow in a vertical, or inclined pipe, based on NFOGM HANDBOOK of Water Fraction Metering [1]_.
    The numerical constant K2 depends on the unit system being used and the default K2 corresponds to SI units, which is being used in this function.
    The function will also work for field SI units (K2 = 550), but the units will no longer be valid. 

    This model is valid for vertical and inclined pipe flow (45° - 90° from the horizontal plane).
    Furthermore, the model is valid for low to moderate high water concentrations, i.e.
    20 – 25 %. 

    Equation and info from NFOGM HANDBOOK of Water Fraction Metering (Revision 2, December 2004), chapter 5.1, Equation 9. 

    Parameters
    ----------
    beta : float
        Volumetric water fraction in per cent [vol%].
    ST_oil_aq : float
        Interfacial (surface) tension between oil and water [N/m].
    rho_o : float
        Oil density [kg/m3].
    rho_aq : float
        Aqueous density [kg/m3].
    Visc_o : float
        Oil viscosity [Pa⋅s].
    D : float
        Inner pipe diameter [m].
    K2 : float
        Constant depending on unit system (SI or field units) The default is 2910 which corresponds to SI units.

    Returns
    -------
    Vc : float
        Critical (minimum) velocity Vc which is required to maintain a homogeneous flow in a vertical, or inclined pipe [m/s].
    
    References
    ----------
    .. [1] NFOGM, Handbook of Water Fraction Metering. Revision 2 ed. 2004
    '''
    
    if rho_o == 0 or Visc_o == 0 or beta >= 100 or beta<0:
        Vc = np.nan
    else:
        Vc = K2 * ((beta ** 0.556) / ((100 - beta) ** 1.556)) * (ST_oil_aq ** 0.278) * (((rho_aq - rho_o) ** 0.278) / (rho_o ** 0.444)) * ((D / Visc_o) ** 0.111)
    
    return Vc

'''
Equations for convering between volume percent and mass percent in a two-phase system and for correcting a mixed density for the presence of a contaminant
The following calculations assumes a mixture of two immiscible liquids with a known density for each phase. If used for a fluid flow scenario, it also assumes no slip between the phases. 
i.e.    rho_mix = rho_A * alpha_A + rho_B * alpha_B
These equations are typically useful in "oil-in-water" and "water-in-oil" systems. 

Nomenclature:
    Dominant phase - The continuous phase, e.g for normal operation the oil phase is the Dominant phase (continous phase) in an oil metering station.
    Contaminant phase - The disperse phase, e.g for normal operation any water present in an oil metering station is the Contaminant(disperse phase) in that oil metering station. 
'''

def volume_percent_to_mass_percent(ContaminantVolP, DominantPhase_EOS_density, ContaminantPhase_EOS_density):
    '''
    Convert from volume percentage to mass percentage
    The EOS density can be calculated from an equation of state, or from another source, as long as it represents the density of the dominant and contaminant phases.
    
    Parameters
    ----------
    ContaminantVolP : float
        Volume percentage, contaminant phase [%]
    DominantPhase_EOS_density : float
        Calculated denstiy from equation of state, dominant phase [kg/m3]
    ContaminantPhase_EOS_density : float
        Calculated denstiy from equation of state, contaminant phase [kg/m3]
        
    Returns
    -------
    ContaminantMassP: float
        Mass percentage, contaminant phase [%]
        
    '''

    Contaminant_alpha = ContaminantVolP / 100
    
    # Check for division by zero error, in which the function will return nan
    if ContaminantPhase_EOS_density == 0.0 or DominantPhase_EOS_density == 0.0:
        Contaminant_omega = np.nan
    else:
        Contaminant_omega = (Contaminant_alpha * ContaminantPhase_EOS_density) / (((1 - Contaminant_alpha) * DominantPhase_EOS_density) +
                    (Contaminant_alpha * ContaminantPhase_EOS_density))
    ContaminantMassP = Contaminant_omega * 100
    
    return ContaminantMassP


def mass_percent_to_volume_percent(ContaminantMassP, DominantPhase_EOS_density, ContaminantPhase_EOS_density):
    '''
    Convert from mass percentage to volume percentage
    The EOS density can be calculated from an equation of state, or from another source, as long as it represents the density of the dominant and contaminant phases.
    
    Parameters
    ----------
    ContaminantMassP : float
        Mass percentage, contaminant phase [%]
    DominantPhase_EOS_density : float
        Calculated denstiy from equation of state, dominant phase [kg/m3]
    ContaminantPhase_EOS_density : kg/m3
        Calculated denstiy from equation of state, contaminant phase [kg/m3]

    Returns
    -------
    ContaminantVolP: float
        Volume percentage, contaminant phase [%]

    '''
    
    # Check for division by zero error, in which the function will return nan
    if ContaminantPhase_EOS_density == 0.0 or DominantPhase_EOS_density == 0.0:
        ContaminantVolP =np.nan
    else:
        Contaminant_omega = ContaminantMassP / 100
        Contaminant_alpha = Contaminant_omega / ContaminantPhase_EOS_density / (
                    Contaminant_omega / ContaminantPhase_EOS_density +
                    (1 - Contaminant_omega) / DominantPhase_EOS_density)
        ContaminantVolP = Contaminant_alpha * 100
    
    return ContaminantVolP


def dominant_phase_corrected_density(measured_total_density, ContaminantVolP, ContaminantPhase_EOS_density):    
    '''
    Use measured total density (for example from a coriolis meter) to estimate a "measured" density of the dominant phase corrected for contamination,
    i.e. the density with the contaminant phase removed.
    The EOS density can be calculated from an equation of state, or from another source, as long as it represents the density of the dominant and contaminant phases.

    If ContaminantVolP is zero, the function returns the measured_total_density.

    Example of usage: What is the density of the oil phase if the measured density is 800 kg/m3 and the water fraction is 1vol%?

    Parameters
    ----------
    measured_total_density : float
        Measured total density, i.e. density including both dominant and contaminant phase [kg/m3]
    ContaminantVolP : float
        Volume percentage, contaminant phase [%]
    ContaminantPhase_EOS_density : float
        Calculated denstiy from equation of state, contaminant phase [kg/m3]

    Returns
    -------
    Density_dominant_corr : float
        Estimated density of the dominant phase, based on measured density, corrected for contaminant phase [kg/m3]
        If ContaminantVolP is zero, returns measured_total_density.

    '''
    
    Contaminant_alpha = ContaminantVolP / 100

    # Check for division by zero error, in which the function will return nan
    if (1 - Contaminant_alpha) == 0:
        Density_dominant_corr = np.nan
    elif Contaminant_alpha == 0:
        Density_dominant_corr = measured_total_density
    else:
        Density_dominant_corr = (measured_total_density - ContaminantPhase_EOS_density * Contaminant_alpha) / (
                    1 - Contaminant_alpha)
    
    return Density_dominant_corr


def contaminant_volume_percent_from_mixed_density(measured_total_density, DominantPhase_EOS_density, ContaminantPhase_EOS_density):
    '''
    Calculate the fraction of contaminant phase in a two-phase system, based on a measured total density and the densities of the two phases.
    The EOS density can be calculated from an equation of state, or from another source, as long as it represents the density of the dominant and contaminant phases.

    Example of usage: What is the water fraction if the measured density is 850 kg/m3, the oil density is 800 kg/m3 and the water density is 1000 kg/m3?
    
    Parameters
    ----------
    measured_total_density : float
        Measured total density, i.e. density including both dominant and contaminant phase [kg/m3]
    DominantPhase_EOS_density : float
        Calculated denstiy from equation of state, dominant phase [kg/m3]
    ContaminantPhase_EOS_density : float
        Calculated denstiy from equation of state, contaminant phase [kg/m3]

    Returns
    -------
    ContaminantVolP : float
        Volume percentage, contaminant phase [%]
    '''
    
    # Check for division by zero error, in which the function will return nan
    if DominantPhase_EOS_density == ContaminantPhase_EOS_density:
        ContaminantVolP = np.nan
    else:
        Contaminant_alpha = (measured_total_density - DominantPhase_EOS_density) / (ContaminantPhase_EOS_density - DominantPhase_EOS_density)
        ContaminantVolP = Contaminant_alpha * 100
    
    #Check that contaminant volume percentage is within physical limits (0-100 %)
    if ContaminantVolP <= 0:
        ContaminantVolP = 0
    elif ContaminantVolP >= 100:
        ContaminantVolP = 100

    return ContaminantVolP