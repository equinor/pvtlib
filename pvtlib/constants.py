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
Physical constants shared across pvtlib.

Every module that needs one of these constants imports it from here instead of writing the
number again, also in default arguments, e.g. ``def static_fluid_pressure(rho, h, g=G_N)``.
Only constants that are defined by a standard or convention belong here, each with its source.

What does NOT belong here
-------------------------
**Gas constant R.** There is deliberately no common gas constant in this module, and the R used
by an equation of state must not be replaced by a "better" value. Each equation of state defines
its own R, and its results (Z, density, speed of sound, ...) are only consistent with that value:

- AGA8 GERG-2008, as called by pvtlib (Rust port of the NIST AGA8 code):
  R = 8.314472 J/(mol K), as in the NIST reference code (AGA8CODE/C/GERG2008.cpp) [2]_.
- AGA8 DETAIL, as called by pvtlib: R = 8.31451 J/(mol K).
- CODATA 2018 (exact since the 2019 redefinition of the SI): R = 8.314462618 J/(mol K).

The values used by AGA8 were back-calculated from pvtlib output as R = P / (D * Z * T), with P in
kPa, D in mol/l and T in K. Results from the AGA8 equations must not change. A function that
combines R with Z, kappa or density from an equation of state must use the R of that equation of
state.

**Other model constants**, e.g. the molar mass of air in the gas density meter functions, stay
with the model they belong to.

References
----------
.. [1] Thompson, A., Taylor, B.N. (2008). Guide for the Use of the International System of Units
   (SI). NIST Special Publication 811, 2008 edition, Appendix B.8.
   https://www.nist.gov/pml/special-publication-811/nist-guide-si-appendix-b-conversion-factors/nist-guide-si-appendix-b8
.. [2] NIST. AGA8 reference code, AGA8CODE/C/GERG2008.cpp (RGERG = 8.314472).
   https://github.com/usnistgov/AGA8
"""

G_N = 9.80665
"""Standard acceleration of free fall [m/s2], exact by definition (NIST SP 811, Appendix B.8)."""

P_ATM_PA = 101325.0
"""Standard atmosphere [Pa], exact by definition (NIST SP 811, Appendix B.8)."""

P_ATM_KPA = P_ATM_PA / 1e3
"""Standard atmosphere [kPa], derived from `P_ATM_PA`."""

P_ATM_BARA = P_ATM_PA / 1e5
"""Standard atmosphere [bara], derived from `P_ATM_PA`. Default ambient pressure for barg <-> bara."""

T0_K = 273.15
"""Temperature of 0 degC in kelvin [K]: T/K = t/degC + 273.15, exact (NIST SP 811, Appendix B.8)."""
