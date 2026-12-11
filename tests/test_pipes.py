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

"""Tests for pvtlib.equipment.pipes.

Expected values come from analytical solutions (Hagen-Poiseuille, static head, dynamic pressure),
an independent numerical integration of the isothermal momentum equation, round trips between
the forward and inverse functions, and the independent implementation in fluids 1.3.1.
"""

import math

import fluids.compressible
import fluids.friction
import numpy as np
import pytest
from scipy.integrate import solve_ivp

from pvtlib.equipment.pipes import (
    _isothermal_choke_pressure_ratio,
    flow_from_pressure_drop_gas_pipe_isothermal,
    flow_from_pressure_drop_pipe,
    outlet_pressure_gas_pipe_isothermal,
    pressure_drop_pipe,
)
from pvtlib.fluid_mechanics import friction_factor

G_N = 9.80665  # standard acceleration of free fall [m/s2], NIST SP 811

# Laminar liquid case: water-like, v = 0.1 m/s in D = 10 mm gives Re = 1000.
RHO, MU, D_SMALL, V_LAM = 1000.0, 1.0e-3, 0.01, 0.1

# Ideal-gas case for the isothermal gas functions: methane-like gas at 50 bara.
P1, RHO1, MU_G, D_G, L_G, EPS_G = 50.0, 33.0, 1.2e-5, 0.1, 1000.0, 0.045e-3


#%% pressure_drop_pipe
def test_pressure_drop_hagen_poiseuille():
    '''dP = 32 mu L v / D^2 = 32 Pa = 0.32 mbar for 1 m at Re = 1000.'''
    r = pressure_drop_pipe(V_LAM, RHO, MU, D_SMALL, 1.0, 0.0)
    assert math.isclose(r['Re'], 1000.0, rel_tol=1e-12)
    assert math.isclose(r['f'], 0.064, rel_tol=1e-12)
    assert math.isclose(r['dP'], 0.32, rel_tol=1e-12)


def test_pressure_drop_fittings_and_elevation_parts():
    '''K = 1 at v = 2 m/s: rho v^2/2 = 2000 Pa = 20 mbar. dz = 10 m: rho g dz = 98066.5 Pa.'''
    r = pressure_drop_pipe(2.0, RHO, MU, 0.1, 0.0, 0.0, K=1.0, dz=10.0)
    assert math.isclose(r['dP_fittings'], 20.0, rel_tol=1e-12)
    assert math.isclose(r['dP_elevation'], 980.665, rel_tol=1e-12)
    assert r['dP_friction'] == 0.0
    assert math.isclose(r['dP'], 1000.665, rel_tol=1e-12)
    # Outlet below the inlet: static head is negative.
    assert math.isclose(pressure_drop_pipe(2.0, RHO, MU, 0.1, 0.0, 0.0, K=1.0, dz=-10.0)['dP'], -960.665,
                        rel_tol=1e-12)


def test_pressure_drop_matches_fluids_and_hagen_poiseuille():
    '''Friction part over a grid selected by Re calculated independently in the test:
    - Re < 2040 and Re >= 4000: equal to fluids.friction.one_phase_dP (Darcy-Weisbach with 64/Re
      and the exact Colebrook solution; fluids uses 64/Re below Re 2040);
    - 2040 <= Re <= 2300: equal to Hagen-Poiseuille, dP = 32 mu L v / D^2 (laminar, but fluids
      switches to turbulent above Re 2040);
    - 2300 < Re < 4000: NaN.
    Every case must give a finite result where expected, so the implementation cannot skip cases.'''
    rho, mu, L = 750.0, 2e-3, 100.0
    counts = {'fluids': 0, 'hagen_poiseuille': 0, 'transitional': 0}
    for v in [0.05, 0.1, 0.5, 1.0, 2.0, 5.0]:
        for D in [0.0254, 0.05, 0.1, 0.17308]:
            for roughness in [0.0, 0.0457e-3, 1e-3]:
                Re = rho * v * D / mu
                r = pressure_drop_pipe(v, rho, mu, D, L, roughness)
                if 2300.0 < Re < 4000.0:
                    assert math.isnan(r['dP']) and math.isnan(r['f']), (v, D, Re)
                    counts['transitional'] += 1
                elif 2040.0 <= Re <= 2300.0:
                    assert math.isclose(r['dP_friction'] * 100.0, 32.0 * mu * L * v / D**2, rel_tol=1e-12), (v, D)
                    counts['hagen_poiseuille'] += 1
                else:
                    m_kg_s = rho * v * math.pi * D**2 / 4.0
                    expected_Pa = fluids.friction.one_phase_dP(m_kg_s, rho, mu, D, roughness, L)
                    assert math.isclose(r['dP_friction'] * 100.0, expected_Pa, rel_tol=1e-10), (v, D, roughness)
                    counts['fluids'] += 1
    # The grid covers laminar, transitional and turbulent cases; Re = 2200, between the laminar
    # limits of fluids (2040) and this module (2300), and Re = 2040 are checked explicitly below.
    assert counts['fluids'] > 50 and counts['transitional'] > 0, counts
    for Re in [2040.0, 2200.0]:
        v = Re * mu / (rho * 0.1)
        r = pressure_drop_pipe(v, rho, mu, 0.1, L, 0.0)
        assert math.isclose(r['dP_friction'] * 100.0, 32.0 * mu * L * v / 0.1**2, rel_tol=1e-12), Re


def test_pressure_drop_zero_flow_and_fittings_only():
    '''v = 0: static head only, f NaN. L = 0: only K counts, also at Re in the transitional range,
    and also with check_input.'''
    r0 = pressure_drop_pipe(0.0, RHO, MU, 0.1, 10.0, 0.0, dz=2.0)
    assert math.isclose(r0['dP'], RHO * G_N * 2.0 / 100.0, rel_tol=1e-12)
    assert r0['dP_friction'] == 0.0 and math.isnan(r0['f'])
    r = pressure_drop_pipe(0.3, RHO, MU, D_SMALL, 0.0, 0.0, K=1.0, check_input=True)  # Re = 3000
    assert math.isclose(r['dP'], 0.45, rel_tol=1e-12)


def test_pressure_drop_transitional_and_invalid():
    r = pressure_drop_pipe(0.3, RHO, MU, D_SMALL, 1.0, 0.0)  # Re = 3000
    assert math.isnan(r['dP']) and math.isnan(r['f'])
    with pytest.raises(ValueError):
        pressure_drop_pipe(0.3, RHO, MU, D_SMALL, 1.0, 0.0, check_input=True)
    assert not math.isnan(pressure_drop_pipe(0.3, RHO, MU, D_SMALL, 1.0, 0.0, method='churchill')['dP'])
    for args in [(-1.0, RHO, MU, 0.1, 1.0, 0.0), (1.0, 0.0, MU, 0.1, 1.0, 0.0), (1.0, RHO, MU, 0.0, 1.0, 0.0),
                 (1.0, RHO, MU, 0.1, -1.0, 0.0), (np.nan, RHO, MU, 0.1, 1.0, 0.0), (1.0, RHO, MU, 0.1, 1.0, np.inf)]:
        assert all(math.isnan(x) for x in pressure_drop_pipe(*args).values()), args
        with pytest.raises(ValueError):
            pressure_drop_pipe(*args, check_input=True)
    with pytest.raises(ValueError):
        pressure_drop_pipe(1.0, RHO, MU, 0.1, 1.0, 0.0, method='unknown')


#%% flow_from_pressure_drop_pipe
def test_flow_from_pressure_drop_laminar():
    '''Hagen-Poiseuille inverted: dP = 0.32 mbar over 1 m gives v = 0.1 m/s.'''
    r = flow_from_pressure_drop_pipe(0.32, RHO, MU, D_SMALL, 1.0, 0.0)
    assert math.isclose(r['Velocity'], V_LAM, rel_tol=1e-12)
    area = math.pi * D_SMALL**2 / 4.0
    assert math.isclose(r['VolFlow'], V_LAM * area * 3600.0, rel_tol=1e-12)
    assert math.isclose(r['MassFlow'], RHO * V_LAM * area * 3600.0, rel_tol=1e-12)


def test_flow_from_pressure_drop_round_trips():
    '''Each friction method inverts its own forward result, with fittings and elevation. The
    velocities give Re = 400, 20000, 100000 and 400000, none in the transitional range, so every
    forward result must be finite.'''
    args = dict(rho=800.0, mu=2e-3, D=0.1, L=200.0, roughness=0.045e-3, K=5.0, dz=-3.0)
    for method in ['colebrook', 'churchill', 'haaland', 'swamee_jain']:
        for v in [0.01, 0.5, 2.5, 10.0]:
            fwd = pressure_drop_pipe(v, **args, method=method)
            assert math.isfinite(fwd['dP']), (method, v)
            back = flow_from_pressure_drop_pipe(fwd['dP'], **args, method=method)
            assert math.isclose(back['Velocity'], v, rel_tol=1e-9), (method, v)


def test_flow_from_pressure_drop_uses_selected_method():
    '''The inverse must use the selected friction method, not silently Colebrook.'''
    args = dict(rho=800.0, mu=2e-3, D=0.1, L=200.0, roughness=0.045e-3)
    dP = pressure_drop_pipe(2.0, **args)['dP']
    v_colebrook = flow_from_pressure_drop_pipe(dP, **args)['Velocity']
    for method in ['haaland', 'swamee_jain', 'churchill']:
        assert flow_from_pressure_drop_pipe(dP, **args, method=method)['Velocity'] != v_colebrook, method


def test_flow_from_pressure_drop_transitional_gap_is_nan():
    '''A driving pressure drop between the laminar maximum (Re 2300) and the turbulent minimum
    (Re 4000) has no solution, also after a large static head is removed.'''
    D, L, dz = 0.5, 100.0, 10.0
    dP_lam_max = pressure_drop_pipe(2300 * MU / (RHO * D), RHO, MU, D, L, 0.0)['dP']
    dP_turb_min = pressure_drop_pipe(4000 * MU / (RHO * D), RHO, MU, D, L, 0.0)['dP']
    dP = RHO * G_N * dz / 100.0 + 0.5 * (dP_lam_max + dP_turb_min)
    assert math.isnan(flow_from_pressure_drop_pipe(dP, RHO, MU, D, L, 0.0, dz=dz)['Velocity'])
    with pytest.raises(ValueError):
        flow_from_pressure_drop_pipe(dP, RHO, MU, D, L, 0.0, dz=dz, check_input=True)
    assert not math.isnan(flow_from_pressure_drop_pipe(dP, RHO, MU, D, L, 0.0, dz=dz, method='churchill')['Velocity'])


def test_flow_from_pressure_drop_regime_limits():
    '''Forward results at exactly Re = 2300 and Re = 4000 invert to the same velocity and Re, also
    with a large static head (round-off from subtracting it) and when Re = rho v D / mu is computed
    one unit in the last place below 4000.'''
    for Re, D in [(2300.0, 0.01), (4000.0, 0.0254)]:
        v = Re * MU / (RHO * D)
        dP = pressure_drop_pipe(v, RHO, MU, D, 1.0, 0.0)['dP']
        back = flow_from_pressure_drop_pipe(dP, RHO, MU, D, 1.0, 0.0)
        assert math.isclose(back['Velocity'], v, rel_tol=1e-9), Re
        assert back['Re'] == Re and back['f'] == friction_factor(Re, 0.0), Re
    # Re = 4000 exactly, with dz = 1 m: static head 98.07 mbar, driving pressure 0.002 mbar.
    r = pressure_drop_pipe(0.008, 1000.0, 1e-3, 0.5, 1.0, 0.0, dz=1.0)
    assert r['Re'] == 4000.0
    back = flow_from_pressure_drop_pipe(r['dP'], 1000.0, 1e-3, 0.5, 1.0, 0.0, dz=1.0)
    assert math.isclose(back['Velocity'], 0.008, rel_tol=1e-6)
    assert math.isclose(back['Re'], 4000.0, rel_tol=1e-6) and not math.isnan(back['f'])
    # rho v D / mu = 3999.9999999999995 for v = 4000 mu / (rho D) with rho = 998.
    v = 4000 * 1e-3 / (998.0 * 0.01)
    assert 998.0 * v * 0.01 / 1e-3 < 4000.0
    assert math.isclose(pressure_drop_pipe(v, 998.0, 1e-3, 0.01, 1.0, 0.0)['f'], friction_factor(4000.0, 0.0),
                        rel_tol=1e-12)


def test_flow_from_pressure_drop_static_head_cases():
    '''dP equal to the static head gives zero flow; below it (reverse flow) NaN; dP = 0 with the
    outlet 1 m below the inlet gives the gravity-driven flow that reproduces dP = 0.'''
    dP_static = pressure_drop_pipe(0.0, 750.0, 2e-3, 0.17308, 100.0, 0.0457e-3, dz=2.0)['dP']
    assert flow_from_pressure_drop_pipe(dP_static, 750.0, 2e-3, 0.17308, 100.0, 0.0457e-3, dz=2.0)['Velocity'] == 0.0
    assert math.isnan(flow_from_pressure_drop_pipe(1.0, RHO, MU, 0.1, 10.0, 0.0, dz=10.0)['MassFlow'])
    args = dict(rho=RHO, mu=MU, D=0.1, L=100.0, roughness=0.05e-3, dz=-1.0)
    r = flow_from_pressure_drop_pipe(0.0, **args)
    assert r['Velocity'] > 0
    assert abs(pressure_drop_pipe(r['Velocity'], **args)['dP']) < 1e-9


def test_flow_from_pressure_drop_fittings_only_and_small_flow():
    '''L = 0: v = sqrt(2 dP / (K rho)). Very small laminar flow (1e-10 m/s) is resolved.'''
    assert math.isclose(flow_from_pressure_drop_pipe(0.45, RHO, MU, D_SMALL, 0.0, 0.0, K=1.0)['Velocity'], 0.3,
                        rel_tol=1e-12)
    for method in ['colebrook', 'churchill']:
        r = flow_from_pressure_drop_pipe(3.2e-10, RHO, MU, D_SMALL, 1.0, 0.0, method=method)
        assert math.isclose(r['Velocity'], 1e-10, rel_tol=1e-9), method


def test_flow_from_pressure_drop_invalid():
    for args in [(np.inf, RHO, MU, 0.1, 1.0, 0.0), (1.0, RHO, MU, 0.1, 0.0, 0.0), (1.0, -1.0, MU, 0.1, 1.0, 0.0)]:
        assert all(math.isnan(x) for x in flow_from_pressure_drop_pipe(*args).values()), args
        with pytest.raises(ValueError):
            flow_from_pressure_drop_pipe(*args, check_input=True)


#%% Isothermal gas
def test_gas_isothermal_equals_numerical_integration():
    '''Integrate dP/dx = -(f G^2/(2 D rho)) / (1 - G^2/(rho P)) for an ideal gas (rho = rho1 P/P1)
    and compare with the closed-form outlet pressure.'''
    v1 = 15.0
    r = outlet_pressure_gas_pipe_isothermal(v1, P1, RHO1, MU_G, D_G, L_G, EPS_G)
    G, f, P1_Pa = RHO1 * v1, r['f'], P1 * 1e5

    def dpdx(x, y):
        rho = RHO1 * y[0] / P1_Pa
        return [-(f * G**2 / (2 * D_G * rho)) / (1 - G**2 / (rho * y[0]))]

    sol = solve_ivp(dpdx, (0, L_G), [P1_Pa], rtol=1e-11, atol=1e-6)
    assert math.isclose(r['P2'], sol.y[0][-1] / 1e5, rel_tol=1e-8)
    assert math.isclose(r['Velocity_outlet'], v1 * P1 / r['P2'], rel_tol=1e-12)


def test_gas_isothermal_matches_fluids():
    '''For each friction method, the friction factor is taken independently from fluids 1.3.1 at
    the inlet Reynolds number; fluids.compressible.isothermal_gas (same isothermal equation) then
    gives the reference outlet pressure for the forward function and the reference mass flow for
    the inverse function. A function that ignored `method` would fail here.'''
    reference_f = {
        'colebrook': (fluids.friction.Colebrook, 1e-10),
        'haaland': (fluids.friction.Haaland, 1e-10),
        'swamee_jain': (fluids.friction.Swamee_Jain_1976, 1e-5),  # fluids uses 6.97^0.9 for 5.74
        'churchill': (fluids.friction.Churchill_1977, 1e-10),
    }
    area = math.pi * D_G**2 / 4.0
    for method, (f_func, rel_tol) in reference_f.items():
        for v1 in [2.0, 5.0, 10.0, 20.0]:
            m_kg_s = RHO1 * v1 * area
            f_ref = f_func(RHO1 * v1 * D_G / MU_G, EPS_G / D_G)
            P2_ref_Pa = fluids.compressible.isothermal_gas(RHO1, f_ref, P1=P1 * 1e5, L=L_G, D=D_G, m=m_kg_s)
            r = outlet_pressure_gas_pipe_isothermal(v1, P1, RHO1, MU_G, D_G, L_G, EPS_G, method=method)
            # Relative to the pressure drop, which is what the friction factor determines.
            assert math.isclose(r['dP'], (P1 * 1e5 - P2_ref_Pa) / 100.0, rel_tol=rel_tol), (method, v1)
            back = flow_from_pressure_drop_gas_pipe_isothermal(P1, P2_ref_Pa / 1e5, RHO1, MU_G, D_G, L_G, EPS_G,
                                                               method=method)
            assert math.isclose(back['MassFlow'], m_kg_s * 3600.0, rel_tol=rel_tol), (method, v1)


def test_gas_small_pressure_drop_equals_incompressible():
    '''For dP/P1 well below 1 %, gas and liquid equations agree to within about dP/P1.'''
    r_gas = outlet_pressure_gas_pipe_isothermal(1.0, P1, RHO1, MU_G, D_G, L_G, EPS_G)
    r_liq = pressure_drop_pipe(1.0, RHO1, MU_G, D_G, L_G, EPS_G)
    assert r_gas['dP'] / (P1 * 1000) < 0.002
    assert math.isclose(r_gas['dP'], r_liq['dP'], rel_tol=0.002)


def test_gas_choke_point():
    '''At the choke pressure ratio the outlet velocity equals the isothermal speed of sound,
    G^2 / rho2^2 = P2 / rho2. Above the maximum flow the forward function returns NaN.'''
    f = 0.015
    r = _isothermal_choke_pressure_ratio(f * L_G / D_G)
    P1_Pa = P1 * 1e5
    G2 = (RHO1 / P1_Pa) * (P1_Pa**2 - (r * P1_Pa) ** 2) / (f * L_G / D_G + 2 * math.log(1 / r))
    assert math.isclose(G2 / (RHO1 * r) ** 2, r * P1_Pa / (RHO1 * r), rel_tol=1e-9)
    assert math.isnan(outlet_pressure_gas_pipe_isothermal(60.0, P1, RHO1, MU_G, D_G, L_G, EPS_G)['P2'])
    with pytest.raises(ValueError):
        outlet_pressure_gas_pipe_isothermal(60.0, P1, RHO1, MU_G, D_G, L_G, EPS_G, check_input=True)


def test_gas_round_trips():
    for method in ['colebrook', 'churchill', 'haaland', 'swamee_jain']:
        P2 = outlet_pressure_gas_pipe_isothermal(15.0, P1, RHO1, MU_G, D_G, L_G, EPS_G, method=method)['P2']
        r = flow_from_pressure_drop_gas_pipe_isothermal(P1, P2, RHO1, MU_G, D_G, L_G, EPS_G, method=method)
        assert math.isclose(r['Velocity'], 15.0, rel_tol=1e-9), method
        assert math.isclose(r['MassFlow'], RHO1 * 15.0 * math.pi * D_G**2 / 4.0 * 3600.0, rel_tol=1e-9), method


def test_gas_round_trip_at_choke_point():
    '''At the highest flow the pipe can carry (sonic outlet, checked independently), the outlet
    pressure inverts to the same flow, and that flow gives the same outlet pressure.'''
    for L in [1.0, 5.0]:
        def carries(v):
            return not math.isnan(outlet_pressure_gas_pipe_isothermal(v, P1, RHO1, MU_G, D_G, L, EPS_G)['P2'])

        v_ok, v_choked = 10.0, 500.0
        assert carries(v_ok) and not carries(v_choked)
        for _ in range(200):
            v_mid = 0.5 * (v_ok + v_choked)
            v_ok, v_choked = (v_mid, v_choked) if carries(v_mid) else (v_ok, v_mid)
        P2 = outlet_pressure_gas_pipe_isothermal(v_ok, P1, RHO1, MU_G, D_G, L, EPS_G)['P2']
        G = RHO1 * v_ok
        assert math.isclose(G**2 * P1 * 1e5 / (RHO1 * (P2 * 1e5) ** 2), 1.0, rel_tol=1e-9), L
        back = flow_from_pressure_drop_gas_pipe_isothermal(P1, P2, RHO1, MU_G, D_G, L, EPS_G)
        assert math.isclose(back['Velocity'], v_ok, rel_tol=1e-9), L
        fwd = outlet_pressure_gas_pipe_isothermal(back['Velocity'], P1, RHO1, MU_G, D_G, L, EPS_G)
        assert math.isclose(fwd['P2'], P2, rel_tol=1e-9), L


def test_gas_inverse_choked_outlet_is_nan():
    '''P2 below the choke pressure: the given outlet is choked, NaN is returned.'''
    f = friction_factor(RHO1 * 40.0 * D_G / MU_G, EPS_G / D_G)
    r_choke = _isothermal_choke_pressure_ratio(f * L_G / D_G)
    assert math.isnan(flow_from_pressure_drop_gas_pipe_isothermal(
        P1, 0.9 * r_choke * P1, RHO1, MU_G, D_G, L_G, EPS_G)['MassFlow'])
    assert not math.isnan(flow_from_pressure_drop_gas_pipe_isothermal(
        P1, 1.05 * r_choke * P1, RHO1, MU_G, D_G, L_G, EPS_G)['MassFlow'])
    with pytest.raises(ValueError):
        flow_from_pressure_drop_gas_pipe_isothermal(P1, 0.9 * r_choke * P1, RHO1, MU_G, D_G, L_G, EPS_G,
                                                    check_input=True)


def test_gas_regime_limits_and_pressure_resolution():
    '''Gas at Re = 2300 and 4000 round-trips (precision limited by P2 as absolute pressure).
    P2 one floating-point step below P1 gives a deeply laminar flow with consistent Re and f.'''
    for Re, L in [(2300.0, L_G), (4000.0, L_G), (2300.0, 10.0), (4000.0, 10.0)]:
        v1 = Re * MU_G / (RHO1 * D_G)
        P2 = outlet_pressure_gas_pipe_isothermal(v1, P1, RHO1, MU_G, D_G, L, 0.0)['P2']
        back = flow_from_pressure_drop_gas_pipe_isothermal(P1, P2, RHO1, MU_G, D_G, L, 0.0)
        assert math.isclose(back['Velocity'], v1, rel_tol=1e-4), (Re, L)
        assert math.isclose(back['Re'], Re, rel_tol=1e-4) and not math.isnan(back['f']), (Re, L)
    r = flow_from_pressure_drop_gas_pipe_isothermal(P1, math.nextafter(P1, 0.0), RHO1, MU_G, D_G, L_G, EPS_G)
    assert r['Velocity'] > 0
    assert math.isclose(r['Re'], RHO1 * r['Velocity'] * D_G / MU_G, rel_tol=1e-12)
    assert r['Re'] < 2300 and math.isclose(r['f'], 64.0 / r['Re'], rel_tol=1e-12)


def test_gas_extreme_and_invalid_inputs():
    '''Extreme inputs give NaN or a value, never an exception, with check_input=False.'''
    assert math.isnan(flow_from_pressure_drop_gas_pipe_isothermal(P1, 1e-16, RHO1, MU_G, D_G, L_G, EPS_G)['MassFlow'])
    assert math.isnan(flow_from_pressure_drop_gas_pipe_isothermal(P1, 1e-180, RHO1, MU_G, D_G, L_G, EPS_G)['MassFlow'])
    assert outlet_pressure_gas_pipe_isothermal(1e-25, P1, RHO1, MU_G, D_G, L_G, EPS_G)['P2'] <= P1
    assert math.isnan(flow_from_pressure_drop_gas_pipe_isothermal(P1, P1, RHO1, MU_G, D_G, L_G, EPS_G)['MassFlow'])
    assert math.isnan(outlet_pressure_gas_pipe_isothermal(0.0, P1, RHO1, MU_G, D_G, L_G, EPS_G)['P2'])
    with pytest.raises(ValueError):
        flow_from_pressure_drop_gas_pipe_isothermal(P1, 60.0, RHO1, MU_G, D_G, L_G, EPS_G, check_input=True)

#%% NumPy scalars, roughness domain and extreme inputs
def test_numpy_scalar_inputs_give_same_result_as_python_floats():
    '''NumPy integer and float32 scalars are converted to binary64; np.int8(12)**2 would otherwise
    overflow to a negative value.'''
    ref = pressure_drop_pipe(12.0, 33.0, 1.2e-5, 0.1, 0.0, 0.0, K=1.0)['dP']
    assert math.isclose(ref, 23.76, rel_tol=1e-12)  # 0.5 * 33 * 144 Pa
    assert pressure_drop_pipe(np.int8(12), 33.0, 1.2e-5, 0.1, 0.0, 0.0, K=1.0)['dP'] == ref
    r32 = pressure_drop_pipe(np.float32(2.0), np.float32(800.0), 2e-3, 0.1, 100.0, 0.045e-3)
    assert r32 == pressure_drop_pipe(2.0, 800.0, 2e-3, 0.1, 100.0, 0.045e-3)
    assert math.isclose(flow_from_pressure_drop_pipe(np.int16(0), np.int16(1000), MU, D_SMALL, 1.0, 0.0,
                                                     dz=np.int8(0))['Velocity'], 0.0)
    assert outlet_pressure_gas_pipe_isothermal(np.int8(15), np.int8(50), np.float32(33.0), MU_G, D_G, L_G, EPS_G)['P2'] \
        == outlet_pressure_gas_pipe_isothermal(15.0, 50.0, float(np.float32(33.0)), MU_G, D_G, L_G, EPS_G)['P2']


def test_roughness_outside_domain_of_friction_equation():
    '''No valid solution of the turbulent friction equations for eps/D >= 3.7 (Colebrook): NaN in
    all functions, ValueError with check_input.'''
    D, roughness = 0.1, 0.4  # eps/D = 4
    assert math.isnan(pressure_drop_pipe(2.0, RHO, MU, D, 10.0, roughness)['dP'])
    assert math.isnan(flow_from_pressure_drop_pipe(100.0, RHO, MU, D, 10.0, roughness)['Velocity'])
    assert math.isnan(outlet_pressure_gas_pipe_isothermal(15.0, P1, RHO1, MU_G, D, L_G, roughness)['P2'])
    assert math.isnan(flow_from_pressure_drop_gas_pipe_isothermal(P1, 45.0, RHO1, MU_G, D, L_G, roughness)['Velocity'])
    with pytest.raises(ValueError):
        flow_from_pressure_drop_pipe(100.0, RHO, MU, D, 10.0, roughness, check_input=True)


def test_extreme_finite_inputs_return_nan_not_raise():
    '''Finite but unrepresentable results give NaN (ValueError with check_input), never an
    unhandled OverflowError.'''
    assert all(math.isnan(x) for x in pressure_drop_pipe(1e200, RHO, MU, 0.1, 1.0, 0.0).values())
    with pytest.raises(ValueError):
        pressure_drop_pipe(1e200, RHO, MU, 0.1, 1.0, 0.0, check_input=True)

def test_extreme_diameter_and_roughness_return_nan_not_raise():
    '''D**2 underflow, an extreme Kv/D combination and an extreme roughness give NaN (ValueError
    with check_input). With L = 0 the roughness does not matter, in both directions.'''
    assert math.isnan(flow_from_pressure_drop_pipe(1.0, 1000.0, 1e-3, 1e-200, 1.0, 0.0)['Velocity'])
    with pytest.raises(ValueError):
        flow_from_pressure_drop_pipe(1.0, 1000.0, 1e-3, 1e-200, 1.0, 0.0, check_input=True)
    assert math.isnan(pressure_drop_pipe(1.0, RHO, MU, 0.1, 1.0, 1e300, method='haaland')['dP'])
    dP = pressure_drop_pipe(2.0, RHO, MU, 0.1, 0.0, 0.4, K=1.0)['dP']  # eps/D = 4, fittings only
    assert math.isclose(dP, 20.0, rel_tol=1e-12)
    assert math.isclose(flow_from_pressure_drop_pipe(dP, RHO, MU, 0.1, 0.0, 0.4, K=1.0)['Velocity'], 2.0, rel_tol=1e-12)

def test_underflowing_viscosity_returns_nan_not_raise():
    '''A positive viscosity so small that mu / (rho D) underflows to zero gives NaN (ValueError
    with check_input), in the liquid and gas inverse functions.'''
    mu_tiny = math.ulp(0.0)
    assert math.isnan(flow_from_pressure_drop_pipe(20.0, 1000.0, mu_tiny, 0.1, 0.0, 0.0, K=1.0)['Velocity'])
    with pytest.raises(ValueError):
        flow_from_pressure_drop_pipe(20.0, 1000.0, mu_tiny, 0.1, 0.0, 0.0, K=1.0, check_input=True)
    assert math.isnan(flow_from_pressure_drop_gas_pipe_isothermal(P1, 45.0, RHO1, mu_tiny, 1e10, L_G, 0.0)['MassFlow'])
    with pytest.raises(ValueError):
        flow_from_pressure_drop_gas_pipe_isothermal(P1, 45.0, RHO1, mu_tiny, 1e10, L_G, 0.0, check_input=True)

def test_unrepresentable_results_are_nan_not_inf():
    '''Results that overflow for extreme but finite input are NaN, never inf: Re = rho v D / mu
    overflows for mu = 1e-300, and 64/Re overflows for Re = 5e-324.'''
    r = pressure_drop_pipe(0.1, 1e300, 1e-300, 1.0, 0.0, 0.0, K=1.0)
    assert all(math.isnan(x) for x in r.values())
    with pytest.raises(ValueError):
        pressure_drop_pipe(0.1, 1e300, 1e-300, 1.0, 0.0, 0.0, K=1.0, check_input=True)
    assert math.isnan(friction_factor(math.ulp(0.0), 0.0))
    with pytest.raises(ValueError):
        friction_factor(math.ulp(0.0), 0.0, check_input=True)

def test_solver_non_convergence_is_reported_as_such(monkeypatch):
    '''A root-solver failure is not a flow regime: NaN by default, "did not converge" in strict mode.'''
    from pvtlib.equipment import pipes

    def failing_brentq(*args, **kwargs):
        raise RuntimeError('forced non-convergence')

    monkeypatch.setattr(pipes, 'brentq', failing_brentq)
    liquid = (500.0, 750.0, 0.002, 0.1, 100.0, 0.0)  # dP, rho, mu, D, L, roughness; turbulent
    gas = (10.0, 50.0, 40.0, 1.2e-5, 0.1, 1000.0, 0.0)  # v1, P1, rho1, mu, D, L, roughness
    assert all(math.isnan(x) for x in pipes.flow_from_pressure_drop_pipe(*liquid).values())
    with pytest.raises(ValueError, match='did not converge'):
        pipes.flow_from_pressure_drop_pipe(*liquid, check_input=True)
    with pytest.raises(ValueError, match='did not converge'):
        pipes.outlet_pressure_gas_pipe_isothermal(*gas, check_input=True)
    with pytest.raises(ValueError, match='did not converge'):
        pipes.flow_from_pressure_drop_gas_pipe_isothermal(50.0, 49.0, 40.0, 1.2e-5, 0.1, 1000.0, 0.0,
                                                          check_input=True)
