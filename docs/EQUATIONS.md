# Equations and assumptions

Source: `backend/app/science/`. Each stored result records the algorithm version, inputs, units, dataset version, assumptions, user and time.

## Units

Stored units: mg/L, L, g, min, °C. Entered values and units are kept unchanged beside the converted ones.

- **ppm in solution** means mg per kg of solution: mg/L = ppm × density (kg/L). Density is 1 unless you give it, and the result says so.
- **ppm in a solid** means mg/kg. Converting it to mg/L is refused.
- Molar units need the molar mass.

## Adsorption

| Quantity | Equation |
|---|---|
| Removal (%) | (C₀ − Cₜ) / C₀ × 100 |
| Capacity (mg/g) | (C₀ − Cₜ) V / m |
| Distribution coefficient (L/g) | qₑ / Cₑ; undefined at Cₑ = 0 |
| Mass balance closure (%) | (C_f V + q_solid m) / (C₀ V) × 100 |

Assumes constant volume and that all loss from solution is adsorption. Confirm the second with an adsorbent-free control.

## UV-Vis calibration

Ordinary least squares on blank-corrected absorbance. LOD = 3.3 s / slope and LOQ = 10 s / slope, where s is the SD of three or more blanks, otherwise the residual SD of the line. Negative concentrations are not reported.

## Isotherms

| Model | Equation |
|---|---|
| Langmuir | q_m K_L C / (1 + K_L C); R_L = 1 / (1 + K_L C₀) |
| Freundlich | K_F C^(1/n) |
| Temkin | B ln(K_T C), B = RT / b_T |
| Sips | q_m (K_S C)^n / (1 + (K_S C)^n) |
| Redlich–Peterson | K_R C / (1 + a_R C^g), 0 < g ≤ 1 |
| Tóth | q_m K_T C / (1 + (K_T C)^t)^(1/t) |

To add a model, append one `Model` to `MODELS` in `isotherms.py`. The API and interface pick it up.

## Kinetics

| Model | Equation |
|---|---|
| Pseudo-first-order | qₑ (1 − e^(−k₁t)) |
| Pseudo-second-order | k₂ qₑ² t / (1 + k₂ qₑ t) |
| Elovich | (1/β) ln(1 + αβt) |
| Intraparticle diffusion | k_id √t + C |
| Boyd | F = q/q∞. Bt = −0.4977 − ln(1 − F) for F > 0.85, otherwise (√π − √(π − π²F/3))² |

Equilibrium time is the first sampled time after which every mean stays within 5% of the last.

## Fitting

- Unweighted nonlinear least squares from several starting points. No linearised forms, except Boyd, which is a straight-line method.
- 95% Student-t intervals from the linearised covariance. They are approximate when a parameter is poorly determined, and a warning says so.
- R² = 1 − SSE/SST. RMSE = √(SSE/n). AIC = n ln(SSE/n) + 2K, with K counting the error variance. AICc adds 2K(K+1)/(n − K − 1).
- Models are ranked by AICc, never by R².

A good fit does not establish a mechanism.

## Thermodynamics

ln K° = −ΔH°/RT + ΔS°/R and ΔG° = −RT ln K°. At least three temperatures are required.

| Input | Dimensionless constant |
|---|---|
| K_L in L/mg | K_L × 1000 × molar mass (standard state 1 mol/L, activity coefficient 1) |
| K_d in L/g | K_d × 1000 (solution density 1000 g/L) |

K_d is valid only where uptake is linear with concentration.

## Statistics

Welch's and paired t-tests; one-way ANOVA with Welch p-value and Tukey HSD; Shapiro–Wilk; Brown–Forsythe; Grubbs; IQR rule; ordinary least squares; Pearson and Spearman correlation. Nothing is deleted automatically.

Designs: two-level and general factorial, central composite (rotatable or face-centred), Box–Behnken (3 to 5 factors). Response surfaces use a full quadratic model in coded units with a lack-of-fit test where points are replicated.

## Machine learning

- Rows with the same source, or identical inputs, stay on one side of every split.
- Imputation, scaling and encoding are fitted on training rows only.
- Columns that come from the same measurement as the target (for example qₑ when predicting removal) are blocked. The check reads column names, so name columns clearly.
- 90% interval: the finite-sample 90th percentile of cross-validated absolute error. It is an average over similar conditions, not a guarantee for one case.
- Outside the training range a prediction is marked as extrapolated and has no interval.
- Hyperparameters are not tuned automatically. You can set them.

## How the calculations were checked

- Hand-worked removal, capacity, K_d, dose and cost examples.
- Potassium dichromate stock: 2.829 g/L for 1000 mg/L Cr.
- NIST StRD Misra1a, which has the pseudo-first-order form: parameters, standard errors and residual sum of squares match the certified values.
- All isotherm and kinetic models recover known parameters from synthetic data.
- Langmuir intervals contain the true q_m in 90 to 99% of 200 simulated experiments.
