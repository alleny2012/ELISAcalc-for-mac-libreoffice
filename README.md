# Instructions for using ELISAcalc for mac libreoffice by Allen
The quantitative extension of the ELISA standard curve in LibreOffice Calc is based on LibreOffice 7.6.
## Instructions for Use
1. Open LibreOffice Calc and prepare two columns of data:
 - **Left column**: Standard concentration (numerical value)
 - **Right column**: corresponding OD / signal values
 - Sample row to be tested: Leave the concentration column blank or fill it with 0, and only fill in the signal value
2. Select the data area of these two columns (including the header is also fine, it will be skipped automatically)
3. From the menu, select **Tools → Extensions → ELISAcalc**, and choose a model:
 - `4PL four-parameter fitting` — the most commonly used, applicable to S-shaped dose-response curves
 - `5PL five-parameter fitting` — provides a better fit when the curve is asymmetric
 - `Linear Regression` — Simple Linear Standard Curve
 - `Standard curve fitting…` — pop up a dialog box and select again
The results will be written into the newly created **ELISAcalc** worksheet: R², curve parameters, and fitted values for each well
Calculate the concentration/standard recovery rate in reverse, and attach a graph of "standard points + fitted curve" on the right side. **The original data will not be modified. **
## Model Formula
```
4PL: y = d + (a − d) / (1 + (x/c)^b)
y = Bottom + (Top − Bottom) / (1 + (x / EC₅₀)^Hill Slope)
5PL: y = d + (a − d) / (1 + (x/c)^b)^g
y = Bottom + (Top − Bottom) / (1 + (x / EC₅₀)^Hill Slope)^Asymmetry
```
- `a` = platform response at zero concentration, `d` = platform response at high concentration
- `c` = half-maximal effective concentration (IC50 / EC50), `b` = slope factor, `g` = asymmetry factor
## About X-axis: Why use logarithmic scale
The concentration axis in the graph is a **logarithmic scale**, which is the standard drawing method for ELISA 4PL/5PL (default setting in Prism, SoftMax, and other software).
Reason: The concentration of the standard typically spans 3 to 4 orders of magnitude (e.g., 0.5→3200). **On the linear axis, the inflection point c is squeezed to the far left**, and the right half of the graph is mostly the tail of the curve. The entire S-shaped curve is visually compressed into a gently descending slope, appearing like a "linear fit". Switching to a logarithmic axis results in equal width for each order of magnitude, bringing the inflection point back to the middle, and allowing the true S-shape to emerge.
When all concentrations are positive, the logarithmic axis will be automatically used; if the concentration column contains 0 or negative values, the linear axis will be used instead.
## Precautions
- At least **4** standard samples (5PL requires 5), with a wider coverage range being preferable
- For multiple replicates of the same concentration, please calculate the average first, and expand the data by treating each row as a single data point
- If the sample signal falls outside the standard curve range, it will be marked as **"Out of Range"** and requires dilution and retesting
- The result table is rebuilt every time it is run, and the old results are overwritten
## File location
| File | Location |
| ----- | ---------------------------------------------------------------- |
| Extension installation package | `~ELISAcalc.oxt` (for reinstallation) |
| Sample data | `~/ELISAcalc_sample.ods` |
| Source Code | `~/ELISAcalc source code/` |
| Installed Location | `~/Library/Application Support/LibreOffice/4/user/uno_packages/` |
## Uninstall / Reinstall
```bash
# Uninstall
/Applications/LibreOffice.app/Contents/MacOS/unopkg remove org.elisacalc.librecalext
# Reinstall
/Applications/LibreOffice.app/Contents/MacOS/unopkg add ~/Desktop/ELISAcalc.oxt
```
After the installation, you need to restart LibreOffice for the menu to refresh.
