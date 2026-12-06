# Security Policy

## Status of this document

Draft for the public release. It takes effect when the repository is public.

## What the reference interpreter is — and is not

The Cardinal reference interpreter is a Python program written for
inspection and cross-checking. **It is not a sandbox.**

- Running an untrusted `.cardl` program is running code through a normal
  Python process. Cardinal's language-level restrictions (no implicit clock
  or environment access, deterministic `rng`, author/runtime separation)
  are properties of well-formed Cardinal programs enforced by its type
  checker and runtime — they are not an OS-level or process-level isolation
  boundary, and they do not protect the host from a maliciously crafted
  host integration, provider, or modified interpreter.
- Execution limits (steps, author calls, evidence counts) are a resource
  accounting mechanism against runaway programs. They are a mitigation for
  resource exhaustion, **not** an isolation guarantee.
- Generation providers run at authoring time and may call external
  services, depending on the provider the host plugs in. The bundled
  scenarios use only the deterministic mock provider. Review any provider
  you connect as you would any other code that handles your credentials:
  this project never asks you to paste API keys into source files, and
  provider credentials must stay in your secret store, not in a `.cardl`
  file or a repository.

## Supported versions

Cardinal is a research prototype in the 0.x series. Only the latest
pre-release is supported, and 0.x makes no compatibility guarantees.

## Reporting a vulnerability

Once the repository is public, please use GitHub's **Private Vulnerability
Reporting** for this repository. Do not open a public issue for a suspected
vulnerability, and do not include secrets or personal data in a report
beyond what is needed to reproduce it.

No personal email address is published for this project.

Reports are handled on a best-effort basis. You can expect an
acknowledgement that the report was received; timelines for a fix are not
guaranteed for a prototype of this size.
