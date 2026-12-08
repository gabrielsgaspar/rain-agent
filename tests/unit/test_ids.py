from rain.ids import is_id, new_id


def test_ids_have_ulid_shape_and_are_unique():
    ids = {new_id() for _ in range(1000)}
    assert len(ids) == 1000
    assert all(is_id(i) for i in ids)


def test_ids_sort_by_time():
    assert new_id(1_000) < new_id(2_000)
