[README.md](https://github.com/user-attachments/files/30657267/README.md)
# Autonomous electrode morphology engineering via electrodeposition for high current density water electrolysis <img width="442" height="74" alt="image" src="https://github.com/user-attachments/assets/be052fb1-725a-4351-9188-17b02c390cdf" />

This repository contains selected scripts and supporting files associated with the autonomous electrodeposition study described in the accompanying *Digital Discovery* manuscript. The released materials document the electrodeposition candidate space, NIMO settings, EC-Lab method templates, and electrochemical data-analysis procedures used in the study.

Low-level hardware-control code, apparatus-specific configuration files, and the complete closed-loop orchestration program are not included. Therefore, this repository is not a standalone implementation for operating the autonomous experimental platform.

## Study workflow

The complete autonomous workflow described in the manuscript consists of the following steps:

1. NIMS-OS/NIMO selects the next electrodeposition condition from the candidate space.
2. The deposition solution is prepared from stock solutions.
3. A fresh substrate is transferred to the deposition vessel.
4. Electrodeposition is conducted under galvanostatic control.
5. The electrode is washed and transferred to the evaluation vessel.
6. Chronopotentiometry (CP), potentiostatic electrochemical impedance spectroscopy (PEIS), and cyclic voltammetry (CV) are performed.
7. The overpotential, double-layer capacitance (`Cdl`), and Tafel slope are calculated.
8. The candidate dataset is updated for the subsequent cycle.

## Repository contents

| Path | Description |
|---|---|
| `nimo_config.py` | Definition of the parameter space, objective, exploration method, and cycle settings used with NIMO. |
| `candidates.csv` | Discrete electrodeposition candidate space and columns for the measured properties. |
| `analysis_execution.py` | Processing of EC-Lab data and calculation of the overpotential, `Cdl`, and Tafel slope. |
| `deposition.mps` | EC-Lab method template used for electrodeposition. |
| `act.mps` | EC-Lab method template used for activity evaluation. |
| `CV.mps` | EC-Lab method template used for cyclic-voltammetry measurements. |

## Requirements

The Python files require Python 3 and the following packages:

- `numpy`
- `pandas`
- `matplotlib`
- `scipy`

The optional `galvanostat` package can be used to read BioLogic `.mpr` files directly. Otherwise, the analysis script reads EC-Lab-exported `.mpt` or `.txt` files.

BioLogic EC-Lab is required to use the supplied `.mps` method templates. The templates may require adjustment for a different potentiostat, channel configuration, electrode area, or measurement setup.

## Analysis notes

`analysis_execution.py` reflects the file-naming convention, directory structure, electrochemical sequence, and analysis parameters used in this study. These settings should be reviewed before applying the script to another dataset.

Raw electrochemical output files are not included in this repository.

## Citation

When using these files, please cite:

> A. Shibuya *et al.*, “Autonomous electrode morphology engineering via electrodeposition for high current density water electrolysis,” *Digital Discovery* (publication details to be added).
