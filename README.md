# Autonomous morphology engineering via electrodeposition for high current density water electrolysis

This repository contains the Python scripts used for the autonomous electrodeposition platform described in the accompanying Digital Discovery manuscript. The scripts coordinate machine-learning-guided condition selection, liquid handling, robotic sample transfer, electrochemical synthesis and evaluation, and automated data analysis. They were developed for the authors’ experimental setup; hardware addresses, robot coordinates, and other device-specific settings must be adapted before use with another platform.

## Workflow

Each autonomous cycle performs the following steps:

1. NIMS-OS/NIMO selects the next electrodeposition condition from `candidates.csv`.
2. The deposition solution is prepared from stock solutions.
3. A fresh substrate is transferred to the deposition vessel by the COBOTTA robot.
4. Electrodeposition is conducted under galvanostatic control.
5. The electrode is washed and transferred to the evaluation vessel.
6. Chronopotentiometry (CP) and potentiostatic electrochemical impedance spectroscopy (PEIS) are performed at a series of current densities, followed by cyclic voltammetry (CV).
7. The overpotential, double-layer capacitance (`Cdl`), and Tafel slope are calculated automatically.
8. The candidate dataset and experiment history are updated for the next cycle.

## Repository structure

| Path | Description |
|---|---|
| `main_nimo_script.py` | Main program coordinating condition selection, experiment execution, analysis, and dataset updates. |
| `nimo_config.py` | Parameter space, objective, exploration method, and cycle settings. |
| `experiment_execution.py` | Automated solution preparation, electrodeposition, washing, sample transfer, and electrochemical measurements. |
| `analysis_execution.py` | Processing of EC-Lab data and calculation of overpotential, Cdl, and Tafel slope. |
| `candidates.csv` | Candidate conditions and measured properties used by NIMS-OS/NIMO. |
| `exploration_history.csv` | Chronological record of completed experiments. |
| `config/robot_tasks.json` | Robot coordinates and motion sequences. |
| `settings2.yml` | Serial ports, valve assignments, tubing dimensions, and pump settings. |
| `cobotta_move_v2.py` | DENSO COBOTTA control through b-CAP. |
| `operation2.py`, `dp11.py`, `va21.py`, `vol.py` | Switching-valve and flow-control-pump operation. |
| `conduct_dep.py` | BioLogic EC-Lab control through the OLE COM interface. |
| `washing_control.py`, `digitalout_contec.py` | Pump control through CONTEC analog and digital outputs. |
| `deposition.mps`, `act.mps`, `CV.mps` | EC-Lab method templates used for synthesis and evaluation. |

The remaining CONTEC interface files provide vendor-driver bindings and diagnostic functions used by the hardware-control modules.

## Requirements

The complete workflow requires a Windows computer connected to the experimental hardware, including:

- DENSO COBOTTA with the b-CAP Python client
- BioLogic potentiostat with EC-Lab and its OLE COM server
- CONTEC analog/digital I/O hardware and drivers
- FLOM VA-21 switching valve and DP-11 flow-control pump
- NIMS-OS/NIMO

Python dependencies include `numpy`, `pandas`, `matplotlib`, `scipy`, `PyYAML`, `pyserial`, `comtypes`, and `nimsos`. The optional `galvanostat` package can be used to read `.mpr` files directly; otherwise, EC-Lab-exported `.mpt` or `.txt` files are read.

The vendor-supplied `pybcapclient` package is not included in this repository and must be installed separately or added to the Python path.

## Configuration

Before running the platform:

1. Define the exploration settings in `nimo_config.py` and confirm that `candidates.csv` represents the intended parameter space.
2. Set the liquid-handling configuration in `settings2.yml`.
3. Verify all robot coordinates and motion sequences in `config/robot_tasks.json`.
4. Confirm the robot IP address, serial ports, EC-Lab device/channel numbers, and CONTEC device settings in the corresponding control scripts.
5. Check that the supplied `.mps` files are compatible with the installed EC-Lab version and measurement configuration.

## Running the autonomous workflow

From the repository root, run:

```bash
python main_nimo_script.py
```

The script communicates directly with the robot, pumps, potentiostat, and I/O devices. Do not execute it on an unverified setup. Robot trajectories, liquid paths, electrical connections, emergency-stop behavior, and safe output states must be checked locally before autonomous operation.

## Output

Results are stored under:

```text
EXPOutput/<YYMMDD>/cycle_<N>/
```

Each cycle directory contains the experimental conditions, EC-Lab output files, analysis results, and generated plots. During execution, `candidates.csv` and `exploration_history.csv` are updated, while `proposals.csv` and `candidates_for_nimsos.csv` are generated as working files.

## Citation

When using this code, please cite:

> A. Shibuya *et al.*, “Autonomous morphology engineering via electrodeposition for high current density water electrolysis,” *Digital Discovery* (publication details to be added).
