# coilEM 0.6.1 fixture results: windows-x86_64

These are coilEM's own results. They include no reference values and no pass or fail verdicts, and they are not a qualification.

- Measured commit `9ffcc4028c35ec6375a3d9106f5d8377c2bde017`, solver `magneto2d-rust-0.6.0`.
- Benchmark 2.0.0, harness 1.12.0. Torque is the weighted stress tensor.
- For now a distributed winding needs the very fine mesh for accuracy: the motors with a distributed winding are solved on it in every cell.
- Windows-11-10.0.26300-SP0, Python 3.12.13; gmsh 4.15.2, meshio 5.3.5, numpy 2.4.6, pydantic 2.13.4.
- 29 motors, 124 cells (a motor at an operating point) in 1 h 13 min.

[Reproduce the run](README.md) · [Motor plots (PDF)](windows-x86_64.pdf) · [Values and curves (JSON)](windows-x86_64.json)


## spm_4p12s_simple

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 5.00372 | 12.015 | 0.0225247 | 0.0112623 | 0.146055 | 0.0692239 | 2.8914e-05 | 1.46268 | 1.45301 | 22456 | 10.2 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A rms, 0° current angle | 0.47742 | 30.681 | 0.0337587 | 0.0112539 | 0.00067666 | 1.56256 | 1.47109 | 59182 | 16.8 |
| 10 A rms, 30° current angle | 0.413746 | 19.0236 | 0.0292563 | 0.0109225 | 0.000587598 | 1.52583 | 1.42853 | 59182 | 15.1 |
| 10 A rms, 60° current angle | 0.23894 | 12.7442 | 0.0168956 | 0.0106765 | 0.00033982 | 1.47634 | 1.39467 | 59182 | 12.7 |
| 20 A rms, 0° current angle | 0.954365 | 18.9475 | 0.0337419 | 0.0112478 | 0.00135188 | 1.6017 | 1.51605 | 59182 | 13.3 |
| 10 A rms, 0° current angle, magnets at 100 °C | 0.433008 | 26.8048 | 0.0306183 | 0.010207 | 0.000684155 | 1.42815 | 1.36903 | 59182 | 11.8 |
| 15 A plateau, six-step | 0.573346 | 32.584 |  |  |  | 1.45314 | 1.43858 | 22456 | 9.3 |

## spm_4p12s_simple_tight_airgap

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 6.09307 | 23.821 | 0.0274285 | 0.0137142 | 0.484732 | 0.184901 | -0.000397546 | 1.78252 | 1.76936 | 20290 | 9.5 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A rms, 0° current angle | 0.581855 | 80.831 | 0.0411433 | 0.0137125 | 0.00072413 | 1.86333 | 1.78915 | 45706 | 10.8 |

## spm_8p12s_concentrated

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 16.3271 | 11.1121 | 0.0734979 | 0.0183745 | 0.900742 | 0.128857 | -0.000344268 | 1.70752 | 1.61445 | 34168 | 16.1 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 20 A peak, 0° current angle | 2.20837 | 34.8038 | 0.110419 | 0.0183516 | 0.00281556 | 1.71244 | 1.64028 | 82952 | 23 |
| 20 A peak, 30° current angle | 1.92067 | 53.0116 | 0.0960336 | 0.017003 | 0.0024553 | 1.67566 | 1.56321 | 82952 | 18.8 |
| 20 A peak, 60° current angle | 1.11246 | 110.122 | 0.0556231 | 0.0159753 | 0.0014229 | 1.65699 | 1.52757 | 82952 | 19.3 |
| 40 A peak, 0° current angle | 4.39355 | 16.6205 | 0.109839 | 0.0182757 | 0.00559005 | 1.71758 | 1.63871 | 82952 | 18.5 |
| 20 A peak, 0° current angle, magnets at 100 °C | 2.01165 | 27.834 | 0.100583 | 0.0167091 | 0.00286748 | 1.57758 | 1.51008 | 82952 | 18.4 |

## spm_8p12s_concentrated_tight_airgap

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 17.3985 | 10.1488 | 0.0783208 | 0.0195802 | 1.46931 | 0.280023 | -0.000114256 | 1.7973 | 1.69457 | 53528 | 28.2 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 20 A peak, 0° current angle | 2.34206 | 52.6265 | 0.117103 | 0.0195457 | 0.00287086 | 1.80515 | 1.72481 | 87050 | 24.1 |

## spm_8p12s_shoed

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 2400 rpm | 31.1936 | 18.2447 | 0.175525 | 0.0438814 | 1.34776 | 0.341417 | -0.00303733 | 1.48725 | 1.24388 | 29038 | 13.8 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 30 A rms, 0° current angle | 11.183 | 10.6817 | 0.263585 | 0.0438407 | 0.00585659 | 1.49072 | 1.24721 | 83202 | 22.2 |
| 30 A rms, 30° current angle | 9.67872 | 23.9796 | 0.22813 | 0.0408679 | 0.00509634 | 1.47786 | 1.23011 | 83202 | 18.5 |
| 30 A rms, 60° current angle | 5.59232 | 74.0437 | 0.131812 | 0.0386808 | 0.00295404 | 1.43496 | 1.2161 | 83202 | 18.2 |
| 60 A rms, 0° current angle | 22.3043 | 8.88044 | 0.262858 | 0.0437659 | 0.0115697 | 1.56505 | 1.25961 | 83202 | 18.8 |
| 30 A rms, 0° current angle, magnets at 100 °C | 10.1185 | 10.4038 | 0.238496 | 0.0396663 | 0.00595675 | 1.36097 | 1.20958 | 83202 | 19 |

## spm_8p12s_reference

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 39.9857 | 11.1031 | 0.179999 | 0.0449997 | 26.1163 | 11.4069 | -0.0156675 | 1.85227 | 1.59286 | 27128 | 12.8 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 A rms, 30° current angle | 16.5888 | 141.433 | 0.234601 | 0.0416354 | 0.0060976 | 1.89806 | 1.5293 | 77276 | 21.8 |
| 50 A plateau, six-step | 14.5438 | 177.973 |  |  |  | 1.87708 | 1.59377 | 27128 | 10.9 |

## spm_14p12s_high_pole

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 2000 rpm | 14.9988 | 10.4326 | 0.101277 | 0.0144682 | 0.0687244 | 0.0290114 | -0.00178308 | 1.37487 | 1.06981 | 28816 | 26.2 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 20 A plateau, six-step | 3.34841 | 13.7408 | 1.40312 | 1.09763 | 28816 | 21.6 |

## spm_8p24s_distributed

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 121.214 | 27.7425 | 0.545656 | 0.136414 | 24.5251 | 4.40133 | -0.0088696 | 1.54652 | 1.464 | 105710 | 52.6 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 A peak, 0° current angle | 6.53813 | 369.499 | 0.817267 | 0.136426 | 0.0026776 | 1.55442 | 1.48364 | 469094 | 151.1 |
| 8 A peak, 30° current angle | 5.66499 | 393.743 | 0.708123 | 0.135188 | 0.00232129 | 1.5395 | 1.47019 | 469094 | 103 |
| 8 A peak, 60° current angle | 3.26798 | 641.172 | 0.408498 | 0.134275 | 0.001341 | 1.52611 | 1.46 | 469094 | 100.9 |
| 16 A peak, 0° current angle | 13.0856 | 184.426 | 0.81785 | 0.136418 | 0.00535545 | 1.5673 | 1.48075 | 469094 | 102.7 |
| 8 A peak, 0° current angle, magnets at 100 °C | 5.94612 | 321.813 | 0.743266 | 0.124169 | 0.00270887 | 1.4176 | 1.3538 | 469094 | 85.5 |

## spm_12p36s_distributed

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 120.584 | 24.6085 | 0.542819 | 0.0904698 | 25.2804 | 6.24685 | -0.0114636 | 1.53613 | 1.44249 | 118798 | 43.2 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 A peak, 0° current angle | 6.52018 | 390.577 | 0.815023 | 0.0904646 | 0.00183857 | 1.54673 | 1.4736 | 486036 | 116.3 |

## spm_8p48s_distributed

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 116.484 | 13.5744 | 0.524363 | 0.131091 | 16.8817 | 6.41338 | 0.0119958 | 1.63419 | 1.34311 | 126396 | 47.7 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 A peak, 0° current angle | 6.28067 | 271.466 | 0.785084 | 0.131105 | 0.00216897 | 1.63933 | 1.37092 | 459022 | 101.1 |
| 8 A peak, 30° current angle | 5.44184 | 299.137 | 0.68023 | 0.13013 | 0.00188097 | 1.62999 | 1.36275 | 459022 | 72.9 |
| 8 A peak, 60° current angle | 3.13773 | 495.235 | 0.392216 | 0.129411 | 0.00108677 | 1.621 | 1.35605 | 459022 | 81.5 |
| 16 A peak, 0° current angle | 12.5741 | 141.047 | 0.78588 | 0.131096 | 0.00433982 | 1.6408 | 1.36979 | 459022 | 77.5 |
| 8 A peak, 0° current angle, magnets at 100 °C | 5.72664 | 230.885 | 0.71583 | 0.119507 | 0.00220196 | 1.51827 | 1.27657 | 459022 | 74.3 |

## spm_8p48s_chorded

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 112.515 | 11.1598 | 0.506495 | 0.126624 | 16.8817 | 6.41338 | 0.0119958 | 1.63419 | 1.34311 | 126396 | 47.3 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 A peak, 0° current angle | 6.06655 | 271.143 | 0.758318 | 0.126645 | 0.00202922 | 1.63647 | 1.37504 | 459022 | 101.9 |
| 8 A peak, 30° current angle | 5.25662 | 300.472 | 0.657078 | 0.125744 | 0.00176212 | 1.62717 | 1.36536 | 459022 | 96.6 |
| 8 A peak, 60° current angle | 3.03153 | 507.582 | 0.378941 | 0.125079 | 0.00103359 | 1.62051 | 1.35803 | 459022 | 110.7 |
| 16 A peak, 0° current angle | 12.1467 | 136.141 | 0.759169 | 0.126645 | 0.00401494 | 1.63419 | 1.37467 | 459022 | 103.6 |
| 8 A peak, 0° current angle, magnets at 100 °C | 5.53128 | 229.982 | 0.69141 | 0.115438 | 0.00203174 | 1.51361 | 1.27838 | 459022 | 99.1 |

## ipm_flat_4p12s_micro

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 0.453769 | 8.33404 | 0.00204268 | 0.00102134 | 0.00153053 | 0.000754158 | 3.86531e-07 | 0.205751 | 0.206801 | 38794 | 17.6 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 5 A rms, 0° current angle | 0.0215589 | 13.5563 | 0.00304889 | 0.00101607 | 0.00033931 | 0.250106 | 0.240088 | 109658 | 17.9 |
| 5 A rms, 30° current angle | 0.019117 | 11.7987 | 0.00270355 | 0.00087084 | 0.000293696 | 0.211573 | 0.201879 | 109658 | 13.1 |
| 5 A rms, 60° current angle | 0.0112243 | 15.3039 | 0.00158736 | 0.000764594 | 0.000169478 | 0.176616 | 0.166012 | 109658 | 11.1 |
| 10 A rms, 0° current angle | 0.0431396 | 12.2065 | 0.00305043 | 0.00101654 | 0.000678726 | 0.317938 | 0.281533 | 109658 | 11.8 |
| 5 A rms, 0° current angle, magnets at 100 °C | 0.0162401 | 12.9907 | 0.0022967 | 0.000765387 | 0.000340215 | 0.20434 | 0.188018 | 109658 | 11.4 |

## ipm_flat_8p12s_fsae

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 7.71138 | 3.57664 | 0.0347134 | 0.00867835 | 0.268473 | 0.132356 | -8.31922e-05 | 0.567179 | 0.376958 | 35446 | 15.9 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 A peak, 0° current angle | 2.59492 | 13.2036 | 0.0518984 | 0.0086468 | 0.00393852 | 0.657948 | 0.47555 | 122890 | 17.4 |
| 50 A peak, 30° current angle | 2.29449 | 11.5492 | 0.0458898 | 0.00686071 | 0.00340793 | 0.594245 | 0.422171 | 122890 | 14.4 |
| 50 A peak, 60° current angle | 1.34473 | 11.3606 | 0.0268946 | 0.00555472 | 0.00196631 | 0.538151 | 0.357115 | 122890 | 13.7 |
| 100 A peak, 0° current angle | 5.19589 | 10.1677 | 0.0519589 | 0.0086575 | 0.00787598 | 0.77695 | 0.580205 | 122890 | 14.7 |
| 50 A peak, 0° current angle, magnets at 100 °C | 2.24166 | 11.8992 | 0.0448333 | 0.00746978 | 0.00395537 | 0.588102 | 0.425316 | 122890 | 13.6 |

## ipm_flat_8p12s_fsae_angled_pocket

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 7.08344 | 5.43913 | 0.0318867 | 0.00797167 | 0.560089 | 0.283305 | 0.000171095 | 0.524903 | 0.370235 | 35384 | 16 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 A peak, 0° current angle | 2.11254 | 24.6771 | 0.0422508 | 0.00704024 | -8.71475e-05 | 0.561595 | 0.381718 | 122872 | 17.2 |

## ipm_flat_8p12s_fsae_thin_bridge

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 9.60211 | 4.45295 | 0.0432247 | 0.0108062 | 0.667104 | 0.336074 | 0.000681769 | 0.68492 | 0.473644 | 35864 | 16.4 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 A peak, 0° current angle | 3.23591 | 23.3927 | 0.0647182 | 0.0107818 | 0.00395871 | 0.77461 | 0.565098 | 122374 | 17.5 |

## ipm_flat_12s10p_fscw

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 23.7658 | 18.7727 | 0.106984 | 0.0213967 | 1.07458 | 0.53154 | -0.00414407 | 1.04924 | 0.921488 | 28896 | 15.8 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 30 A peak, 0° current angle | 4.81385 | 22.3132 | 0.160462 | 0.021377 | 0.0118033 | 1.18019 | 1.15008 | 87570 | 12.7 |
| 30 A peak, 30° current angle | 4.4892 | 23.8431 | 0.14964 | 0.017141 | 0.0101763 | 1.10364 | 1.08652 | 87570 | 10.7 |
| 30 A peak, 60° current angle | 2.72901 | 46.6195 | 0.090967 | 0.0140678 | 0.00586012 | 1.05403 | 0.950567 | 87570 | 10.1 |
| 60 A peak, 0° current angle | 9.65747 | 13.7804 | 0.160958 | 0.0214511 | 0.0230519 | 1.53566 | 1.31114 | 87570 | 10.4 |
| 30 A peak, 0° current angle, magnets at 100 °C | 4.17182 | 20.4594 | 0.139061 | 0.0185282 | 0.0119327 | 1.08794 | 1.09493 | 87570 | 9.9 |

## ipm_flat_24s16p_industrial

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 29.23 | 3.43016 | 0.131581 | 0.0164477 | 1.63599 | 0.844161 | -0.0059942 | 0.56543 | 0.340508 | 29560 | 16.1 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 100 A peak, 0° current angle | 19.5953 | 12.3534 | 0.195953 | 0.0163304 | 0.0175104 | 0.82605 | 0.551164 | 97074 | 14.1 |
| 100 A peak, 30° current angle | 17.6543 | 10.5736 | 0.176543 | 0.00825013 | 0.0151374 | 0.647094 | 0.454169 | 97074 | 11 |
| 100 A peak, 60° current angle | 10.4767 | 9.81465 | 0.104767 | 0.00234883 | 0.00872577 | 0.519434 | 0.323346 | 97074 | 10.7 |
| 200 A peak, 0° current angle | 39.3707 | 10.143 | 0.196854 | 0.0164072 | 0.0349881 | 1.33251 | 0.842485 | 97074 | 11.2 |
| 100 A peak, 0° current angle, magnets at 100 °C | 16.8735 | 11.5231 | 0.168735 | 0.0140623 | 0.0175754 | 0.774724 | 0.512478 | 97074 | 11.3 |

## ipm_vshape_8p12s

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 2.15845 | 16.6519 | 0.00971644 | 0.00242911 | 0.0524405 | 0.0224823 | -2.44266e-05 | 0.189634 | 0.0959686 | 107412 | 40.5 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 A peak, 0° current angle | 0.83875 | 45.3114 | 0.016775 | 0.00279408 | 0.015024 | 0.871125 | 0.657764 | 217886 | 32.8 |
| 50 A peak, 30° current angle | 1.06194 | 13.8842 | 0.0212388 | -0.00325272 | 0.0127097 | 0.797879 | 0.570827 | 217886 | 25.4 |
| 50 A peak, 60° current angle | 0.76376 | 43.8008 | 0.0152752 | -0.0074082 | 0.00721582 | 0.654232 | 0.490745 | 217886 | 24.4 |
| 100 A peak, 0° current angle | 2.27958 | 35.9377 | 0.0227958 | 0.00379656 | 0.0292318 | 1.50443 | 1.22857 | 217886 | 25.5 |
| 50 A peak, 0° current angle, magnets at 100 °C | 0.541175 | 46.0568 | 0.0108235 | 0.00180286 | 0.0152944 | 0.863697 | 0.656089 | 217886 | 23.6 |

## ipm_vshape_8p12s_deep_apex

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 1.42477 | 6.38061 | 0.00641373 | 0.00160343 | 0.0343951 | 0.0166549 | -1.49799e-05 | 0.11365 | 0.0630449 | 109674 | 40.3 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 A peak, 0° current angle | 0.626863 | 21.2639 | 0.0125373 | 0.00208837 | 0.0149453 | 0.854272 | 0.640022 | 228398 | 32.3 |

## ipm_vshape_8p12s_narrow_angle

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 2.17293 | 24.3827 | 0.00978162 | 0.00244541 | 0.206038 | 0.0944388 | -1.62813e-05 | 0.198158 | 0.094558 | 108238 | 40 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 A peak, 0° current angle | 0.838629 | 61.5164 | 0.0167726 | 0.00279348 | 0.0151111 | 0.873705 | 0.66251 | 222278 | 31.6 |

## ipm_vshape_8p12s_pocket_offset

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 2.15957 | 16.6691 | 0.00972147 | 0.00243037 | 0.0527465 | 0.0224211 | 2.40059e-05 | 0.182124 | 0.101332 | 107386 | 39.9 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 A peak, 0° current angle | 1.03331 | 23.6293 | 0.0206661 | 0.00344136 | 0.0135316 | 0.822121 | 0.610468 | 218508 | 32.2 |

## ipm_vshape_8p12s_thin_bridge

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 7.36582 | 25.6716 | 0.0331578 | 0.00828946 | 1.19897 | 0.506159 | -0.0013497 | 0.696297 | 0.345635 | 106266 | 40.6 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 A peak, 0° current angle | 2.55436 | 73.5474 | 0.0510872 | 0.00850693 | 0.0145916 | 1.01335 | 0.768829 | 211476 | 31.6 |

## ipm_vshape_8p12s_wide_angle

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 1.85329 | 8.11492 | 0.00834274 | 0.00208568 | 0.0626133 | 0.0279704 | 1.87676e-05 | 0.150705 | 0.0833358 | 109360 | 39.7 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 A peak, 0° current angle | 0.748754 | 28.1105 | 0.0149751 | 0.0024942 | 0.0149544 | 0.863007 | 0.649667 | 209278 | 30.9 |

## spm_outer_10p12s_single_layer

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 5.63549 | 5.79585 | 0.0253686 | 0.00507373 | 0.0317826 | 0.0157317 | 3.63743e-05 | 1.88098 | 1.91877 | 48890 | 24.4 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 15 A peak, 0° current angle | 0.568306 | 5.77468 | 0.0378871 | 0.00505239 | 0.000886817 | 1.8953 | 1.94465 | 91210 | 26.8 |
| 15 A peak, 30° current angle | 0.507812 | 8.06638 | 0.0338542 | 0.00475967 | 0.000784897 | 1.83241 | 1.88877 | 91210 | 22.6 |
| 15 A peak, 60° current angle | 0.299316 | 15.462 | 0.0199544 | 0.00452607 | 0.000459468 | 1.76184 | 1.81919 | 91210 | 22.1 |
| 30 A peak, 0° current angle | 1.1226 | 3.04157 | 0.0374199 | 0.00499012 | 0.00174435 | 1.92514 | 1.96928 | 91210 | 22.8 |
| 15 A peak, 0° current angle, magnets at 100 °C | 0.54801 | 5.33315 | 0.036534 | 0.00487243 | 0.000918829 | 1.856 | 1.91241 | 91210 | 22.4 |

## spm_outer_12p9s_micro

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 0.454355 | 7.2047 | 0.00204532 | 0.000340886 | 0.0379426 | 0.0191388 | 7.22415e-08 | 2.20308 | 1.47995 | 90696 | 55.5 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 5 A peak, 0° current angle | 0.0153252 | 243.404 | 0.00306503 | 0.000340541 | 2.14519e-05 | 2.20009 | 1.48142 | 124068 | 39.4 |
| 5 A peak, 30° current angle | 0.0132049 | 295.465 | 0.00264098 | 0.000328072 | 1.86103e-05 | 2.19599 | 1.4186 | 124068 | 32.3 |
| 5 A peak, 60° current angle | 0.007591 | 530.041 | 0.0015182 | 0.000318712 | 1.0752e-05 | 2.19814 | 1.37167 | 124068 | 35.5 |
| 10 A peak, 0° current angle | 0.0306356 | 122.025 | 0.00306356 | 0.000340402 | 4.29336e-05 | 2.20408 | 1.48053 | 124068 | 35.2 |
| 5 A peak, 0° current angle, magnets at 100 °C | 0.0143056 | 196.348 | 0.00286111 | 0.000317881 | 2.29762e-05 | 2.16347 | 1.39211 | 124068 | 35.5 |

## spm_outer_14p12s_drone

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 0.791459 | 6.4456 | 0.00356282 | 0.000508974 | 0.0102432 | 0.00513959 | -9.80085e-07 | 2.2077 | 1.70959 | 105854 | 52.6 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A peak, 0° current angle | 0.0533519 | 17.7214 | 0.00533519 | 0.000508075 | 4.16851e-05 | 2.19855 | 1.69702 | 103348 | 33.3 |
| 10 A peak, 30° current angle | 0.0467513 | 20.9863 | 0.00467513 | 0.000492893 | 3.66752e-05 | 2.19271 | 1.65543 | 103348 | 27.3 |
| 10 A peak, 60° current angle | 0.027203 | 37.73 | 0.0027203 | 0.000480995 | 2.14072e-05 | 2.18663 | 1.61905 | 103348 | 26.7 |
| 20 A peak, 0° current angle | 0.106286 | 8.15437 | 0.00531428 | 0.000506055 | 8.32087e-05 | 2.19139 | 1.70877 | 103348 | 27.3 |
| 10 A peak, 0° current angle, magnets at 100 °C | 0.0508659 | 15.3152 | 0.00508659 | 0.000484338 | 4.51629e-05 | 2.15558 | 1.65515 | 103348 | 26.9 |

## spm_outer_14p12s_drone_tight_airgap

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 0.836409 | 1.76048 | 0.00376516 | 0.00053788 | 0.00775136 | 0.00387472 | 1.02059e-06 | 2.24023 | 1.74964 | 103880 | 52.7 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A peak, 0° current angle | 0.0564017 | 12.6888 | 0.00564017 | 0.000537122 | 4.03111e-05 | 2.22343 | 1.7339 | 93828 | 31.3 |

## spm_outer_28p24s_multirotor

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 4.82398 | 11.2487 | 0.0217155 | 0.00155111 | 0.0366905 | 0.0181302 | 0.000161116 | 2.08925 | 1.51536 | 162084 | 112.9 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A peak, 0° current angle | 0.324606 | 12.8093 | 0.0324606 | 0.00154498 | 0.000123174 | 2.09085 | 1.52302 | 70564 | 30.6 |
| 10 A peak, 30° current angle | 0.281502 | 14.9636 | 0.0281502 | 0.00148509 | 0.000107379 | 2.08732 | 1.45838 | 70564 | 23.1 |
| 10 A peak, 60° current angle | 0.162466 | 27.0939 | 0.0162466 | 0.00143879 | 6.227e-05 | 2.08089 | 1.41295 | 70564 | 23.2 |
| 20 A peak, 0° current angle | 0.648101 | 6.94213 | 0.032405 | 0.00154226 | 0.000246153 | 2.07351 | 1.50135 | 70564 | 24.5 |
| 10 A peak, 0° current angle, magnets at 100 °C | 0.301551 | 7.16979 | 0.0301551 | 0.00143519 | 0.000130309 | 2.02242 | 1.42223 | 70564 | 24.7 |

## spm_outer_30p27s_hub

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 32.9416 | 12.4109 | 0.148289 | 0.00988596 | 0.0618156 | 0.0300256 | -0.000249393 | 2.13685 | 1.5263 | 93676 | 75.3 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 20 A peak, 0° current angle | 4.43061 | 3.99322 | 0.22153 | 0.00984184 | 0.00106369 | 2.11553 | 1.53327 | 53216 | 20.6 |
| 20 A peak, 30° current angle | 3.83658 | 5.2334 | 0.191829 | 0.0093051 | 0.00092815 | 2.10721 | 1.44978 | 53216 | 16.8 |
| 20 A peak, 60° current angle | 2.21049 | 12.1035 | 0.110525 | 0.00888879 | 0.000538083 | 2.10514 | 1.3786 | 53216 | 15.8 |
| 40 A peak, 0° current angle | 8.83561 | 3.44409 | 0.22089 | 0.00981361 | 0.00212477 | 2.11873 | 1.53373 | 53216 | 16.1 |
| 20 A peak, 0° current angle, magnets at 100 °C | 4.1083 | 4.07145 | 0.205415 | 0.0091264 | 0.00111745 | 2.06366 | 1.44245 | 53216 | 15.9 |
