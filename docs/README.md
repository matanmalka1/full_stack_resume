# Documentation map

| I need to know | Read |
| --- | --- |
| What the product does and does not do | [`spec/product-spec.md`](spec/product-spec.md) |
| A state value, a command's preconditions, an error code, an HTTP route | [`spec/state-and-use-cases.md`](spec/state-and-use-cases.md) |
| Layers, storage, runtime config, process model | [`spec/architecture.md`](spec/architecture.md) |
| Which tests cover what, the golden matrix, the live AI smoke checklist | [`spec/test-and-acceptance-plan.md`](spec/test-and-acceptance-plan.md) |
| Decided changes not yet built, and why | [`spec/decisions.md`](spec/decisions.md) |
| Open frontend UX work | [`frontend-ux.md`](frontend-ux.md) |
| How to run, build, and test the system | [`../README.md`](../README.md) |
| How agents work in this repository | [`../CLAUDE.md`](../CLAUDE.md) |
| Frontend tokens, theming, RTL rules | [`../frontend/docs/design-system.md`](../frontend/docs/design-system.md) |
| Frontend module boundaries and where server state lives | [`../frontend/src/features/README.md`](../frontend/src/features/README.md) |

The specs describe the system as it is, plus decided changes marked *Decided, not
built* and listed in `spec/decisions.md`. Change them together with the code. Past
decisions and plans are in Git history.
