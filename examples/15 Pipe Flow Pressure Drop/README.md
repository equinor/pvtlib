# Pipe Flow Pressure Drop

This example calculates single-phase pressure drop in pipes with elbows and elevation, and the
flow rate from a measured pressure drop.

## Description

The example shows how to:
- Calculate the flow rate of oil in an 8 inch schedule 160 pipe from a measured pressure drop,
  with two 90° and one 45° long-radius elbow and a 2 m rise
- Split the pressure drop into wall friction, elbows and static head
- Look up typical elbow loss coefficients with `fittings.K_fitting`
- Calculate the outlet pressure of an isothermal gas pipe from the flow, with density from
  GERG-2008 and viscosity from Lee et al., and the mass flow from the inlet and outlet pressures

The pipe functions in `pvtlib.equipment.pipes` are stand-alone: density, viscosity and velocity
are inputs. Elbow loss coefficients are typical values for an elbow type; published values
differ considerably between sources, so vendor or measured values should be used where
available. The gas functions account for the density change along the pipe (density
proportional to pressure, with constant temperature, Z and viscosity), but not for elbows or
elevation. All input values are illustrative.

## Usage

```bash
python pipe_flow_pressure_drop.py
```

## Required Packages

- `pvtlib` (only)

## Output

The script prints:
- Volume flow (m³/h), mass flow (kg/h), velocity (m/s), Reynolds number and friction factor of
  the oil flow
- Pressure drop from wall friction, elbows and static head (mbar)
- Gas inlet density and viscosity, outlet pressure (bara) and pressure drop (mbar), and the mass
  flow (kg/h) calculated from the two pressures
