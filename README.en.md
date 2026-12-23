<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/logo/srim_studio_mark_dark.svg">
    <img src="docs/logo/srim_studio_mark.svg" alt="SRIM Studio logo" width="128">
  </picture>
</p>

# SRIM Studio (srim-studio)

[日本語](README.md) | English

A Windows app that **runs TRIM.exe from SRIM-2013 in parallel, merges the outputs, and works out dpa and implanted-ion concentration**.

See what it can do on the [SRIM Studio website](https://taichi-miya.github.io/srim-studio/en/).

> SRIM Studio is an **unofficial** front end for SRIM-2013. It is not affiliated with SRIM or J. F. Ziegler and has not been endorsed by them. SRIM itself is not included; the app uses your own copy of SRIM-2013.

- One calculation (for example, 3 MeV Si → SiO₂ with 30,000 ions) is split into several TRIM runs with different random seeds. They run at the same time, and their results are merged into one.
- The merged output in `merged/` has the same layout as SRIM output (header lines and columns), so your existing plotting scripts can read it as it is.
- Before the main run, the app makes a short estimate with a few ions. You can see how long the run will take and check in a figure how deep the ions stop.
- From a result you get depth profiles of dpa and implanted-ion concentration for your fluence Φ, averages over depth regions, estimates for nanoindentation and micropillar tests, and an irradiation plan (beam current → irradiation time).
- The result folder also contains English text for the methods section of a paper (`methods.txt`) and a list of sources for the values you used (`references.txt` and `references.bib`).
- For first-time users, there is a tutorial that takes you through one calculation on the real screens, with badges and a certificate.
- The app is available in Japanese, English, Korean and Simplified Chinese. The Korean and Chinese texts are still being checked by native speakers.

> **To learn SRIM itself**: Part II of the web textbook [Radiation Damage Basics](https://taichi-miya.github.io/radiation-damage-basics/) (in Japanese) is a [SRIM/TRIM manual](https://taichi-miya.github.io/radiation-damage-basics/srim/00-install/) (in Japanese). It covers installation, choosing the inputs and the calculation mode, and calculating dpa.

![The estimate window](docs/images/en/estimate.png)

## Requirements

- Windows 10 or 11. The app does not run on any other operating system. On a Mac, you can use it in a virtual machine running Windows 11 on Arm. This was tested on Windows 11 on Arm, but not yet on a real Mac: [Using SRIM Studio on a Mac](docs/mac.md) (in Japanese).
  - The app has been checked mainly on Japanese Windows. It has not been tested on Korean or Chinese Windows.
- Python 3.11 or later
- Git for Windows (needed to install directly from GitHub)
- SRIM-2013, from <http://www.srim.org/>. Unpack it **together with its `SRIM-Setup` folder**.
  - You **do not need to run** the SRIM installer (`_SRIM-Setup (Right-Click).bat`, which needs administrator rights).
    SRIM Studio takes only the VB5 runtime out of `MSVBvm50.exe` in SRIM-Setup (signed by Microsoft) and puts it next to its own working copy of TRIM. It does not change your PC settings or the registry.
  - Files needed: `TRIM.exe`; everything in `Data/`, including `Data/ATOMDATA`; and `MSVBvm50.exe`, `ComDlg32.ocx`, `ComCtl32.ocx`, `MSFlxGrd.ocx`, `TabCtl32.ocx` and `RichTx32.ocx` in `SRIM-Setup/`.

## Installation

1. **Install Python 3.11 or later**: use the installer from <https://www.python.org/downloads/> (tick "Add python.exe to PATH"), or run `winget install Python.Python.3.13` in PowerShell.
2. **Install Git for Windows**: from <https://git-scm.com/download/win>, or run `winget install Git.Git`.
3. **Install pipx** (recommended; it installs the app in its own environment):

   ```powershell
   python -m pip install --user pipx
   python -m pipx ensurepath
   ```

   Then close PowerShell and open it again. If `python` is not found, use `py` instead.
4. **Install SRIM Studio**:

   ```powershell
   pipx install git+https://github.com/taichi-miya/srim-studio
   # without pipx
   pip install git+https://github.com/taichi-miya/srim-studio
   ```

### Updating

```powershell
pipx upgrade srim-studio
# without pipx
pip install --upgrade git+https://github.com/taichi-miya/srim-studio
```

If the version number has not changed and the app is not updated, reinstall it with `pipx reinstall srim-studio` (with pip, add `--force-reinstall`). Your settings, work and results are kept. Since version 0.1.3, the Excel export needs openpyxl. If you updated with pip and `--no-deps`, install again without that option.

## Starting the app and first-time setup

```powershell
srim-studio            # open the app
srim-studio check      # check the SRIM location and the work folder (no window)
```

If the SRIM location is not set, the Settings tab opens the first time you start the app.

### Import SRIM (recommended)

"Import SRIM" in Settings copies your SRIM folder or SRIM `.zip` to `%LOCALAPPDATA%\SRIMStudio\SRIM-2013`, a location used only by this PC. The app then no longer depends on OneDrive syncing, or on the original folder being moved or changed.

- When you open Settings, the app looks in the usual places (Documents, Documents in OneDrive, Downloads, Desktop, `C:\SRIM*` and `C:\Program Files*\SRIM*`) and lists usable SRIM folders and `.zip` files whose names start with `SRIM`. Press "Import", or choose one yourself with "Choose a folder to import…" or "Choose a zip to import…". Progress and the outcome are shown there.
- The original folder or zip is only read, never changed. The app first copies it to a temporary folder, checks the contents (`TRIM.exe`, `Data/ATOMDATA` and the whole of `SRIM-Setup`), and then replaces the previous import. If anything fails, you can go on using the previous SRIM.
- The official SRIM packages (such as `SRIM-2013-Std.exe`) are self-extracting files and cannot be imported directly. Run the file once to unpack it, then choose the unpacked folder.
- After the import, "SRIM location" points to the new copy. If the SRIM location is empty, the app also uses the imported SRIM when there is one. You cannot import during an estimate or a calculation.
- SRIM itself is not included with SRIM Studio (the right to redistribute it belongs to the authors of SRIM).

| Setting | Default | Description |
|---|---|---|
| SRIM location | The imported SRIM (none if there is no import) | The folder that contains `TRIM.exe`. It may be inside OneDrive or have a Japanese name, because it is only read as the source of the copy. |
| Work folder | `%LOCALAPPDATA%\SRIMStudio\work` | Where the app makes its own copies for running TRIM (`w01`, `w02`, …). Keep it **outside OneDrive**, on a path that this PC's character encoding (ANSI) can represent. |
| Output folder | `%USERPROFILE%\SRIMStudio\results` | Where the result folders are created. |

Settings are saved in `%LOCALAPPDATA%\SRIMStudio\config.json`. If the environment variable `SRIM_STUDIO_SRIM_DIR` is set, it takes priority as the SRIM location.

## Layout of the window

| Place | Contents |
|---|---|
| Top left | Switch between **Setup / Analysis** (`Ctrl+1` / `Ctrl+2`) |
| Tabs at the top | Sequences (ordered lists of batches) in Setup, and open results in Analysis. Settings also opens as a tab (⚙ at the top right, or `Ctrl+,`). "Commands" at the top right (`Ctrl+K`) lets you find any action by name and run it |
| Left | **Run history**. Each row is one run; open it to see its batches. In Analysis, click a batch to open its result in a tab. Point at a row and press "Duplicate" to make a new sequence with the same conditions (during a run, the button is "Stop"). `Ctrl+B` hides or shows this pane |
| Top centre | The steps of Setup (1 Material → 2 Beam → 3 Calculation → 4 Sequence), a diagram of the current batch, and the items for the current step. Click a step to go back to it (you do not have to follow the order) |
| Centre | Where you edit the current step. The main buttons are at the right of the bar at the bottom; only the one to press next is dark |
| Right | Values of the selected item, and candidates from the literature (show or hide it with the button at the top right or `Ctrl+I`) |
| Bottom | Status bar: what you are doing, progress from estimate to queue to run, time remaining and finish time, and "Cancel" |

Terms: a **batch** is material × beam × calculation settings (plus the number of parallel runs), the unit for one SRIM calculation. A **sequence** is a list of batches in order. A **run** is one batch, or one "Run all" of a sequence (one row in the run history).

## How to use it

### Setup 1: Material

![Material](docs/images/en/material.png)

- Create a material with "New material" and enter its composition as a chemical formula (for example `Al2O3`) or under "Elements". Under "Elements", you pick the elements from the periodic table and enter the atomic ratio, wt%, at% or vol%. wt% is converted to atomic ratio with the atomic masses. vol% is entered for each phase (an element or a compound). It is converted to atomic ratio with the density of the pure substance (the recommended literature value, or your own value if there is none) and the formula mass, and the layer density follows the rule of mixtures without pores. The atomic ratio is what is saved in every case.
- **Material library**: "Library" in the right pane holds 86 ready-made materials with their sources (oxides, carbides, steels, W alloys, fusion materials and more). Search by name, formula or element symbol, and press "Use" to put the composition, density and E_d into the selected layer together with their sources. To keep a material you often use, press "Save to My materials"; you will find it under "My materials". A value without a source, such as a density, is shown as "Input required", and you need to enter it yourself.
- **Candidates**: click a field such as density, E_d, lattice or surface, and the right pane changes to "Candidates", a list of literature values for it (with a recommendation grade from S to F, the source and the number of citations). Click one to use it (`Ctrl+Z` undoes it). From "Papers that used SRIM for the same composition", you can enter the E_d values and density of a paper in one go.
- For a multilayer target, use "Add layer". You can also drag a single-layer material from the items at the top onto an empty layer in the cross-section.
- Go on with "Next: Beam" at the bottom (`Ctrl+Enter`).

### Setup 2: Beam

- Type something like `Si 3 MeV 2+` in the name field to fill in the ion, energy and charge state. You can also edit each of them separately: ion (also from "Periodic table"), energy (eV, keV, MeV or GeV), incident angle, charge state, and mass (click it to see literature candidates on the right).
- The **number of ions** is also set here. It goes into the batches you create next, and you can change it for each batch in 3 Calculation.
- Select one or more beams under "Beams to use", then press "Next: Calculation" (`Ctrl+Enter`) to create a batch for every combination of selected material and beam.
- **Energy degrader**: turn on the switch next to the name to add an energy-degrader wheel (open slots, foils and shields) to the beam. You can define it freely by slots or by fractions, and there is a preset for the 18-hole wheel of the Kasada lab. TRIM runs once for each type, and the results are combined with the slot fractions as weights (see "Degrader" below).

### Setup 3: Calculation

![Calculation](docs/images/en/calc.png)

Work down the numbered steps. The number of the step to set next is blue.

1. **① Number of ions and calculation mode**: the number of ions, and K-P quick or Full cascade (see "Calculation mode" below). Other modes such as surface sputtering, the output files and the seed are under "Details" (`Ctrl+I`).
2. **② Parallel runs**: how many TRIM runs go at the same time. The default is **"Auto (recommended for this PC)"**, which uses the speed measured on this PC to choose the number that finishes this batch soonest. Move the slider, type a number or press `[` or `]` to switch to manual; exactly that number is then used. The diagram of the split on the right (below, in a narrow window) changes with the number. If the speed has not been measured yet, you see "Set by the estimate in ③".
3. **③ Estimate**: "Estimate" (`Ctrl+E`) makes short runs with a few ions to measure the seconds per ion, the speed for each number of parallel runs, and the depth where the ions stop. Progress is shown in a window in the centre, where you can also press "Cancel" (the figure at the top of this page). When it ends, you see the duration, the finish time and "Go to ④ Run". Measurements are saved and are not repeated for the same conditions. The ion tracks in the estimate show whether ions pass right through the target.
4. **④ Run**: "Run (parallel runs N)" (`Ctrl+Enter`) runs this batch only. If it has not been estimated, it is estimated first. During the run you see the progress, time remaining and finish time; to stop it, use "Cancel" at the very bottom of the window. Each run stays as one row in the history on the left.

To run several batches one after another, add them to 4 Sequence with "Add to sequence" at the bottom. A finished batch offers "Open result", "Duplicate as new" and "Estimate irradiation time" (which opens the irradiation plan for that result).

### Setup 4: Sequence

![Sequence](docs/images/en/sequence.png)

1. **① Arrange**: the batches in this tab, in order from the top. Reorder them with ↑↓ on a row or `Alt+↑` / `Alt+↓`, and group them with `Ctrl+G`. For each group, choose "Continue on failure" or "Stop the rest on failure".
2. **② Estimate**: estimates all batches that have no estimate yet ("Estimate N batches" at the bottom).
3. **③ Run all**: "Run all (N batches)" (`Ctrl+R`) runs the batches one at a time from the top (within a batch, the parallel runs go at the same time). The total, duration, start and finish time are shown. If another run is in progress, this one waits in the queue after it.

Rename a tab with "Rename" (`F2`). To make a new sequence, press + in the tabs at the top, or `Ctrl+N` when you are in 3 Calculation, Analysis or the history.

### Analysis

![Analysis](docs/images/en/analysis.png)

Switch to "Analysis" at the top left and click a batch in the history to open its result in a tab. Hold `Ctrl` or `Shift` while clicking to add results and overlay them. You can also open existing SRIM output folders (those with `VACANCY.txt` and `RANGE.txt`) with "Load results from a folder"; they appear under "Imported results" in the history.

Enter the fluence Φ [ions/cm²] to see the dpa and implanted-ion plots, averages over the depth regions, the PIE estimates and the irradiation plan (see [Analysis and irradiation planning](#analysis-and-irradiation-planning)). "Export" at the top centre writes the result in the format chosen in the menu next to it. A save window opens, where you choose the place and the name (formats are in the table below). You can export even when Φ is empty. "Duplicate as new" in the right pane (`Ctrl+D`) makes a new batch in Setup with the same conditions.

### Keys

| Key | Action |
|---|---|
| `Ctrl+K` | Command palette (find any action by name and run it) |
| `Ctrl+1` / `Ctrl+2` | Setup / Analysis |
| `Alt+1` … `Alt+4` | Setup steps 1 Material … 4 Sequence |
| `Ctrl+Enter` | Next step (Material → Beam → Calculation). In 3 Calculation, runs the selected batch |
| `Ctrl+E` | Estimate (the selected batches in 3 Calculation, the batches not yet run in 4 Sequence) |
| `Ctrl+R` | Run all batches in the sequence |
| `[` / `]` | One fewer / one more parallel run (4 at a time with `Shift`; 3 Calculation) |
| `Alt+↑` / `Alt+↓` | Move the selected batch up / down (4 Sequence) |
| `Ctrl+G` | Group the selected batches (4 Sequence) |
| `Ctrl+N` | New material, beam or batch, depending on the step. In 3 Calculation, Analysis and the history, a new sequence |
| `Ctrl+D` | Duplicate the selected item (for a result, a new batch with the same conditions) |
| `Ctrl+Tab` / `Ctrl+Shift+Tab` | Next / previous tab |
| `Ctrl+W` | Close the tab |
| `Ctrl+,` | Settings |
| `Ctrl+I` | Show / hide the right pane |
| `Ctrl+B` | Hide / show the history on the left |
| `Ctrl+F` | Search the items at the top (in Analysis, the history) |
| `F2` | Rename |
| `Ctrl+Z` / `Ctrl+Y` | Undo / redo |
| `Delete` | Delete (can be undone) |

- In Settings you can change the appearance (match the system, light or dark), the colour scheme and the motion (full or reduced). `Ctrl+K` → "Switch theme" also changes between light and dark.
- **Language**: you choose it the first time the app opens. (If the PC still has settings from version 0.1.5 or earlier, the app opens in Japanese without asking.) To change it later, choose a language under "言語 / Language" in Settings (`Ctrl+K` → "Language / 言語" also takes you there), then press the button beside it to restart the app. You cannot restart during an estimate or a calculation, or while you are practising in the tutorial. The `methods.txt` file for papers is written in English whichever language you use. A material added from the material library is written with its English name if you have not changed the name. Names you changed or gave yourself are written exactly as they are. Sources you typed in yourself are not translated either. However, in the E_d sentence, a source that contains Japanese or Chinese characters has its non-ASCII characters replaced with `_`, or is replaced with `a user-specified source`. Correct it before you use the text in a paper; `ed_sources.txt` has the source as you typed it.
- To run many calculations without the window, use `Ctrl+K` → "Export the selected calculations as a batch" to save them as JSON, then run `srim-studio run batch.json` (add `--estimate-only` for an estimate only). An existing `TRIM.IN` can be loaded with `Ctrl+K` → "Import TRIM.IN".
- The output of `srim-studio check` and `srim-studio run` is in the same language as the app. If you write Korean or Chinese output to a file on Japanese Windows, characters missing from the Japanese encoding become `\uXXXX`. To keep the characters, run these two lines first (the second is for Windows PowerShell 5.1):

  ```powershell
  $env:PYTHONIOENCODING = "utf-8"
  [Console]::OutputEncoding = [Text.Encoding]::UTF8
  srim-studio check > check.txt
  ```

### Calculation mode

TRIM.IN sets the mode with a number on line 4 (the TRIM header reads "1=No;2=Full;3=Sputt;4-5=Ions;6-7=Neutrons"). In the app you choose it by name. Step ① of 3 Calculation shows only K-P quick and Full cascade; the others are under "Details".

| Number | Name in the app | Description |
|---|---|---|
| 1 | K-P quick (simple damage calculation, fast) | Estimates the number of vacancies with the Kinchin–Pease formula. For comparing dpa and planning fluence. Can be split and run in parallel |
| 2 | Full cascade (follows every recoil, slow) | Follows the collisions of recoils to the end. For detailed distributions of vacancies and replacement collisions. Can be split and run in parallel |
| 3 | Surface sputtering (collisions per atomic layer) | Records collisions for each atomic layer at the surface. For sputtering yields |
| 4, 5 | Use the incident conditions in TRIM.DAT | Needs a TRIM.DAT file with the starting conditions of each ion. The app cannot create this file, so these modes cannot be selected |
| 6, 7 | Start from recoils made by neutrons or similar | Needs an input file of recoils. These cannot be selected either (a calculation loaded from TRIM.IN keeps its number) |

### What is in a result folder

`<output folder>/YYYYMMDD_<calculation name>/`

| File | Contents |
|---|---|
| `merged/` | The merged SRIM output (`VACANCY.txt`, `RANGE.txt`, `IONIZ.txt` and so on). Same layout as SRIM; numbers are in ordinary exponent notation such as `3.0993E-03` |
| `chunks/c001/`… | The output of each TRIM run and its `TRIM.IN` (with the seed, so you can reproduce the run exactly) |
| `profile.csv`, `profile.png` | Vacancies and ion distribution against depth |
| `recipe.json` | All inputs, the number of ions and seed of each chunk, and the versions |
| `methods.txt` | English text for the methods section of a paper (written when the calculation finishes) |
| `references.txt`, `references.bib` | SRIM and the sources of the values used (E_d, density, binding energies), also as BibTeX. "Export references" in Analysis writes them again with the basis for the region rules added |
| `ed_sources.txt` | The E_d values used and their sources |

#### Formats of "Export" (`<name>` is the name you choose in the save window)

| Format | Files written |
|---|---|
| Excel + images (PNG) (default) | `<name>.xlsx` and the two PNG files described below |
| Excel | `<name>.xlsx` with four sheets: 1 merged data (the SRIM tables, not rounded); 2 dpa calculation (blue cells are inputs; the formulas are live, so you can work back from a target dpa to the irradiation time); 3 references (English text for a paper and the list of references); 4 regions and PIE (average for each region, indentation depth limits, micropillars, irradiation plan and rules) |
| CSV (raw data) | One file for each merged table, such as `<name>_VACANCY.csv` and `<name>_RANGE.csv` (line 1 has the column names, line 2 the units; values are not rounded) |
| PNG, JPEG, TIF | `<name>_paper.*` for papers (3.5 in, 9 pt) and `<name>_slide.*` for slides (6.4 × 4.8 in, 20 pt), at 300 dpi, black only and without a title. The caption is in `<name>_caption.txt`. With Φ, the plots show dpa and implanted ions; without it, vacancies and ion distribution |

- A summary of the batch, `summary_YYYYMMDD_HHMM.csv`, is also written directly in the output folder. When you compare two or more results, "Export plot and table" writes to `compare_YYYYMMDD_HHMM/` directly in the output folder.
- A result with a degrader is divided into `combined/` (the combined result, used in Analysis), `type_*/` (one for each type), `degrader.json` and `degrader_summary.csv`.

## Analysis and irradiation planning

- **dpa** (from the vacancies in VACANCY.txt)

  dpa(z) = vacancies [vac/(Å·ion)] × 10⁸ [Å/cm] × Φ [ions/cm²] ÷ n_atoms [atoms/cm³]

  n_atoms is the atomic number density from the density and composition. Which vacancy columns are used depends on the calculation mode:
  - K-P quick: the sum of "VACANCIES by IONS" and "VACANCIES by RECOILS".
  - Full cascade: the sum of the vacancy columns of the elements (Si, O and so on). Column 2, Knock-Ons (the number of primary knock-on atoms), is not included.

  The Analysis screen recalculates from `merged/VACANCY.txt` every time you open it. Development versions before 2026-12-11 added the Knock-Ons column for Full cascade, so the vacancies and dpa in the profile.csv, profile.png and summary files written by those versions are still about 45% too small (K-P quick is not affected).
- **Implanted-ion concentration**

  c(z) [atoms/cm³] = ion distribution in RANGE [(atoms/cm³)/(atoms/cm²)] × Φ, and at.% = c ÷ n_atoms × 100 (relative to the host atoms)
- **Depth regions**: bars below the plot mark the whole damaged layer, the plateau, the peak, custom ranges, the indentation plastic zone and the micropillar, and the app gives the mean dpa and mean concentration of each. Drag the ends of a bar to move them. The plateau and the peak are found automatically and can be adjusted by hand. The region marked ● is the one used for "Mean dpa".
- **Estimates for post-irradiation examination (PIE)**:
  - Nanoindentation: with t as the depth of the damaged layer, two lines in the plot show the indentation depth limit. The solid line is h ≤ t/5 (taking the plastic zone as 5 times the indentation depth; Kiener 2012, Kareer 2018). The dashed line is the stricter limit, h ≤ t/8.4 (converted in SRIM Studio from the plastic zone R = 3a of Geng 2024). The conservative limit t/10 (the 10% rule) is given only as a number. The mean dpa in the plastic zone is also given.
  - Micropillar: the height that fits within the damaged layer, and the diameter that follows from the aspect ratio.
- **Rules and provisional defaults**: how the edge of the damaged layer is set, k, the aspect ratio, how the plateau and peak are found and so on can be changed in the right pane of Analysis, under "Region rules", "Nanoindentation" and "Micropillar", and are shown with their sources. Values for which we found no basis in the literature, set as conventions of this tool, are marked "Provisional default". If your lab has its own rule or you have a literature value, change the value and enter its source in the field beside it (the "Provisional default" mark then disappears). The default values are listed in `srim_studio/core/data/analysis_rules.json`, and their sources under `analysis.ruledata` in `srim_studio/i18n/locales/en/analysis.json`.
- **Calculation flow**: a section below the plot shows, with values and units, how beam current leads to particle flux and fluence Φ, and how vacancies lead to dpa. "How is this calculated?" also opens it.
- **Irradiation planning**: "Irradiation plan" is at the top of the right pane. The default is "From target dpa": choose the target dpa and the depth region whose mean should reach it (the region is marked in the plot). You can also choose "From fluence" or "From time". From the beam current I, charge state q (the beam's charge state by default), irradiated area A and the target, the app gives the fluence Φ you need, the particle flux φ = I/(q·e·A), the irradiation time, the dpa rate, and the beam power density P = E·φ. By default, the power density is not compared with any limit; it is compared only if you enter your lab's rule under "Beam power density guideline" in Settings. With a degrader, the time is longer because the beam reaches the sample for only part of the time (5/6 for the Kasada lab wheel).

## Degrader

- Add one with the switch in 2 Beam; it is saved as an item you can use again. There are three types: **open** (the beam passes through), **foil** (material and thickness are required) and **shield** (stops the beam). Define the wheel by the total number of slots and their order (click the ring to place them), or by the fraction of each type.
- For each type except shields, one TRIM job is run (a foil is a layer in front of the sample). Only the part inside the sample is taken out, and depths are measured from the sample surface. The combined result is an average weighted by the fractions of the slots other than shields. A small job with the foil alone also gives the transmitted and backscattered fractions and the mean energy after the foil.
- A batch with a degrader is not estimated; start it with "Run the degrader calculation" in 3 Calculation. In Analysis, open the combined result to see the contribution of each type (dpa and concentration) and a table of losses and transmission.
- The physical assumptions and details are in `docs/design/degrader.md` (in Japanese).

## Tutorial and certification

For first-time users, a tutorial takes you through one calculation, Si ions into SiC, on the real screens (an opening and 4 chapters, about 53 minutes; you can pause and resume by chapter).

- **How to take it**: the first time you start the app, it asks once: "Take the tutorial", "Later" or "No thanks" (after the guide to importing SRIM, if that is shown first). You can also start it later from the badge button at the top right (left of ⚙), "Tutorial and certification" in Settings, or `Ctrl+K` → "Tutorial". You can use every calculation and analysis feature without taking it.
- **Contents**: the opening shows the whole picture (material > beam > calculation > analysis), and the chapters follow the real procedure. Chapter 1, Material setup: library, density and recommendation grades, thickness, E_d and binding energies. Chapter 2, Beam setup: name field, periodic table, charge state and degrader. Chapter 3, Calculation: calculation mode, number of ions, correcting the thickness after an estimate, the number of parallel runs for this PC, and the main run (needs SRIM). Chapter 4, Analysing results: overlaying your result on example A, dpa, irradiation plan, nanoindentation, degrader results and references.
- **Callouts**: the heading says what to do, the text says why, and the □ items below are the conditions for finishing the step. "Next" is enabled when every □ is done; the tutorial never moves on by itself. Terms are explained where they first appear, and references are footnotes marked * (click a DOI to open it in your browser). Formulas are under "Read more".
- **Quiz**: 13 questions (2, 2, 3 and 6 in the four chapters). You are told before a quiz starts. Once you answer, the options are locked: a correct answer turns green, a wrong one turns red, and the correct option gets a green frame. Questions you got wrong come back at the end of the set with the options in a different order. Numbers can be typed as 1, 0.34, 9.6e22, 9.6×10^22 or in full-width characters. The answers in chapter 4 are the values of the bundled example A.
- **Examples**: results calculated once with the real SRIM-2013 and bundled with the app (3 MeV Si → SiC 2 µm, K-P with 10,000 ions and Full cascade with 1,000 ions; and He 3 MeV + the Kasada lab 18-hole wheel → F82H). The main run in chapter 3 is split to suit your PC, so your result will be almost the same as example A (within statistical scatter), and you overlay the two in chapter 4 to check. Without SRIM, you can take chapters 1, 2 and 4 (chapter 4 with example A).
- **Practice workspace**: the tutorial runs in a separate workspace in `%LOCALAPPDATA%\SRIMStudio\tutorial\` and does not touch your own work (workspace.json) or your result folders. "Leave practice" at the top right takes you back to your own work.
- **Badges and certification**: each chapter has a badge of its own shape (crystal, ion, split and graph), and the ring around it fills as you go through the chapter. With all four you get the "SRIM Studio certification" and can export a certificate (PNG; name and affiliation are optional). If you use "Do this step for me", the badge is not awarded until you do that step yourself.
- **Your record stays on this PC**: it is kept in `%LOCALAPPDATA%\SRIMStudio\tutorial.json` and is not sent anywhere.

Differences between the design and the app are described in `docs/design/tutorial.md` (in Japanese).

## Tips while you wait

- During an estimate and during ④ Run in 3 Calculation, the app can show short cards about radiation damage (heading, text and source), one at a time. They move on automatically and stop while you point at them.
- No cards are included (with no cards, nothing is shown; the card in the figure at the top is a sample for testing). To add some, paste text in the required format ("## Heading", the body, then "Source: …") under "Tips" in Settings. Imported cards stay on this PC (`%LOCALAPPDATA%\SRIMStudio\tips.json`). During the tutorial, three bundled cards are shown if you have none.
- The format is described in `docs/design/tips.md` (in Japanese).

## How the parallel calculation works, and how to describe it in a paper

- One calculation is divided into k chunks, and TRIM runs each one independently with a different random seed (1 to 99999, no repeats).
- Depth profiles (VACANCY, RANGE, IONIZ, PHONON, E2RECOIL, NOVAC and so on) are values per ion, so they are averaged with the numbers of ions as weights. The projected range and straggling are combined from the first and second moments of each chunk. Event files such as COLLISON are joined with the ion numbers shifted.
- A single run and the same number of ions split into 16 agree within statistical error (checked on the development PC: for SiO₂ and 10,000 ions, total vacancies differed by 0.07% and every bin was within 3σ).
- **Number of parallel runs**: TRIM redraws its window for every ion, and all TRIM processes compete for a drawing lock shared by the whole Windows session. Unless drawing is stopped, running too many at once therefore makes the whole calculation slower (about 2 runs are fastest for K-P quick and about 8 for Full cascade). During an estimate, SRIM Studio measures the total throughput while increasing the number of runs (1, 2, 3, 4, 6, 8, 12 and 16 when drawing is not stopped; when it is stopped, three levels: 1, half the physical cores, and all physical cores). From this, "Auto" chooses the number with the shortest duration for this batch (its number of ions and mode). A manual number is used as it is. "Upper limit for parallel runs" in Settings is the most that Auto picks and the most an estimate tries.

### Stop drawing (faster): a setting, on by default

- **What it does**: only in the memory of the TRIM.exe processes that SRIM Studio starts, it replaces the first 8 bytes of three window-drawing calls (`NtGdiRectangle`, `NtUserInvalidateRect` and `NtGdiPolyPatBlt` in the 32-bit `win32u.dll`) so that they do nothing and report success. No file on disk is changed, neither TRIM.exe nor any DLL. The change applies to that process only and does not affect other processes.
- **Safety checks**: before the change, the app compares the code in memory with `C:\Windows\SysWOW64\win32u.dll` on disk and makes no change if they differ. In addition, once for each combination of PC, TRIM.exe and win32u.dll (about 10 seconds), it runs K-P with the same random seed with and without the change and checks that seven outputs (RANGE, VACANCY, IONIZ, PHONON, E2RECOIL, NOVAC and LATERAL) are byte-for-byte identical. If they are not, or if the change cannot be made, the feature is not used and the calculation runs at normal speed (a one-line notice is shown). If a Windows update changes win32u.dll, the check is repeated.
- **Speed** (development PC with 16 physical cores, K-P, SiO₂, Si 3 MeV, median of 3 runs on 2026-12-11): with drawing on, total throughput levels off at about 1.5 times that of a single run (about 60–70 ions/s), however many runs you add. With drawing stopped, a single run already reaches about 100 ions/s. With 16 runs at once, a complete run through the app (including splitting, start-up and merging) took 13.2 s for 10,000 ions (7.4 times as fast as a single run with drawing stopped), 38.8 s for 40,000 ions (9.9 times) and 16.0 s for 800 Full cascade ions (11 times). In a test with TRIM.exe alone, 16 runs reached about 985 ions/s. The speed does not grow in proportion to the number of cores: 16 runs give roughly 6 to 9 times one run (the smaller the chunks, the larger the share of the fixed time for start-up and merging).
- **Side effects**: the progress display in the TRIM window no longer updates (this does no harm because the window is not visible; see [Running in the background](#running-in-the-background-no-trim-windows)). Because the app changes the memory of another process, antivirus software may react (Microsoft Defender on the development PC did not).
- **To turn it off**: switch off "Stop drawing (faster)" in Settings (on the command line, `srim-studio run batch.json --draw` turns it off for that run only). Whether it was used, and the result of the check, are recorded under `no_draw` in `recipe.json` in the result folder. The calculation itself is the same, so `methods.txt` does not change. If you mention it in a paper, it is safest to add a sentence such as "The runs were executed in parallel with window-drawing calls disabled, and the outputs were confirmed to be byte-for-byte identical to those obtained without disabling them".

### Running in the background (no TRIM windows)

- All TRIM processes start on an **invisible desktop** (Windows `CreateDesktop`), one for each running copy of the app. No TRIM window or taskbar button appears, so your work is not interrupted. The calculation is the same (with the same seed, the output was confirmed to be byte-for-byte identical to that of a normal, minimised start).
- If TRIM shows an error dialog (for example "Run-time error '62'"), nobody can close it. SRIM Studio therefore checks once a second, reads the message, stops that TRIM and reports the chunk as failed with "TRIM reported an error: …" (the cause is usually the input, so it does not try again with another seed).
- Where an invisible desktop cannot be created, TRIM runs in minimised windows instead.

### Describing the calculation in a paper

The first paragraph of `methods.txt` in the result folder contains text like this (the numbers and sources depend on the calculation):

> 30000 ions were simulated as 4 independent SRIM-2013 runs with different random seeds, and the per-ion depth profiles were averaged with ion-number weights (SRIM Studio 0.1.0). Displacement energies of 37 eV (Si) and 50 eV (O) were taken from Konobeyev 2017 Table 4 for Si and Zinkle & Kinoshita 1997 Table 3 (Al2O3) for O.

If you chose the density or binding energies from candidates with sources, those sources follow. The second paragraph is one sentence saying that the list of sources is in `references.txt` (BibTeX in `references.bib`). You can copy the first paragraph from "One-sentence methods text" in the right pane of Analysis.

## Choosing the displacement energy E_d, and its sources

- The candidates are Konobeyev et al. (2017) Table 4 (values for 81 elements), Zinkle & Kinoshita (1997) Table 3 (values for each element in compounds), other literature values (from calculations and experiments), and values from papers that used SRIM for the same composition.
- **The default is "Prefer element values"**: each element gets its elemental value. For an element without one (such as O), the app uses a value from a similar compound (for example, for O in SiO₂, the Zinkle & Kinoshita value in Al₂O₃) and shows the reason. Compound values are also listed as candidates, and choosing one replaces the value (`Ctrl+Z` undoes it). You can switch to "Prefer material values" under "Default E_d" in Settings. For materials from the library, if there is a published SRIM setup with a matching composition, its values are used first (`docs/material_library.md`, in Japanese).
- Each candidate shows its source (authors, year and table), how it was obtained (experimental, calculated or evaluated), its recommendation grade and its number of citations. The citation numbers were taken from OpenAlex at release and are bundled with the app (`srim_studio/core/ed/data/citations.json`; hover over the tag to see "OpenAlex, as of" and the date), so they are shown without a network connection. Only if you want newer numbers, use `Ctrl+K` → "Update E_d citations": the app sends only the DOIs to OpenAlex and uses the new numbers instead of the bundled ones. The app makes no other external connection.
- Values you type in yourself are described as "set by the user" in methods.txt. Check the source before you use them in a paper.

## Common problems

| Message or symptom | Cause and what to do |
|---|---|
| `pipx install` says "git not found" | Install Git for Windows and open PowerShell again. |
| "The work folder path contains characters this PC's character encoding (ANSI) cannot represent" | TRIM (VB5) can only handle ANSI paths. Choose a work folder without those characters. On Japanese Windows, Japanese folder names are fine. The SRIM location and the output folder have no such limit. |
| "The work folder is inside OneDrive" | Syncing can stop TRIM. Use a folder outside OneDrive (such as the default `%LOCALAPPDATA%\SRIMStudio\work`). SRIM itself may be inside OneDrive. |
| "The SRIM-2013 distribution files (SRIM-Setup folder) were not found" | Unpack SRIM again together with its `SRIM-Setup` folder. `MSVBvm50.exe` and the five `.ocx` files are needed. |
| "MSVBvm50.exe in SRIM-Setup is not used because it has no valid Microsoft signature" | The file is damaged or has been replaced. Get SRIM again from its official site. |
| Runs are slow, or running more at once does not make them faster | This is how TRIM behaves; see **Number of parallel runs** above. Leaving "Parallel runs" on Auto is the safe choice. A manual number above the number of physical cores does not make it faster. |
| "TRIM reported an error: …" | TRIM showed an error dialog out of sight, so it was stopped. Use the message (a VB run-time error, for example) as a clue and check the input (layer thickness, elements, energy). |
| "This format cannot be imported" | You chose something that is neither a folder nor a `.zip` when importing SRIM (such as a self-extracting `.exe`). Unpack it first and choose the folder that contains `TRIM.exe`. |
| You forced the app to close | The TRIM.exe processes it started stop with it (Windows job object). Chunks that had already finished remain in `chunks/`. |

## Licence

- SRIM Studio is released under the MIT licence (`LICENSE`, Copyright (c) 2026 Taichi Miyagishi).
- SRIM itself (TRIM.exe and Data) and the Microsoft runtime are not included. For the terms of use of SRIM, follow the information from its distributor.
- The licences of the bundled fonts (IBM Plex, SIL OFL 1.1) and the libraries used (PySide6 is LGPL-3.0, and others) are listed in `NOTICE`.

## Development

```powershell
python -m venv .venv
.venv\Scripts\pip install -e .[dev]
.venv\Scripts\python -m pytest -m "not srim"          # tests that do not use TRIM
$env:SRIM_STUDIO_SRIM_DIR = "<SRIM folder>"
.venv\Scripts\python -m pytest -m srim                # tests that run the real TRIM.exe with a few ions
```

Screenshots can be retaken with `scripts\screenshot_*.py`. The figures in the README are in `docs/images/` (English screens in `docs/images/en/`).

### Release steps

1. Update the bundled citation numbers: `.venv\Scripts\python scripts\update_citation_counts.py` (it sends only DOIs to OpenAlex, for references that have one; for any DOI that could not be fetched, the previous number is kept and the DOI is listed). Check the changes in `srim_studio/core/ed/data/citations.json` and commit them.
2. Raise the version in `pyproject.toml`, and add a section for that version with the release date to `CHANGELOG.md`. Keep `README.md` and `README.en.md` in step.
3. Run `.venv\Scripts\python -m pytest -m "not srim"`, and `-m srim` on a PC with SRIM.
4. If the screens have changed, retake the screenshots and replace the figures in the README (`docs/images/` and `docs/images/en/`).
5. Check that no fix that exists only in the public version would be lost: run `git fetch` in the public repository, then `scripts\compare_public.py <public repository folder> --since <commit of the last export>`. Only the version line of `pyproject.toml` should be listed.
6. Check the package: `scripts\check_wheel.py --release`. It builds a wheel from the committed files, installs it in a temporary virtual environment and starts the app in every language on offer (it needs a network connection to download from PyPI).

The scripts in steps 5 and 6 are for the maintainer and are not in the public repository.

Acceptance checks (agreement between a single run and 16 chunks, parallel speed, comparison with existing results, and accuracy of the estimate) are measured with `scripts/acceptance.py`.
