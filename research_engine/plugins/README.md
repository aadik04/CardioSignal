# Adding an algorithm or noise model

Put a Python file in this folder. It is imported automatically at start-up, so nothing else has
to change: the API publishes the new component and the interface builds its form from the
parameter specifications.

1. Copy `_template.py` to a new name that does not start with an underscore.
2. Change `id`, `name`, `parameters` and `doc`, and implement `_apply`.
3. Add tests with an analytically known result to `tests/`.
4. Restart the backend.

Increase `version` whenever the numerical behaviour changes. The version is stored with every
experiment run.
