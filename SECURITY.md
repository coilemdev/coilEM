# Security Policy

## Supported release

Security fixes are considered for the latest published coilEM developer
preview. This project is provided without a support SLA or guaranteed response
or fix deadline.

## Report a vulnerability privately

Do not open a public issue for a suspected vulnerability. Use GitHub's private
vulnerability-reporting form for this repository:

<https://github.com/coilemdev/coilem/security/advisories/new>

Include the affected coilEM version and commit, operating system, reproduction
steps or proof of concept, expected impact, and any suggested mitigation. Avoid
including real secrets or data belonging to someone else.

If the private form is unavailable, do not disclose the report in GitHub
Issues or Discussions.

## Public bugs and usage questions

Non-sensitive defects belong in
[GitHub Issues](https://github.com/coilemdev/coilem/issues), and usage
questions in [GitHub Discussions](https://github.com/coilemdev/coilem/discussions).
See [SUPPORT.md](SUPPORT.md) for the information that makes a report actionable.

The public runtime is designed to bind only to loopback. It makes two kinds of
outbound request of its own. The daily [update
check](README.md#updates-and-privacy) sends coilem.com the coilEM version, the
operating system and whether it is the first check that week or month or the
first run on that computer, with no identifier, and is turned off with
`COILEM_UPDATE_CHECK=0`. A [crash report](README.md#updates-and-privacy) is sent
only when the user clicks **Send report** for that error, and holds versions,
error type names and code locations, with no error text, paths or design data.
Reports about any other network access, path traversal, unsafe artifact
handling, dependency compromise, or exposure of local run data should be treated
as security reports.
