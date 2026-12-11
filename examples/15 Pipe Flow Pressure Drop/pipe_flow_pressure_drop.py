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
EXAMPLE: Pressure drop in a pipe with elbows and elevation, and flow rate from pressure drop
Liquid: oil in 100 m of 8 inch schedule 160 pipe with two 90 degree and one 45 degree long-radius
elbow and a 2 m rise. The flow rate is calculated from a measured pressure drop, and the pressure
drop is split into wall friction, elbows and static head.
Gas: isothermal flow of natural gas in a 1000 m pipe, with density and viscosity at the inlet
from pvtlib (GERG-2008 and Lee et al.): outlet pressure from the mass flow, and mass flow from
the inlet and outlet pressures.
All input values are illustrative.
"""

import math

from pvtlib import AGA8
from pvtlib.equipment import fittings, pipes
from pvtlib.thermodynamics import natural_gas_viscosity_Lee_et_al

# %% Liquid: flow rate from pressure drop
# 8 inch schedule 160 pipe (ASME B36.10): OD 219.1 mm, wall 23.01 mm
D = (219.1 - 2 * 23.01) / 1000  # Inner diameter [m]
L = 100.0  # Straight pipe length [m]
roughness = 0.0457e-3  # Commercial steel, 0.00015 ft (Moody diagram) [m]
dz = 2.0  # Outlet above inlet [m]

rho_oil = 750.0  # Oil density [kg/m3]
mu_oil = 2.0e-3  # Oil dynamic viscosity [Pa s] (2 cP)
dP_measured = 200.0  # Measured pressure drop, inlet minus outlet [mbar]

# Loss coefficients of the elbows, typical values from the EPANET table. Use vendor or measured
# values where available; published values differ considerably between sources.
K_elbows = 2 * fittings.K_fitting('elbow_90_long_radius') + fittings.K_fitting('elbow_45')

flow = pipes.flow_from_pressure_drop_pipe(
    dP=dP_measured,  # [mbar]
    rho=rho_oil,  # [kg/m3]
    mu=mu_oil,  # [Pa s]
    D=D,  # [m]
    L=L,  # [m]
    roughness=roughness,  # [m]
    K=K_elbows,  # [-]
    dz=dz,  # [m]
)
print(f"Liquid: inner diameter {D * 1000:.2f} mm, sum of elbow K = {K_elbows:.2f}")
print(f"Flow from dP = {dP_measured:.0f} mbar: {flow['VolFlow']:.1f} m3/h, {flow['MassFlow']:.0f} kg/h, "
      f"{flow['Velocity']:.2f} m/s, Re = {flow['Re']:.0f}, f = {flow['f']:.4f}")

# Pressure drop at the calculated flow, split into friction, elbows and static head
dP_split = pipes.pressure_drop_pipe(
    v=flow['Velocity'],  # [m/s]
    rho=rho_oil,  # [kg/m3]
    mu=mu_oil,  # [Pa s]
    D=D,  # [m]
    L=L,  # [m]
    roughness=roughness,  # [m]
    K=K_elbows,  # [-]
    dz=dz,  # [m]
)
print(f"  wall friction {dP_split['dP_friction']:.1f} mbar, elbows {dP_split['dP_fittings']:.1f} mbar, "
      f"static head {dP_split['dP_elevation']:.1f} mbar, total {dP_split['dP']:.1f} mbar\n")

# %% Gas: outlet pressure from flow, and flow from pressures
# The gas functions account for the density change along the pipe: density proportional to
# pressure (constant temperature, Z and viscosity at inlet values). Elbows and elevation are not
# included. For large pressure drops, split the pipe and update the gas properties per section.
composition = {'N2': 1.0, 'CO2': 2.0, 'C1': 90.0, 'C2': 5.0, 'C3': 2.0}  # [mol%]
P1 = 50.0  # Inlet pressure [bara]
T = 40.0  # Flowing temperature, taken as constant [C]
D_gas = 0.1  # Inner diameter [m]
L_gas = 1000.0  # Pipe length [m]
mass_flow_gas = 15000.0  # [kg/h]

gerg = AGA8('GERG-2008')
gas_props = gerg.calculate_from_PT(
    composition=composition,  # [mol%]
    pressure=P1,  # [bara]
    temperature=T,  # [C]
)
rho1 = gas_props['rho']  # Inlet density [kg/m3]
mu_gas = natural_gas_viscosity_Lee_et_al(T, gas_props['mm'], rho1) / 1000  # cP -> Pa s
v1 = mass_flow_gas / 3600 / (rho1 * math.pi * D_gas**2 / 4)  # Inlet velocity [m/s]

# Outlet pressure from the mass flow
gas_outlet = pipes.outlet_pressure_gas_pipe_isothermal(
    v1=v1,  # [m/s]
    P1=P1,  # [bara]
    rho1=rho1,  # [kg/m3]
    mu=mu_gas,  # [Pa s]
    D=D_gas,  # [m]
    L=L_gas,  # [m]
    roughness=roughness,  # [m]
)
print(f"Gas: rho1 = {rho1:.2f} kg/m3, mu = {mu_gas * 1e6:.2f} uPa s, v1 = {v1:.2f} m/s")
print(f"Outlet pressure at {mass_flow_gas:.0f} kg/h: {gas_outlet['P2']:.3f} bara "
      f"(dP = {gas_outlet['dP']:.0f} mbar), outlet velocity {gas_outlet['Velocity_outlet']:.2f} m/s")

# Mass flow from the inlet and outlet pressures
gas_flow = pipes.flow_from_pressure_drop_gas_pipe_isothermal(
    P1=P1,  # [bara]
    P2=gas_outlet['P2'],  # [bara]
    rho1=rho1,  # [kg/m3]
    mu=mu_gas,  # [Pa s]
    D=D_gas,  # [m]
    L=L_gas,  # [m]
    roughness=roughness,  # [m]
)
print(f"Flow from P1 and P2: {gas_flow['MassFlow']:.1f} kg/h")
