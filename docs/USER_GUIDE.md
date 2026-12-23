# User guide

## A first study

1. **Research projects:** create a project. The short code appears in every experiment ID.
2. **Experiment designer, Pollutants and adsorbents:** add your pollutant, with its molar mass, and each material.
3. **Experiment designer:** create an experiment with C₀, dose, volume, pH and temperature. Print the protocol from Actions.
4. **Experimental database:** type the results or import a CSV or Excel file. Tick *at equilibrium* for isotherm points.
5. **Isotherms** or **Kinetics:** choose the experiment and models, then fit. Read the warnings before the parameters.
6. **Reports and thesis:** create a draft, fill in the passages in square brackets, and export to Word, PDF or PowerPoint.

## Data types

Every number is experimental (●), literature (■), simulated (○) or a prediction (▲). Analyses use one type at a time. If a fit reports no usable data, check the data type first.

## Fixing a mistake

Raw measurements cannot be edited or deleted. Open the measurement and choose **Correct values** or **Exclude from analysis**, and give a reason. Results made earlier keep the data they used; run the analysis again.

## Absorbance readings

**Adsorption calculator, UV-Vis calibration:** save a calibration, then enter raw absorbances and the dilution factor. The app warns when a reading is outside the calibration or below the detection limit.

## Machine learning

1. Upload a dataset with one row per experiment and a column naming the paper or batch.
2. A project owner approves it.
3. Choose the target and features, and set *Keep together by* to the paper column.
4. Compare cross-validated and test error. A high R² on a small dataset proves little.
5. Predict, save the prediction, create an experiment from it, measure it, then compare and review under **Experimental validation**.

## Papers

Upload a PDF, then check its title, authors and year. Suggested values are found by pattern matching and can belong to another study quoted in the sentence, so none is used until you confirm it. Scanned PDFs need OCR first.

## Assistant

Without an AI key it finds and quotes matching passages and records. With one it writes answers with numbered sources, and flags figures that do not appear in them. Check answers before using them.

## Roles

Viewers read. Editors add and change data. Owners also manage people and approve datasets.
