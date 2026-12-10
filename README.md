# Morphology engineering via autonomous exploration of electrodeposition conditions for high current density water electrolysis
This repository contains scripts, experimental datasets, and supporting files associated with the autonomous electrodeposition study described in the accompanying *Digital Discovery* manuscript.
The released materials include the closed-loop orchestration code, experimental workflow, electrodeposition candidate space, NIMO settings, EC-Lab method templates, and electrochemical data-analysis procedures.
The closed-loop orchestration code is included, whereas low-level hardware-control modules and apparatus-specific configuration files are not included in this repository.

## Study workflow
The autonomous workflow described in the manuscript consists of the following steps:

1. NIMS-OS/NIMO selects the next electrodeposition condition from the candidate space.
2. The deposition solution is prepared from stock solutions.
3. A fresh substrate is transferred to the deposition vessel.
4. Electrodeposition is conducted under galvanostatic control.
5. The electrode is washed and transferred to the evaluation vessel.
6. Chronopotentiometry (CP), potentiostatic electrochemical impedance spectroscopy (PEIS), and cyclic voltammetry (CV) are performed.
7. The HER overpotential and double-layer capacitance (`Cdl`) are calculated.
8. The candidate dataset and exploration history are updated for the subsequent cycle.

## Repository contents
| Path | Description |
|---|---|
| `main_nimo_script.py` | Main closed-loop orchestration script integrating experiment selection, experimental execution, data analysis, and dataset updates. |
| `experiment_execution.py` | Experimental workflow coordinating electrodeposition, robotic sample transfer, liquid handling, washing, and electrochemical evaluation. |
| `nimo_config.py` | Definition of the parameter space, objectives, exploration method, and cycle settings used with NIMO. |
| `analysis_execution.py` | Processing of EC-Lab data, calculation of the overpotential and `Cdl`, and generation of electrochemical plots. |
| `candidates.csv` | Discrete electrodeposition candidate space containing 2,052 conditions and the available experimental results. |
| `exploration_history.csv` | Chronological record of the 65 experiments, including the exploration method, electrodeposition conditions, and measured properties. |
| `deposition.mps` | EC-Lab method template used for electrodeposition. |
| `act.mps` | EC-Lab method template used for HER activity evaluation. |
| `CV.mps` | EC-Lab method template used for cyclic voltammetry measurements. |
| `requirements.txt` | Python package versions for the experimental environment. |

## Exploration strategy
The autonomous experimental campaign consisted of three sequential phases:

| Phase | Experimental cycles | Exploration method | Outputs used for selection |
|---|---|---|---|
| 1 | 1–4 | Random exploration (RE) | — |
| 2 | 5–42 | BLOX | Overpotential and Cdl |
| 3 | 43–65 | PHYSBO | Overpotential |

The initial random exploration phase is controlled by `random_exploration_threshold = 4` in `nimo_config.py`.
For the BLOX phase, the following settings are used:

```python
main_method = "BLOX"
objectives = ["Overpotential_V", "Cdl_mF"]
```

For the PHYSBO phase, these settings are manually changed to:

```python
main_method = "PHYSBO"
objectives = ["Overpotential_V"]
```

The variable `cycles_num` specifies the cycle limit for an individual execution of the main script, rather than the total number of experiments in the campaign.

## Requirements
The experimental software environment includes:

- Windows
- Python 3.14.3
- NIMS-OS 1.0.1
- PHYSBO 3.2.0
- scikit-learn 1.8.0
- BioLogic EC-Lab 11.62

The Python package versions are listed in `requirements.txt`. The listed packages can be installed using:

```bash
python -m pip install -r requirements.txt
```

The supplied EC-Lab method templates may require adjustment for a different potentiostat, channel configuration, electrode area, or measurement setup.
Installation of the listed Python packages alone does not enable operation of the physical platform, as the apparatus-specific hardware-control modules and configuration files are not included.

## Experimental data
The candidate space comprises 2,052 discrete electrodeposition conditions defined by Cu²⁺ concentration, deposition current density, and deposition time.
The experimental results for the 65 evaluated conditions are provided in `candidates.csv` and `exploration_history.csv`. Overpotential data are available for all 65 conditions, while Cdl data are available for 64 conditions.

## Analysis notes
`analysis_execution.py` reflects the file-naming convention, directory structure, electrochemical sequence, and analysis parameters of the experimental workflow. These settings should be reviewed before applying the script to another dataset.
The analysis script supports EC-Lab-exported `.mpt` or `.txt` data files associated with the corresponding `.mpr` files.
Raw electrochemical output files are not included in this repository.

## Citation
When using these files, please cite:
> A. Shibuya *et al.*, “Morphology engineering via autonomous exploration of electrodeposition conditions for high current density water electrolysis,” *Digital Discovery* (publication details to be added).
