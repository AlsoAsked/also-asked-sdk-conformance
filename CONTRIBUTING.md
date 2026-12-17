# Contributing

This repository doesn't accept pull requests from outside the AlsoAsked team. By policy, outside pull requests are
closed without review.

To report a bug or ask for a feature, open an issue. For help with your account, contact us through
[alsoasked.com/contact](https://alsoasked.com/contact). To report a security problem, follow [SECURITY.md](SECURITY.md).

## The realism bar

A behaviour gets a contract rule and a scenario only if the API itself, its edge (Cloudflare, nginx or ALB), or a
plausible caller configuration can produce the input. For anything else the contract says whatever the language's
standard parser does and the SDK must not crash; no scenario pins it. When a rule, fixture or test needs an input none
of those can produce, drop it or open an issue rather than adding a more exotic case.
