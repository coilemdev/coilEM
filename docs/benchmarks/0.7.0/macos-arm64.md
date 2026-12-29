# coilEM 0.7.0 benchmark 2.1.3 on macos-arm64

Solved every cell. Torque is the weighted stress tensor. These are coilEM's own values: the run holds no reference value and gives no verdict. The meshes are made by MagnetoMesh.

For now a distributed winding needs the very fine mesh for accuracy: the motors with a distributed winding are solved on it in every cell.

For cogging torque below 2 % of rated torque, use the Very fine value. If only the Normal value is available, the Very fine solve is still needed.

Experimental geometry, with no qualification record yet: arc with radial magnetization (4 motors); bread_loaf (7 motors); constant_width_tooth (7 motors); inset_arc (4 motors); parallel_slot (6 motors); rectangular (3 motors); round_bottom (8 motors).

Cells: 207 complete.

## spm_4p12s_simple_inset

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 4.96723 | 14.0696 | 0.0223604 | 0.0111802 | 0.182024 | 0.0842267 | -6.96392e-05 | 1.49477 | 1.42892 | 28865 | 6.5 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A rms, 0° current angle | 0.474371 | 42.3288 | 0.0335431 | 0.0111757 | 0.00121196 | 1.50656 | 1.51342 | 25365 | 3.1 |
| 10 A rms, 30° current angle | 0.419995 | 29.4336 | 0.0296981 | 0.0108157 | 0.00105476 | 1.47114 | 1.45822 | 25365 | 3.2 |

## spm_4p12s_simple_radial_ring

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 5.22646 | 22.6017 | 0.0235274 | 0.0117637 | 0.220369 | 0.102477 | 2.26055e-06 | 1.50532 | 1.44731 | 28735 | 6.2 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A rms, 0° current angle | 0.499176 | 44.8576 | 0.0352971 | 0.0117612 | 0.000676908 | 1.53658 | 1.48098 | 25255 | 3.1 |

## spm_outer_14p12s_drone_bread_loaf_thin_edge

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 0.637155 | 9.473 | 0.0028682 | 0.000409743 | 0.000828723 | 0.000403293 | -2.30072e-06 | 2.08183 | 1.43835 | 85122 | 32.6 |
| Cogging torque, very fine mesh |  |  |  |  | 0.000809869 | 0.00039517 | 1.1453e-08 |  |  | 263504 | 113.6 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A peak, 0° current angle | 0.0428407 | 4.09584 | 0.00428407 | 0.000407951 | 5.18714e-05 | 2.0888 | 1.51777 | 70494 | 22.2 |

## spm_8p12s_shoed_parallel_slot_narrow_mouth

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 2400 rpm | 31.3406 | 19.3212 | 0.176353 | 0.0440881 | 0.130154 | 0.0618237 | 0.000149299 | 1.16031 | 1.23073 | 96861 | 36.2 |
| Cogging torque, very fine mesh |  |  |  |  | 0.131203 | 0.0618577 | -1.8822e-05 |  |  | 300149 | 69.4 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 30 A rms, 0° current angle | 11.2115 | 8.60225 | 0.264258 | 0.0439929 | 0.0153315 | 1.49769 | 1.25622 | 96413 | 23.9 |

## ipm_flat_24s16p_industrial

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 28.9341 | 3.6423 | 0.130249 | 0.0162811 | 1.70319 | 0.840712 | 0.000198669 | 0.560459 | 0.342446 | 129595 | 25.4 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 100 A peak, 0° current angle | 19.5631 | 12.68 | 0.195631 | 0.0163005 | 0.0175053 | 0.811021 | 0.512758 | 119597 | 9.1 |
| 100 A peak, 30° current angle | 17.6277 | 10.8743 | 0.176277 | 0.00822227 | 0.0151332 | 0.637809 | 0.430518 | 119597 | 9.9 |
| 100 A peak, 60° current angle | 10.4609 | 9.81881 | 0.104609 | 0.00232208 | 0.008723 | 0.510476 | 0.306149 | 119597 | 9.5 |
| 200 A peak, 0° current angle | 39.307 | 10.4075 | 0.196535 | 0.0163761 | 0.0349762 | 1.32093 | 0.748994 | 119597 | 9.7 |
| 100 A peak, 0° current angle, magnets at 100 °C | 16.8294 | 11.8921 | 0.168294 | 0.0140231 | 0.0175701 | 0.763581 | 0.47781 | 119597 | 9.3 |

## spm_4p12s_simple

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 5.00068 | 11.9989 | 0.022511 | 0.0112555 | 0.145736 | 0.0690325 | -8.2041e-06 | 1.49726 | 1.43369 | 28803 | 3.6 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A rms, 0° current angle | 0.477529 | 30.7436 | 0.0337664 | 0.0112527 | 0.000675285 | 1.50651 | 1.46605 | 25363 | 1.7 |
| 10 A rms, 30° current angle | 0.413832 | 19.1123 | 0.0292623 | 0.0109216 | 0.000586364 | 1.4709 | 1.41862 | 25363 | 1.7 |
| 10 A rms, 60° current angle | 0.23899 | 12.7196 | 0.0168992 | 0.010676 | 0.000339095 | 1.46309 | 1.37677 | 25363 | 1.6 |
| 20 A rms, 0° current angle | 0.954558 | 19.0059 | 0.0337487 | 0.0112467 | 0.00134928 | 1.57205 | 1.51268 | 25363 | 1.6 |
| 10 A rms, 0° current angle, magnets at 100 °C | 0.43317 | 26.8916 | 0.0306297 | 0.0102058 | 0.000682755 | 1.38496 | 1.3485 | 25363 | 1.6 |
| 15 A plateau, six-step | 0.57317 | 32.6335 |  |  |  | 1.47842 | 1.4212 | 28803 | 4.6 |

## spm_outer_30p27s_hub

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 32.97 | 12.3676 | 0.148417 | 0.00989448 | 0.049881 | 0.0248651 | -3.59438e-05 | 2.1304 | 1.5018 | 190176 | 73.3 |
| Cogging torque, very fine mesh |  |  |  |  | 0.0454215 | 0.0227036 | 8.58573e-05 |  |  | 582024 | 122.8 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 20 A peak, 0° current angle | 4.44861 | 3.0456 | 0.22243 | 0.00988477 | 0.00106043 | 2.13142 | 1.51045 | 187136 | 36.5 |
| 20 A peak, 30° current angle | 3.8515 | 4.34649 | 0.192575 | 0.00934736 | 0.000926209 | 2.12504 | 1.42768 | 187136 | 41.9 |
| 20 A peak, 60° current angle | 2.21871 | 8.72037 | 0.110935 | 0.0089293 | 0.000537345 | 2.12249 | 1.36137 | 187136 | 38.9 |
| 40 A peak, 0° current angle | 8.8691 | 2.97735 | 0.221727 | 0.0098537 | 0.0021201 | 2.13381 | 1.51779 | 187136 | 37.9 |
| 20 A peak, 0° current angle, magnets at 100 °C | 4.12746 | 2.82721 | 0.206373 | 0.0091713 | 0.00112099 | 2.07319 | 1.41976 | 187136 | 37.3 |

## spm_8p48s_chorded

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 112.568 | 11.073 | 0.506735 | 0.126684 | 16.0681 | 6.15266 | 0.000241775 | 1.63705 | 1.3585 | 514775 | 78.1 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 A peak, 0° current angle | 6.08037 | 258.476 | 0.760046 | 0.126687 | 0.00202787 | 1.63689 | 1.35407 | 469505 | 57.7 |
| 8 A peak, 30° current angle | 5.27044 | 285.742 | 0.658806 | 0.125786 | 0.00176095 | 1.6276 | 1.34663 | 469505 | 59.8 |
| 8 A peak, 60° current angle | 3.0451 | 481.131 | 0.380638 | 0.12512 | 0.00103297 | 1.62157 | 1.3404 | 469505 | 57.9 |
| 16 A peak, 0° current angle | 12.1616 | 129.954 | 0.7601 | 0.126687 | 0.0040121 | 1.6351 | 1.35126 | 469505 | 58.9 |
| 8 A peak, 0° current angle, magnets at 100 °C | 5.54275 | 218.048 | 0.692844 | 0.115483 | 0.00202941 | 1.51374 | 1.26466 | 469505 | 60 |

## ipm_flat_12s10p_fscw

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 23.4684 | 18.7264 | 0.105645 | 0.021129 | 0.999203 | 0.4994 | -4.43778e-05 | 1.06344 | 0.903573 | 116713 | 26.3 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 30 A peak, 0° current angle | 4.77128 | 22.3044 | 0.159043 | 0.0212016 | 0.0117885 | 1.17781 | 1.12346 | 117109 | 9.8 |
| 30 A peak, 30° current angle | 4.4495 | 23.5381 | 0.148317 | 0.0169665 | 0.0101564 | 1.10144 | 1.04408 | 117109 | 9.4 |
| 30 A peak, 60° current angle | 2.70266 | 44.0997 | 0.0900888 | 0.0138986 | 0.00584399 | 1.05258 | 0.895891 | 117109 | 9.4 |
| 60 A peak, 0° current angle | 9.58766 | 13.8003 | 0.159794 | 0.0213012 | 0.0230518 | 1.5418 | 1.2894 | 117109 | 9.9 |
| 30 A peak, 0° current angle, magnets at 100 °C | 4.13084 | 20.5809 | 0.137695 | 0.0183536 | 0.0119322 | 1.08676 | 1.06332 | 117109 | 9.3 |

## spm_8p12s_shoed_round_bottom_narrow_mouth

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 2400 rpm | 31.1136 | 19.2095 | 0.175076 | 0.0437689 | 0.140504 | 0.062743 | -0.000295764 | 1.14424 | 1.24207 | 98703 | 13.9 |
| Cogging torque, very fine mesh |  |  |  |  | 0.140993 | 0.0628467 | -3.84918e-05 |  |  | 305285 | 47.2 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 30 A rms, 0° current angle | 11.1398 | 7.08667 | 0.262568 | 0.0437653 | 0.0196147 | 1.68062 | 1.26841 | 98313 | 12.7 |

## ipm_flat_4p12s_micro

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 0.451968 | 8.3156 | 0.00203457 | 0.00101729 | 0.00147313 | 0.000738232 | 2.35999e-06 | 0.200348 | 0.199889 | 51817 | 5.6 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 5 A rms, 0° current angle | 0.0215795 | 13.6007 | 0.0030518 | 0.00101702 | 0.000339164 | 0.239921 | 0.216616 | 47501 | 3 |
| 5 A rms, 30° current angle | 0.0191373 | 11.8162 | 0.00270642 | 0.000871948 | 0.00029358 | 0.203622 | 0.183354 | 47501 | 3.1 |
| 5 A rms, 60° current angle | 0.0112386 | 15.1282 | 0.00158938 | 0.000765816 | 0.000169429 | 0.169754 | 0.150381 | 47501 | 3 |
| 10 A rms, 0° current angle | 0.0431762 | 12.2222 | 0.00305302 | 0.00101748 | 0.000678407 | 0.307902 | 0.250236 | 47501 | 3.1 |
| 5 A rms, 0° current angle, magnets at 100 °C | 0.0162392 | 13.0363 | 0.00229656 | 0.000765353 | 0.000340054 | 0.195838 | 0.170245 | 47501 | 3 |

## spm_8p12s_concentrated_rectangular_widest

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 11.8295 | 24.5615 | 0.0532514 | 0.0133129 | 1.61671 | 0.450929 | -1.24852e-05 | 1.24213 | 1.15914 | 110663 | 17.3 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 20 A peak, 0° current angle | 1.59783 | 101.093 | 0.0798915 | 0.0133123 | 0.00256995 | 1.25304 | 1.17156 | 121371 | 13 |

## spm_8p12s_shoed_constant_tooth_narrow_mouth

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 2400 rpm | 31.3924 | 19.3183 | 0.176644 | 0.0441611 | 0.183214 | 0.0859259 | -0.000147488 | 1.26505 | 1.22944 | 99705 | 15.9 |
| Cogging torque, very fine mesh |  |  |  |  | 0.183136 | 0.0854713 | -6.16269e-06 |  |  | 304349 | 47.2 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 30 A rms, 0° current angle | 11.2429 | 8.49579 | 0.264997 | 0.044121 | 0.00966626 | 1.45095 | 1.23785 | 99763 | 11 |

## spm_outer_28p24s_multirotor_u_slot_narrow_mouth

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 5.13647 | 11.4139 | 0.0231222 | 0.00165159 | 0.00209434 | 0.00101858 | 1.51243e-05 | 1.79162 | 1.56886 | 145746 | 29.6 |
| Cogging torque, very fine mesh |  |  |  |  | 0.00211756 | 0.00106321 | 4.05416e-06 |  |  | 450400 | 84.5 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A peak, 0° current angle | 0.342714 | 1.97105 | 0.0342714 | 0.00163133 | 0.000354071 | 1.8917 | 1.62675 | 142990 | 20.7 |

## spm_outer_12p9s_micro

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 0.454066 | 7.22098 | 0.00204402 | 0.00034067 | 0.0380661 | 0.0191878 | 3.38254e-07 | 2.19678 | 1.48084 | 52998 | 10.8 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 5 A peak, 0° current angle | 0.015336 | 248.043 | 0.00306721 | 0.000340719 | 2.1338e-05 | 2.20307 | 1.47854 | 49126 | 6.4 |
| 5 A peak, 30° current angle | 0.0132134 | 300.055 | 0.00264268 | 0.000328289 | 1.85108e-05 | 2.20311 | 1.4143 | 49126 | 5.4 |
| 5 A peak, 60° current angle | 0.00759531 | 536.869 | 0.00151906 | 0.000318959 | 1.06969e-05 | 2.19998 | 1.36663 | 49126 | 5.3 |
| 10 A peak, 0° current angle | 0.030659 | 124.292 | 0.0030659 | 0.000340587 | 4.27015e-05 | 2.21462 | 1.47824 | 49126 | 6.4 |
| 5 A peak, 0° current angle, magnets at 100 °C | 0.0143243 | 199.495 | 0.00286485 | 0.00031823 | 2.28586e-05 | 2.16571 | 1.38681 | 49126 | 6.4 |

## spm_8p12s_shoed_round_bottom

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 2400 rpm | 31.208 | 18.1885 | 0.175607 | 0.0439017 | 1.31012 | 0.353867 | -0.000385885 | 1.51582 | 1.23093 | 103325 | 16.8 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 30 A rms, 0° current angle | 11.1698 | 10.6875 | 0.263274 | 0.0438772 | 0.00579105 | 1.55248 | 1.23224 | 104187 | 10.9 |

## spm_8p12s_shoed_inset

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 2400 rpm | 30.7378 | 20.5402 | 0.172961 | 0.0432402 | 2.67442 | 0.744997 | -0.000389559 | 1.44174 | 1.23223 | 100035 | 18.3 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 30 A rms, 0° current angle | 10.9975 | 29.4544 | 0.259214 | 0.0432204 | 0.0120605 | 1.46869 | 1.25454 | 100757 | 12.4 |
| 30 A rms, 30° current angle | 9.92405 | 21.3783 | 0.233912 | 0.0389935 | 0.0104649 | 1.44802 | 1.23335 | 100757 | 13.4 |

## spm_8p12s_concentrated_bread_loaf_thin_edge

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 13.4093 | 8.30299 | 0.0603631 | 0.0150908 | 0.245975 | 0.117639 | -2.28841e-05 | 1.44008 | 1.33615 | 113261 | 19.2 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 20 A peak, 0° current angle | 1.80977 | 18.4003 | 0.0904885 | 0.0150804 | 0.0035315 | 1.45177 | 1.33951 | 123881 | 15.3 |

## spm_8p24s_distributed

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 121.253 | 27.6654 | 0.54583 | 0.136458 | 23.481 | 4.26552 | -1.95139e-05 | 1.54968 | 1.46704 | 422727 | 67.8 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 A peak, 0° current angle | 6.55016 | 357.798 | 0.81877 | 0.136453 | 0.00267461 | 1.55463 | 1.46855 | 400229 | 53.7 |
| 8 A peak, 30° current angle | 5.67679 | 380.021 | 0.709599 | 0.135214 | 0.00231876 | 1.53979 | 1.45457 | 400229 | 57.2 |
| 8 A peak, 60° current angle | 3.27921 | 616.385 | 0.409901 | 0.134301 | 0.00133977 | 1.52568 | 1.44363 | 400229 | 56.3 |
| 16 A peak, 0° current angle | 13.0993 | 178.76 | 0.818708 | 0.136444 | 0.00534891 | 1.56487 | 1.46667 | 400229 | 56.7 |
| 8 A peak, 0° current angle, magnets at 100 °C | 5.96168 | 310.223 | 0.74521 | 0.124192 | 0.00270518 | 1.41743 | 1.34523 | 400229 | 57.8 |

## ipm_vshape_8p12s_wide_angle

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 1.84295 | 8.01967 | 0.00829617 | 0.00207404 | 0.061645 | 0.0275724 | 9.4431e-06 | 0.151922 | 0.086605 | 153533 | 24.4 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 A peak, 0° current angle | 0.744897 | 27.4793 | 0.0148979 | 0.00248198 | 0.0149898 | 0.867035 | 0.615881 | 153397 | 10.5 |

## ipm_flat_8p12s_fsae

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 7.68184 | 3.58482 | 0.0345804 | 0.00864511 | 0.269806 | 0.134365 | 8.74772e-05 | 0.545649 | 0.363014 | 59793 | 11.7 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 A peak, 0° current angle | 2.59388 | 13.5431 | 0.0518776 | 0.00864224 | 0.00392778 | 0.646545 | 0.426011 | 55041 | 4.5 |
| 50 A peak, 30° current angle | 2.29364 | 11.9088 | 0.0458727 | 0.00686142 | 0.00339872 | 0.58961 | 0.380992 | 55041 | 4.6 |
| 50 A peak, 60° current angle | 1.34429 | 12.0396 | 0.0268858 | 0.00555926 | 0.00196118 | 0.539944 | 0.318183 | 55041 | 4.6 |
| 100 A peak, 0° current angle | 5.19358 | 10.31 | 0.0519358 | 0.00865279 | 0.00785418 | 0.769622 | 0.532596 | 55041 | 4.9 |
| 50 A peak, 0° current angle, magnets at 100 °C | 2.24029 | 12.1694 | 0.0448057 | 0.00746437 | 0.00394441 | 0.581967 | 0.384772 | 55041 | 4.4 |

## spm_8p12s_reference

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 40.0452 | 11.0462 | 0.180267 | 0.0450667 | 26.0287 | 11.3685 | -0.000680178 | 1.91281 | 1.56341 | 96949 | 16.1 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 A rms, 30° current angle | 16.5945 | 142.575 | 0.234682 | 0.0416443 | 0.00609489 | 1.89564 | 1.5022 | 97375 | 12 |
| 50 A plateau, six-step | 14.5665 | 175.826 |  |  |  | 1.9203 | 1.56316 | 96949 | 16.2 |

## spm_8p48s_distributed

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 116.539 | 13.4998 | 0.524611 | 0.131153 | 16.0681 | 6.15266 | 0.000241775 | 1.63705 | 1.3585 | 514775 | 78.9 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 A peak, 0° current angle | 6.29454 | 259.266 | 0.786817 | 0.131149 | 0.00216782 | 1.64029 | 1.35188 | 469505 | 65.6 |
| 8 A peak, 30° current angle | 5.45571 | 284.931 | 0.681963 | 0.130173 | 0.00187999 | 1.62881 | 1.34504 | 469505 | 65.2 |
| 8 A peak, 60° current angle | 3.15134 | 469.727 | 0.393917 | 0.129454 | 0.00108634 | 1.62191 | 1.33895 | 469505 | 65.9 |
| 16 A peak, 0° current angle | 12.5891 | 135.103 | 0.786816 | 0.131139 | 0.00433712 | 1.64121 | 1.3503 | 469505 | 68.1 |
| 8 A peak, 0° current angle, magnets at 100 °C | 5.73813 | 219.401 | 0.717267 | 0.119553 | 0.00219958 | 1.51817 | 1.26386 | 469505 | 66.4 |

## ipm_flat_8p12s_fsae_constant_tooth

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 6.93178 | 2.21917 | 0.031204 | 0.00780099 | 0.273389 | 0.136031 | 0.000327377 | 0.539537 | 0.31926 | 59785 | 11.2 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 A peak, 0° current angle | 2.3377 | 11.8956 | 0.046754 | 0.00779446 | 0.00297689 | 0.579223 | 0.362508 | 54781 | 4.4 |

## spm_outer_10p12s_single_layer_parallel_slot

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 5.56619 | 4.54289 | 0.0250566 | 0.00501133 | 0.0359778 | 0.018111 | 1.15273e-05 | 1.93132 | 1.95408 | 81864 | 16.4 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 15 A peak, 0° current angle | 0.561873 | 5.71323 | 0.0374582 | 0.00499388 | 0.00087662 | 1.93359 | 1.95377 | 81728 | 11.4 |

## spm_8p12s_concentrated_radial

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 16.1821 | 8.89024 | 0.0728451 | 0.0182113 | 1.35706 | 0.311842 | 4.57947e-06 | 1.68581 | 1.59302 | 92131 | 14.7 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 20 A peak, 0° current angle | 2.18319 | 60.7947 | 0.10916 | 0.0181918 | 0.00282022 | 1.6879 | 1.57895 | 92839 | 10.3 |

## ipm_vshape_8p12s_u_slot

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 1.8074 | 14.2068 | 0.00813614 | 0.00203404 | 0.168916 | 0.0800559 | 7.53992e-06 | 0.12547 | 0.0940574 | 159495 | 27.4 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 A peak, 0° current angle | 0.6821 | 47.265 | 0.013642 | 0.00227304 | 0.011078 | 0.625371 | 0.524392 | 159635 | 10.4 |

## ipm_flat_8p12s_fsae_parallel_slot

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 6.98505 | 1.91539 | 0.0314438 | 0.00786094 | 0.263156 | 0.130725 | 0.000173341 | 0.448595 | 0.298582 | 60545 | 11.1 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 A peak, 0° current angle | 2.35643 | 11.44 | 0.0471286 | 0.00785646 | 0.00302067 | 0.502 | 0.346481 | 55327 | 4.4 |

## spm_outer_14p12s_drone_rectangular

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 0.729712 | 10.4936 | 0.00328486 | 0.000469266 | 0.00587539 | 0.00294405 | -3.34055e-06 | 2.15828 | 1.62511 | 85190 | 18.6 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A peak, 0° current angle | 0.049235 | 11.4313 | 0.0049235 | 0.000468814 | 4.29483e-05 | 2.16037 | 1.61211 | 79970 | 11.9 |

## spm_8p24s_distributed_parallel_slot

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 110.768 | 30.8517 | 0.498632 | 0.124658 | 112.515 | 39.2697 | 0.000276396 | 1.35367 | 1.19693 | 425367 | 65.8 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 A peak, 0° current angle | 5.98259 | 1878.12 | 0.747824 | 0.124657 | 0.00186467 | 1.35527 | 1.19075 | 402001 | 51.5 |

## spm_outer_14p12s_drone_round_bottom

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 0.794284 | 6.78338 | 0.00357553 | 0.000510791 | 0.0106866 | 0.00534789 | 2.51274e-06 | 2.21036 | 1.73031 | 70864 | 15.5 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A peak, 0° current angle | 0.0535878 | 18.738 | 0.00535878 | 0.000510271 | 4.13979e-05 | 2.20914 | 1.73168 | 67888 | 10.3 |

## spm_outer_14p12s_drone_constant_tooth

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 0.778809 | 6.59309 | 0.00350587 | 0.000500839 | 0.0103629 | 0.00520032 | -9.84926e-06 | 2.20496 | 1.68144 | 70500 | 17.3 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A peak, 0° current angle | 0.0525414 | 18.6943 | 0.00525414 | 0.000500275 | 4.13328e-05 | 2.21047 | 1.66778 | 67046 | 11.3 |

## spm_14p12s_high_pole

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 2000 rpm | 14.9873 | 10.3151 | 0.1012 | 0.0144571 | 0.0676066 | 0.0332258 | -2.55093e-05 | 1.43365 | 1.11267 | 62689 | 23.5 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 20 A plateau, six-step | 3.3448 | 13.451 | 1.45375 | 1.10801 | 62689 | 20.9 |

## spm_outer_14p12s_drone_radial

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 0.806372 | 5.22082 | 0.00362995 | 0.000518564 | 0.01166 | 0.00583975 | 1.15808e-06 | 2.21769 | 1.72225 | 69784 | 18.8 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A peak, 0° current angle | 0.0543985 | 21.1148 | 0.00543985 | 0.00051799 | 4.09411e-05 | 2.21871 | 1.7118 | 66774 | 12.7 |

## spm_8p24s_distributed_filleted_slot

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 110.773 | 30.8498 | 0.498655 | 0.124664 | 112.512 | 39.27 | 0.000401101 | 1.36437 | 1.21856 | 455475 | 71.8 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 A peak, 0° current angle | 5.98415 | 1877.47 | 0.748019 | 0.124663 | 0.00186205 | 1.3645 | 1.21365 | 425137 | 54 |

## spm_4p12s_simple_bread_loaf

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 4.0624 | 14.0827 | 0.0182872 | 0.00914361 | 0.0556209 | 0.01127 | -2.00421e-05 | 1.25054 | 1.25825 | 27825 | 3.3 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A rms, 0° current angle | 0.388051 | 13.6729 | 0.0274393 | 0.00914471 | 0.000814431 | 1.23773 | 1.28296 | 41765 | 2.2 |

## ipm_vshape_8p12s

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 2.15029 | 16.358 | 0.00967972 | 0.00241993 | 0.0501075 | 0.0212974 | 1.52075e-05 | 0.191701 | 0.099496 | 157249 | 27.2 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 A peak, 0° current angle | 0.835891 | 45.0292 | 0.0167178 | 0.00278522 | 0.0150586 | 0.876593 | 0.625452 | 157211 | 11.1 |
| 50 A peak, 30° current angle | 1.06099 | 13.8717 | 0.0212197 | -0.00327202 | 0.0127382 | 0.796756 | 0.532636 | 157211 | 13.1 |
| 50 A peak, 60° current angle | 0.764179 | 43.0144 | 0.0152836 | -0.00743329 | 0.00723208 | 0.657329 | 0.468353 | 157211 | 12.1 |
| 100 A peak, 0° current angle | 2.27633 | 35.9364 | 0.0227633 | 0.00379237 | 0.0292613 | 1.49856 | 1.18414 | 157211 | 12.5 |
| 50 A peak, 0° current angle, magnets at 100 °C | 0.538088 | 45.9512 | 0.0107618 | 0.00179265 | 0.015334 | 0.876854 | 0.626436 | 157211 | 14.6 |

## spm_8p12s_shoed_bread_loaf_constant_tooth

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 2400 rpm | 28.022 | 18.8838 | 0.157679 | 0.0394197 | 1.13582 | 0.0474511 | -0.00034702 | 1.2755 | 1.19552 | 110887 | 19.2 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 30 A rms, 0° current angle | 10.0336 | 6.05143 | 0.236493 | 0.0394121 | 0.0072704 | 1.31445 | 1.21433 | 142253 | 16.1 |

## spm_outer_10p12s_single_layer

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 5.63393 | 5.8401 | 0.0253616 | 0.00507232 | 0.0324596 | 0.0162733 | 3.2356e-05 | 1.88756 | 1.91948 | 81682 | 17.4 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 15 A peak, 0° current angle | 0.568918 | 5.25754 | 0.0379278 | 0.00505656 | 0.000886521 | 1.90264 | 1.93909 | 81628 | 11.5 |
| 15 A peak, 30° current angle | 0.508232 | 7.62015 | 0.0338821 | 0.00476307 | 0.000784399 | 1.8384 | 1.8827 | 81628 | 11.5 |
| 15 A peak, 60° current angle | 0.299479 | 14.5809 | 0.0199652 | 0.00452841 | 0.000459028 | 1.76265 | 1.8125 | 81628 | 11.3 |
| 30 A peak, 0° current angle | 1.12395 | 2.81914 | 0.0374651 | 0.00499486 | 0.00174389 | 1.93069 | 1.96112 | 81628 | 13.3 |
| 15 A peak, 0° current angle, magnets at 100 °C | 0.548697 | 4.85736 | 0.0365798 | 0.00487678 | 0.000918314 | 1.86312 | 1.90651 | 81628 | 11.4 |

## spm_8p12s_concentrated_inset_thin_web

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 17.7579 | 16.3349 | 0.0799384 | 0.0199846 | 1.92674 | 0.684251 | -9.31579e-06 | 1.75375 | 1.64453 | 91921 | 15.8 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 20 A peak, 0° current angle | 2.39049 | 67.8537 | 0.119525 | 0.0199276 | 0.003854 | 1.7508 | 1.63327 | 92027 | 11.9 |

## spm_8p12s_shoed

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 2400 rpm | 31.1937 | 18.1717 | 0.175526 | 0.0438816 | 1.27941 | 0.3398 | -0.000315282 | 1.45352 | 1.23746 | 100055 | 17 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 30 A rms, 0° current angle | 11.1644 | 10.5064 | 0.263148 | 0.043857 | 0.00588553 | 1.47986 | 1.23508 | 100557 | 11.6 |
| 30 A rms, 30° current angle | 9.66162 | 23.3297 | 0.227727 | 0.0408685 | 0.00511943 | 1.46052 | 1.21884 | 100557 | 12.2 |
| 30 A rms, 60° current angle | 5.57627 | 73.1431 | 0.131434 | 0.0386703 | 0.00296638 | 1.42562 | 1.20199 | 100557 | 12 |
| 60 A rms, 0° current angle | 22.2927 | 9.02923 | 0.262722 | 0.0437859 | 0.0116376 | 1.5661 | 1.25253 | 100557 | 12.5 |
| 30 A rms, 0° current angle, magnets at 100 °C | 10.1018 | 10.1632 | 0.238101 | 0.0396815 | 0.00598041 | 1.35937 | 1.19236 | 100557 | 12.2 |

## spm_outer_28p24s_multirotor

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 4.82412 | 11.2178 | 0.0217161 | 0.00155115 | 0.0368024 | 0.0183715 | -1.43825e-05 | 2.07635 | 1.51272 | 148134 | 36.4 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A peak, 0° current angle | 0.325593 | 11.6423 | 0.0325593 | 0.00155021 | 0.000123563 | 2.07984 | 1.49765 | 144058 | 23.2 |
| 10 A peak, 30° current angle | 0.282348 | 13.5101 | 0.0282348 | 0.00149005 | 0.00010778 | 2.07462 | 1.4301 | 144058 | 26.3 |
| 10 A peak, 60° current angle | 0.162952 | 24.468 | 0.0162952 | 0.00144348 | 6.24919e-05 | 2.0709 | 1.38014 | 144058 | 25.5 |
| 20 A peak, 0° current angle | 0.649929 | 6.35449 | 0.0324965 | 0.00154722 | 0.000247073 | 2.07839 | 1.49654 | 144058 | 24.6 |
| 10 A peak, 0° current angle, magnets at 100 °C | 0.30241 | 6.51515 | 0.030241 | 0.00143981 | 0.000131477 | 2.00834 | 1.39447 | 144058 | 26.9 |

## spm_8p12s_concentrated

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 16.3312 | 11.1042 | 0.0735163 | 0.0183791 | 0.838762 | 0.123522 | 2.99514e-05 | 1.71114 | 1.61539 | 92131 | 17.2 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 20 A peak, 0° current angle | 2.2033 | 32.2423 | 0.110165 | 0.0183581 | 0.00280923 | 1.71311 | 1.60219 | 92839 | 11.6 |
| 20 A peak, 30° current angle | 1.91486 | 49.6953 | 0.0957431 | 0.0170095 | 0.00244936 | 1.67141 | 1.554 | 92839 | 11.6 |
| 20 A peak, 60° current angle | 1.10658 | 104.244 | 0.0553288 | 0.0159825 | 0.00141928 | 1.65215 | 1.49624 | 92839 | 11.9 |
| 40 A peak, 0° current angle | 4.38865 | 15.4336 | 0.109716 | 0.018284 | 0.00557715 | 1.71764 | 1.60043 | 92839 | 12.7 |
| 20 A peak, 0° current angle, magnets at 100 °C | 2.00605 | 25.587 | 0.100303 | 0.016714 | 0.00285984 | 1.57725 | 1.47486 | 92839 | 12.3 |

## spm_4p12s_simple_tight_airgap

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 6.09902 | 23.7652 | 0.0274552 | 0.0137276 | 0.478302 | 0.180966 | 2.86203e-06 | 1.83028 | 1.76085 | 46661 | 6.5 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A rms, 0° current angle | 0.582042 | 81.2389 | 0.0411566 | 0.0137189 | 0.000723456 | 1.84066 | 1.79032 | 46197 | 2.8 |

## spm_8p12s_concentrated_constant_tooth

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 14.5177 | 5.92039 | 0.0653528 | 0.0163382 | 1.30809 | 0.423659 | 0.000420149 | 1.6845 | 1.41067 | 91265 | 17.8 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 20 A peak, 0° current angle | 1.95951 | 61.0224 | 0.0979757 | 0.0163296 | 0.00187056 | 1.69392 | 1.39778 | 92591 | 12 |

## spm_outer_14p12s_drone

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 0.791291 | 6.45418 | 0.00356206 | 0.000508866 | 0.0105724 | 0.00528762 | 6.47009e-07 | 2.20276 | 1.7069 | 69784 | 19.4 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A peak, 0° current angle | 0.0533827 | 18.6132 | 0.00533827 | 0.000508313 | 4.15131e-05 | 2.20375 | 1.69348 | 66774 | 12.6 |
| 10 A peak, 30° current angle | 0.0467757 | 21.9014 | 0.00467757 | 0.000493197 | 3.65175e-05 | 2.19988 | 1.65214 | 66774 | 12.2 |
| 10 A peak, 60° current angle | 0.0272164 | 39.3249 | 0.00272164 | 0.000481351 | 2.13144e-05 | 2.19886 | 1.62171 | 66774 | 12.1 |
| 20 A peak, 0° current angle | 0.106352 | 8.58779 | 0.00531758 | 0.000506324 | 8.28653e-05 | 2.20145 | 1.68891 | 66774 | 11.9 |
| 10 A peak, 0° current angle, magnets at 100 °C | 0.0509144 | 15.8324 | 0.00509144 | 0.000484786 | 4.49645e-05 | 2.16772 | 1.65204 | 66774 | 12.9 |

## spm_outer_14p12s_drone_bread_loaf_constant_tooth

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 0.680974 | 11.6287 | 0.00306546 | 0.000437923 | 0.00171934 | 0.000846685 | 1.30927e-06 | 2.12674 | 1.53416 | 87366 | 21.8 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A peak, 0° current angle | 0.0458377 | 6.4196 | 0.00458377 | 0.000436519 | 4.69787e-05 | 2.13398 | 1.6068 | 72580 | 12.5 |

## spm_8p12s_concentrated_u_slot

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 14.7256 | 6.10353 | 0.0662885 | 0.0165721 | 1.23945 | 0.393668 | 8.48334e-05 | 1.55785 | 1.18987 | 95339 | 16.6 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 20 A peak, 0° current angle | 1.98797 | 57.7904 | 0.0993985 | 0.0165689 | 0.00191657 | 1.56848 | 1.19636 | 96931 | 11.1 |

## spm_8p12s_concentrated_parallel_slot

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 14.7231 | 6.10428 | 0.0662774 | 0.0165693 | 1.24027 | 0.394108 | 0.000154787 | 1.48542 | 1.20016 | 91171 | 16.5 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 20 A peak, 0° current angle | 1.98759 | 57.8669 | 0.0993793 | 0.0165665 | 0.00193959 | 1.49152 | 1.19814 | 92815 | 11.6 |

## spm_4p12s_simple_touching_ring

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 5.27753 | 25.4818 | 0.0237572 | 0.0118786 | 0.190467 | 0.0738101 | 4.86346e-05 | 1.53773 | 1.4534 | 27637 | 4.2 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A rms, 0° current angle | 0.504181 | 38.9811 | 0.035651 | 0.0118762 | 0.000678483 | 1.5546 | 1.48675 | 24565 | 1.9 |

## ipm_flat_8p12s_fsae_angled_pocket

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 7.05239 | 5.43139 | 0.0317469 | 0.00793673 | 0.566932 | 0.282824 | -0.000193116 | 0.491757 | 0.359456 | 59823 | 13.4 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 A peak, 0° current angle | 2.11185 | 25.0587 | 0.0422371 | 0.00703615 | -9.57125e-05 | 0.549772 | 0.346785 | 55065 | 5.4 |

## spm_8p12s_concentrated_tight_airgap

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 17.4049 | 10.1361 | 0.0783497 | 0.0195874 | 1.3864 | 0.275024 | 2.45795e-05 | 1.79924 | 1.69416 | 144587 | 29.5 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 20 A peak, 0° current angle | 2.34671 | 49.854 | 0.117335 | 0.0195546 | 0.002866 | 1.80377 | 1.69171 | 146479 | 20.3 |

## ipm_flat_8p12s_fsae_thin_bridge

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 9.58501 | 4.44908 | 0.0431477 | 0.0107869 | 0.683019 | 0.340222 | -0.000763624 | 0.674699 | 0.451754 | 68175 | 18.4 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 A peak, 0° current angle | 3.2372 | 23.9735 | 0.0647441 | 0.0107819 | 0.00394805 | 0.774872 | 0.500759 | 63457 | 7.1 |

## spm_outer_14p12s_drone_tight_airgap

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 0.836404 | 1.76692 | 0.00376514 | 0.000537877 | 0.00799564 | 0.0040183 | -2.33301e-06 | 2.23206 | 1.74526 | 100806 | 32.1 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A peak, 0° current angle | 0.0564163 | 14.6378 | 0.00564163 | 0.000537232 | 4.01337e-05 | 2.23548 | 1.7367 | 100752 | 21.1 |

## spm_8p12s_concentrated_inset

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 16.1405 | 12.9264 | 0.0726577 | 0.0181644 | 0.438775 | 0.0191016 | 4.96056e-05 | 1.70215 | 1.60759 | 92177 | 18.4 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 20 A peak, 0° current angle | 2.17408 | 12.8343 | 0.108704 | 0.0181005 | 0.00623183 | 1.70341 | 1.59348 | 92907 | 12.7 |
| 20 A peak, 30° current angle | 2.00967 | 27.0976 | 0.100483 | 0.0161714 | 0.00545004 | 1.65784 | 1.53432 | 92907 | 13 |

## spm_8p12s_shoed_parallel_slot

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 2400 rpm | 31.2268 | 18.2253 | 0.175713 | 0.0439281 | 1.31857 | 0.357145 | -0.000196839 | 1.3394 | 1.21369 | 98485 | 20.1 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 30 A rms, 0° current angle | 11.1796 | 10.8184 | 0.263506 | 0.0439173 | 0.00608577 | 1.35442 | 1.21543 | 98543 | 13 |

## spm_8p12s_concentrated_rectangular

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 12.7542 | 12.3265 | 0.0574142 | 0.0143535 | 1.42781 | 0.361663 | -1.285e-05 | 1.35573 | 1.29775 | 114409 | 22 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 20 A peak, 0° current angle | 1.72251 | 82.5404 | 0.0861256 | 0.0143515 | 0.00274269 | 1.35985 | 1.29745 | 125301 | 17.9 |

## ipm_vshape_8p12s_thin_bridge

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 7.37031 | 25.4433 | 0.0331781 | 0.00829452 | 1.19347 | 0.498962 | 0.000165992 | 0.682892 | 0.354349 | 164629 | 37.1 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 A peak, 0° current angle | 2.55516 | 73.1493 | 0.0511032 | 0.00851516 | 0.0146189 | 1.00992 | 0.726652 | 164393 | 16.2 |

## ipm_vshape_8p12s_deep_apex

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 1.414 | 6.44448 | 0.00636523 | 0.00159131 | 0.033772 | 0.0163404 | 5.3974e-06 | 0.112126 | 0.0652465 | 160413 | 34.6 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 A peak, 0° current angle | 0.624655 | 21.294 | 0.0124931 | 0.0020812 | 0.0149834 | 0.864824 | 0.614908 | 160139 | 14.2 |

## ipm_vshape_8p12s_narrow_angle

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 2.16994 | 24.2631 | 0.00976816 | 0.00244204 | 0.200714 | 0.0921233 | 2.12043e-05 | 0.195756 | 0.0981503 | 157687 | 33.9 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 A peak, 0° current angle | 0.837334 | 61.3668 | 0.0167467 | 0.00279004 | 0.0151475 | 0.879622 | 0.629308 | 157521 | 11.7 |

## ipm_vshape_8p12s_pocket_offset

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 2.15028 | 16.3566 | 0.00967968 | 0.00241992 | 0.050129 | 0.0213029 | 1.13071e-05 | 0.183139 | 0.104804 | 157309 | 30.2 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 A peak, 0° current angle | 1.03126 | 23.6439 | 0.0206253 | 0.00343652 | 0.0135664 | 0.823549 | 0.583606 | 157177 | 11.8 |

## spm_outer_28p24s_multirotor_u_slot

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 4.70994 | 5.7374 | 0.0212022 | 0.00151444 | 0.00984517 | 0.00493268 | -3.21456e-06 | 2.02287 | 1.87107 | 148960 | 34.7 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A peak, 0° current angle | 0.317341 | 4.7037 | 0.0317341 | 0.00151092 | 0.000153889 | 2.02631 | 1.87234 | 145612 | 22.3 |

## spm_8p12s_shoed_constant_tooth

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 2400 rpm | 31.3184 | 18.7686 | 0.176228 | 0.044057 | 1.03551 | 0.121309 | 0.000428593 | 1.40911 | 1.23891 | 100279 | 16.1 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 30 A rms, 0° current angle | 11.2132 | 9.73877 | 0.264298 | 0.0440342 | 0.00625275 | 1.45306 | 1.23499 | 100623 | 11.2 |

## spm_12p36s_distributed

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 120.618 | 24.5077 | 0.54297 | 0.0904951 | 23.9369 | 5.98532 | -0.000379387 | 1.53878 | 1.45576 | 479351 | 74.7 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 A peak, 0° current angle | 6.51527 | 374.25 | 0.814409 | 0.0904909 | 0.00183616 | 1.54602 | 1.4514 | 444905 | 62.9 |

## spm_8p12s_concentrated_bread_loaf

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 15.3908 | 11.9426 | 0.069283 | 0.0173207 | 0.803219 | 0.122615 | -9.78147e-06 | 1.62369 | 1.52636 | 113277 | 20.1 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 20 A peak, 0° current angle | 2.07686 | 33.4699 | 0.103843 | 0.0173054 | 0.00333159 | 1.6216 | 1.52635 | 123923 | 15.6 |

## spm_outer_14p12s_drone_bread_loaf

| No current | Back-EMF fundamental (V) | Back-EMF distortion (%) | Back-EMF constant (V·s/rad) | Magnet flux linkage (Wb) | Cogging torque, peak to peak (N·m) | Cogging torque, first harmonic (N·m) | Mean torque at no current (N·m) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Back-EMF at 3000 rpm | 0.690302 | 10.9068 | 0.00310745 | 0.000443922 | 0.00129722 | 0.000636331 | -3.33797e-06 | 2.11867 | 1.5546 | 87178 | 20.8 |

| Operating point | Mean torque (N·m) | Torque ripple (%) | Torque constant (N·m/A) | d-axis flux linkage (Wb) | q-axis flux linkage (Wb) | Peak tooth flux density (T) | Peak yoke flux density (T) | Mesh elements | Time (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 A peak, 0° current angle | 0.0464315 | 5.55965 | 0.00464315 | 0.000442182 | 4.69756e-05 | 2.13053 | 1.62837 | 72954 | 12.1 |
