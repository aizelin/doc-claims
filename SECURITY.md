# Security policy

## Supported version

The `main` branch.

## Reporting a vulnerability

Please do not open a public issue. Use GitHub's
[private vulnerability reporting](https://github.com/aizelin/doc-claims/security/advisories/new) and give the commit and the smallest input that shows the
problem. This project is maintained with no guaranteed response time.

## Scope

`doc-claims` runs the commands written in the configuration file you give it. The allowlist is a guard against accidents, not a
sandbox: only run configurations you trust. The configuration chooses its own allowlist, so running it is running code: do not run
one from a pull request you have not read. A way to run a command that the allowlist should refuse is worth reporting.
