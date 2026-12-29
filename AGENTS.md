# Rules for coding agents in this repository

The global house rules apply (names, tests, errors, safe to run twice). This file adds what is specific here.

- The one check is `./check`. `./check lint` runs without the tests.
- Python 3.12. Runtime dependencies: none yet. Adding one needs a reason in the commit.
- Code lives in `src/proving_ground/`, tests in `tests/`.
- Never edit, delete or skip tests.
- Programs under test start only through `fence`. Never widen what it allows to the owner's folders or live ports.
- A scenario that passes may pass for the wrong reason: read what was said (`voice/turns/` in its folder) before you trust a new one.
- This project repairs no other one. A fault goes to its builder with the command that repeats it.
