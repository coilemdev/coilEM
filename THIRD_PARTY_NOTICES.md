# Third-Party Software Notices

This source snapshot does not vendor Python wheels, Rust crates, Node packages,
or compiled third-party binaries. `requirements.lock`,
`solvers/magneto2d/Cargo.lock`, and `frontend/package-lock.json` record the
audited dependency versions. Anyone distributing an installer or binary bundle
must also preserve the license files supplied by those packages and satisfy
their source-distribution obligations.

coilEM release wheels bundle a compiled Magneto2D executable and the built
browser UI. They ship this file, `LICENSE` and `NOTICE` as license files. The license
files of the Rust crates linked into each wheel's executable are in
`backend/_licenses/magneto2d-rust-crates.txt`. The frontend runtime notices
below cover the bundled UI. Python dependencies are installed from their own
wheels, which carry their own license files.

## Modelica Standard Library M350-50A material model

`materials/electrical-steel/M350-50A.csv` is generated from the `M350_50A`
material parameters and `mu_rApprox` approximation function in the Modelica
Standard Library. The generator records the upstream source locations and fit
parameters. The relevant upstream source is distributed under this notice:

    BSD 3-Clause License

    Copyright (c) 1998-2025, Modelica Association and contributors
    All rights reserved.

    Redistribution and use in source and binary forms, with or without
    modification, are permitted provided that the following conditions are met:

    * Redistributions of source code must retain the above copyright notice,
      this list of conditions and the following disclaimer.

    * Redistributions in binary form must reproduce the above copyright notice,
      this list of conditions and the following disclaimer in the documentation
      and/or other materials provided with the distribution.

    * Neither the name of the copyright holder nor the names of its contributors
      may be used to endorse or promote products derived from this software
      without specific prior written permission.

    THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
    AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
    IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
    ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE
    LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR
    CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF
    SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS
    INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
    CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE)
    ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
    POSSIBILITY OF SUCH DAMAGE.

## Python runtime lock

| Package | Version | License expression |
| --- | ---: | --- |
| annotated-doc | 0.0.4 | MIT |
| annotated-types | 0.7.0 | MIT |
| anyio | 4.14.2 | MIT |
| attrs | 26.1.0 | MIT |
| charset-normalizer | 3.4.9 | MIT |
| click | 8.4.2 | BSD-3-Clause |
| colorama (Windows) | 0.4.6 | BSD-3-Clause |
| fastapi | 0.139.2 | MIT |
| h11 | 0.16.0 | MIT |
| idna | 3.18 | BSD-3-Clause |
| jsonschema | 4.26.0 | MIT |
| jsonschema-specifications | 2025.9.1 | MIT |
| numpy (Python 3.11 to 3.14) | 2.4.6 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| numpy (Python 3.15) | 2.5.4 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| pillow | 13.0.0 | MIT-CMU |
| pydantic (Python 3.11 to 3.14) | 2.13.4 | MIT |
| pydantic (Python 3.15) | 2.14.1 | MIT |
| pydantic-core (Python 3.11 to 3.14) | 2.46.4 | MIT |
| pydantic-core (Python 3.15) | 2.50.1 | MIT |
| reportlab | 4.4.9 | BSD-3-Clause |
| referencing | 0.37.0 | MIT |
| rpds-py (Python 3.11 to 3.14) | 0.30.0 | MIT |
| rpds-py (Python 3.15) | 2026.9.1 | MIT |
| starlette | 1.3.1 | BSD-3-Clause |
| typing-extensions | 4.16.0 | PSF-2.0 |
| typing-inspection (Python 3.11 to 3.14) | 0.4.2 | MIT |
| typing-inspection (Python 3.15) | 0.4.4 | MIT |
| uvicorn | 0.51.0 | BSD-3-Clause |

The licenses above are the package metadata shipped with the audited wheels.
NumPy's wheel contains additional component notices; a binary distributor must
retain NumPy's bundled `LICENSE.txt` in addition to this summary.
Pillow's wheel is distributed under its MIT-CMU license; binary distributors
must retain the license file shipped with Pillow.

## Rust direct dependencies

| Crate | Locked version | License expression |
| --- | ---: | --- |
| serde | 1.0.228 | MIT OR Apache-2.0 |
| serde_json | 1.0.157 | MIT OR Apache-2.0 |
| rayon | 1.12.0 | MIT OR Apache-2.0 |
| faer | 0.24.0 | MIT, with incorporated algorithm notices below |

`Cargo.lock` is the exact transitive crate inventory. Its resolved crates use
MIT, Apache-2.0, BSD-2-Clause, BSD-3-Clause, Zlib, Unlicense, Unicode-3.0, or
compatible dual-license expressions. One of them, faer, also contains code under
MPL-2.0 (below). The lock also includes target-specific
Windows support crates even when building for another platform. No crate source
is copied into this repository.

Some MIT-licensed crates publish packages without their own license file:
faer 0.24.0 ships only the incorporated notices below, and faer-traits,
equator, equator-macro, nano-gemm with its c32, c64, core, f32 and f64 crates,
and pulp-wasm-simd-flag ship none. Their upstream LICENSE files are kept in
`tools/release/crate_notices/`, with their sources recorded in
`tools/release/rust_licenses.py`. Release wheels include them.

### faer incorporated algorithms

The faer 0.24.0 crate distributes four additional notice files:

- `COPYING.EIGEN.MPL2` for algorithms ported from Eigen under MPL-2.0;
- `COPYING.LAPACK.BSD` for algorithms ported from LAPACK under BSD-3-Clause;
- `COPYING.SUITE_SPARSE.AMD.BSD`; and
- `COPYING.SUITE_SPARSE.COLAMD.BSD`.

coilEM uses faer unmodified. The source of the MPL-2.0 parts is the faer 0.24.0
crate on [crates.io](https://crates.io/crates/faer/0.24.0) and its repository,
https://codeberg.org/sarah-quinones/faer.

The SuiteSparse notices are reproduced verbatim below.

#### AMD

    AMD, Copyright (c), 1996-2022, Timothy A. Davis,
    Patrick R. Amestoy, and Iain S. Duff.  All Rights Reserved.

    Availability:

        http://www.suitesparse.com

    -------------------------------------------------------------------------------
    AMD License: BSD 3-clause:
    -------------------------------------------------------------------------------

        Redistribution and use in source and binary forms, with or without
        modification, are permitted provided that the following conditions are met:
            * Redistributions of source code must retain the above copyright
              notice, this list of conditions and the following disclaimer.
            * Redistributions in binary form must reproduce the above copyright
              notice, this list of conditions and the following disclaimer in the
              documentation and/or other materials provided with the distribution.
            * Neither the name of the organizations to which the authors are
              affiliated, nor the names of its contributors may be used to endorse
              or promote products derived from this software without specific prior
              written permission.

        THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
        AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
        IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
        ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDERS BE LIABLE FOR ANY
        DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES
        (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES;
        LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND
        ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
        (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
        SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.

#### COLAMD

    COLAMD, Copyright 1998-2022, Timothy A. Davis.  http://www.suitesparse.com
    http://www.suitesparse.com

    --------------------------------------------------------------------------------

    COLAMD License: BSD 3-clause

        Redistribution and use in source and binary forms, with or without
        modification, are permitted provided that the following conditions are met:
            * Redistributions of source code must retain the above copyright
              notice, this list of conditions and the following disclaimer.
            * Redistributions in binary form must reproduce the above copyright
              notice, this list of conditions and the following disclaimer in the
              documentation and/or other materials provided with the distribution.
            * Neither the name of the organizations to which the authors are
              affiliated, nor the names of its contributors may be used to endorse
              or promote products derived from this software without specific prior
              written permission.

        THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
        AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
        IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
        ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDERS BE LIABLE FOR ANY
        DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES
        (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES;
        LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND
        ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
        (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
        SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.

## Frontend runtime

The browser application uses React 18.3.1, React DOM 18.3.1, and three.js
0.183.2. Their runtime dependency set is React, React DOM, Scheduler 0.23.2,
loose-envify 1.4.0, js-tokens 4.0.0, and three.js; all are MIT-licensed and locked in
`frontend/package-lock.json`.

React, React DOM, and Scheduler carry this notice:

    MIT License

    Copyright (c) Facebook, Inc. and its affiliates.

    Permission is hereby granted, free of charge, to any person obtaining a copy
    of this software and associated documentation files (the "Software"), to deal
    in the Software without restriction, including without limitation the rights
    to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
    copies of the Software, and to permit persons to whom the Software is
    furnished to do so, subject to the following conditions:

    The above copyright notice and this permission notice shall be included in all
    copies or substantial portions of the Software.

    THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
    IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
    FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
    AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
    LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
    OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
    SOFTWARE.

loose-envify is Copyright (c) 2015 Andres Suarez
<zertosh@gmail.com>. js-tokens is Copyright (c) 2014-2018 Simon Lydell. Both
are distributed under the same MIT terms reproduced above.

three.js carries this notice:

    The MIT License

    Copyright © 2010-2026 three.js authors

    Permission is hereby granted, free of charge, to any person obtaining a copy
    of this software and associated documentation files (the "Software"), to deal
    in the Software without restriction, including without limitation the rights
    to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
    copies of the Software, and to permit persons to whom the Software is
    furnished to do so, subject to the following conditions:

    The above copyright notice and this permission notice shall be included in
    all copies or substantial portions of the Software.

    THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
    IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
    FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
    AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
    LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
    OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
    THE SOFTWARE.

## Frontend build tooling

Vite 6.4.6, `@vitejs/plugin-react` 4.7.0, and their resolved build graph are
MIT-licensed development tools locked in `frontend/package-lock.json`.
TypeScript 5.6.3 is an Apache-2.0-licensed development tool. The build graph
also records esbuild, Rollup, PostCSS, Babel packages, source maps, filesystem
helpers, and platform-specific optional packages; these tools are not imported
as application runtime modules.

The browser regression suite uses `@playwright/test`, `playwright`, and
`playwright-core` 1.60.0 under Apache-2.0. Browser executables are installed
separately for testing and are not included in this source snapshot.

## Motor data from open-access articles (CC BY 4.0)

Some example and reference motors use data from the articles below. Each article
is licensed under the [Creative Commons Attribution 4.0 International
license](https://creativecommons.org/licenses/by/4.0/). coilEM changed the data as
described. The authors, the publisher and the motor makers do not endorse coilEM.

- **Toyota Prius, fourth generation.** M. Gierczynski, R. Jakubowski, E. Kupiec,
  M. Seredynski, M. Jaworski and L. M. Grzesiak, "Modeling of the
  Fourth-Generation Toyota Prius Traction Machine as the Reference for Future
  Designs", Energies 2024, 17(19), 4796, https://doi.org/10.3390/en17194796.
  Used: the one-pole drawing and the steel curve of supplementary files S3 and S1.
  Changes: the drawing is traced into closed regions, turned and repeated eight
  times; the eight conductors of a slot are one region; the shaft is air; the
  stacking factor 0.97 is folded into the steel curve. Files:
  `backend/reference_models/prius_gen4_energies_2024.json`,
  `prius_gen4_energies_2024_config.json` beside it, and
  `frontend/src/public/examples/prius-gen4-energies-2024.coilem`.
- **Drone motor, 36 slots and 40 poles.** M.-M. Koo and H.-J. Shin, "Performance
  Analysis and Experimental Validation of Outer-Rotor Permanent Magnet Synchronous
  Motors for Drone Propulsion Systems", Energies 2026, 19(16), 3845,
  https://doi.org/10.3390/en19163845. Used: the dimensions of model B in Table 1
  and the curves of the 20PN1500 and S18C steels in Figure 3b. Changes: the curves
  are digitised from the figure, and dimensions the table leaves out are read from
  the drawing. Files: `frontend/src/public/examples/drone_outrunner_36s40p_b.coilem`
  and, in the source repository, `benchmarks/h-v1.0/fixtures/drone_outrunner_36s40p.json`.
- **Robot-joint motor, 36 slots and 40 poles.** G. Zhang, Q. Tong, T. Zhang, J. Tao
  and A. Qiu, "Design of a High Torque Density Robot Joint and Analysis of Force
  Control Method Applied for a Light Exoskeleton", Electronics 2023, 12(2), 397,
  https://doi.org/10.3390/electronics12020397. Used: the dimensions in Table 1.
  Changes: the tooth shoes are read from the cross-section, and catalogue magnet
  and steel data stand in for the paper's. Files:
  `frontend/src/public/examples/joint_outrunner_36s40p.coilem` and the landing-page
  pictures computed from it.

## Pyleecan Prius reference data

The experimental Prius geometry, winding and steel data derive from
[Pyleecan's Toyota_Prius.json](https://github.com/Eomys/pyleecan/blob/cbfe7be3b8a50dbcdecccb655cc7ea74f2443890/pyleecan/Data/Machine/Toyota_Prius.json),
under Apache-2.0. Copyright 2018 EOMYS ENGINEERING, 2019-2020 Pyleecan developers.

coilEM changed the data representation: it exports analytic lines/arcs in mm,
rotates the drawing, partitions coincident shared edges and reflects it into
the app's clockwise frame. The shared IR preserves the analytic dimensions.
The bundled fixture also carries the published B-H samples and winding data.
Pyleecan and FEMM are optional research tools and are not runtime dependencies
of this fixture. The upstream license follows in full.

Adapted from Pyleecan reference data. No affiliation with or endorsement by
EOMYS, the Pyleecan project, or Toyota. The standalone Prius `.coilem` examples
and reference designs saved by the app include this attribution, a conversion
notice and the full Apache-2.0 license in their `reference_notice` metadata.

```
                                 Apache License
                           Version 2.0, January 2004
                        http://www.apache.org/licenses/

   TERMS AND CONDITIONS FOR USE, REPRODUCTION, AND DISTRIBUTION

   1. Definitions.

      "License" shall mean the terms and conditions for use, reproduction,
      and distribution as defined by Sections 1 through 9 of this document.

      "Licensor" shall mean the copyright owner or entity authorized by
      the copyright owner that is granting the License.

      "Legal Entity" shall mean the union of the acting entity and all
      other entities that control, are controlled by, or are under common
      control with that entity. For the purposes of this definition,
      "control" means (i) the power, direct or indirect, to cause the
      direction or management of such entity, whether by contract or
      otherwise, or (ii) ownership of fifty percent (50%) or more of the
      outstanding shares, or (iii) beneficial ownership of such entity.

      "You" (or "Your") shall mean an individual or Legal Entity
      exercising permissions granted by this License.

      "Source" form shall mean the preferred form for making modifications,
      including but not limited to software source code, documentation
      source, and configuration files.

      "Object" form shall mean any form resulting from mechanical
      transformation or translation of a Source form, including but
      not limited to compiled object code, generated documentation,
      and conversions to other media types.

      "Work" shall mean the work of authorship, whether in Source or
      Object form, made available under the License, as indicated by a
      copyright notice that is included in or attached to the work
      (an example is provided in the Appendix below).

      "Derivative Works" shall mean any work, whether in Source or Object
      form, that is based on (or derived from) the Work and for which the
      editorial revisions, annotations, elaborations, or other modifications
      represent, as a whole, an original work of authorship. For the purposes
      of this License, Derivative Works shall not include works that remain
      separable from, or merely link (or bind by name) to the interfaces of,
      the Work and Derivative Works thereof.

      "Contribution" shall mean any work of authorship, including
      the original version of the Work and any modifications or additions
      to that Work or Derivative Works thereof, that is intentionally
      submitted to Licensor for inclusion in the Work by the copyright owner
      or by an individual or Legal Entity authorized to submit on behalf of
      the copyright owner. For the purposes of this definition, "submitted"
      means any form of electronic, verbal, or written communication sent
      to the Licensor or its representatives, including but not limited to
      communication on electronic mailing lists, source code control systems,
      and issue tracking systems that are managed by, or on behalf of, the
      Licensor for the purpose of discussing and improving the Work, but
      excluding communication that is conspicuously marked or otherwise
      designated in writing by the copyright owner as "Not a Contribution."

      "Contributor" shall mean Licensor and any individual or Legal Entity
      on behalf of whom a Contribution has been received by Licensor and
      subsequently incorporated within the Work.

   2. Grant of Copyright License. Subject to the terms and conditions of
      this License, each Contributor hereby grants to You a perpetual,
      worldwide, non-exclusive, no-charge, royalty-free, irrevocable
      copyright license to reproduce, prepare Derivative Works of,
      publicly display, publicly perform, sublicense, and distribute the
      Work and such Derivative Works in Source or Object form.

   3. Grant of Patent License. Subject to the terms and conditions of
      this License, each Contributor hereby grants to You a perpetual,
      worldwide, non-exclusive, no-charge, royalty-free, irrevocable
      (except as stated in this section) patent license to make, have made,
      use, offer to sell, sell, import, and otherwise transfer the Work,
      where such license applies only to those patent claims licensable
      by such Contributor that are necessarily infringed by their
      Contribution(s) alone or by combination of their Contribution(s)
      with the Work to which such Contribution(s) was submitted. If You
      institute patent litigation against any entity (including a
      cross-claim or counterclaim in a lawsuit) alleging that the Work
      or a Contribution incorporated within the Work constitutes direct
      or contributory patent infringement, then any patent licenses
      granted to You under this License for that Work shall terminate
      as of the date such litigation is filed.

   4. Redistribution. You may reproduce and distribute copies of the
      Work or Derivative Works thereof in any medium, with or without
      modifications, and in Source or Object form, provided that You
      meet the following conditions:

      (a) You must give any other recipients of the Work or
          Derivative Works a copy of this License; and

      (b) You must cause any modified files to carry prominent notices
          stating that You changed the files; and

      (c) You must retain, in the Source form of any Derivative Works
          that You distribute, all copyright, patent, trademark, and
          attribution notices from the Source form of the Work,
          excluding those notices that do not pertain to any part of
          the Derivative Works; and

      (d) If the Work includes a "NOTICE" text file as part of its
          distribution, then any Derivative Works that You distribute must
          include a readable copy of the attribution notices contained
          within such NOTICE file, excluding those notices that do not
          pertain to any part of the Derivative Works, in at least one
          of the following places: within a NOTICE text file distributed
          as part of the Derivative Works; within the Source form or
          documentation, if provided along with the Derivative Works; or,
          within a display generated by the Derivative Works, if and
          wherever such third-party notices normally appear. The contents
          of the NOTICE file are for informational purposes only and
          do not modify the License. You may add Your own attribution
          notices within Derivative Works that You distribute, alongside
          or as an addendum to the NOTICE text from the Work, provided
          that such additional attribution notices cannot be construed
          as modifying the License.

      You may add Your own copyright statement to Your modifications and
      may provide additional or different license terms and conditions
      for use, reproduction, or distribution of Your modifications, or
      for any such Derivative Works as a whole, provided Your use,
      reproduction, and distribution of the Work otherwise complies with
      the conditions stated in this License.

   5. Submission of Contributions. Unless You explicitly state otherwise,
      any Contribution intentionally submitted for inclusion in the Work
      by You to the Licensor shall be under the terms and conditions of
      this License, without any additional terms or conditions.
      Notwithstanding the above, nothing herein shall supersede or modify
      the terms of any separate license agreement you may have executed
      with Licensor regarding such Contributions.

   6. Trademarks. This License does not grant permission to use the trade
      names, trademarks, service marks, or product names of the Licensor,
      except as required for reasonable and customary use in describing the
      origin of the Work and reproducing the content of the NOTICE file.

   7. Disclaimer of Warranty. Unless required by applicable law or
      agreed to in writing, Licensor provides the Work (and each
      Contributor provides its Contributions) on an "AS IS" BASIS,
      WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or
      implied, including, without limitation, any warranties or conditions
      of TITLE, NON-INFRINGEMENT, MERCHANTABILITY, or FITNESS FOR A
      PARTICULAR PURPOSE. You are solely responsible for determining the
      appropriateness of using or redistributing the Work and assume any
      risks associated with Your exercise of permissions under this License.

   8. Limitation of Liability. In no event and under no legal theory,
      whether in tort (including negligence), contract, or otherwise,
      unless required by applicable law (such as deliberate and grossly
      negligent acts) or agreed to in writing, shall any Contributor be
      liable to You for damages, including any direct, indirect, special,
      incidental, or consequential damages of any character arising as a
      result of this License or out of the use or inability to use the
      Work (including but not limited to damages for loss of goodwill,
      work stoppage, computer failure or malfunction, or any and all
      other commercial damages or losses), even if such Contributor
      has been advised of the possibility of such damages.

   9. Accepting Warranty or Additional Liability. While redistributing
      the Work or Derivative Works thereof, You may choose to offer,
      and charge a fee for, acceptance of support, warranty, indemnity,
      or other liability obligations and/or rights consistent with this
      License. However, in accepting such obligations, You may act only
      on Your own behalf and on Your sole responsibility, not on behalf
      of any other Contributor, and only if You agree to indemnify,
      defend, and hold each Contributor harmless for any liability
      incurred by, or claims asserted against, such Contributor by reason
      of your accepting any such warranty or additional liability.

   END OF TERMS AND CONDITIONS

   APPENDIX: How to apply the Apache License to your work.

      To apply the Apache License to your work, attach the following
      boilerplate notice, with the fields enclosed by brackets "[]"
      replaced with your own identifying information. (Don't include
      the brackets!)  The text should be enclosed in the appropriate
      comment syntax for the file format. We also recommend that a
      file or class name and description of purpose be included on the
      same "printed page" as the copyright notice for easier
      identification within third-party archives.

   Copyright 2018 EOMYS ENGINEERING, 2019-2020 Pyleecan developers

   Licensed under the Apache License, Version 2.0 (the "License");
   you may not use this file except in compliance with the License.
   You may obtain a copy of the License at

       http://www.apache.org/licenses/LICENSE-2.0

   Unless required by applicable law or agreed to in writing, software
   distributed under the License is distributed on an "AS IS" BASIS,
   WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
   See the License for the specific language governing permissions and
   limitations under the License.
```
