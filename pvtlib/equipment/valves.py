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
import numpy as np

def Kv(Q, SG, dP):
    r'''
    Kv is the flow factor (expressed in m3/h), and is the metric equivalent of Cv (flow coefficient of a device).
    
    Kv is proportional to the Cv.         
    
    .. math::
        Kv = Q\sqrt{\frac{SG}{dP}}
        
        {\displaystyle C_{\text{v}}=1.156\cdot K_{\text{v}}.}

    https://en.wikipedia.org/wiki/Flow_coefficient

    Parameters
    ----------
    Q : TYPE
        Q is the flowrate [m3/h].
    SG : TYPE
        SG is the specific gravity of the fluid (for water = 1).
    dP : TYPE
        dP is the differential pressure across the device [bar].

    Returns
    -------
    Kv : float
        The flow factor (expressed in m3/h)

    '''
    
    if dP!=0 and (SG/dP)>=0:
        Kv = Q*math.sqrt(SG/dP)
    else:
        Kv = np.nan
        
    return Kv


def Q_from_Kv(Kv, SG, dP):
    '''
    Parameters
    ----------
    Kv : TYPE
        The flow factor (expressed in m3/h)
    SG : TYPE
        SG is the specific gravity of the fluid (for water = 1).
    dP : TYPE
        dP is the differential pressure across the device [bar].

    Returns
    -------
    Q : float
        Q is the flowrate [m3/h].

    '''
    
    if dP>0 and SG>0 and math.sqrt(SG/dP)!=0:
        Q = Kv/math.sqrt(SG/dP)
    else:
        Q = np.nan
        
    return Q

def K_from_Kv(Kv, D, check_input=False):
    r'''
    Loss coefficient K of a valve from its flow factor Kv, based on the velocity in a pipe of inner
    diameter D, for use as the K input of `pvtlib.equipment.pipes`.

    Derivation: the Kv definition used in `Kv` and `Q_from_Kv`, :math:`Q = K_v\sqrt{\Delta P/SG}`
    (Q in m3/h, dP in bar, SG = rho / 1000 kg/m3), combined with :math:`\Delta P = K\rho v^2/2` and
    :math:`v = Q/A`, gives

    .. math::
        K = \frac{2\cdot 10^5\,(3600\,A)^2}{1000\,K_v^2} = 0.0015989\,\frac{d^4}{K_v^2},
        \qquad A = \frac{\pi D^2}{4},\ d \text{ in mm}

    Cross-check: in the Emerson Control Valve Handbook [1]_ the piping geometry factor
    :math:`F_p = [1 + (\Sigma K/N_2)(C_v/d^2)^2]^{-1/2}` (p. 112) makes
    :math:`1/(F_p C_v)^2 = 1/C_v^2 + \Sigma K/(N_2 d^4)`: series resistances add as
    :math:`1/C_v^2`, so an element with loss coefficient K is equivalent to :math:`C_v^2 = N_2 d^4/K`.
    With :math:`N_2 = 0.00214` (d in mm) and :math:`K_v = 0.865\,C_v` (p. 111) this gives
    0.0016012, 0.15 % above the derivation because the handbook constants are rounded.

    Valid for incompressible, non-choked flow with constant K, i.e. turbulent flow through the
    valve.

    Parameters
    ----------
    Kv : float
        Flow factor [m3/h].
    D : float
        Inner diameter of the pipe the K value refers to [m].
    check_input : bool, optional
        If True, raise ValueError for invalid input. If False (default), return NaN.

    Returns
    -------
    K : float
        Loss coefficient [-].

    References
    ----------
    .. [1] Emerson Automation Solutions (2023). Control Valve Handbook, 6th edition, D101881X012,
       section 5.7 (equation constants, p. 111) and section 5.8.1 (p. 112).
       https://www.emerson.com/documents/automation/control-valve-handbook-en-3661206.pdf
    '''
    # Plain floats: NumPy integer scalars would otherwise overflow in Kv**2.
    Kv, D = float(Kv), float(D)
    K = np.nan
    if math.isfinite(Kv) and math.isfinite(D) and Kv > 0 and D > 0:
        # 200 = 2 * 1e5 Pa/bar / 1000 kg/m3: dynamic pressure factor, bar -> Pa, Kv reference density.
        # Written as a squared ratio, so Kv**2 cannot underflow to zero; an overflow for extreme but
        # finite input gives NaN below.
        try:
            area_m2 = math.pi * D**2 / 4.0
            K = 200.0 * (3600.0 * area_m2 / Kv) ** 2
        except OverflowError:
            K = math.inf
    if not (math.isfinite(K) and K > 0):
        if check_input:
            raise ValueError('Kv and D must be finite and > 0, with a representable K')
        return np.nan
    return K
