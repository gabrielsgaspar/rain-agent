"""The data layer (M3): registry, split, views and the read entries they write."""

import csv
import inspect
import time
import tracemalloc

import pytest

import rain
import rain.data
from rain.data import (
    DataError,
    _assign,
    _units,
    add_dataset,
    draw_split,
    registry,
    view,
)
from rain.ledger import Ledger, LedgerError
from tests.unit._panels import PREDETERMINED, ROLES, units_in, write_panel


def _register(root, dataset="panel", **kwargs):
    path = write_panel(root / "data" / f"{dataset}.csv", **kwargs)
    add_dataset(
        dataset, path, use_restriction="public", roles=ROLES, predetermined=PREDETERMINED, root=root
    )
    return path


def _reads(root):
    return list(Ledger(root).entries("read"))


# --- Registry -----------------------------------------------------------------------------


def test_register_records_hash_roles_and_supersedes(project):
    path = _register(project)
    first = registry(list(Ledger(project).entries()))["panel"]
    assert first["body"]["sha256"] == rain.ledger.envelope.file_sha256(path)
    assert first["body"]["column_roles"]["outcome"] == ["y", "z"]
    assert first["body"]["path"] == "data/panel.csv"
    second = add_dataset(
        "panel", path, use_restriction="unclassified", roles={"outcome": ["y"]}, root=project
    )
    assert second["supersedes"] == [first["id"]]
    assert registry(list(Ledger(project).entries()))["panel"]["id"] == second["id"]
    assert rain.data.effective_restriction(second) == "restricted"  # floor rule 6


@pytest.mark.parametrize(
    ("roles", "predetermined", "message"),
    [
        ({}, [], "needs column roles"),
        ({"outcome": ["nope"]}, [], "not in the header"),
        ({"outcome": ["y"], "covariate": ["y"]}, [], "two roles"),
        ({"result": ["y"]}, [], "unknown role"),
        ({"outcome": ["y"]}, ["y"], "cannot be predetermined"),
        ({"outcome": ["y"]}, ["x1"], "has no role"),
    ],
)
def test_register_refuses_bad_roles(project, roles, predetermined, message):
    path = write_panel(project / "data" / "p.csv")
    with pytest.raises(DataError, match=message):
        add_dataset(
            "p",
            path,
            use_restriction="public",
            roles=roles,
            predetermined=predetermined,
            root=project,
        )


# --- Views and read entries ---------------------------------------------------------------


def test_every_outcome_served_creates_a_read(project):
    _register(project)
    a = view("panel", ["y", "d"], "estimate", root=project)
    b = view("panel", ["y", "z", "unit"], "export", root=project)
    c = view("panel", ["d", "x1"], "balance", root=project)
    reads = _reads(project)
    assert [r["body"]["columns"]["outcome"] for r in reads] == [["y"], ["y", "z"], []]
    assert reads[1]["body"]["columns"]["id"] == ["unit"]
    assert [r["body"]["purpose"] for r in reads] == ["estimate", "export", "balance"]
    assert all(r["body"]["kernel_mediated"] and r["body"]["row_count"] == 120 for r in reads)
    assert all(r["body"]["row_scope"] == "all" for r in reads)
    with open(b, encoding="utf-8", newline="") as handle:
        assert next(csv.reader(handle)) == ["y", "z", "unit"]
    for path in (a, b, c):
        assert path.parent == project / ".rain" / "views"


def test_a_view_refuses_columns_without_a_role_and_unregistered_data(project):
    path = write_panel(project / "data" / "p.csv")
    add_dataset("p", path, use_restriction="public", roles={"treatment": ["d"]}, root=project)
    with pytest.raises(DataError, match="without a role"):
        view("p", ["y"], "estimate", root=project)  # y has no role: it could be an outcome
    with pytest.raises(DataError, match="not registered"):
        view("other", ["d"], "estimate", root=project)
    with pytest.raises(DataError, match="purpose"):
        view("p", ["d"], "peek", root=project)
    assert _reads(project) == []


def test_a_changed_file_is_refused(project):
    path = _register(project)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write("u9999,0,A,small,t9,0,0,0,0\n")
    with pytest.raises(DataError, match="changed since it was registered"):
        view("panel", ["d"], "count", root=project)


def test_no_read_record_means_no_view(project, monkeypatch):
    """Floor rule 1: if the read cannot be recorded, the view is deleted and the call fails."""
    _register(project)

    def broken(self, entry):
        raise LedgerError("disk full")

    monkeypatch.setattr(Ledger, "write", broken)
    with pytest.raises(LedgerError):
        view("panel", ["y"], "estimate", root=project)
    assert list((project / ".rain" / "views").iterdir()) == []


def test_a_million_rows_stream_without_loading_the_file(project):
    path = project / "data" / "big.csv"
    path.parent.mkdir(exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write("unit,y,d\n")
        handle.writelines(f"u{i % 5000},{i % 97},{i % 2}\n" for i in range(1_000_000))
    add_dataset(
        "big",
        path,
        use_restriction="public",
        roles={"outcome": ["y"], "treatment": ["d"], "id": ["unit"]},
        root=project,
    )
    size_mb = path.stat().st_size / 2**20
    tracemalloc.start()
    started = time.perf_counter()
    out = view("big", ["y"], "count", root=project)
    seconds = time.perf_counter() - started
    peak_mb = tracemalloc.get_traced_memory()[1] / 2**20
    tracemalloc.stop()
    assert _reads(project)[-1]["body"]["row_count"] == 1_000_000
    assert out.stat().st_size > 0
    assert peak_mb < size_mb / 4, f"peak {peak_mb:.1f} MB for a {size_mb:.1f} MB file"
    assert seconds < 120


# --- Split (ADR 0003) ---------------------------------------------------------------------

LAYOUTS = {"none": [], "one": ["state"], "two": ["state", "band"], "singletons": ["tiny"]}


@pytest.mark.parametrize("layout", LAYOUTS)
def test_split_property_no_confirmation_unit_ever_in_a_view(project_in, layout):
    """Over 20 seeds: every unit is in exactly one part, each stratum gets floor or ceil of
    share x n units, and no exploration view holds a confirmation unit."""
    root = project_in("split")
    strata = LAYOUTS[layout]
    for seed in range(1, 21):
        dataset = f"d{seed}"
        path = _register(root, dataset, n_units=30 + seed, seed=seed)
        share = (0.3, 0.5, 0.7)[seed % 3]
        decision = draw_split(
            dataset, unit="unit", strata=strata, share=share, seed=seed, root=root
        )
        units, _ = _units(path, "unit", strata)
        parts = _assign(units, share, seed)
        explore = {u for u, p in parts.items() if p == "exploration"}
        confirm = {u for u, p in parts.items() if p == "confirmation"}
        assert explore | confirm == set(units) and not explore & confirm
        assert decision["body"]["details"]["units"] == {
            "exploration": len(explore),
            "confirmation": len(confirm),
        }
        by_stratum: dict = {}
        for u, s in units.items():
            by_stratum.setdefault(s, []).append(u)
        for members in by_stratum.values():
            k = sum(u in explore for u in members)
            assert int(share * len(members)) <= k <= int(share * len(members)) + 1
        out = view(dataset, ["unit", "y"], "estimate", root=root)
        assert units_in(out) == explore
        assert not units_in(out) & confirm
        read = _reads(root)[-1]
        assert read["body"]["row_scope"] == "exploration"
        assert read["body"]["row_count"] == 3 * len(explore)
        assert read["links"]["split"] == decision["id"]


def test_the_split_is_the_same_on_every_draw(project_in):
    root = project_in("split")
    path = _register(root)
    units, _ = _units(path, "unit", ["state"])
    assert _assign(units, 0.5, 7) == _assign(dict(reversed(units.items())), 0.5, 7)
    assert _assign(units, 0.5, 7) != _assign(units, 0.5, 8)


def test_split_is_refused_after_an_outcome_read(project_in):
    root = project_in("split")
    _register(root)
    view("panel", ["d", "x1"], "power", root=root)  # not an outcome: allowed before the split
    rain.log_read(
        dataset="panel", columns={"outcome": ["y"]}, row_scope="all", purpose="estimate", root=root
    )
    with pytest.raises(DataError, match="already read"):
        draw_split("panel", unit="unit", share=0.5, seed=1, root=root)


def test_split_is_refused_after_an_outcome_read_in_another_mode(project_in):
    root = project_in("look_logging")
    _register(root)
    view("panel", ["y"], "estimate", root=root)
    toml = root / "rain.toml"
    toml.write_text(
        toml.read_text(encoding="utf-8").replace('"look_logging"', '"split"'), encoding="utf-8"
    )
    with pytest.raises(DataError, match="already read"):
        draw_split("panel", unit="unit", share=0.5, seed=1, root=root)


def test_split_is_drawn_once(project_in):
    root = project_in("split")
    _register(root)
    draw_split("panel", unit="unit", strata=["state"], share=0.5, seed=1, root=root)
    with pytest.raises(DataError, match="drawn once"):
        draw_split("panel", unit="unit", strata=["state"], share=0.5, seed=2, root=root)


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"share": "auto"}, "needs --idea"),
        ({"share": 1.0}, "between 0 and 1"),
        ({"unit": "state"}, "role id"),
        ({"strata": ["x1"]}, "predetermined"),
        ({"share": 0.001}, "leaves a part empty"),
    ],
)
def test_split_refusals(project_in, kwargs, message):
    root = project_in("split")
    _register(root)
    args = {"unit": "unit", "share": 0.5, "seed": 1} | kwargs
    with pytest.raises(DataError, match=message):
        draw_split("panel", root=root, **args)
    assert not [e for e in Ledger(root).entries("decision") if e["body"]["kind"] == "split"]


def test_split_needs_split_mode(project):
    _register(project)
    with pytest.raises(DataError, match="split mode"):
        draw_split("panel", unit="unit", share=0.5, seed=1, root=project)


def test_split_records_hashes_not_units(project_in):
    root = project_in("split")
    _register(root)
    decision = draw_split("panel", unit="unit", strata=["state"], share=0.5, seed=3, root=root)
    text = (root / Ledger(root).path_for(decision)).read_text(encoding="utf-8")
    assert "u00" not in text  # no unit id in the ledger
    details = decision["body"]["details"]
    assert len(details["assignment_sha256"]) == 64 and details["algorithm"] == "rain.split/1"
    split_read = [r for r in _reads(root) if r["body"]["purpose"] == "split"]
    assert split_read and split_read[0]["body"]["columns"]["outcome"] == []


def test_a_corrected_file_keeps_the_split_but_new_units_break_it(project_in):
    root = project_in("split")
    path = _register(root)
    draw_split("panel", unit="unit", strata=["state"], share=0.5, seed=1, root=root)
    before = units_in(view("panel", ["unit", "y"], "estimate", root=root))
    rows = path.read_text(encoding="utf-8").splitlines()
    head, first = rows[0], rows[1].split(",")
    first[-1] = "99"  # a corrected x1 value: same units, same strata
    path.write_text("\n".join([head, ",".join(first), *rows[2:]]) + "\n", encoding="utf-8")
    add_dataset(
        "panel", path, use_restriction="public", roles=ROLES, predetermined=PREDETERMINED, root=root
    )
    assert units_in(view("panel", ["unit", "y"], "estimate", root=root)) == before
    with open(path, "a", encoding="utf-8") as handle:
        handle.write("u9999,0,A,small,t9,0,0,0,0\n")
    add_dataset(
        "panel", path, use_restriction="public", roles=ROLES, predetermined=PREDETERMINED, root=root
    )
    with pytest.raises(DataError, match="no longer holds"):
        view("panel", ["y"], "estimate", root=root)


# --- No route serves confirmation rows ----------------------------------------------------


def test_split_mode_serves_no_outcome_before_the_split(project_in):
    root = project_in("split")
    _register(root)
    with pytest.raises(DataError, match="before its split"):
        view("panel", ["y"], "estimate", root=root)
    assert _reads(root) == []


def test_view_has_no_way_to_ask_for_confirmation_rows():
    assert set(inspect.signature(view).parameters) == {
        "dataset",
        "columns",
        "purpose",
        "links",
        "root",
    }
    assert set(inspect.signature(rain.data.open_view).parameters) == {
        "dataset",
        "columns",
        "purpose",
        "links",
        "root",
    }


def test_the_public_surface_of_rain_data_is_reviewed():
    """A new public function in rain.data must be added here, after checking it can never
    return a confirmation row. Only view and open_view serve rows."""
    public = {
        name
        for name, obj in vars(rain.data).items()
        if not name.startswith("_") and callable(obj) and obj.__module__ == "rain.data"
    }
    assert public == {
        "DataError",
        "add_dataset",  # registers; serves no rows
        "draw_split",  # writes hashes and counts; serves no rows
        "effective_restriction",
        "marginal_moments",  # four numbers, exploration rows only in split mode
        "open_view",  # exploration rows only in split mode
        "plan_view",  # checks only
        "registry",
        "split_entry",
        "view",  # exploration rows only in split mode
    }
    assert rain.view is view
