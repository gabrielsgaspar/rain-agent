# Example: a synthetic panel with a known effect

A unit-by-period panel where the true effect of `d` on `y` is 2.0. Treatment is more likely
in units with a high unit effect, so a regression without unit fixed effects is biased and
a fixed-effects regression is not.

```bash
mkdir demo && cd demo && git init
rain init --mode look_logging --name demo
rain example            # the same data and spec as this folder; registers the panel
rain estimate spec.toml
rain list
```

Expected: an estimate for `d` close to 2.0, neither kill rule met, and three new ledger
entries (spec, read, run).
