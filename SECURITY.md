# Security

> 🇩🇪 Deutsche Fassung: [SECURITY_de.md](SECURITY_de.md)

## Supported versions

Security fixes are provided for the latest version. The KiCad Plugin Manager
offers it automatically.

## Reporting a vulnerability

Please do not report security vulnerabilities as a public issue. Use GitHub's
private reporting: in the repository under **Security**, the button
[**Report a vulnerability**](https://github.com/the78mole/DenTiler/security/advisories/new).

Helpful are the versions of DenTiler and KiCad, the operating system and a
description of how to trigger the problem, ideally with an example board.

DenTiler is a spare-time project. An answer comes as soon as possible; there
is no fixed deadline.

## Scope

DenTiler runs locally next to KiCad and opens no network connections.
Relevant are mainly:

- a crafted board or request that makes the placement core `dentiler-core` or
  the plugin do more than crash, such as executing foreign code or writing
  outside the board,
- problems in the package for the Plugin Manager or in its publication
  (PCM repository, releases, workflow).

Bugs in KiCad itself or in `kicad-python` belong to the respective projects.
