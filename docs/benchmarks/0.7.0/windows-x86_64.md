# coilEM 0.7.0 benchmark 2.1.3 on windows-x86_64

Solved every cell. Torque is the weighted stress tensor. These are coilEM's own values: the run holds no reference value and gives no verdict. The meshes are made by MagnetoMesh.

For now a distributed winding needs the very fine mesh for accuracy: the motors with a distributed winding are solved on it in every cell.

For cogging torque below 2 % of rated torque, use the Very fine value. If only the Normal value is available, the Very fine solve is still needed.

Experimental geometry, with no qualification record yet: arc with radial magnetization (4 motors); bread_loaf (7 motors); constant_width_tooth (7 motors); inset_arc (4 motors); parallel_slot (6 motors); rectangular (3 motors); round_bottom (8 motors).

Cells: 207 complete.

## spm_4p12s_simple_inset

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 4.96723 | 14.0695 | 0.0223604 | 0.0111802 | 0.182019 | 0.0842258 | -6.90712e-05 | 1.49448 | 1.42891 | 28865 | 4.5 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A rms, 0° current angle | 0.474373 | 42.3292 | 0.0335432 | 0.0111757 | 0.00121196 | 1.50656 | 1.51342 | 25367 | 2.2 |
| 10 A rms, 30° current angle | 0.419996 | 29.4339 | 0.0296982 | 0.0108157 | 0.00105476 | 1.47114 | 1.45822 | 25367 | 2.2 |

## spm_4p12s_simple_radial_ring

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 5.22646 | 22.6017 | 0.0235274 | 0.0117637 | 0.220366 | 0.102482 | 2.08101e-06 | 1.50526 | 1.4473 | 28729 | 4.4 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A rms, 0° current angle | 0.499174 | 44.8574 | 0.035297 | 0.0117612 | 0.000676907 | 1.53658 | 1.48098 | 25255 | 2.3 |

## spm_outer_14p12s_drone_bread_loaf_thin_edge

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 0.637154 | 9.47293 | 0.0028682 | 0.000409743 | 0.000828573 | 0.000403135 | -1.92734e-06 | 2.08189 | 1.43834 | 85116 | 19.3 |
| Cogging torque, very fine mesh |  |  |  |  | 0.000810529 | 0.000395498 | 3.76251e-07 |  |  | 263540 | 44.2 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A peak, 0° current angle | 0.0428406 | 4.09323 | 0.00428406 | 0.00040795 | 5.18714e-05 | 2.0888 | 1.51776 | 70500 | 10.7 |

## spm_8p12s_shoed_parallel_slot_narrow_mouth

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 2400 rpm | 31.3406 | 19.3211 | 0.176353 | 0.0440881 | 0.130152 | 0.0618227 | 0.000149789 | 1.16032 | 1.23073 | 96873 | 15.1 |
| Cogging torque, very fine mesh |  |  |  |  | 0.1312 | 0.0618587 | -1.36483e-05 |  |  | 300137 | 48.5 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 30 A rms, 0° current angle | 11.2115 | 8.60221 | 0.264258 | 0.0439929 | 0.0153315 | 1.4977 | 1.25622 | 96365 | 10.8 |

## ipm_flat_24s16p_industrial

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 28.9341 | 3.64268 | 0.130249 | 0.0162811 | 1.70579 | 0.840496 | 0.000245588 | 0.560464 | 0.342446 | 129601 | 24.8 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 100 A peak, 0° current angle | 19.5631 | 12.6843 | 0.195631 | 0.0163006 | 0.0175053 | 0.81102 | 0.512757 | 119601 | 9 |
| 100 A peak, 30° current angle | 17.6275 | 10.8809 | 0.176275 | 0.00822229 | 0.0151332 | 0.637805 | 0.430521 | 119601 | 9.5 |
| 100 A peak, 60° current angle | 10.4605 | 9.80219 | 0.104605 | 0.00232211 | 0.00872301 | 0.510475 | 0.306155 | 119601 | 9.6 |
| 200 A peak, 0° current angle | 39.3073 | 10.4082 | 0.196536 | 0.0163762 | 0.0349762 | 1.32093 | 0.748999 | 119601 | 10.1 |
| 100 A peak, 0° current angle, magnets at 100 °C | 16.8295 | 11.8954 | 0.168295 | 0.0140231 | 0.0175701 | 0.763579 | 0.477806 | 119601 | 9.5 |

## spm_4p12s_simple

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 5.00068 | 11.9988 | 0.022511 | 0.0112555 | 0.14573 | 0.0690314 | -7.5462e-06 | 1.4972 | 1.43369 | 28805 | 4.5 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A rms, 0° current angle | 0.47753 | 30.7441 | 0.0337665 | 0.0112527 | 0.000675285 | 1.50651 | 1.46604 | 25367 | 2.3 |
| 10 A rms, 30° current angle | 0.413833 | 19.113 | 0.0292624 | 0.0109216 | 0.000586364 | 1.47091 | 1.41862 | 25367 | 2.2 |
| 10 A rms, 60° current angle | 0.238991 | 12.7212 | 0.0168992 | 0.010676 | 0.000339094 | 1.46301 | 1.37677 | 25367 | 2.2 |
| 20 A rms, 0° current angle | 0.95456 | 19.0065 | 0.0337488 | 0.0112467 | 0.00134928 | 1.57199 | 1.51268 | 25367 | 2.4 |
| 10 A rms, 0° current angle, magnets at 100 °C | 0.433171 | 26.892 | 0.0306298 | 0.0102058 | 0.000682754 | 1.38496 | 1.3485 | 25367 | 2.2 |
| 15 A plateau, six-step | 0.573169 | 32.6341 |  |  |  | 1.47838 | 1.42119 | 28805 | 5.3 |

## spm_outer_30p27s_hub

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 32.97 | 12.3676 | 0.148417 | 0.00989447 | 0.0498715 | 0.0248592 | -2.1499e-05 | 2.13037 | 1.5018 | 190174 | 64.5 |
| Cogging torque, very fine mesh |  |  |  |  | 0.0453667 | 0.0226715 | 4.82334e-05 |  |  | 582084 | 99.3 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 20 A peak, 0° current angle | 4.44861 | 3.04681 | 0.22243 | 0.00988477 | 0.00106043 | 2.13137 | 1.51045 | 187134 | 30 |
| 20 A peak, 30° current angle | 3.8515 | 4.34805 | 0.192575 | 0.00934736 | 0.000926207 | 2.12498 | 1.42768 | 187134 | 31.4 |
| 20 A peak, 60° current angle | 2.21871 | 8.7202 | 0.110935 | 0.0089293 | 0.000537344 | 2.12252 | 1.36137 | 187134 | 31.9 |
| 40 A peak, 0° current angle | 8.8691 | 2.978 | 0.221728 | 0.0098537 | 0.0021201 | 2.13409 | 1.51779 | 187134 | 31.7 |
| 20 A peak, 0° current angle, magnets at 100 °C | 4.12746 | 2.82788 | 0.206373 | 0.0091713 | 0.00112098 | 2.07331 | 1.41976 | 187134 | 31.6 |

## spm_8p48s_chorded

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 112.568 | 11.073 | 0.506735 | 0.126684 | 16.0681 | 6.15267 | 1.06963e-05 | 1.63705 | 1.3585 | 514689 | 50.4 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 A peak, 0° current angle | 6.08046 | 258.468 | 0.760058 | 0.126687 | 0.0020279 | 1.63689 | 1.35407 | 469543 | 47 |
| 8 A peak, 30° current angle | 5.27054 | 285.732 | 0.658817 | 0.125786 | 0.00176098 | 1.6276 | 1.34658 | 469543 | 49 |
| 8 A peak, 60° current angle | 3.04519 | 481.108 | 0.380649 | 0.12512 | 0.001033 | 1.62157 | 1.3404 | 469543 | 49.2 |
| 16 A peak, 0° current angle | 12.1617 | 129.951 | 0.760106 | 0.126687 | 0.00401213 | 1.6351 | 1.35125 | 469543 | 50.4 |
| 8 A peak, 0° current angle, magnets at 100 °C | 5.54282 | 218.041 | 0.692853 | 0.115483 | 0.00202943 | 1.51374 | 1.26465 | 469543 | 49.8 |

## ipm_flat_12s10p_fscw

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 23.4684 | 18.7265 | 0.105645 | 0.0211289 | 0.999212 | 0.499408 | -4.32163e-05 | 1.06344 | 0.903573 | 116717 | 27.4 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 30 A peak, 0° current angle | 4.77128 | 22.3056 | 0.159043 | 0.0212016 | 0.0117885 | 1.17796 | 1.12346 | 117085 | 9.4 |
| 30 A peak, 30° current angle | 4.44951 | 23.5384 | 0.148317 | 0.0169665 | 0.0101564 | 1.10144 | 1.04408 | 117085 | 9.6 |
| 30 A peak, 60° current angle | 2.70267 | 44.0995 | 0.0900889 | 0.0138986 | 0.00584398 | 1.05257 | 0.895881 | 117085 | 9.6 |
| 60 A peak, 0° current angle | 9.58767 | 13.8012 | 0.159795 | 0.0213012 | 0.0230518 | 1.5418 | 1.2894 | 117085 | 9.8 |
| 30 A peak, 0° current angle, magnets at 100 °C | 4.13084 | 20.582 | 0.137695 | 0.0183536 | 0.0119322 | 1.08676 | 1.06332 | 117085 | 9.4 |

## spm_8p12s_shoed_round_bottom_narrow_mouth

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 2400 rpm | 31.1136 | 19.2095 | 0.175076 | 0.0437689 | 0.140505 | 0.0627436 | -0.000294718 | 1.14422 | 1.24208 | 98697 | 15.2 |
| Cogging torque, very fine mesh |  |  |  |  | 0.140988 | 0.0628467 | -3.4516e-05 |  |  | 305251 | 48.2 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 30 A rms, 0° current angle | 11.1398 | 7.08675 | 0.262568 | 0.0437653 | 0.0196147 | 1.68062 | 1.2697 | 98293 | 12.7 |

## ipm_flat_4p12s_micro

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 0.451967 | 8.31511 | 0.00203457 | 0.00101728 | 0.00148497 | 0.000740487 | -2.1585e-08 | 0.200568 | 0.199889 | 51797 | 7 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 5 A rms, 0° current angle | 0.0215774 | 13.6002 | 0.0030515 | 0.00101702 | 0.000339164 | 0.239924 | 0.216606 | 47499 | 3.7 |
| 5 A rms, 30° current angle | 0.019135 | 11.7965 | 0.0027061 | 0.000871946 | 0.00029358 | 0.203621 | 0.183357 | 47499 | 3.8 |
| 5 A rms, 60° current angle | 0.0112364 | 15.0155 | 0.00158906 | 0.000765814 | 0.000169428 | 0.169753 | 0.150373 | 47499 | 3.7 |
| 10 A rms, 0° current angle | 0.043174 | 12.2224 | 0.00305286 | 0.00101747 | 0.000678408 | 0.3079 | 0.250214 | 47499 | 3.8 |
| 5 A rms, 0° current angle, magnets at 100 °C | 0.0162377 | 13.0359 | 0.00229636 | 0.000765351 | 0.000340054 | 0.195821 | 0.170231 | 47499 | 3.7 |

## spm_8p12s_concentrated_rectangular_widest

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 11.8295 | 24.5615 | 0.0532514 | 0.0133129 | 1.6167 | 0.450927 | -1.22801e-05 | 1.24336 | 1.15914 | 110675 | 17.2 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 20 A peak, 0° current angle | 1.59783 | 101.093 | 0.0798915 | 0.0133123 | 0.00256995 | 1.25343 | 1.17156 | 121373 | 13.4 |

## spm_8p12s_shoed_constant_tooth_narrow_mouth

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 2400 rpm | 31.3924 | 19.3183 | 0.176644 | 0.0441611 | 0.183217 | 0.0859274 | -0.000146845 | 1.26497 | 1.22944 | 99695 | 15.7 |
| Cogging torque, very fine mesh |  |  |  |  | 0.183134 | 0.085473 | -3.43026e-07 |  |  | 304331 | 49.1 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 30 A rms, 0° current angle | 11.2429 | 8.49565 | 0.264997 | 0.044121 | 0.00966626 | 1.4509 | 1.23785 | 99753 | 11.1 |

## spm_outer_28p24s_multirotor_u_slot_narrow_mouth

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 5.13647 | 11.4139 | 0.0231222 | 0.00165159 | 0.00209426 | 0.00101859 | 1.52814e-05 | 1.7916 | 1.56887 | 145748 | 32.3 |
| Cogging torque, very fine mesh |  |  |  |  | 0.00211755 | 0.00106344 | 4.09955e-06 |  |  | 450468 | 76.9 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A peak, 0° current angle | 0.342714 | 1.97112 | 0.0342714 | 0.00163133 | 0.000354072 | 1.89193 | 1.62675 | 142994 | 20.7 |

## spm_outer_12p9s_micro

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 0.454067 | 7.22091 | 0.00204402 | 0.00034067 | 0.0380664 | 0.0191878 | 3.07605e-07 | 2.19678 | 1.48084 | 52996 | 13.3 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 5 A peak, 0° current angle | 0.015336 | 248.041 | 0.0030672 | 0.000340719 | 2.13379e-05 | 2.20307 | 1.47853 | 49132 | 6.2 |
| 5 A peak, 30° current angle | 0.0132134 | 300.053 | 0.00264267 | 0.000328289 | 1.85107e-05 | 2.20241 | 1.4143 | 49132 | 6.4 |
| 5 A peak, 60° current angle | 0.00759529 | 536.865 | 0.00151906 | 0.000318959 | 1.06969e-05 | 2.19998 | 1.36663 | 49132 | 6.2 |
| 10 A peak, 0° current angle | 0.030659 | 124.291 | 0.0030659 | 0.000340587 | 4.27015e-05 | 2.21412 | 1.47824 | 49132 | 6.4 |
| 5 A peak, 0° current angle, magnets at 100 °C | 0.0143242 | 199.493 | 0.00286485 | 0.000318231 | 2.28586e-05 | 2.16602 | 1.38681 | 49132 | 6.3 |

## spm_8p12s_shoed_round_bottom

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 2400 rpm | 31.208 | 18.1885 | 0.175607 | 0.0439017 | 1.31009 | 0.353853 | -0.000407892 | 1.51582 | 1.23093 | 103337 | 15.7 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 30 A rms, 0° current angle | 11.1698 | 10.6878 | 0.263274 | 0.0438772 | 0.00579119 | 1.55249 | 1.23217 | 104181 | 10.7 |

## spm_8p12s_shoed_inset

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 2400 rpm | 30.7378 | 20.5403 | 0.172961 | 0.0432402 | 2.6743 | 0.744996 | -0.000414002 | 1.44219 | 1.23038 | 100057 | 16.1 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 30 A rms, 0° current angle | 10.9975 | 29.454 | 0.259213 | 0.0432203 | 0.0120603 | 1.46872 | 1.25454 | 100751 | 11.5 |
| 30 A rms, 30° current angle | 9.924 | 21.3787 | 0.233911 | 0.0389935 | 0.0104647 | 1.4487 | 1.23335 | 100751 | 11.7 |

## spm_8p12s_concentrated_bread_loaf_thin_edge

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 13.4093 | 8.30298 | 0.0603631 | 0.0150908 | 0.245975 | 0.117639 | -2.37639e-05 | 1.44008 | 1.33615 | 113269 | 17.3 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 20 A peak, 0° current angle | 1.80977 | 18.4005 | 0.0904886 | 0.0150804 | 0.0035315 | 1.45177 | 1.33951 | 123887 | 14.5 |

## spm_8p24s_distributed

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 121.253 | 27.6654 | 0.54583 | 0.136458 | 23.4808 | 4.26554 | 0.000193308 | 1.54972 | 1.46704 | 422727 | 49.5 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 A peak, 0° current angle | 6.5502 | 357.796 | 0.818775 | 0.136453 | 0.00267459 | 1.55463 | 1.46855 | 400259 | 40.9 |
| 8 A peak, 30° current angle | 5.67683 | 380.019 | 0.709604 | 0.135214 | 0.00231874 | 1.53979 | 1.45457 | 400259 | 43.8 |
| 8 A peak, 60° current angle | 3.27925 | 616.379 | 0.409906 | 0.134301 | 0.00133976 | 1.52568 | 1.44363 | 400259 | 44.5 |
| 16 A peak, 0° current angle | 13.0994 | 178.759 | 0.818711 | 0.136444 | 0.0053489 | 1.56487 | 1.46667 | 400259 | 44.6 |
| 8 A peak, 0° current angle, magnets at 100 °C | 5.96171 | 310.222 | 0.745214 | 0.124192 | 0.00270517 | 1.41743 | 1.34523 | 400259 | 44 |

## ipm_vshape_8p12s_wide_angle

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 1.84295 | 8.02209 | 0.00829618 | 0.00207405 | 0.0616453 | 0.0275725 | 9.22776e-06 | 0.151968 | 0.0865911 | 153527 | 25 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 A peak, 0° current angle | 0.744896 | 27.4796 | 0.0148979 | 0.00248199 | 0.0149898 | 0.867034 | 0.615883 | 153411 | 10.7 |

## ipm_flat_8p12s_fsae

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 7.68186 | 3.58457 | 0.0345805 | 0.00864513 | 0.269813 | 0.13434 | 0.000146644 | 0.545391 | 0.363015 | 59769 | 11.6 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 A peak, 0° current angle | 2.59387 | 13.5424 | 0.0518773 | 0.00864223 | 0.00392775 | 0.645089 | 0.426012 | 55047 | 4.7 |
| 50 A peak, 30° current angle | 2.29362 | 11.9082 | 0.0458724 | 0.00686142 | 0.00339869 | 0.584879 | 0.380993 | 55047 | 5 |
| 50 A peak, 60° current angle | 1.34428 | 12.0385 | 0.0268855 | 0.00555926 | 0.00196115 | 0.536655 | 0.318184 | 55047 | 4.9 |
| 100 A peak, 0° current angle | 5.19357 | 10.3098 | 0.0519357 | 0.00865278 | 0.00785415 | 0.764167 | 0.532598 | 55047 | 5.1 |
| 50 A peak, 0° current angle, magnets at 100 °C | 2.24028 | 12.1691 | 0.0448055 | 0.00746436 | 0.00394438 | 0.579434 | 0.384769 | 55047 | 4.7 |

## spm_8p12s_reference

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 40.0452 | 11.0461 | 0.180267 | 0.0450667 | 26.03 | 11.3685 | -0.000644746 | 1.91279 | 1.56319 | 96965 | 15.6 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 A rms, 30° current angle | 16.5946 | 142.575 | 0.234682 | 0.0416443 | 0.00609489 | 1.89572 | 1.5022 | 97379 | 11.4 |
| 50 A plateau, six-step | 14.5665 | 175.827 |  |  |  | 1.92029 | 1.56298 | 96965 | 16 |

## spm_8p48s_distributed

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 116.539 | 13.4997 | 0.524611 | 0.131153 | 16.0681 | 6.15267 | 1.06963e-05 | 1.63705 | 1.3585 | 514689 | 50.7 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 A peak, 0° current angle | 6.29463 | 259.258 | 0.786829 | 0.131149 | 0.00216784 | 1.64029 | 1.35188 | 469543 | 47 |
| 8 A peak, 30° current angle | 5.4558 | 284.921 | 0.681975 | 0.130173 | 0.00188001 | 1.6288 | 1.34492 | 469543 | 49.8 |
| 8 A peak, 60° current angle | 3.15143 | 469.706 | 0.393929 | 0.129454 | 0.00108637 | 1.62191 | 1.33895 | 469543 | 50 |
| 16 A peak, 0° current angle | 12.5892 | 135.1 | 0.786822 | 0.131139 | 0.00433715 | 1.64121 | 1.3503 | 469543 | 50.9 |
| 8 A peak, 0° current angle, magnets at 100 °C | 5.7382 | 219.394 | 0.717275 | 0.119553 | 0.00219961 | 1.51817 | 1.26386 | 469543 | 49.1 |

## ipm_flat_8p12s_fsae_constant_tooth

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 6.93177 | 2.21929 | 0.0312039 | 0.00780099 | 0.273393 | 0.136019 | 0.000320921 | 0.539536 | 0.319261 | 59777 | 11.4 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 A peak, 0° current angle | 2.33782 | 11.8988 | 0.0467563 | 0.00779453 | 0.00297692 | 0.579204 | 0.362511 | 54791 | 4.6 |

## spm_outer_10p12s_single_layer_parallel_slot

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 5.56621 | 4.54317 | 0.0250567 | 0.00501135 | 0.0359744 | 0.0181097 | 7.8054e-06 | 1.93132 | 1.95408 | 81846 | 16.7 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 15 A peak, 0° current angle | 0.561873 | 5.71331 | 0.0374582 | 0.00499388 | 0.000876621 | 1.93359 | 1.95377 | 81744 | 11.5 |

## spm_8p12s_concentrated_radial

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 16.1821 | 8.89027 | 0.0728451 | 0.0182113 | 1.35706 | 0.31184 | 1.39125e-06 | 1.68581 | 1.59302 | 92135 | 14.9 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 20 A peak, 0° current angle | 2.18319 | 60.7951 | 0.10916 | 0.0181918 | 0.00282022 | 1.6879 | 1.57895 | 92841 | 10.6 |

## ipm_vshape_8p12s_u_slot

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 1.80741 | 14.2063 | 0.00813619 | 0.00203405 | 0.168914 | 0.0800568 | 6.29427e-06 | 0.125463 | 0.0940531 | 159503 | 27.7 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 A peak, 0° current angle | 0.682104 | 47.2634 | 0.0136421 | 0.00227305 | 0.011078 | 0.625469 | 0.524386 | 159663 | 10.5 |

## ipm_flat_8p12s_fsae_parallel_slot

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 6.98504 | 1.91543 | 0.0314437 | 0.00786094 | 0.263163 | 0.130714 | 0.000164139 | 0.448599 | 0.298582 | 60539 | 11.7 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 A peak, 0° current angle | 2.35637 | 11.4397 | 0.0471273 | 0.00785646 | 0.00302069 | 0.501632 | 0.34648 | 55335 | 4.7 |

## spm_outer_14p12s_drone_rectangular

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 0.729712 | 10.4936 | 0.00328486 | 0.000469265 | 0.00587516 | 0.0029431 | -3.06756e-06 | 2.15825 | 1.6251 | 85182 | 19.7 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A peak, 0° current angle | 0.049235 | 11.4312 | 0.0049235 | 0.000468814 | 4.29478e-05 | 2.16027 | 1.61211 | 79962 | 12.5 |

## spm_8p24s_distributed_parallel_slot

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 110.768 | 30.8517 | 0.498632 | 0.124658 | 112.515 | 39.2697 | 0.000167207 | 1.35367 | 1.19696 | 425391 | 52 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 A peak, 0° current angle | 5.98305 | 1877.99 | 0.747882 | 0.124656 | 0.00186474 | 1.35532 | 1.19074 | 402059 | 41.6 |

## spm_outer_14p12s_drone_round_bottom

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 0.794284 | 6.7834 | 0.00357553 | 0.000510791 | 0.010687 | 0.00534767 | 2.52506e-06 | 2.21004 | 1.73031 | 70864 | 17.2 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A peak, 0° current angle | 0.0535877 | 18.7311 | 0.00535877 | 0.000510271 | 4.13979e-05 | 2.20927 | 1.73169 | 67880 | 10.7 |

## spm_outer_14p12s_drone_constant_tooth

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 0.778809 | 6.59309 | 0.00350587 | 0.000500839 | 0.010363 | 0.00520025 | -9.7082e-06 | 2.20515 | 1.68144 | 70500 | 17.4 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A peak, 0° current angle | 0.0525403 | 18.6513 | 0.00525403 | 0.000500276 | 4.13323e-05 | 2.21057 | 1.66778 | 67070 | 11.1 |

## spm_14p12s_high_pole

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 2000 rpm | 14.9873 | 10.315 | 0.1012 | 0.0144571 | 0.0676146 | 0.0332255 | -2.88804e-05 | 1.43425 | 1.11268 | 62713 | 22.9 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 20 A plateau, six-step | 3.3448 | 13.4537 | 1.45355 | 1.10801 | 62713 | 18.2 |

## spm_outer_14p12s_drone_radial

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 0.806372 | 5.22077 | 0.00362995 | 0.000518564 | 0.0116604 | 0.00583967 | 9.06635e-07 | 2.21736 | 1.72225 | 69784 | 17.5 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A peak, 0° current angle | 0.0543985 | 21.1251 | 0.00543985 | 0.00051799 | 4.09411e-05 | 2.21877 | 1.7118 | 66772 | 11.4 |

## spm_8p24s_distributed_filleted_slot

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 110.773 | 30.8498 | 0.498655 | 0.124664 | 112.511 | 39.27 | 0.00030189 | 1.36418 | 1.21855 | 455495 | 53.2 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 A peak, 0° current angle | 5.98423 | 1877.42 | 0.748029 | 0.124664 | 0.00186205 | 1.36455 | 1.21376 | 425141 | 41.7 |

## spm_4p12s_simple_bread_loaf

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 4.0624 | 14.0827 | 0.0182872 | 0.00914361 | 0.0556276 | 0.0112692 | -2.01467e-05 | 1.25054 | 1.25839 | 27833 | 4.3 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A rms, 0° current angle | 0.388051 | 13.6726 | 0.0274393 | 0.00914471 | 0.000814431 | 1.23773 | 1.28296 | 41765 | 2.9 |

## ipm_vshape_8p12s

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 2.1503 | 16.3585 | 0.00967977 | 0.00241994 | 0.0501056 | 0.0212977 | 1.39702e-05 | 0.19166 | 0.0994821 | 157245 | 27.3 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 A peak, 0° current angle | 0.835892 | 45.031 | 0.0167178 | 0.00278523 | 0.0150586 | 0.876593 | 0.62545 | 157255 | 11.1 |
| 50 A peak, 30° current angle | 1.06099 | 13.8711 | 0.0212198 | -0.00327202 | 0.0127382 | 0.796756 | 0.53264 | 157255 | 11.6 |
| 50 A peak, 60° current angle | 0.764185 | 43.0153 | 0.0152837 | -0.00743329 | 0.00723208 | 0.65733 | 0.468355 | 157255 | 11.5 |
| 100 A peak, 0° current angle | 2.27633 | 35.9388 | 0.0227633 | 0.00379238 | 0.0292613 | 1.49856 | 1.18414 | 157255 | 11.3 |
| 50 A peak, 0° current angle, magnets at 100 °C | 0.53809 | 45.9487 | 0.0107618 | 0.00179265 | 0.015334 | 0.876855 | 0.626437 | 157255 | 12.2 |

## spm_8p12s_shoed_bread_loaf_constant_tooth

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 2400 rpm | 28.022 | 18.8838 | 0.157679 | 0.0394197 | 1.13582 | 0.0474512 | -0.00034701 | 1.2755 | 1.19552 | 110887 | 16.9 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 30 A rms, 0° current angle | 10.0336 | 6.05143 | 0.236493 | 0.0394121 | 0.00727039 | 1.31445 | 1.21433 | 142243 | 15.4 |

## spm_outer_10p12s_single_layer

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 5.63393 | 5.8401 | 0.0253616 | 0.00507232 | 0.0324593 | 0.0162732 | 3.25384e-05 | 1.88756 | 1.91948 | 81684 | 16.5 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 15 A peak, 0° current angle | 0.568918 | 5.25761 | 0.0379279 | 0.00505657 | 0.000886521 | 1.90264 | 1.93909 | 81630 | 11.2 |
| 15 A peak, 30° current angle | 0.508232 | 7.61954 | 0.0338821 | 0.00476307 | 0.000784399 | 1.8384 | 1.8827 | 81630 | 11.3 |
| 15 A peak, 60° current angle | 0.299479 | 14.5809 | 0.0199653 | 0.00452841 | 0.000459027 | 1.76265 | 1.8125 | 81630 | 11.4 |
| 30 A peak, 0° current angle | 1.12395 | 2.81923 | 0.0374652 | 0.00499486 | 0.00174389 | 1.93069 | 1.96112 | 81630 | 11.5 |
| 15 A peak, 0° current angle, magnets at 100 °C | 0.548697 | 4.85765 | 0.0365798 | 0.00487678 | 0.000918314 | 1.86312 | 1.90651 | 81630 | 11.2 |

## spm_8p12s_concentrated_inset_thin_web

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 17.7578 | 16.3349 | 0.0799384 | 0.0199846 | 1.92673 | 0.684247 | -9.11073e-06 | 1.75375 | 1.64453 | 91929 | 15.3 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 20 A peak, 0° current angle | 2.3905 | 67.8531 | 0.119525 | 0.0199276 | 0.00385401 | 1.7508 | 1.63327 | 92011 | 10.8 |

## spm_8p12s_shoed

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 2400 rpm | 31.1937 | 18.1717 | 0.175526 | 0.0438816 | 1.27941 | 0.339798 | -0.000339483 | 1.45365 | 1.23461 | 100075 | 15.9 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 30 A rms, 0° current angle | 11.1644 | 10.506 | 0.263147 | 0.0438569 | 0.00588531 | 1.47986 | 1.23508 | 100553 | 11.3 |
| 30 A rms, 30° current angle | 9.66157 | 23.3298 | 0.227725 | 0.0408684 | 0.00511925 | 1.46052 | 1.21884 | 100553 | 11.9 |
| 30 A rms, 60° current angle | 5.57622 | 73.1435 | 0.131433 | 0.0386703 | 0.00296625 | 1.4258 | 1.20199 | 100553 | 11.6 |
| 60 A rms, 0° current angle | 22.2927 | 9.0287 | 0.262721 | 0.0437858 | 0.0116374 | 1.56575 | 1.25253 | 100553 | 11.7 |
| 30 A rms, 0° current angle, magnets at 100 °C | 10.1017 | 10.1626 | 0.238101 | 0.0396815 | 0.00598029 | 1.35994 | 1.19236 | 100553 | 11.6 |

## spm_outer_28p24s_multirotor

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 4.82412 | 11.2178 | 0.0217162 | 0.00155115 | 0.0368035 | 0.018371 | -1.6751e-05 | 2.07661 | 1.51271 | 148124 | 33.6 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A peak, 0° current angle | 0.325593 | 11.6326 | 0.0325593 | 0.00155021 | 0.000123562 | 2.07995 | 1.49769 | 144060 | 21.5 |
| 10 A peak, 30° current angle | 0.282347 | 13.4984 | 0.0282347 | 0.00149005 | 0.000107779 | 2.07462 | 1.43014 | 144060 | 22.5 |
| 10 A peak, 60° current angle | 0.162952 | 24.4473 | 0.0162952 | 0.00144348 | 6.2491e-05 | 2.07098 | 1.38016 | 144060 | 23 |
| 20 A peak, 0° current angle | 0.64993 | 6.34991 | 0.0324965 | 0.00154723 | 0.000247072 | 2.07829 | 1.49654 | 144060 | 23 |
| 10 A peak, 0° current angle, magnets at 100 °C | 0.30241 | 6.50568 | 0.030241 | 0.00143981 | 0.000131476 | 2.00835 | 1.39449 | 144060 | 22.4 |

## spm_8p12s_concentrated

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 16.3312 | 11.1042 | 0.0735163 | 0.0183791 | 0.838758 | 0.12352 | 2.74748e-05 | 1.71114 | 1.61539 | 92135 | 15.4 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 20 A peak, 0° current angle | 2.2033 | 32.243 | 0.110165 | 0.0183581 | 0.00280923 | 1.71311 | 1.60219 | 92841 | 10.6 |
| 20 A peak, 30° current angle | 1.91486 | 49.6946 | 0.0957431 | 0.0170095 | 0.00244936 | 1.67149 | 1.554 | 92841 | 11.2 |
| 20 A peak, 60° current angle | 1.10658 | 104.243 | 0.0553289 | 0.0159825 | 0.00141929 | 1.65215 | 1.49624 | 92841 | 11.4 |
| 40 A peak, 0° current angle | 4.38865 | 15.4337 | 0.109716 | 0.018284 | 0.00557715 | 1.71764 | 1.60043 | 92841 | 10.8 |
| 20 A peak, 0° current angle, magnets at 100 °C | 2.00606 | 25.5867 | 0.100303 | 0.016714 | 0.00285985 | 1.57725 | 1.47486 | 92841 | 10.7 |

## spm_4p12s_simple_tight_airgap

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 6.09902 | 23.7653 | 0.0274552 | 0.0137276 | 0.478305 | 0.180965 | 9.21506e-08 | 1.8309 | 1.76085 | 46659 | 6.7 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A rms, 0° current angle | 0.582042 | 81.239 | 0.0411566 | 0.0137189 | 0.000723456 | 1.84066 | 1.79032 | 46195 | 3.2 |

## spm_8p12s_concentrated_constant_tooth

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 14.5177 | 5.92027 | 0.0653528 | 0.0163382 | 1.30817 | 0.423661 | 0.000430484 | 1.68423 | 1.41067 | 91279 | 15.1 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 20 A peak, 0° current angle | 1.95952 | 61.0217 | 0.0979758 | 0.0163296 | 0.00187056 | 1.69396 | 1.39778 | 92583 | 10.6 |

## spm_outer_14p12s_drone

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 0.791291 | 6.45412 | 0.00356206 | 0.000508866 | 0.0105727 | 0.00528755 | 5.95416e-07 | 2.20263 | 1.7069 | 69784 | 17.3 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A peak, 0° current angle | 0.0533828 | 18.6213 | 0.00533828 | 0.000508313 | 4.1513e-05 | 2.20375 | 1.69348 | 66772 | 11.3 |
| 10 A peak, 30° current angle | 0.0467757 | 21.9107 | 0.00467757 | 0.000493197 | 3.65174e-05 | 2.19988 | 1.65214 | 66772 | 11.3 |
| 10 A peak, 60° current angle | 0.0272164 | 39.3408 | 0.00272164 | 0.000481351 | 2.13143e-05 | 2.19907 | 1.62171 | 66772 | 11.5 |
| 20 A peak, 0° current angle | 0.106352 | 8.59224 | 0.00531758 | 0.000506324 | 8.28652e-05 | 2.20145 | 1.68892 | 66772 | 11.4 |
| 10 A peak, 0° current angle, magnets at 100 °C | 0.0509145 | 15.8379 | 0.00509145 | 0.000484787 | 4.49643e-05 | 2.1683 | 1.65204 | 66772 | 11.2 |

## spm_outer_14p12s_drone_bread_loaf_constant_tooth

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 0.680974 | 11.6287 | 0.00306546 | 0.000437923 | 0.00171905 | 0.000846666 | 1.58247e-06 | 2.12651 | 1.53416 | 87360 | 19.7 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A peak, 0° current angle | 0.0458417 | 6.54162 | 0.00458417 | 0.000436522 | 4.69609e-05 | 2.13329 | 1.60677 | 72578 | 11.3 |

## spm_8p12s_concentrated_u_slot

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 14.7256 | 6.10338 | 0.0662884 | 0.0165721 | 1.23952 | 0.393669 | 9.27056e-05 | 1.5581 | 1.18987 | 95335 | 14.6 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 20 A peak, 0° current angle | 1.98797 | 57.7933 | 0.0993985 | 0.0165689 | 0.00191657 | 1.56874 | 1.19636 | 96939 | 10.5 |

## spm_8p12s_concentrated_parallel_slot

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 14.7231 | 6.10417 | 0.0662774 | 0.0165693 | 1.24034 | 0.394111 | 0.000164142 | 1.48548 | 1.20016 | 91191 | 14.3 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 20 A peak, 0° current angle | 1.98759 | 57.8684 | 0.0993793 | 0.0165665 | 0.0019396 | 1.49196 | 1.19814 | 92831 | 10.3 |

## spm_4p12s_simple_touching_ring

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 5.27753 | 25.4818 | 0.0237572 | 0.0118786 | 0.190458 | 0.073814 | 4.83196e-05 | 1.53772 | 1.4534 | 27641 | 4.3 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A rms, 0° current angle | 0.504179 | 38.9789 | 0.0356508 | 0.0118762 | 0.000678482 | 1.5546 | 1.48675 | 24571 | 2.3 |

## ipm_flat_8p12s_fsae_angled_pocket

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 7.05239 | 5.431 | 0.0317469 | 0.00793673 | 0.566998 | 0.282847 | -0.000101074 | 0.491753 | 0.359455 | 59805 | 11.8 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 A peak, 0° current angle | 2.11186 | 25.0589 | 0.0422371 | 0.00703614 | -9.57403e-05 | 0.543805 | 0.346786 | 55069 | 4.9 |

## spm_8p12s_concentrated_tight_airgap

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 17.4049 | 10.1361 | 0.0783497 | 0.0195874 | 1.3864 | 0.275025 | 2.36867e-05 | 1.79924 | 1.69416 | 144591 | 24.4 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 20 A peak, 0° current angle | 2.34671 | 49.8544 | 0.117336 | 0.0195546 | 0.00286602 | 1.80377 | 1.69171 | 146553 | 16.8 |

## ipm_flat_8p12s_fsae_thin_bridge

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 9.58503 | 4.44895 | 0.0431478 | 0.0107869 | 0.682627 | 0.340097 | -0.00054652 | 0.674673 | 0.451751 | 68149 | 14.8 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 A peak, 0° current angle | 3.23713 | 23.9726 | 0.0647426 | 0.0107818 | 0.00394801 | 0.77105 | 0.500761 | 63437 | 5.7 |

## spm_outer_14p12s_drone_tight_airgap

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 0.836404 | 1.76713 | 0.00376514 | 0.000537877 | 0.00799478 | 0.00401673 | -2.60144e-06 | 2.23208 | 1.74525 | 100796 | 26.4 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A peak, 0° current angle | 0.0564165 | 14.6383 | 0.00564165 | 0.000537232 | 4.01342e-05 | 2.23551 | 1.7367 | 100758 | 17.2 |

## spm_8p12s_concentrated_inset

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 16.1405 | 12.9263 | 0.0726577 | 0.0181644 | 0.438772 | 0.0190994 | 4.83518e-05 | 1.70215 | 1.60759 | 92179 | 15 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 20 A peak, 0° current angle | 2.17408 | 12.8336 | 0.108704 | 0.0181005 | 0.00623183 | 1.70341 | 1.59347 | 92903 | 10.8 |
| 20 A peak, 30° current angle | 2.00967 | 27.0983 | 0.100483 | 0.0161714 | 0.00545004 | 1.65784 | 1.53432 | 92903 | 11.4 |

## spm_8p12s_shoed_parallel_slot

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 2400 rpm | 31.2268 | 18.2253 | 0.175713 | 0.0439281 | 1.31855 | 0.357136 | -0.000221877 | 1.3394 | 1.21369 | 98497 | 16.4 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 30 A rms, 0° current angle | 11.1796 | 10.8186 | 0.263506 | 0.0439173 | 0.00608577 | 1.35442 | 1.21543 | 98537 | 11.1 |

## spm_8p12s_concentrated_rectangular

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 12.7542 | 12.3265 | 0.0574142 | 0.0143535 | 1.42781 | 0.361661 | -1.29914e-05 | 1.35573 | 1.29775 | 114415 | 18.1 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 20 A peak, 0° current angle | 1.72251 | 82.5396 | 0.0861256 | 0.0143515 | 0.00274269 | 1.35985 | 1.29745 | 125311 | 13.8 |

## ipm_vshape_8p12s_thin_bridge

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 7.37031 | 25.4434 | 0.0331781 | 0.00829452 | 1.19348 | 0.498962 | 0.000163929 | 0.682827 | 0.354352 | 164611 | 29.5 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 A peak, 0° current angle | 2.55516 | 73.1495 | 0.0511032 | 0.00851516 | 0.0146189 | 1.00992 | 0.726652 | 164427 | 11.8 |

## ipm_vshape_8p12s_deep_apex

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 1.41402 | 6.44499 | 0.00636533 | 0.00159133 | 0.0337726 | 0.0163405 | 5.18813e-06 | 0.112128 | 0.0652466 | 160383 | 27.7 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 A peak, 0° current angle | 0.624656 | 21.2974 | 0.0124931 | 0.00208121 | 0.0149834 | 0.864826 | 0.614904 | 160141 | 11.1 |

## ipm_vshape_8p12s_narrow_angle

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 2.16994 | 24.2629 | 0.00976818 | 0.00244205 | 0.200711 | 0.0921226 | 2.14992e-05 | 0.195729 | 0.0981371 | 157683 | 26 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 A peak, 0° current angle | 0.837334 | 61.3666 | 0.0167467 | 0.00279004 | 0.0151475 | 0.879622 | 0.629309 | 157543 | 10.6 |

## ipm_vshape_8p12s_pocket_offset

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 2.15029 | 16.3566 | 0.00967969 | 0.00241992 | 0.0501334 | 0.0213029 | 9.93963e-06 | 0.183138 | 0.104871 | 157311 | 27.5 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 A peak, 0° current angle | 1.03127 | 23.6438 | 0.0206253 | 0.00343651 | 0.0135664 | 0.823549 | 0.583606 | 157191 | 11 |

## spm_outer_28p24s_multirotor_u_slot

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 4.70994 | 5.73748 | 0.0212022 | 0.00151444 | 0.00984455 | 0.00493425 | -1.08985e-06 | 2.02282 | 1.87107 | 148958 | 33.7 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A peak, 0° current angle | 0.317342 | 4.70403 | 0.0317342 | 0.00151092 | 0.000153889 | 2.02632 | 1.87234 | 145616 | 21.5 |

## spm_8p12s_shoed_constant_tooth

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 2400 rpm | 31.3184 | 18.7686 | 0.176228 | 0.044057 | 1.03546 | 0.121315 | 0.000414145 | 1.40918 | 1.23891 | 100301 | 15.9 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 30 A rms, 0° current angle | 11.2132 | 9.73878 | 0.264298 | 0.0440342 | 0.00625275 | 1.45301 | 1.23499 | 100665 | 11.2 |

## spm_12p36s_distributed

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 120.618 | 24.5077 | 0.54297 | 0.0904951 | 23.9369 | 5.98533 | -0.000265327 | 1.53876 | 1.45576 | 479385 | 54.6 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 A peak, 0° current angle | 6.51535 | 374.247 | 0.814419 | 0.0904909 | 0.00183616 | 1.54602 | 1.4514 | 445035 | 44.6 |

## spm_8p12s_concentrated_bread_loaf

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 15.3908 | 11.9426 | 0.069283 | 0.0173207 | 0.803213 | 0.122615 | -9.87756e-06 | 1.62369 | 1.52636 | 113289 | 18.2 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 20 A peak, 0° current angle | 2.07686 | 33.469 | 0.103843 | 0.0173054 | 0.00333159 | 1.6216 | 1.52635 | 123937 | 13.5 |

## spm_outer_14p12s_drone_bread_loaf

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 0.690302 | 10.9067 | 0.00310745 | 0.000443921 | 0.00129608 | 0.000635653 | -2.87964e-06 | 2.11811 | 1.55459 | 87170 | 19.8 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A peak, 0° current angle | 0.0464314 | 5.55883 | 0.00464314 | 0.000442181 | 4.69757e-05 | 2.1304 | 1.62837 | 72956 | 11 |
