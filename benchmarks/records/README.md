# Published benchmark records

The installed command now runs [Benchmark 2.0](../../docs/BENCHMARK_2.md).
These are the historical [protocol 1.10.0](../af-v1.10/README.md)
platform records. They bind the full A-F selection, the frozen reviewed
reference components, measured physics, gate statuses, numerical values and
per-case times. Phase E records peak-to-peak cogging and its first harmonic;
F uses the existing torque and back-EMF gates.

| Record | Measured at | Outcome |
| --- | --- | --- |
| [Windows x86-64](windows-x86_64.json) | `5e6fab283d165dc9e2ccec7e1a477c7080a993c4` | 68 PASS, 468 gates, one planned unsupported |
| [macOS arm64](macos-arm64.json) | `5e6fab283d165dc9e2ccec7e1a477c7080a993c4` | 68 PASS, 468 gates, one planned unsupported |

[Full measured reports and Prius evidence](../qualification-5e6fab283d16/publication-projection.json)
retain the source identities and verification receipts. The
[previous A-D records](../records-historical/protocol19-20261110/) remain
byte-for-byte available. A Linux run can compare to the closest record; a
cross-platform match is not a Linux qualification.

## Matching a record

The historical replay tool hashes the installed physics sources and compares them with the
record. A wheel includes the corresponding native source hashes with its
solver executable. A changed source yields **NOT_COMPARABLE**; the
reference gates still run.

A comparable case must keep its verdict and each gate status. Numeric replay
tolerances use the greater of the relative limit and absolute floor:

| Metric | Relative limit | Absolute floor |
| --- | ---: | ---: |
| Mean torque | 0.5% | 0.001 N·m |
| Back-EMF fundamental | 0.05% | 0.001 V |
| Back-EMF peak | 1.5% | 0.001 V |
| Cogging peak-to-peak and first harmonic | 0.5% each | 0.0001 N·m each |

The historical replay tool reports **MATCH** when every selected case agrees, and **DIFFERS**
with the affected cases and values otherwise. The [registered FEMM
gates](../af-v1.10/README.md) are separate from these replay tolerances.

The frozen records supply timing estimates and the historical qualification
basis. For the original gates and measured commits, see the [archived
protocol](../af-v1.10/README.md).
